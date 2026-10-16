"""帮助菜单防漂移：注册表 ↔ 菜单文本 ↔ 命令手册 三者必须一致。

路由不再在 `cp2kflow.py` 里手写分支链（旧版是 `elif cmd_arg == 'xxx':`），而是查
`core/registry.py` 的注册表。因此这里不再"从源码里抠命令名"（那样只能验旧结构），
改为两条更强的断言：

1. 路由源码里**不许**再出现手写的命令名比较/清单——出现就说明分支链回来了；
2. 注册表的每个名字与别名都必须能被路由的查表函数解析到同一条目。

"逐条走注册表，验证路由/菜单/spec/文档/向导五边一致"在
`tests/test_command_registry.py`（含"一行表 + 一个新模块即可加一条命令"的实测）。
"""

import pathlib
import re
import unittest

from helpers import captured

from cli import clihelp
from core import registry

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


class RegistryDriftTests(unittest.TestCase):
    def test_dispatch_routes_by_table_lookup_not_by_name_comparisons(self):
        """路由必须查表：cp2kflow.py 里不许再有 `cmd_arg == 'xxx'` / `cmd_arg in [...]`。

        这是"加一条命令不必改路由"的结构性判据：只要还剩一处手写比较，
        就又出现了第二个登记点（注册表里有、分支里没有 → 静默路由错误）。
        """
        source = (REPO_ROOT / "cp2kflow.py").read_text(encoding="utf-8")

        self.assertNotRegex(source, r"cmd_arg\s*==",
                            "分派又在手写命令名比较了（应改为查 core/registry.py）")
        self.assertNotRegex(source, r"cmd_arg\s+(?:not\s+)?in\s*[\[\(]",
                            "分派又在手写命令名清单了（应改为查 core/registry.py）")
        self.assertIn("resolve_command(cmd_arg)", source,
                      "分派必须按注册表查命令（cp2kflow.resolve_command）")

    def test_table_lookup_resolves_every_declared_name_and_alias(self):
        for entry in registry.entries():
            with self.subTest(name=entry.name):
                self.assertIs(registry.lookup(entry.name), entry)
                self.assertIs(registry.lookup(entry.name.upper()), entry,
                              "命令名必须大小写不敏感")
            for alias in entry.aliases:
                with self.subTest(alias=alias):
                    self.assertIs(registry.lookup(alias), entry)

    def test_unknown_names_resolve_to_nothing(self):
        for name in ("definitely-not-a-command", "", None):
            with self.subTest(name=name):
                self.assertIsNone(registry.lookup(name))

    def test_menu_mentions_every_registered_command(self):
        with captured() as buf:
            clihelp.print_help_menu()

        text = buf.getvalue()
        for name in sorted(clihelp.command_names()):
            self.assertIn(name, text, f"帮助菜单里看不到命令 {name}")

    def test_menu_is_not_empty_and_keeps_entry_line(self):
        with captured() as buf:
            clihelp.print_help_menu()

        text = buf.getvalue()
        self.assertIn("python cp2kflow.py <提示词/命令>", text)
        # 环境变量小节整块删除后菜单 45 行；这里只守住"菜单还有实质内容"这条下限，
        # 行数上限由 HelpMenuBudgetTests 的预算统一把关。
        self.assertGreater(len(text.splitlines()), 40)


def _menu_text():
    with captured() as buf:
        clihelp.print_help_menu()
    return buf.getvalue()


#: 帮助菜单现在是"执行向导"（命令 × 在哪个目录执行 × 一行作用），长描述都在 docs/commands.md。
#: 实测行数 45 行（环境变量小节整块删除后从 52 行继续下降），离上限还有余量，所以这里按 < 80 断言。
MENU_LINE_BUDGET = 80


class HelpMenuBudgetTests(unittest.TestCase):
    """菜单必须保持"短"：信息搬进 docs/commands.md，而不是删掉。"""

    def test_menu_is_shorter_than_before(self):
        line_count = len(_menu_text().splitlines())

        self.assertLess(
            line_count, MENU_LINE_BUDGET,
            f"帮助菜单 {line_count} 行，超过 {MENU_LINE_BUDGET} 行预算："
            "长描述应压缩并搬进 docs/commands.md")

    def test_menu_shows_only_the_submit_control_switch(self):
        """命令行只剩 --no-submit；已取消的开关一个都不许回到菜单里。

        self.assertIn("python cp2kflow.py <命令> [目录] [--no-submit]", text)   # 只保留调用形式的形状断言
        """
        text = _menu_text()

        self.assertIn("提交控制", text)
        self.assertIn("--no-submit", text)
        # 旧清单的标题与逐条说明行必须消失
        self.assertNotIn("全局物理量覆盖开关", text)
        for gone in ("只生成输入文件与提交脚本，回显 sbatch 命令，不真正提交",
                     "批量提交与每波并行上限",
                     "强制开/关 UKS 自旋极化（省略即交互询问，优先继承母版）",
                     "neb 爬坡像 CI-NEB（默认先做 5 步 IT-NEB）"):
            self.assertNotIn(gone, text, f"帮助菜单不该再逐条解释开关：{gone!r}")
        # 兼容别名随开关一起取消，不许被广告
        self.assertNotIn("--dry-run", text)
        self.assertNotIn("--submit", text)
        # 已取消的开关必须**一次都不出现**（出现即说明旧清单又回来了）
        for name in ("--profile", "--max-parallel", "--ci-neb", "--npt-virial",
                     "--scf-fallback", "--level", "--attempts", "--state",
                     "--spin", "--charge", "--mult"):
            self.assertEqual(text.count(name), 0,
                             f"已取消的开关 {name} 出现在帮助菜单里 {text.count(name)} 次："
                             "细节应只在 docs/commands.md")

    def test_menu_mentions_no_submit_and_entry_shape(self):
        text = _menu_text()

        self.assertIn("--no-submit", text)
        self.assertIn("python cp2kflow.py <命令> [目录] [--no-submit]", text)

    def test_menu_points_to_commands_reference(self):
        self.assertIn("docs/commands.md", _menu_text(),
                      "短菜单必须把读者引向 docs/commands.md 才能查到完整细节")

    def test_menu_keeps_banner_entry_line(self):
        self.assertIn("python cp2kflow.py <提示词/命令>", _menu_text())

    def test_menu_has_no_env_var_section_at_all(self):
        """环境变量小节整块删除：菜单里不许再出现任何 CP2KFLOW_* 环境变量名。

        用户已决定取消全部用户可见环境变量（改为执行过程中按需提问），菜单是"执行向导"，
        再广告环境变量就等于把读者引向一条已经废弃的通道。替代方式在 docs/commands.md。
        """
        text = _menu_text()

        self.assertNotIn("环境变量", text)
        for name in ("CP2KFLOW_DATA_DIR", "CP2K_DATA_DIR", "CP2KFLOW_MULTIWFN",
                     "CP2KFLOW_WALLTIME", "CP2KFLOW_TM_TABLE", "CP2KFLOW_SLURM_PROFILES",
                     "CP2KFLOW_DEBUG", "CP2KFLOW_LEGACY_POSCAR"):
            self.assertEqual(text.count(name), 0,
                             f"帮助菜单里不该再出现已取消的环境变量 {name}")


class CommandsReferenceTests(unittest.TestCase):
    """docs/commands.md 是短菜单的完整版：新命令不能只登记进注册表而不写文档。"""

    REFERENCE = REPO_ROOT / "docs" / "commands.md"

    @classmethod
    def setUpClass(cls):
        # 文件不存在时也不要在这里抛异常：让 test_reference_file_exists_* 给出可读的失败信息
        cls.text = cls.REFERENCE.read_text(encoding="utf-8") if cls.REFERENCE.is_file() else ""
        # 只认"标题行"与"表格行"：命令名必须被它们收录，正文里顺手提一句不算数
        cls.index_lines = [line for line in cls.text.splitlines()
                           if line.lstrip().startswith(("#", "|"))]

    def test_reference_file_exists_and_is_chinese(self):
        self.assertTrue(self.REFERENCE.is_file(), "docs/commands.md 必须存在")
        self.assertIn("执行目录", self.text)

    def test_reference_documents_every_registered_command(self):
        missing = []
        for name in sorted(clihelp.command_names()):
            pattern = re.compile(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])")
            if not any(pattern.search(line) for line in self.index_lines):
                missing.append(name)

        self.assertEqual(missing, [],
                         f"docs/commands.md 里没有这些命令的标题或表格行: {missing}")


if __name__ == "__main__":
    unittest.main()
