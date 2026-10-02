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
        self.assertGreater(len(text.splitlines()), 50)


if __name__ == "__main__":
    unittest.main()
