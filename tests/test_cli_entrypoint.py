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

    def test_removed_switch_fails_loudly(self):
        """旧脚本里的 `--charge abc` 必须立刻报错——绝不能让取值变成目录名。"""
        res = run_cli("cell", "--charge", "abc")

        self.assertEqual(res.returncode, 1)
        self.assertIn("[错误] --charge 已取消", res.stdout)
        self.assertIn("spec 的 options", res.stdout)
        self.assertNotIn("目录不存在", res.stdout)

    def test_cell_without_poscar_fails_cleanly(self):
        with workdir("cli-cell-missing"):
            res = run_cli("cell", cwd=os.getcwd())

            self.assertEqual(res.returncode, 1)
            self.assertIn("POSCAR", res.stdout)

    def test_unknown_command_prints_menu(self):
        res = run_cli("definitely-not-a-command")

        self.assertEqual(res.returncode, 1)
        self.assertIn("OPT 模块", res.stdout)

    def test_unknown_switch_is_rejected(self):
        res = run_cli("neb", "--frobnicate", "somedir")

        self.assertEqual(res.returncode, 1)
        self.assertIn("[错误] 未知开关 --frobnicate", res.stdout)

    def test_slurm_command_asks_and_prints_script(self):
        """原来 `slurm --print --input aimd.inp --job-name my_job`，现在按提问回答。

        第 1 条是"是否使用自定义的提交脚本 profile（JSON）"（回车 = N，用内置 cpu/gpu），
        第 2 条是"是否自定义 CP2K 可执行文件路径"（回车 = N），
        接下来才是配方 / 输入 / 输出 / 作业名 / 只打印。
        """
        with workdir("cli-slurm-print"):
            # 自定义 profile = 否 / 自定义 CP2K 路径 = 否 / 配方 cpu / 输入 aimd.inp /
            # 输出回车 / 作业名 my_job / 只打印 = y
            res = run_cli("slurm", cwd=os.getcwd(),
                          stdin_text="\n\n1\naimd.inp\n\nmy_job\ny\n")

            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("#SBATCH -p debug", res.stdout)
            self.assertIn("#SBATCH -J my_job", res.stdout)
            self.assertIn('INPUT_FILE="aimd.inp"', res.stdout)
            self.assertFalse(os.path.exists(os.path.join(os.getcwd(), "cp2k_slurm.sh")),
                             "只打印时不该落盘")

    def test_slurm_command_generates_file_with_backup(self):
        with workdir("cli-slurm-generate") as root:
            existing = os.path.join(root, "cp2k_slurm.sh")
            with open(existing, "w", encoding="utf-8") as fh:
                fh.write("#!/bin/bash\n#SBATCH -p my-old-queue\n")

            # 自定义 profile = 否 / 自定义 CP2K 路径 = 否 / 配方 gpu（序号 2）/
            # 输入输出作业名全回车 / 不打印 = 回车
            res = run_cli("slurm", cwd=root, stdin_text="\n\n2\n\n\n\n\n")

            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("已生成提交脚本", res.stdout)
            with open(existing, encoding="utf-8") as fh:
                generated = fh.read()
            self.assertIn("#SBATCH --gres=gpu:1", generated)
            backups = [n for n in os.listdir(root) if n.startswith("cp2k_slurm.sh.") and n.endswith(".bak")]
            self.assertTrue(backups, "原有脚本应被时间戳归档")

    def test_cancelled_env_var_is_announced_and_not_honoured(self):
        """子进程级回归：已取消的环境变量只在大声点名里出现，绝不生效。"""
        with workdir("cli-cancelled-env"):
            res = run_cli("slurm", cwd=os.getcwd(),
                          extra_env={"CP2KFLOW_DATA_DIR": os.path.join(TMP_ROOT, "nope"),
                                     "CP2KFLOW_WALLTIME": "24:00:00",
                                     "CP2KFLOW_CP2K_BIN": "/x/y"},
                          stdin_text="\n\n1\naimd.inp\n\n\ny\n")

            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("已取消的环境变量 CP2KFLOW_DATA_DIR", res.stdout)
            self.assertIn("已取消的环境变量 CP2KFLOW_WALLTIME", res.stdout)
            self.assertIn("已取消的环境变量 CP2KFLOW_CP2K_BIN", res.stdout)
            self.assertNotIn("24:00:00", res.stdout, "已取消的墙钟变量不得生效")
            self.assertIn("#SBATCH -t 120:00:00", res.stdout, "墙钟应回到内置默认值")
            self.assertNotIn('CP2K_BIN="/x/y"', res.stdout,
                             "已取消的 CP2KFLOW_CP2K_BIN 不得生效")


if __name__ == "__main__":
    unittest.main()
