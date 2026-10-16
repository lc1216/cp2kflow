"""🧯 作业失败分类与自动恢复。

为什么在 `flows/` 而不是 `core/`
--------------------------------
本模块依赖 `scf_guard`（CP2K 的 `&SCF` 升级阶梯），而那份阶梯是**领域知识**，
已经按分层规则搬到 `flows/scf_guard.py`；`core/` 不许 import `flows/`，
所以"依赖阶梯"的这份失败处置也跟着下沉到领域层（另一条路是依赖注入，
但这里的建议文本本身就是 CP2K/队列口味的，留在 `core/` 只会让"core 不知道
任何计算类型"这条红线变成一句空话）。公开函数名一个都没改。

为什么先分类再动手
-----------------
"作业失败了"有很多种，**只有一种该改输入**：

| 类别 | 典型证据 | 正确的处置 |
|---|---|---|
| `scf` | 日志有 `SCF run NOT converged` | 升级 `&SCF` 策略后重投（唯一该改输入的） |
| `timeout` | state=TIMEOUT / `DUE TO TIME LIMIT` | 延长墙钟或分段续跑；**升级 SCF 毫无用处** |
| `memory` | state=OUT_OF_MEMORY / `Out of memory` | 调小 `CUTOFF`/`REL_CUTOFF` 或加内存 |
| `disk` | `No space left on device` / 配额 | 清理目录/查配额 |
| `node` | state=NODE_FAIL / `slurmstepd: error` | 集群瞬时故障：**原样重投**，别动输入 |
| `cancelled` | state=CANCELLED | 人为取消或依赖失败：确认原因后重投 |
| `none` | 正常收尾 | 什么都不做 |

因此这里的规矩是：**只有 SCF 改输入；瞬时故障原样重投；超时/内存/磁盘一律不自动重投**，
只给出该改什么。盲目自动重投会掩盖真实故障并浪费机时。
"""

import os
from dataclasses import asdict, dataclass

import ui

from flows import scf_guard

#: Slurm 作业状态 → 失败类别（状态是权威证据，优先于日志）
STATE_CATEGORIES = {
    "TIMEOUT": "timeout",
    "DEADLINE": "timeout",
    "OUT_OF_MEMORY": "memory",
    "OOM": "memory",
    "NODE_FAIL": "node",
    "BOOT_FAIL": "node",
    "CANCELLED": "cancelled",
}

#: 日志特征 → 失败类别（状态缺失或状态为 FAILED 时使用）
LOG_PATTERNS = (
    ("memory", r"out of memory|oom[-_ ]?kill|exceeded .{0,20}memory|"
               r"cannot allocate memory|insufficient memory|bad_alloc"),
    ("timeout", r"due to time limit|time limit|maximum walltime|wall ?clock.{0,20}limit"),
    ("disk", r"no space left on device|disk quota exceeded|read-only file system"),
    ("node", r"slurmstepd: error|node failure|mpi_abort|orted: |oom-kill"),
)

#: 各类别给用户的一句话建议
ADVICE = {
    "scf": "用 `cp2kflow scf <目录>`（或 recover）升级 &SCF 策略后重投；原输入会自动时间戳留档",
    "timeout": "延长墙钟（执行向导里的 Slurm 墙钟提问 / spec 的 options.walltime / "
               "提交脚本 -t）或改为分段 RESTART 续跑；"
               "**不要去升级 SCF**，那是另一回事",
    "memory": "降低 MGRID/CUTOFF 或提高 --mem；先看 slurm-*.out 里的峰值内存",
    "disk": "清理工作目录或检查配额（wfn/轨迹文件常是大头）",
    "node": "集群节点瞬时故障：可直接原样重投，输入文件不用改",
    "cancelled": "人为取消或上游依赖失败：确认原因后再重投",
    "unknown": "先看 slurm-*.out 的退出原因与 CP2K 日志尾部，不要盲目改输入",
    "none": "无需处置",
}

#: 可以"原样重投"的类别（瞬时故障）
TRANSIENT = ("node",)


@dataclass
class Failure:
    category: str
    reason: str
    evidence: str = ""
    advice: str = ""
    state: str = ""

    @property
    def scf_retryable(self):
        return self.category == "scf"

    @property
    def transient(self):
        return self.category in TRANSIENT

    def as_dict(self):
        return asdict(self)


def classify_failure(state=None, log_text=""):
    """判定失败类别。state（Slurm 状态）优先，其次日志特征，最后 SCF 签名。"""
    state = (state or "").strip().upper()
    log_text = log_text or ""

    if state in ("COMPLETED",):
        return Failure("none", "作业正常完成", state=state, advice=ADVICE["none"])
    if state in STATE_CATEGORIES:
        category = STATE_CATEGORIES[state]
        return Failure(category, f"Slurm 状态 {state}", state=state, advice=ADVICE[category])

    for category, pattern in LOG_PATTERNS:
        match = _search(pattern, log_text)
        if match:
            return Failure(category, f"日志命中 {category} 特征", evidence=match,
                           state=state, advice=ADVICE[category])

    diagnosis = scf_guard.detect_scf_failure(log_text)
    if diagnosis["failed"]:
        return Failure("scf", diagnosis["reason"], evidence=diagnosis["evidence"],
                       state=state, advice=ADVICE["scf"])

    if state and state not in ("COMPLETED", "RUNNING", "PENDING"):
        return Failure("unknown", f"Slurm 状态 {state}，日志里没有可识别的失败特征",
                       state=state, advice=ADVICE["unknown"])
    return Failure("unknown", "没有可识别的失败特征，且日志未正常收尾",
                   state=state, advice=ADVICE["unknown"])


def _search(pattern, text, width=120):
    import re
    match = re.search(pattern, text, re.I)
    if not match:
        return ""
    start = max(0, match.start() - width // 2)
    return " ".join(text[start:match.end() + width].split())


def recover_directory(directory=".", state=None, attempts_left=0, submit=False,
                      log_path=None, inp_path=None, current_level=None):
    """对一个失败作业目录执行恢复，返回结果 dict。

    行为矩阵（刻意保守）：
    - `scf` 且还有次数 → 升级 `&SCF` 一级 + （submit 时）重投；
    - `node`（瞬时故障）→ 不动输入，submit 时原样重投；
    - `timeout`/`memory`/`disk`/`unknown` → **不改不投**，只给建议；
    - `none` → 什么都不做。
    """
    log_path = log_path or scf_guard.find_log(directory)
    text = scf_guard.read_log(log_path) if log_path and os.path.exists(log_path) else ""
    failure = classify_failure(state=state, log_text=text)

    result = {"directory": directory, "action": "none", "level": None, "job_id": None,
              "log": log_path, "input": None, **failure.as_dict()}

    if failure.category == "none":
        result["message"] = "本次运行没有失败，无需恢复"
        return result

    if failure.category == "scf":
        inp_path = inp_path or scf_guard.find_input(directory, log_path)
        if not inp_path:
            result["action"] = "manual"
            result["message"] = "找不到输入文件，无法自动升级；请手动处理"
            return result
        if current_level is None:
            with open(inp_path, "r", encoding="utf-8") as fh:
                current_level = scf_guard.detect_current_level(fh.readlines())
        plan = scf_guard.plan_recovery(text, current_level)
        if attempts_left <= 0 or plan["next_level"] is None:
            result["action"] = "give_up"
            result["message"] = (f"SCF 已无可用升级（当前级别 {current_level}，剩余次数 {attempts_left}）："
                                 + plan["action_text"])
            return result
        applied = scf_guard.apply_level(inp_path, plan["next_level"])
        result.update(action="escalate_resubmit", level=applied["level"], input=inp_path,
                      backup=applied["backup"])
        result["message"] = (f"已升级 &SCF 到级别 {applied['level']}（{applied['label']}）"
                             f"，原输入留档 {os.path.basename(applied['backup'] or '')}")
    elif failure.transient:
        result["action"] = "resubmit_same"
        result["message"] = "瞬时故障：输入保持不变，直接重投"
    else:
        result["action"] = "manual"
        result["message"] = f"不自动重投（{failure.category}）：{failure.advice}"

    if submit and result["action"] in ("escalate_resubmit", "resubmit_same"):
        result["job_id"] = ui.submit(directory)
        result["message"] += f"；已重投 → Job ID {result['job_id']}"
    return result
