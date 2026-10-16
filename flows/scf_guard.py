"""🔁 SCF 失败自动降级：诊断失败日志 → 升级 &SCF 策略 → 备份并重投。

为什么在 `flows/` 而不是 `core/`
--------------------------------
这里的每一行都是 **CP2K 领域知识**（`&SCF` 段的写法、`OT`/`DIIS`/`ADDED_MOS`/`SMEAR`
这些关键字的组合、CP2K 日志里的失败签名），不是"纯解析/输入改写"这类基础设施。
`core/` 的契约是"不知道任何计算类型存在"（见 `tests/test_layering.py`），
所以这份阶梯归领域层：原 `core/scf_guard.py` 原样搬到 `flows/scf_guard.py`，
公开函数名一个都没改。

为什么是"事后"闭环
-----------------
SCF 是否收敛取决于集群上真实跑出来的结果，生成器无法预判。因此这里的闭环是：

    detect_scf_failure(日志)  →  escalate(&SCF, 下一级)  →  备份旧输入  →  （可选）重新提交

阶梯里的每一级 SCF 写法都取自本仓库**已在用**的组合（cell_opt 的三种自洽策略、
AIMD 的 SCF 重建），不引入未经核对的新关键字：

    0 原样不动
    1 OT + DIIS + FULL_SINGLE_INVERSE + &OUTER_SCF          （绝缘体/分子，最快）
    2 OT + CG + LINE_SEARCH 2PNT + &OUTER_SCF               （难收敛的几何）
    3 关闭 OT：SCF_GUESS ATOMIC + ADDED_MOS + FERMI_DIRAC SMEAR + Broyden 混合
                                                            （金属/近简并，最稳但最慢）
"""

import os
import re

from core import cp2kinp
from core.fsutil import backup_file

#: 升级阶梯：level → (标签, &SCF 段体行, 说明)
SCF_LEVELS = {
    1: ("OT-DIIS", [
        "      SCF_GUESS ATOMIC\n",
        "      MAX_SCF 400\n",
        "      EPS_SCF {eps_scf}\n",
        "      &OT ON\n",
        "        MINIMIZER DIIS\n",
        "        PRECONDITIONER FULL_SINGLE_INVERSE\n",
        "      &END OT\n",
        "      &OUTER_SCF\n",
        "        MAX_SCF 10\n",
        "        EPS_SCF {eps_scf}\n",
        "      &END OUTER_SCF\n",
    ], "OT + DIIS + OUTER_SCF：绝缘体/分子体系的首选"),
    2: ("OT-CG", [
        "      SCF_GUESS ATOMIC\n",
        "      MAX_SCF 400\n",
        "      EPS_SCF {eps_scf}\n",
        "      &OT ON\n",
        "        MINIMIZER CG\n",
        "        LINE_SEARCH 2PNT\n",
        "        PRECONDITIONER FULL_SINGLE_INVERSE\n",
        "      &END OT\n",
        "      &OUTER_SCF\n",
        "        MAX_SCF 10\n",
        "        EPS_SCF {eps_scf}\n",
        "      &END OUTER_SCF\n",
    ], "OT + CG + 2PNT 线搜索 + OUTER_SCF：OT 仍可用但 DIIS 反复震荡时"),
    3: ("DIAG-SMEAR", [
        "      &OT OFF\n      &END OT\n",
        "      SCF_GUESS ATOMIC\n",
        "      EPS_SCF {eps_scf}\n",
        "      MAX_SCF 400\n",
        "      ADDED_MOS -1\n",
        "      &SMEAR ON\n",
        "        METHOD FERMI_DIRAC\n",
        "        ELECTRONIC_TEMPERATURE [K] 800\n",
        "      &END SMEAR\n",
        "      &MIXING\n",
        "        METHOD BROYDEN_MIXING\n",
        "        ALPHA 0.03\n",
        "        NBROYDEN 8\n",
        "      &END MIXING\n",
    ], "关闭 OT + Fermi-Dirac 展宽 + Broyden 混合：金属/近简并体系的兜底"),
}

MAX_LEVEL = max(SCF_LEVELS)

#: 日志里代表"SCF 没能收敛"的签名（大小写不敏感）
_FAILURE_PATTERNS = (
    (r"SCF run NOT converged", "CP2K 明确报告 SCF run NOT converged"),
    (r"SCF run did not converge", "CP2K 报告 SCF run did not converge"),
    (r"SCF is not converged", "CP2K 报告 SCF is not converged"),
    (r"Maximum number of SCF iterations", "达到 SCF 最大迭代数"),
)

#: 正常收尾的签名（用于区分"没跑完"与"跑完了但结果不对"）
_COMPLETED_PATTERNS = (
    r"PROGRAM ENDED AT",
    r"CP2K\|\s*PROGRAM ENDED",
)


def detect_scf_failure(text):
    """诊断日志：返回 dict(reason, evidence, completed, failed)。

    failed=True 仅在有明确 SCF 失败签名时为真；仅仅"没有正常收尾"会给出
    completed=False 但不武断判定为 SCF 失败（可能是超时被杀、磁盘满等）。
    """
    completed = any(re.search(pattern, text, re.I) for pattern in _COMPLETED_PATTERNS)
    for pattern, reason in _FAILURE_PATTERNS:
        match = re.search(pattern, text, re.I)
        if match:
            return {"failed": True, "completed": completed, "reason": reason,
                    "evidence": _evidence(text, match.start())}
    if not completed:
        return {"failed": False, "completed": False,
                "reason": "日志里没有正常收尾标志（PROGRAM ENDED AT），但也未见 SCF 失败签名",
                "evidence": _evidence(text, len(text) - 1)}
    return {"failed": False, "completed": True, "reason": "日志正常收尾，未见 SCF 失败签名",
            "evidence": ""}


def _evidence(text, offset, width=120):
    start = max(0, offset - width // 2)
    return " ".join(text[start:offset + width].split())


def read_log(path, limit=4_000_000):
    with open(path, "r", encoding="utf-8", errors="ignore") as fh:
        return fh.read(limit)


def find_log(directory="."):
    """找最可能的主日志：优先 <PROJECT>.out，其次非数字/非 slurm 的 .out，最后.log。"""
    names = [n for n in os.listdir(directory)
             if n.endswith(".out") or n.endswith(".log")]
    if not names:
        return None

    def rank(name):
        stem = os.path.splitext(name)[0]
        penalised = stem.isdigit() or "slurm" in name.lower() or "-BAND" in name
        return (penalised, -os.path.getmtime(os.path.join(directory, name)))

    return os.path.join(directory, sorted(names, key=rank)[0])


def find_input(directory=".", log_path=None):
    """找与日志配套的输入文件：优先同名的 .inp，其次目录里唯一的 .inp。"""
    inps = [n for n in os.listdir(directory) if n.endswith(".inp")]
    if not inps:
        return None
    if log_path:
        stem = os.path.splitext(os.path.basename(log_path))[0]
        same = [n for n in inps if os.path.splitext(n)[0] == stem]
        if same:
            return os.path.join(directory, same[0])
    if len(inps) == 1:
        return os.path.join(directory, inps[0])
    return os.path.join(directory, sorted(inps, key=lambda n: -os.path.getmtime(
        os.path.join(directory, n)))[0])


def current_eps_scf(doc, default="1.0E-6"):
    scf = doc.find_deep("SCF")
    if scf is not None and scf.get("EPS_SCF"):
        return scf.get("EPS_SCF")
    return default


def apply_level(inp_path, level, eps_scf=None):
    """把输入文件的 &SCF 段改写为指定升级级别（先备份原文件）。

    返回 dict(path, level, label, description, eps_scf, backup)。
    """
    if level not in SCF_LEVELS:
        raise ValueError(f"未知的 SCF 升级级别: {level}（可用: {sorted(SCF_LEVELS)}）")

    with open(inp_path, "r", encoding="utf-8") as fh:
        lines = fh.readlines()
    doc = cp2kinp.parse(lines)
    scf = doc.find_deep("SCF")
    if scf is None:
        raise ValueError(f"{inp_path} 里找不到 &SCF 段，无法升级自洽策略")

    label, body, description = SCF_LEVELS[level]
    eps = eps_scf or current_eps_scf(doc)
    scf.replace_body([line.format(eps_scf=eps) for line in body])

    backup = backup_file(inp_path, suffix=".bak", overwrite=False)
    with open(inp_path, "w", encoding="utf-8") as fh:
        fh.writelines(doc.dump().splitlines(keepends=True))
    return {"path": inp_path, "level": level, "label": label, "description": description,
            "eps_scf": eps, "backup": backup}


def next_level(level):
    """返回下一级；已到顶返回 None。"""
    return level + 1 if level + 1 <= MAX_LEVEL else None


def detect_current_level(lines):
    """从输入里判断当前处在哪一级，便于"再跑一次自动再升一级"。"""
    doc = cp2kinp.parse(lines)
    scf = doc.find_deep("SCF")
    if scf is None:
        return 0
    ot = scf.first("OT")
    if ot is None:
        # 未指定算法（CP2K 用默认值）：属于"基线"，阶梯应从 1 开始，不能当成已到 3 级
        return 0
    if (ot.arg or "").upper() in (".FALSE.", "F", "OFF"):
        return 3
    minimizer = (ot.get("MINIMIZER") or "").upper()
    if minimizer == "CG":
        return 2
    return 1


def plan_recovery(log_text, current_level=0):
    """只做决策、不动文件：返回 dict(failed, reason, evidence, next_level, action)。

    action ∈ {"escalate", "resubmit_same", "investigate", "none"}
    """
    diagnosis = detect_scf_failure(log_text)
    level = next_level(current_level)
    if diagnosis["failed"]:
        if level is None:
            return {**diagnosis, "next_level": None, "action": "investigate",
                    "action_text": f"已到最高级别 {MAX_LEVEL} 仍不收敛，需要人工介入"
                                   "（检查几何/磁性/展宽/基组设置）"}
        label, _, description = SCF_LEVELS[level]
        return {**diagnosis, "next_level": level, "action": "escalate",
                "action_text": f"升级到级别 {level}（{label}）：{description}"}
    if not diagnosis["completed"]:
        return {**diagnosis, "next_level": None, "action": "investigate",
                "action_text": "日志没有正常收尾也没有 SCF 失败签名：可能是超时被判、磁盘/内存不足，"
                               "建议先看 slurm-*.out 的退出原因，不要盲目升级 SCF"}
    return {**diagnosis, "next_level": None, "action": "none",
            "action_text": "本次运行没有 SCF 失败，无需降级"}
