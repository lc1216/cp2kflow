"""帮助菜单防漂移：注册表 ↔ 分发分支 ↔ 菜单文本 三者必须一致。"""

import pathlib
import re
import unittest

from helpers import captured

import clihelp

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _dispatch_commands():
    """从 cp2kflow.py 的分发代码里抽出命令名。

    两种写法都要认：`cmd_arg == 'x'` 与 `cmd_arg in ['help', 'h', '-h', '--help']`；
    后者里的短别名（h / -h / --help）不算独立命令，过滤掉。
    """
    source = (REPO_ROOT / "cp2kflow.py").read_text(encoding="utf-8")
    names = set(re.findall(r"cmd_arg\s*==\s*['\"]([a-z0-9_]+)['\"]", source))
    for group in re.findall(r"cmd_arg\s+in\s*\[([^\]]*)\]", source):
        names |= {n for n in re.findall(r"['\"]([a-z0-9_]+)['\"]", group) if len(n) > 1}
    return names


class RegistryDriftTests(unittest.TestCase):
    def test_registry_covers_every_dispatch_branch(self):
        missing = _dispatch_commands() - clihelp.command_names()

        self.assertEqual(missing, set(),
                         f"这些命令有分发分支却没登记进 clihelp.COMMANDS: {sorted(missing)}")

    def test_registry_has_no_stale_entries(self):
        stale = clihelp.command_names() - _dispatch_commands()

        self.assertEqual(stale, set(),
                         f"这些命令登记在册却没有分发分支: {sorted(stale)}")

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
