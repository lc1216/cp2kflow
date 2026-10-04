"""生成 CP2K「用户决策面」参数清单：只保留手册标注为常用/重要的参数。

与 COMMON_SETTINGS.md 的分工
---------------------------
* ``CP2K_INPUT_REFERENCE.txt`` —— 全量 2.7 万参数（查"存在什么"）
* ``COMMON_SETTINGS.md``       —— 10 类任务的**教程式**速查（带示例，教你写）
* ``USER_PARAMETERS.md``（本文件）—— **决策面清单**：手册标 ⭐ 的参数，
  按所属段列出，用于快速判断"这个段里我到底需要关心哪几个"

筛选口径
--------
1. 手册把常改的参数用粗体（``vital``）标出 —— 这是**官方口径**的"该关心的参数"，
   全树共 387 处、325 个不同名字；
2. 另外补上**关键入口子段**（如 ``&OT``、``&SMEAR``、``&XC_FUNCTIONAL``）：
   它们本身没有 ⭐ 参数，却是启用某项功能必须写的，漏了就没法用；
3. ``__CONTROL_VAL`` / ``__ROOT__`` 这类内部记账键一律排除。

类型与默认值仍从 ``CP2K_INPUT_REFERENCE.json`` 取，不手写。

用法::

    python tools/make_user_params.py            # 生成
    python tools/make_user_params.py --check    # 只校验是否最新
    python tools/make_user_params.py --stats    # 只看口径统计
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cp2k_ref_hierarchy as H  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUTFILE = "USER_PARAMETERS.md"

#: 内部记账键，不是给用户调的
INTERNAL = {"__CONTROL_VAL", "__ROOT__", "SECTION_PARAMETERS"}

#: 说明行截断长度（取自手册 description 的首段，太长会让清单失去"可扫读"的意义）
DESC_LIMIT = 110

#: 无论有没有 ⭐ 参数，都要列出来的关键入口子段 —— 它们不写就没法启用对应功能。
#: 值是给这些段的一句话说明（手册的 section 说明常常为空或过短）。
KEY_SECTIONS: dict[str, str] = {
    "MOTION.GEO_OPT": "固定晶胞的原子位置优化；与 &CELL_OPT 二选一",
    "MOTION.CELL_OPT": "原子+晶胞同时优化（变胞）；与 &GEO_OPT 二选一",
    "MOTION.GEO_OPT.BFGS": "BFGS 优化器参数（信赖域、Hessian）",
    "MOTION.CELL_OPT.BFGS": "BFGS 优化器参数（信赖域、Hessian）",
    "MOTION.MD": "从头算分子动力学；系综由 ENSEMBLE 决定",
    "MOTION.MD.THERMOSTAT": "控温（NVT 必需）",
    "MOTION.MD.BAROSTAT": "控压（NPT 必需）",
    "MOTION.BAND": "NEB 微动弹性带；端点用 &REPLICA 给",
    "MOTION.BAND.OPTIMIZE_BAND": "路径优化器选择（DIIS/SD/MD）",
    "MOTION.BAND.CONVERGENCE_CONTROL": "NEB 收敛判据",
    "FORCE_EVAL.DFT.SCF": "SCF 迭代控制：收敛阈值与步数",
    "FORCE_EVAL.DFT.SCF.OT": "轨道变换求解器（大体系推荐）；与对角化互斥",
    "FORCE_EVAL.DFT.SCF.DIAGONALIZATION": "传统对角化求解器；金属/smearing 走这条",
    "FORCE_EVAL.DFT.SCF.MIXING": "对角化模式的密度混合（收敛震荡就调它）",
    "FORCE_EVAL.DFT.SCF.SMEAR": "分数占据/展宽；金属性体系必需",
    "FORCE_EVAL.DFT.SCF.OUTER_SCF": "两层 SCF（外层收敛）",
    "FORCE_EVAL.DFT.SCF.MOM": "钉住轨道占据，锁定特定自旋态",
    "FORCE_EVAL.DFT.MGRID": "平面波网格：CUTOFF/REL_CUTOFF，精度第一开关",
    "FORCE_EVAL.DFT.QS": "Quickstep 主设置（GPW/GAPW、积分阈值）",
    "FORCE_EVAL.DFT.XC.XC_FUNCTIONAL": "泛函选择：名字写在段名后面，如 &XC_FUNCTIONAL PBE",
    "FORCE_EVAL.DFT.XC.VDW_POTENTIAL": "色散修正（D3、VV10…）",
    "FORCE_EVAL.SUBSYS.KIND": "按元素给基组/赝势/初始磁矩",
    "FORCE_EVAL.SUBSYS.KIND.DFT_PLUS_U": "DFT+U：给该元素 L 与有效 U",
    "FORCE_EVAL.PRINT": "受力/应力等输出控制",
    "FORCE_EVAL.DFT.PRINT": "电子结构量输出（轨道、密度、布居、DOS）",
    "MOTION.PRINT": "轨迹/重启/收尾结构输出",
    "MOTION.PRINT.TRAJECTORY": "轨迹文件（格式、单位、文件名）",
    "MOTION.PRINT.RESTART": "重启文件（续算必需）",
    "MOTION.PRINT.FINAL_STRUCTURE": "收尾结构（默认同时出 xyz 与 cif）",
    "GLOBAL": "任务类型、项目名、并行/输出全局设置",
}


def load_tree() -> dict:
    path = ROOT / H.OUTDIR / "CP2K_INPUT_REFERENCE.json"
    if not path.is_file():
        sys.exit(f"找不到 {path}，先跑 python tools/cp2k_ref_hierarchy.py")
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def index(nodes: list, parent="") -> dict[str, dict]:
    out: dict[str, dict] = {}
    for n in nodes:
        path = f"{parent}.{n['name']}" if parent else n["name"]
        out[path] = n
        out.update(index(n.get("sections", []), path))
    return out


def first_sentence(text: str, limit: int = DESC_LIMIT) -> str:
    """取描述的首段，压到 limit 以内，去掉手册里的样板句。"""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if not t:
        return ""
    # 手册后面常跟 "Valid values: A … B …"，对扫读没帮助，砍掉
    t = t.split("Valid values:")[0].strip()
    # 取到第一个句末标点
    m = re.match(r"^(.{20,}?[.。;；])\s", t + " ")
    if m and len(m.group(1)) <= limit:
        t = m.group(1)
    if len(t) > limit:
        t = t[: limit - 1].rstrip() + "…"
    return t


def fmt_meta(kw: dict) -> str:
    dtype = kw.get("type") or "?"
    default = kw.get("default") or ""
    return f"`{dtype}` / `{default}`" if default else f"`{dtype}`"


def collect(tree: dict) -> tuple[dict[str, list[dict]], dict[str, str], dict]:
    """返回 (段路径 → ⭐参数列表, 段路径 → 说明, 统计)。"""
    idx = index(tree["sections"])
    picked: dict[str, list[dict]] = {}
    for path, node in idx.items():
        kws = [
            k
            for k in node.get("keywords", [])
            if k.get("vital") and k["name"] not in INTERNAL
        ]
        if kws:
            picked[path] = kws

    # 汇总统计
    all_kw = sum(len(n.get("keywords", [])) for n in idx.values())
    star_rows = sum(len(v) for v in picked.values())
    star_names = {k["name"] for v in picked.values() for k in v}
    stats = {
        "sections_total": len(idx),
        "keywords_total": all_kw,
        "sections_with_star": len(picked),
        "star_rows": star_rows,
        "star_names": len(star_names),
        "key_sections": len(KEY_SECTIONS),
    }
    return picked, idx, stats


def render_with(
    tree: dict,
    describe,
    section_note,
    title: str,
    intro: str,
    nav_lines: list[str],
    howto: list[str],
    appendix_intro: str,
    appendix_cols: tuple[str, str, str],
    footer_cmd: str,
) -> str:
    """通用渲染器：把决策面清单渲染成 Markdown。

    ``describe(path, kw) -> str`` 给出参数说明，``section_note(path) -> str`` 给出
    关键子段的一句话说明 —— 英文版与中文版的差别只在这两个函数和文案，
    结构完全共用，避免两份文件出现不一致的排版或口径。
    """
    picked, idx, stats = collect(tree)

    out: list[str] = []
    out.append(title)
    out.append("")
    out.append(intro.format(**stats, pct=stats["star_rows"] / stats["keywords_total"] * 100))
    out.append("")
    out.extend(nav_lines)
    out.append("")
    out.extend(howto)
    out.append("")

    # 只保留"有 ⭐ 参数"或"是关键入口"的段
    keep = set(picked) | set(KEY_SECTIONS)
    # 父段若只因为有子段被保留而没有自己的内容，也一并显示以保留层级
    for p in list(keep):
        parts = p.split(".")
        for i in range(1, len(parts)):
            keep.add(".".join(parts[:i]))

    # 按树顺序输出（深度优先），保持和手册一致的心智模型
    ordered: list[tuple[int, str]] = []

    def walk(nodes: list, parent="", depth=0):
        for n in nodes:
            path = f"{parent}.{n['name']}" if parent else n["name"]
            if path in keep:
                ordered.append((depth, path))
            walk(n.get("sections", []), path, depth + 1)

    walk(tree["sections"])

    out.append("## 清单")
    out.append("")
    for depth, path in ordered:
        name = path.split(".")[-1]
        kws = picked.get(path, [])
        indent = "  " * depth

        note = section_note(path)
        head = f"{indent}- **`&{name}`**"
        if note:
            head += f" ◆ — {note}"
        out.append(head)

        for k in kws:
            desc = describe(path, k)
            line = f"{indent}  - `{k['name']}` — {fmt_meta(k)}"
            if desc:
                line += f" — {desc}"
            out.append(line)
    out.append("")

    # 附录：按名字去重的索引
    out.append("## 附录：按名字索引")
    out.append("")
    out.append(appendix_intro)
    out.append("")
    h_name, h_count, h_where = appendix_cols
    out.append(f"| {h_name} | {h_count} | {h_where} |")
    out.append("|---|---|---|")
    where: dict[str, list[str]] = {}
    for path, kws in picked.items():
        for k in kws:
            where.setdefault(k["name"], []).append(path)
    for nm in sorted(where):
        paths = where[nm]
        shown = ", ".join(f"`{p.split('.')[-1]}`" for p in paths[:6])
        if len(paths) > 6:
            shown += f" …(+{len(paths) - 6})"
        out.append(f"| `{nm}` | {len(paths)} | {shown} |")
    out.append("")
    out.append(footer_cmd)
    return "\n".join(out).rstrip() + "\n"


def render(tree: dict) -> str:
    return render_with(
        tree,
        describe=lambda path, kw: first_sentence(kw.get("description", "")),
        section_note=lambda path: KEY_SECTIONS.get(path, ""),
        title="# CP2K 用户决策面参数清单（USER PARAMETERS）",
        intro=(
            "全树有 {sections_total} 个段、{keywords_total} 处参数；"
            "其中手册用粗体标为**常用/重要**的只有 "
            "**{star_rows} 处 / {star_names} 个不同名字**"
            "（{pct:.1f}%）。本文件就是这份清单，另补 {key_sections} 个"
            "「不写就没法启用功能」的关键入口子段。"
        ),
        nav_lines=[
            "> 分工：",
            "> - 想知道**存在什么** → [`CP2K_INPUT_REFERENCE.txt`](CP2K_INPUT_REFERENCE.txt)（全量）",
            "> - 想学**怎么写**（带完整示例）→ [`COMMON_SETTINGS.md`](COMMON_SETTINGS.md)（教程）",
            "> - 想知道**该关心哪几个** → 本文件（英文原文）／"
            "[`USER_PARAMETERS_CHINESE.md`](USER_PARAMETERS_CHINESE.md)（中文版，条目相同）",
        ],
        howto=[
            "**怎么读**：`类型 / 默认值` 取自手册；带 `◆` 的是子段（入口），",
            "不带的是参数。⭐ 是手册自己的「常用」标注。",
        ],
        appendix_intro=(
            "同一个名字常出现在多个段（例如 `EPS_SCF` 在 SCF、OUTER_SCF、LS_SCF 都有）。"
            "下表列出每个 ⭐ 名字出现在哪些段，便于判断「我改的是不是那个」。"
        ),
        appendix_cols=("参数名", "出现段数", "所在段"),
        footer_cmd="\n".join([
            "## 生成",
            "",
            "```bash",
            "python tools/make_user_params.py          # 重新生成",
            "python tools/make_user_params.py --check  # 只校验是否最新",
            "python tools/make_user_params.py --stats  # 只看口径统计",
            "```",
        ]),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 CP2K 用户决策面参数清单")
    parser.add_argument("--check", action="store_true", help="只校验是否最新")
    parser.add_argument("--stats", action="store_true", help="只打印统计")
    args = parser.parse_args(argv)

    tree = load_tree()
    if args.stats:
        _picked, _idx, stats = collect(tree)
        for k, v in stats.items():
            print(f"{k}: {v}")
        print(f"占比: {stats['star_rows'] / stats['keywords_total'] * 100:.2f}%")
        return 0

    text = render(tree)
    target = ROOT / H.OUTDIR / OUTFILE
    if args.check:
        if not target.is_file():
            print(f"{target} 不存在")
            return 1
        if target.read_text(encoding="utf-8") != text:
            print(f"{target} 已过期，请跑 python tools/make_user_params.py")
            return 1
        print(f"[OK] {target.name} 是最新的")
        return 0

    target.write_text(text, encoding="utf-8")
    print(f"已写入 {target}（{len(text)} 字符）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
