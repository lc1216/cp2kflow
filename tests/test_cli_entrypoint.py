"""真实 CLI 入口端到端回归：python cp2kflow.py <cmd> 的退出码与提示。

进程内调用 main() 无法覆盖 __main__ 引导、sys.path 注入与真实退出码，
这里用子进程补齐（同时验证从任意工作目录调用都能找到仓库模块）。
"""

import os
import unittest

from helpers import REPO_ROOT, TMP_ROOT, run_cli, workdir


class CliEntrypointTests(unittest.TestCase):
    def test_help_exits_zero_with_banner(self):
        res = run_cli("help")

        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("OPT 模块", res.stdout)
        # 提交控制收敛为 --no-submit：旧的长开关清单（"全局物理量覆盖开关…"）已删除
        self.assertIn("--no-submit", res.stdout)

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

    def test_slurm_command_prints_script(self):
        res = run_cli("slurm", "--print", "--input", "aimd.inp", "--job-name", "my_job")

        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("#SBATCH -p debug", res.stdout)
        self.assertIn("#SBATCH -J my_job", res.stdout)
        self.assertIn('INPUT_FILE="aimd.inp"', res.stdout)

    def test_slurm_command_generates_file_with_backup(self):
        with workdir("cli-slurm-generate") as root:
            existing = os.path.join(root, "cp2k_slurm.sh")
            with open(existing, "w", encoding="utf-8") as fh:
                fh.write("#!/bin/bash\n#SBATCH -p my-old-queue\n")

            res = run_cli("slurm", "--profile", "gpu", cwd=root)

            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("已生成提交脚本", res.stdout)
            with open(existing, encoding="utf-8") as fh:
                generated = fh.read()
            self.assertIn("#SBATCH --gres=gpu:1", generated)
            backups = [n for n in os.listdir(root) if n.startswith("cp2k_slurm.sh.") and n.endswith(".bak")]
            self.assertTrue(backups, "原有脚本应被时间戳归档")


if __name__ == "__main__":
    unittest.main()
