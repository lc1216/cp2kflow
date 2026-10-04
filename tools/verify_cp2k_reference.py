"""独立校验：把生成结果和本地 HTML 镜像对账，确认没有漏页/漏 keyword/脏数据。

不依赖抓取过程的内部状态，只读：
  * ``_cp2k_mirror/**/*.html``                        —— 抓下来的原始页面
  * ``cp2k_input_params/CP2K_INPUT_REFERENCE.json``    —— 生成的树
  * ``cp2k_input_params/CP2K_INPUT_REFERENCE.txt``     —— 生成的文本层级树
  * ``cp2k_input_params/CP2K_INPUT_CODE_BLOCK.txt``    —— 生成的输入骨架

检查项：
  1. 每个 Input Reference 页面都在树里（按 doc_id 对齐），没有孤儿页面；
  2. 每个页面的 keyword 名字序列与树里完全一致；
  3. 磁盘上的四个产物与"用当前代码重新渲染一遍"的结果逐字节一致
     （同时覆盖"文件是不是当前代码生成的"和"层级渲染是否稳定"两件事）；
  4. 代码块文件里每个 &SECTION 都有对应 &END；
  5. 没有三个字段全空的脏 keyword，也没有描述里混进页脚的情况。

用法::

    python tools/verify_cp2k_reference.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cp2k_ref_hierarchy as H  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MIRROR = ROOT / H.MIRROR_DIR
DOCS = ROOT / H.OUTDIR

#: 页脚/版权字样绝不该出现在 keyword 描述里
FOOTER_MARKERS = ("Copyright", "Built with", "Read the Docs", "rst-footer", "Previous Next")


def walk_json(nodes: list[dict]):
    for node in nodes:
        yield node
        yield from walk_json(node.get("sections", []))


def index_sections(sections: list) -> dict[str, tuple[str, list[str]]]:
    """doc_id → (path, [keyword names])，只收有 doc_id 的 Input Reference 页面。"""
    out: dict[str, tuple[str, list[str]]] = {}
    for node in walk_json(sections):
        if node.get("doc_id"):
            out[node["doc_id"]] = (
                node["path"],
                [k["name"] for k in node.get("keywords", [])],
            )
    return out


def check_mirror_matches_tree(tree: dict, problems: list[str], notes: list[str]) -> None:
    """1/2：镜像里的每个页面都要在树里，且 keyword 序列一致。

    镜像（``_cp2k_mirror/``）只是可再生的下载缓存，平时允许删掉。
    没有镜像时跳过这两项，并明确提示怎么恢复，而不是报一堆假错误。
    """
    sections = index_sections(tree["sections"])
    if not MIRROR.is_dir():
        notes.append(
            f"镜像目录 {H.MIRROR_DIR}/ 不存在 —— 跳过「页面/树对账」；"
            f"要恢复完整校验请先跑 python tools/cp2k_ref_hierarchy.py"
        )
        notes.append(f"树里 section 数: {len(sections)}")
        return

    pages = sorted(MIRROR.rglob("*.html"))
    notes.append(f"镜像页面数: {len(pages)}")
    notes.append(f"树里 section 数: {len(sections)}")

    orphans: list[str] = []
    mismatched: list[tuple[str, list[str], list[str]]] = []
    for page in pages:
        if page.name == "CP2K_INPUT.html":
            continue  # 顶层入口页，不对应某个 section
        html = page.read_text(encoding="utf-8", errors="replace")
        doc_id = H.parse_doc_id(html)
        if not doc_id.startswith("cp2k-input"):
            continue
        rel = str(page.relative_to(MIRROR))
        if doc_id not in sections:
            orphans.append(rel)
            continue
        html_kws = [k.name for k in H.parse_keywords(html, set())]
        tree_kws = sections[doc_id][1]
        if html_kws != tree_kws:
            mismatched.append((rel, html_kws, tree_kws))

    if orphans:
        problems.append(f"{len(orphans)} 个页面不在树里: {orphans[:10]}")
    for rel, html_kws, tree_kws in mismatched[:10]:
        problems.append(
            f"keyword 不一致 {rel}: 页面 {len(html_kws)} 个 {html_kws[:5]} / "
            f"树 {len(tree_kws)} 个 {tree_kws[:5]}"
        )
    if mismatched:
        problems.append(f"共 {len(mismatched)} 个页面 keyword 不一致")


def check_artifacts_fresh(tree: dict, problems: list[str], notes: list[str]) -> None:
    """3：磁盘产物必须与"当前代码重新渲染"的结果逐字节一致。

    这比"解析文本再数一遍"更能说明问题：文件过期、渲染逻辑改动后忘了重跑，
    都会在这里直接暴露。
    """
    # 由 JSON 还原成 Section 树，再用生成器自己的渲染函数重算
    def to_section(node: dict) -> H.Section:
        sec = H.Section(
            name=node["name"],
            # parent_path 由 JSON 显式给出：名字里可能含点，不能靠切 path 反推
            parent_path=node.get("parent_path", ""),
            doc_id=node.get("doc_id", ""),
            purpose=node.get("purpose", ""),
        )
        sec.keywords = [
            H.Keyword(
                name=k["name"],
                dtype=k.get("type", ""),
                default=k.get("default", ""),
                usage=k.get("usage", ""),
                description=k.get("description", ""),
                vital=bool(k.get("vital")),
            )
            for k in node.get("keywords", [])
        ]
        sec.subsections = [to_section(c) for c in node.get("sections", [])]
        return sec

    root = H.Section(name="CP2K_INPUT", purpose="CP2K input file top level")
    root.subsections = [to_section(c) for c in tree["sections"]]
    expected = H.build_outputs(root)

    for key, filename in H.OUTPUT_FILES.items():
        path = DOCS / filename
        if not path.is_file():
            problems.append(f"缺少产物文件 {filename}")
            continue
        on_disk = path.read_text(encoding="utf-8")
        if on_disk != expected[key]:
            problems.append(
                f"{filename} 与当前代码重新渲染的结果不一致"
                f"（磁盘 {len(on_disk)} 字符 / 应为 {len(expected[key])} 字符）—— "
                f"产物可能已过期，请重跑 tools/cp2k_ref_hierarchy.py"
            )


def check_code_block(problems: list[str]) -> None:
    """4：代码块文件里 &SECTION / &END 必须配对。"""
    path = DOCS / H.OUTPUT_FILES["code"]
    if not path.is_file():
        return
    depth = 0
    unbalanced = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("!"):
            continue
        if s.startswith("&END "):
            depth -= 1
            if depth < 0:
                unbalanced += 1
                depth = 0
        elif s.startswith("&"):
            depth += 1
    if depth != 0 or unbalanced:
        problems.append(f"代码块文件 &SECTION/&END 不配对（残留深度 {depth}）")


def check_hygiene(tree: dict, problems: list[str], notes: list[str]) -> None:
    """5：脏数据检查。"""
    empty_kw: list[str] = []
    footer_leaks: list[str] = []
    total_kw = 0
    for node in walk_json(tree["sections"]):
        for kw in node.get("keywords", []):
            total_kw += 1
            if not kw["type"] and not kw["default"] and not kw["description"]:
                empty_kw.append(f"{node['path']}.{kw['name']}")
            desc = kw["description"]
            if any(bad in desc for bad in FOOTER_MARKERS):
                footer_leaks.append(f"{node['path']}.{kw['name']}")
    if empty_kw:
        problems.append(f"{len(empty_kw)} 个 keyword 三个字段全空: {empty_kw[:10]}")
    if footer_leaks:
        problems.append(
            f"{len(footer_leaks)} 个 keyword 描述里混进了页脚: {footer_leaks[:10]}"
        )
    notes.append(f"树里 keyword 总数: {total_kw}")


def main() -> int:
    problems: list[str] = []
    notes: list[str] = []

    json_path = DOCS / H.OUTPUT_FILES["json"]
    if not json_path.is_file():
        print(f"找不到 {json_path}，先跑 tools/cp2k_ref_hierarchy.py")
        return 1
    with json_path.open(encoding="utf-8") as fh:
        tree = json.load(fh)

    check_mirror_matches_tree(tree, problems, notes)
    check_hygiene(tree, problems, notes)
    check_artifacts_fresh(tree, problems, notes)
    check_code_block(problems)

    for note in notes:
        print(f"  {note}")
    if problems:
        print("\n发现问题:")
        for p in problems:
            print(f"  [X] {p}")
        return 1
    print("\n[OK] 全部校验通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
