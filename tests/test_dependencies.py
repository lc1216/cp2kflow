"""依赖边界回归：没装 ASE 时，哪些命令还能用、需要 ASE 的命令报错是否干净。

Phase 3 把 cp2kflow 的工作流导入改成惰性，并且 common.py 不再在 import 期 sys.exit。
这条边界如果被破坏（例如有人把 import 提到模块顶部），本文件立刻变红。
"""

import os
import unittest

from helpers import blocked_ase_env, run_cli, workdir


class WithoutAseTests(unittest.TestCase):
    def test_help_still_works(self):
        res = run_cli("help", extra_env=blocked_ase_env())

        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("OPT 模块", res.stdout)
        self.assertNotIn("MissingDependency", res.stdout)

    def test_restart_still_works(self):
        with workdir("dep-restart"):
            # 先放一个 Slurm 母版脚本，才能走到"找断点文件"这一步
            from helpers import write
            write("cp2k_slurm.sh", "#!/bin/bash\n#SBATCH -t 1:00:00\nINPUT_FILE=\"a.inp\"\n")

            res = run_cli("restart", cwd=os.getcwd(), extra_env=blocked_ase_env())

            self.assertEqual(res.returncode, 1)
            self.assertNotIn("MissingDependency", res.stdout)
            self.assertIn(".restart", res.stdout)   # 走到业务逻辑：没找到断点文件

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
