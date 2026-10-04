"""生成 CP2K 决策面参数的**中文版**：USER_PARAMETERS_CHINESE.md。

与 USER_PARAMETERS.md 的关系
---------------------------
两份文件**条目完全相同**（同一套筛选口径：手册标 ⭐ 的参数 + 关键入口子段），
差别只在说明文字：英文版用手册原文，本文件用中文。

中文说明维护在 ``tools/user_params_zh.py``：
* ``ZH_BY_NAME`` —— 参数名 → 中文（绝大多数参数各处含义一致）
* ``ZH_BY_PATH`` —— (参数名, 段) → 中文（同名但含义随段不同的，必须精确指定）
* ``SECTION_ZH`` —— 关键入口子段的中文说明

排版复用 ``make_user_params.render_with``，保证两份文件结构一致。

用法::

    python tools/make_user_params_zh.py
    python tools/make_user_params_zh.py --check
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cp2k_ref_hierarchy as H  # noqa: E402
import make_user_params as U  # noqa: E402
import user_params_zh as ZH  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUTFILE = "USER_PARAMETERS_CHINESE.md"


def load_tree() -> dict:
    path = ROOT / H.OUTDIR / "CP2K_INPUT_REFERENCE.json"
    if not path.is_file():
        sys.exit(f"找不到 {path}，先跑 python tools/cp2k_ref_hierarchy.py")
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def describe(path: str, kw: dict) -> str:
    """取中文说明：先看 (名字, 段) 的精确覆盖，再退回按名字的通用说明。"""
    key = (kw["name"], path)
    if key in ZH.ZH_BY_PATH:
        return ZH.ZH_BY_PATH[key]
    return ZH.ZH_BY_NAME.get(kw["name"], "")


def missing_translations(tree: dict) -> list[tuple[str, str]]:
    """找出还没有中文说明的条目（应为空；非空说明翻译表有缺口）。"""
    picked, _idx, _stats = U.collect(tree)
    out = []
    for path in sorted(picked):
        for k in picked[path]:
            if not describe(path, k):
                out.append((k["name"], path))
    return out


def render(tree: dict) -> str:
    return U.render_with(
        tree,
        describe=describe,
        section_note=lambda path: ZH.SECTION_ZH.get(
            path, U.KEY_SECTIONS.get(path, "")
        ),
        title="# CP2K 用户决策面参数清单（中文版）",
        intro=(
            "本文件与 [`USER_PARAMETERS.md`](USER_PARAMETERS.md) **条目完全相同**，"
            "只是把说明换成了中文。\n\n"
            "全树有 {sections_total} 个段、{keywords_total} 处参数；"
            "手册用粗体标为**常用/重要**的只有 "
            "**{star_rows} 处 / {star_names} 个不同名字**（{pct:.1f}%）。"
            "本文件就是这份清单，另补 {key_sections} 个"
            "「不写就没法启用功能」的关键入口子段。"
        ),
        nav_lines=[
            "> 分工：",
            "> - 想知道**存在什么** → [`CP2K_INPUT_REFERENCE.txt`](CP2K_INPUT_REFERENCE.txt)（全量）",
            "> - 想学**怎么写**（带完整示例）→ [`COMMON_SETTINGS.md`](COMMON_SETTINGS.md)（教程）",
            "> - 想知道**该关心哪几个** → 本文件（中文）／"
            "[`USER_PARAMETERS.md`](USER_PARAMETERS.md)（英文原文）",
        ],
        howto=[
            "**怎么读**：`类型 / 默认值` 取自手册；带 `◆` 的是子段（入口），",
            "不带的是参数。⭐ 是手册自己的「常用」标注。",
            "",
            "说明为中文翻译/整理，参数名、段名与取值保持英文 —— 它们在输入文件里要原样写。",
            "个别参数名在不同段含义不同（如 `EPS_FILTER`、`ALGORITHM`），已按所在段分别给出。",
        ],
        appendix_intro=(
            "同一个名字常出现在多个段（例如 `EPS_SCF` 在 SCF、OUTER_SCF、LS_SCF 都有）。"
            "下表列出每个 ⭐ 名字出现在哪些段，便于判断「我改的是不是那个」。"
        ),
        appendix_cols=("参数名", "出现段数", "所在段"),
        footer_cmd="\n".join([
            "## 生成",
            "",
            "中文说明维护在 [`tools/user_params_zh.py`](../tools/user_params_zh.py)。",
            "",
            "```bash",
            "python tools/make_user_params_zh.py          # 重新生成",
            "python tools/make_user_params_zh.py --check  # 只校验是否最新",
            "```",
        ]),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成决策面参数的中文版清单")
    parser.add_argument("--check", action="store_true", help="只校验是否最新")
    args = parser.parse_args(argv)

    tree = load_tree()

    gaps = missing_translations(tree)
    if gaps:
        print(f"有 {len(gaps)} 条没有中文说明：", file=sys.stderr)
        for name, path in gaps[:20]:
            print(f"  {name}  [{path}]", file=sys.stderr)
        return 2

    text = render(tree)
    target = ROOT / H.OUTDIR / OUTFILE
    if args.check:
        if not target.is_file():
            print(f"{target} 不存在")
            return 1
        if target.read_text(encoding="utf-8") != text:
            print(f"{target} 已过期，请跑 python tools/make_user_params_zh.py")
            return 1
        print(f"[OK] {target.name} 是最新的")
        return 0

    target.write_text(text, encoding="utf-8")
    print(f"已写入 {target}（{len(text)} 字符）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
