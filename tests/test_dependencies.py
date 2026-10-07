"""依赖边界回归：没装 ASE 时，哪些命令还能用、需要 ASE 的命令报错是否干净。

Phase 3 把 cp2kflow 的工作流导入改成惰性，并且 common.py 不再在 import 期 sys.exit。
这条边界如果被破坏（例如有人把 import 提到模块顶部），本文件立刻变红。
"""

import os
import unittest

from helpers import blocked_ase_env, run_cli, workdir


class WithoutAseTests(unittest.TestCase):
    #: 依赖隔离的本意断言：restart 全程不该碰 ASE，也不该冒出导入失败/异常堆栈。
    ASE_FREE_FORBIDDEN = ("No module named 'ase'", "MissingDependency",
                          "Traceback (most recent call last)")

    def assert_ase_free(self, res):
        for bad in self.ASE_FREE_FORBIDDEN:
            self.assertNotIn(bad, res.stdout, res.stdout)
            self.assertNotIn(bad, res.stderr, res.stderr)

    def test_help_still_works(self):
        res = run_cli("help", extra_env=blocked_ase_env())

        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("OPT 模块", res.stdout)
        self.assertNotIn("MissingDependency", res.stdout)

    def test_restart_still_works(self):
        """裸 `restart` 现在 = 自动识别：空目录即"无操作成功"，退出码 0。

        旧的"没断点就报错"语义由 `restart continue` 保留（见下一条）。
        """
        with workdir("dep-restart"):
            # 先放一个 Slurm 母版脚本，才能走到"找断点文件"这一步
            from helpers import write
            write("cp2k_slurm.sh", "#!/bin/bash\n#SBATCH -t 1:00:00\nINPUT_FILE=\"a.inp\"\n")

            res = run_cli("restart", cwd=os.getcwd(), extra_env=blocked_ase_env())

            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(".restart", res.stdout)   # 走到业务逻辑：报告没探测到任何断点
            self.assert_ase_free(res)

    def test_restart_continue_still_fails_without_restart_file(self):
        """明确请求接力却没有 *.restart → 仍然报错退出（"明确请求失败要报错"不被统合吃掉）。"""
        with workdir("dep-restart-continue"):
            from helpers import write
            write("cp2k_slurm.sh", "#!/bin/bash\n#SBATCH -t 1:00:00\nINPUT_FILE=\"a.inp\"\n")

            res = run_cli("restart", "continue", cwd=os.getcwd(), extra_env=blocked_ase_env())

            self.assertEqual(res.returncode, 1)
            self.assertIn(".restart", res.stdout)
            self.assert_ase_free(res)

    def test_convert_still_works(self):
        with workdir("dep-convert"):
            res = run_cli("convert", "pdb", cwd=os.getcwd(), extra_env=blocked_ase_env())

            self.assertEqual(res.returncode, 1)
            self.assertNotIn("MissingDependency", res.stdout)
            self.assertIn(".pdb", res.stdout)

    def test_cell_reports_missing_dependency_cleanly(self):
        with workdir("dep-cell"):
            res = run_cli("cell", cwd=os.getcwd(), extra_env=blocked_ase_env())

            self.assertEqual(res.returncode, 1)
            self.assertIn("MissingDependency", res.stdout)
            self.assertIn("requirements.txt", res.stdout)
            self.assertNotIn("Traceback (most recent call last)", res.stdout)


if __name__ == "__main__":
    unittest.main()
