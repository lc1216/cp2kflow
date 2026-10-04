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
import make_user_params as U  # noqa: E402
import make_user_params_zh as UZ  # noqa: E402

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


class UserParametersTests(unittest.TestCase):
    """``cp2k_input_params/USER_PARAMETERS.md``（用户决策面清单）。

    这份文件的口径是"手册标 ⭐ 的参数 + 关键入口子段"，所以测试要盯住：
    * 列出的每个参数/子段都真实存在，且**确实是 ⭐**（别把普通参数混进来充数）；
    * 内部记账键（``__CONTROL_VAL`` 等）不能出现；
    * 产物与生成器当前输出一致。
    """

    @classmethod
    def setUpClass(cls):
        if not TREE_JSON.is_file():
            raise unittest.SkipTest(f"缺少 {TREE_JSON.name}")
        cls.index = load_index()
        cls.path = ROOT / H.OUTDIR / U.OUTFILE
        cls.text = cls.path.read_text(encoding="utf-8")

    def _entries(self):
        """产出 (完整段路径, 参数名)。

        清单是缩进树，段名会重名（``&PRINT``/``&SCF``/``&KPOINTS`` 到处都是），
        所以必须靠缩进栈还原**完整路径**，不能只按段名去找 ——
        否则会匹配到同名的另一个段，得出"这个参数不是 ⭐"的错误结论。
        """
        stack: list[tuple[int, str]] = []
        for line in self.text.splitlines():
            m = re.match(r"^(\s*)- \*\*`&([A-Za-z0-9_]+)`\*\*", line)
            if m:
                indent, name = len(m.group(1)), m.group(2)
                while stack and stack[-1][0] >= indent:
                    stack.pop()
                stack.append((indent, name))
                continue
            m2 = re.match(r"^\s*- `([A-Za-z0-9_]+)` — ", line)
            if m2 and stack:
                yield ".".join(n for _, n in stack), m2.group(1)

    def test_entries_are_real_and_vital(self):
        """每个列出的参数都必须存在，且带 ⭐ 标记。

        注意：清单里的段路径是**相对于顶层模块**的（``FORCE_EVAL.DFT.SCF``），
        但树的根节点是 CP2K_INPUT，所以要按后缀匹配。
        """
        problems = []
        checked = 0
        for sec_path, kw_name in self._entries():
            want = "." + sec_path
            hit = None
            for path, node in self.index.items():
                # 路径必须整体对齐（要么完全相等，要么以 .<sec_path> 结尾）
                if path != sec_path and not path.endswith(want):
                    continue
                for k in node.get("keywords", []):
                    if k["name"] == kw_name:
                        hit = k
                        break
                if hit:
                    break
            checked += 1
            if hit is None:
                problems.append(f"&{sec_path}/{kw_name} 在树里找不到")
            elif not hit.get("vital"):
                problems.append(f"&{sec_path}/{kw_name} 不是 ⭐ 参数")
        self.assertGreater(checked, 300, "解析到的参数行太少，正则可能失效")
        self.assertEqual(problems, [], "决策面清单混入了不存在或非 ⭐ 的参数")

    def test_no_internal_keys(self):
        for bad in U.INTERNAL:
            self.assertNotIn(f"`{bad}` — ", self.text, f"不该包含内部键 {bad}")

    def test_declares_the_filter_ratio(self):
        """开头应说明口径与占比，让人知道这不是全量。"""
        self.assertIn("手册用粗体标为", self.text)
        self.assertIn("个不同名字", self.text)
        self.assertIn("1.4%", self.text)

    def test_no_unresolved_placeholders(self):
        self.assertNotIn("⚠️", self.text)
        self.assertNotIn("未找到", self.text)

    def test_appendix_covers_all_names(self):
        """附录索引要覆盖清单里出现的每个参数名。"""
        listed = {kw for _, kw in self._entries()}
        appendix = set(re.findall(r"^\| `([A-Za-z0-9_]+)` \| \d+ \|", self.text, re.M))
        self.assertTrue(appendix)
        self.assertEqual(listed - appendix, set(), "附录漏了这些参数名")

    def test_is_up_to_date(self):
        expected = U.render(json.loads(TREE_JSON.read_text(encoding="utf-8")))
        self.assertEqual(
            self.text,
            expected,
            "USER_PARAMETERS.md 已过期，请跑 python tools/make_user_params.py",
        )

    def test_cli_check_mode_reports_fresh(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "make_user_params.py"), "--check"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class UserParametersChineseTests(unittest.TestCase):
    """``cp2k_input_params/USER_PARAMETERS_CHINESE.md``（决策面清单中文版）。

    这份文件与英文版**条目必须完全一致**，只有说明文字换成中文。
    所以测试一是查结构对齐，二是查翻译有没有缺口。
    """

    @classmethod
    def setUpClass(cls):
        if not TREE_JSON.is_file():
            raise unittest.SkipTest(f"缺少 {TREE_JSON.name}")
        cls.tree = json.loads(TREE_JSON.read_text(encoding="utf-8"))
        cls.zh_path = ROOT / H.OUTDIR / UZ.OUTFILE
        cls.en_path = ROOT / H.OUTDIR / U.OUTFILE
        cls.zh = cls.zh_path.read_text(encoding="utf-8")
        cls.en = cls.en_path.read_text(encoding="utf-8")

    @staticmethod
    def _entries(text: str) -> list[tuple[str, str]]:
        """按缩进栈还原 (完整路径, 参数名)；段行记为 (路径, "")。"""
        out: list[tuple[str, str]] = []
        stack: list[tuple[int, str]] = []
        for line in text.splitlines():
            m = re.match(r"^(\s*)- \*\*`&([A-Za-z0-9_]+)`\*\*", line)
            if m:
                indent, name = len(m.group(1)), m.group(2)
                while stack and stack[-1][0] >= indent:
                    stack.pop()
                stack.append((indent, name))
                out.append((".".join(n for _, n in stack), ""))
                continue
            m2 = re.match(r"^\s*- `([A-Za-z0-9_]+)` — ", line)
            if m2 and stack:
                out.append((".".join(n for _, n in stack), m2.group(1)))
        return out

    def test_structure_matches_english_version(self):
        """中文版与英文版的段/参数序列必须逐条一致（只是文字不同）。"""
        self.assertEqual(
            self._entries(self.zh),
            self._entries(self.en),
            "中文版与英文版的条目结构不一致",
        )
        self.assertGreater(len(self._entries(self.zh)), 500)

    def test_appendix_matches(self):
        pat = r"^\| `([A-Za-z0-9_]+)` \| \d+ \|"
        self.assertEqual(
            set(re.findall(pat, self.zh)),
            set(re.findall(pat, self.en)),
            "附录索引与英文版不一致",
        )

    def test_no_missing_translations(self):
        """生成器在缺翻译时会报错；这里直接查翻译表覆盖。"""
        self.assertEqual(UZ.missing_translations(self.tree), [])

    def test_no_english_prose_left(self):
        """说明行不应还是手册英文原文。"""
        leaks = re.findall(
            r"^\s*- `[A-Za-z0-9_]+` — .*? — "
            r"(The |Whether |Number |Specifies |Defines |Print |Use |Sets |Selects )",
            self.zh,
            re.M,
        )
        self.assertEqual(leaks, [], f"这些条目似乎没翻译：{leaks[:5]}")

    def test_every_description_is_chinese(self):
        """每条参数说明里至少要有一个中日韩字符。"""
        bad = []
        for line in self.zh.splitlines():
            m = re.match(r"^\s*- `([A-Za-z0-9_]+)` — .*? — (.+)$", line)
            if not m:
                continue
            desc = m.group(2)
            if not re.search(r"[\u4e00-\u9fff]", desc):
                bad.append(f"{m.group(1)}: {desc[:60]}")
        self.assertEqual(bad, [], f"这些说明不含中文：{bad[:5]}")

    def test_section_notes_are_chinese(self):
        bad = []
        for line in self.zh.splitlines():
            m = re.match(r"^\s*- \*\*`&[A-Za-z0-9_]+`\*\* ◆ — (.+)$", line)
            if m and not re.search(r"[\u4e00-\u9fff]", m.group(1)):
                bad.append(m.group(1)[:60])
        self.assertEqual(bad, [], f"这些子段说明不含中文：{bad[:5]}")

    def test_context_specific_translations_differ(self):
        """同名但含义不同的参数，中文说明必须按段区分开。"""
        # EPS_FILTER 在 &RI（张量收缩）与 &LS_SCF（稀疏矩阵）下含义不同
        self.assertIn("DBT 张量收缩的过滤阈值", self.zh)
        self.assertIn("稀疏矩阵运算的过滤阈值", self.zh)
        # ALGORITHM 在 &OT 与 &DIAGONALIZATION 下是两个东西
        self.assertIn("OT 所用的算法", self.zh)
        self.assertIn("对角化所用的算法", self.zh)

    def test_is_up_to_date(self):
        self.assertEqual(
            self.zh,
            UZ.render(self.tree),
            "USER_PARAMETERS_CHINESE.md 已过期，请跑 tools/make_user_params_zh.py",
        )

    def test_cli_check_mode_reports_fresh(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "make_user_params_zh.py"), "--check"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
