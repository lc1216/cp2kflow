"""真实 CLI 入口端到端回归：python cp2kflow.py <cmd> 的退出码与提示。

进程内调用 main() 无法覆盖 __main__ 引导、sys.path 注入与真实退出码，
这里用子进程补齐（同时验证从任意工作目录调用都能找到仓库模块）。
"""

import os
import subprocess
import sys
import unittest

from helpers import REPO_ROOT, TMP_ROOT, workdir

CLI = os.path.join(REPO_ROOT, "cp2kflow.py")


def run_cli(*args, cwd=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return subprocess.run(
        [sys.executable, CLI, *args],
        cwd=cwd or REPO_ROOT, env=env,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


class CliEntrypointTests(unittest.TestCase):
    def test_help_exits_zero_with_banner(self):
        res = run_cli("help")

        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("OPT 模块", res.stdout)
        self.assertIn("全局物理量覆盖开关", res.stdout)

    def test_no_argument_exits_one(self):
        res = run_cli()

        self.assertEqual(res.returncode, 1)
        self.assertIn("使用主入口命令", res.stdout)

    def test_runs_from_other_working_directory(self):
        os.makedirs(TMP_ROOT, exist_ok=True)
        res = run_cli("help", cwd=TMP_ROOT)

        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("OPT 模块", res.stdout)

    def test_bad_override_is_reported(self):
        res = run_cli("cell", "--charge", "abc")

        self.assertEqual(res.returncode, 1)
        self.assertIn("ChargeSpinError", res.stdout)

    def test_cell_without_poscar_fails_cleanly(self):
        with workdir("cli-cell-missing"):
            res = run_cli("cell", cwd=os.getcwd())

            self.assertEqual(res.returncode, 1)
            self.assertIn("POSCAR", res.stdout)

    def test_unknown_command_prints_menu(self):
        res = run_cli("definitely-not-a-command")

        self.assertEqual(res.returncode, 1)
        self.assertIn("OPT 模块", res.stdout)


if __name__ == "__main__":
    unittest.main()
