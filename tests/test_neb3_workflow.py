"""neb3（能带接力重启）回归：镜像提取 + &BAND 控制流重组。

neb3 此前没有任何测试覆盖，本文件在迁移到 cp2kinp 的同时补上。
"""

import os
import unittest

from ase.io import read as ase_read

from helpers import (
    MULTIWFN_NEB_TEMPLATE,
    fake_cp2k_data,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
)

from core import cp2kinp
from flows.neb import neb3

#: 每帧的 Fe 位置不同，用来验证 frame_idx（读第几帧）确实生效
REPLICA_XYZ = """     2
 i =        0, time =        0.000, E =      -10.0
 Fe       0.00000000       0.00000000       0.00000000
 Cl       3.00000000       0.00000000       0.00000000
     2
 i =        1, time =        1.000, E =      -11.0
 Fe       1.50000000       0.00000000       0.00000000
 Cl       3.00000000       0.00000000       0.00000000
"""

#: 母版里刻意留下"上一轮"的痕迹：旧优化段、旧镜像链、旧打印段、旧收敛段
PARENT_NEB = MULTIWFN_NEB_TEMPLATE.replace(
    "    &REPLICA\n      COORD_FILE_NAME old_replica_1.xyz\n    &END REPLICA\n",
    "    &REPLICA\n      COORD_FILE_NAME old_replica_1.xyz\n    &END REPLICA\n"
    "    &CONVERGENCE_INFO OFF\n      &EACH\n        BAND 5\n      &END EACH\n    &END CONVERGENCE_INFO\n"
    "    &PROGRAM_RUN_INFO\n      INITIAL_CONFIGURATION_INFO T\n    &END PROGRAM_RUN_INFO\n",
)

ANSWERS_MD = ["1", "300", "1"]


class Neb3WorkflowTests(unittest.TestCase):
    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def _prepare(self):
        write("neb.inp", PARENT_NEB)
        for replica in (1, 2, 3):
            write(f"cp2k-pos-Replica_nr_{replica}-1.xyz", REPLICA_XYZ)

    def _run(self, frame="-1", answers=None):
        with patched_inputs(answers or ANSWERS_MD):
            return run_silently(neb3.run_neb3_workflow, frame)[1]

    def test_rebuilt_band_control_flow(self):
        with workdir("neb3-md"):
            self._prepare()
            self._run()

            path_dir = "path_step_last"
            neb_inp = read(os.path.join(path_dir, "neb.inp"))

            # 优化段按策略重建
            self.assertIn("OPT_TYPE MD", neb_inp)
            self.assertIn("MAX_STEPS 300", neb_inp)
            self.assertIn("ANNEALING 0.95", neb_inp)
            self.assertEqual(neb_inp.count("&OPTIMIZE_BAND"), 1)
            # 收敛信息（段行 lone keyword）与初始构型打印
            self.assertIn("&CONVERGENCE_INFO ON", neb_inp)
            self.assertIn("INITIAL_CONFIGURATION_INFO F", neb_inp)
            self.assertNotIn("BAND 5", neb_inp)          # 旧收敛设置被清掉
            # 重启存档（段行 lone keyword）
            self.assertIn("&RESTART_HISTORY OFF", neb_inp)
            self.assertIn("BACKUP_COPIES 1", neb_inp)
            # 镜像链按本次提取数量重建，旧链不残留
            self.assertEqual(neb_inp.count("&REPLICA"), 3)
            self.assertIn("COORD_FILE_NAME xyz/reactant.xyz", neb_inp)
            self.assertIn("COORD_FILE_NAME xyz/replica_01.xyz", neb_inp)
            self.assertIn("COORD_FILE_NAME xyz/product.xyz", neb_inp)
            self.assertNotIn("old_replica_1.xyz", neb_inp)
            # 生成结果本身必须结构合法
            cp2kinp.parse(neb_inp)

    def test_diis_strategy(self):
        with workdir("neb3-diis"):
            self._prepare()
            self._run(answers=["2", "500", "3"])

            neb_inp = read(os.path.join("path_step_last", "neb.inp"))
            self.assertIn("OPT_TYPE DIIS", neb_inp)
            self.assertIn("MAX_STEPS 500", neb_inp)
            self.assertIn("MAX_STEPSIZE 0.05", neb_inp)
            self.assertIn("N_DIIS 3", neb_inp)
            self.assertIn("BACKUP_COPIES 3", neb_inp)

    def test_replica_frames_and_xyz_export(self):
        with workdir("neb3-frames"):
            self._prepare()
            self._run()

            xyz_dir = os.path.join("path_step_last", "xyz")
            for name in ("reactant.xyz", "replica_01.xyz", "product.xyz"):
                self.assertTrue(os.path.exists(os.path.join(xyz_dir, name)), name)
            self.assertTrue(os.path.exists(os.path.join("path_step_last", "POSCAR")))

            # 默认读最后一帧（Fe 在 1.5）
            poscar = ase_read(os.path.join("path_step_last", "POSCAR"))
            self.assertAlmostEqual(poscar.positions[0][0], 1.5, places=5)

    def test_explicit_frame_index(self):
        with workdir("neb3-frame0"):
            self._prepare()
            self._run(frame="0")

            self.assertTrue(os.path.exists(os.path.join("path_step_0", "neb.inp")))
            poscar = ase_read(os.path.join("path_step_0", "POSCAR"))
            self.assertAlmostEqual(poscar.positions[0][0], 0.0, places=5)

    def test_slurm_script_is_generated_without_master(self):
        with workdir("neb3-slurm"):
            self._prepare()
            self._run()

            script = read(os.path.join("path_step_last", "cp2k_slurm.sh"))
            self.assertIn('INPUT_FILE="neb.inp"', script)
            self.assertIn('OUTPUT_FILE="neb.out"', script)
            self.assertIn("#SBATCH -J cp2k_neb3", script)

    def test_missing_replica_files_is_reported(self):
        with workdir("neb3-missing"):
            write("neb.inp", PARENT_NEB)

            with patched_inputs([]):
                with self.assertRaises(SystemExit) as ctx:
                    run_silently(neb3.run_neb3_workflow, "-1")

            self.assertEqual(ctx.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
