"""``cp2k_input_params/COMMON_SETTINGS.md``（常用参数速查）的离线回归测试。

这份速查表是**派生文档**：参数的类型/默认值来自 ``CP2K_INPUT_REFERENCE.json``，
说明文字在 ``tools/make_cheatsheet.py`` 里手工维护。手工那部分最容易出错 ——
实际就写错过两类：

* 把 ``&PRINT`` 的**子段**（``&TRAJECTORY``、``&MO_CUBES``…）当成参数写进表里；
* 把 ``OPT_TYPE`` 挂到了 ``&MOTION/&BAND`` 下（它其实属于 ``&OPTIMIZE_BAND``）。

所以这里逐行核对：表里出现的每个参数/子段，都必须真的在那个段下面。
另外校验目录锚点能对上标题、以及文件确实是最新生成的。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import cp2k_ref_hierarchy as H  # noqa: E402
import make_cheatsheet as M  # noqa: E402

SHEET = ROOT / H.OUTDIR / M.OUTFILE
TREE_JSON = ROOT / H.OUTDIR / "CP2K_INPUT_REFERENCE.json"

#: 表格行形如 "| `NAME` | `type`，默认 `x` | 说明 |" 或 "| **`&SUB`** | 子段… | … |"
RE_ROW = re.compile(r"^\|\s*(?:\*\*)?`([^`]+)`(?:\*\*)?\s*\|")


def load_index() -> dict[str, dict]:
    tree = json.loads(TREE_JSON.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}

    def walk(nodes, parent=""):
        for n in nodes:
            path = f"{parent}.{n['name']}" if parent else n["name"]
            out[path] = n
            walk(n.get("sections", []), path)

    walk(tree["sections"])
    return out


class CheatsheetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not TREE_JSON.is_file():
            raise unittest.SkipTest(f"缺少 {TREE_JSON.name}")
        cls.index = load_index()
        cls.text = SHEET.read_text(encoding="utf-8")

    def _blocks(self):
        """把文档切成 (heading, 该节的行) —— 以 ### 标题分段。"""
        current, lines = None, []
        for line in self.text.splitlines():
            if line.startswith("### "):
                if current is not None:
                    yield current, lines
                current, lines = line[4:].strip(), []
            elif current is not None:
                lines.append(line)
        if current is not None:
            yield current, lines

    @staticmethod
    def _sec_path(heading: str) -> str | None:
        """从标题里的 `&A/&B/&C` 反推段路径；没有 & 开头的标题返回 None。

        标题可能带后缀注释（如 ``&MOTION/&PRINT/&RESTART（续算必调）``），
        要把注释剥掉再当路径用。
        """
        m = re.search(r"`(&[^`]+)`", heading)
        if not m:
            return None
        raw = re.sub(r"[（(].*?[）)]", "", m.group(1)).strip()
        parts = [p.lstrip("&") for p in raw.split("/") if p.strip()]
        return ".".join(parts)

    def test_every_table_row_exists_in_tree(self):
        """表里每个参数/子段都必须真的挂在标题所说的段下面。"""
        problems: list[str] = []
        checked = 0
        for heading, lines in self._blocks():
            path = self._sec_path(heading)
            if path is None or path not in self.index:
                continue
            section = self.index[path]
            keywords = {k["name"] for k in section.get("keywords", [])}
            subs = {s["name"] for s in section.get("sections", [])}
            for line in lines:
                m = RE_ROW.match(line)
                if not m:
                    continue
                name = m.group(1)
                checked += 1
                if name.startswith("&"):
                    # 通用占位条目（&EACH、&LIBXC…）不做存在性校验
                    if name in M.GENERIC_MARKERS:
                        continue
                    if name[1:] not in subs:
                        problems.append(f"{path} 下没有子段 {name}")
                elif name not in keywords:
                    problems.append(f"{path} 下没有参数 {name}")
        self.assertGreater(checked, 50, "解析到的表格行太少，正则可能失效了")
        self.assertEqual(problems, [], "速查表引用了不存在的参数/子段")

    def test_section_paths_in_headings_are_real(self):
        """标题里写的 ``&A/&B`` 必须能在层级树里找到对应段。"""
        missing = []
        for heading, _ in self._blocks():
            path = self._sec_path(heading)
            if path and path not in self.index:
                missing.append(f"{heading} -> {path}")
        self.assertEqual(missing, [], "标题引用了层级树里不存在的段")

    def test_toc_anchors_match_headings(self):
        """目录里的锚点必须能对上实际标题（标题一改就容易断）。"""
        anchors = {M.gh_slug(m.group(1)) for m in re.finditer(r"^## (.+)$", self.text, re.M)}
        links = re.findall(r"\]\(#([^)]+)\)", self.text)
        self.assertTrue(links, "目录里应有锚点链接")
        broken = [l for l in links if l not in anchors]
        self.assertEqual(broken, [], "目录锚点对不上标题")

    def test_no_unresolved_placeholders(self):
        """生成器解析失败时会留 ⚠️，不该出现在产物里。"""
        self.assertNotIn("⚠️", self.text)
        self.assertNotIn("未找到", self.text)

    def test_key_defaults_come_from_tree(self):
        """抽查几个默认值确实是树里的值，而不是手写的。"""
        cases = [
            ("MOTION.GEO_OPT", "MAX_ITER", "200"),
            ("MOTION.MD", "TIMESTEP", "5.00000000E-001 [fs]"),
            ("MOTION.BAND", "NUMBER_OF_REPLICA", "10"),
        ]
        for path, kw_name, expected in cases:
            kw = next(
                k for k in self.index[path]["keywords"] if k["name"] == kw_name
            )
            self.assertEqual(kw["default"], expected)
            self.assertIn(expected, self.text, f"{kw_name} 的默认值应出现在速查表里")

    def test_cheatsheet_is_up_to_date(self):
        """产物必须与生成器当前输出一致（防止改了脚本忘了重跑）。"""
        expected = M.render(M.NOTES, self.index)
        self.assertEqual(
            self.text,
            expected,
            "COMMON_SETTINGS.md 已过期，请跑 python tools/make_cheatsheet.py",
        )

    def test_cli_check_mode_reports_fresh(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "make_cheatsheet.py"), "--check"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
