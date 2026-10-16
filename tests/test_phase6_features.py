"""Phase 6 新增能力回归：NEB 能量监控（真实势垒/TS）、压力列、约束继承、核数推断、备份轮转。"""

import json
import os
import re
import unittest

from helpers import captured, read, run_silently, workdir, write

from flows import conv
from flows import restart
import slurmgen
from flows.aimd.utils import rebuild_inp_for_aimd
from ase import Atoms


def _write_band_logs(replica_steps, per_replica_energy):
    """生成 *-BAND<n>.out：replica_steps[i] 给出该镜像的 step 序号，值用于造能量。"""
    for replica, steps in replica_steps.items():
        lines = []
        for step in steps:
            lines.append(f" BAND STEP NUMBER = {step}\n")
            lines.append(f" ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] : "
                         f"{per_replica_energy(replica, step):.8f}\n")
        write(f"cp2k-BAND{replica}.out", "".join(lines))


class NebEnergyTests(unittest.TestCase):
    def setUp(self):
        # 三步 × 三个镜像，中间镜像为鞍点（第 2 步时 TS 在第 2 个镜像）
        self.energies = {
            1: {1: -10.00, 2: -9.98, 3: -10.10},
            2: {1: -10.00, 2: -9.95, 3: -10.10},
            3: {1: -10.00, 2: -9.90, 3: -10.10},
        }

    def _emit(self, misalign_replica_3=False):
        steps = {1: [1, 2, 3], 2: [1, 2, 3], 3: [1, 2, 3]}
        if misalign_replica_3:
            # 3 号镜像多跑一步（日志里 STEP NUMBER 是 1,2,3,4）——
            # 按行号对齐会整体错位，按 step 号对齐则正确
            steps[3] = [1, 2, 3, 4]
        _write_band_logs(steps, lambda replica, step: self.energies[min(step, 3)][replica])

    def test_barrier_uses_smooth_fit(self):
        metric = conv.neb_barrier([-10.0, -9.9, -10.1])

        self.assertTrue(metric["fitted"])
        # 平滑拟合势垒应 ≥ 单纯的最高镜像能量差（-9.9 - -10.1 = 0.2 Ha），
        # 但远小于 max-min 极差（0.2 Ha 同样是极差；这里校验量级与 TS 定位）
        self.assertGreater(metric["barrier_eV"], 0.0)
        self.assertLess(metric["barrier_eV"], metric["raw_span_eV"] + 1e-9)
        self.assertEqual(metric["ts_index"], 1)          # 中间镜像
        self.assertAlmostEqual(metric["ts_frac"], 0.5, places=2)
        self.assertAlmostEqual(metric["dE_eV"], (-10.1 + 10.0) * conv.HARTREE_TO_EV, places=4)

    def test_barrier_falls_back_when_too_few_images(self):
        metric = conv.neb_barrier([-10.0, -9.9])

        self.assertFalse(metric["fitted"])
        self.assertGreater(metric["barrier_eV"], 0.0)

    def test_aligns_replicas_by_step_number(self):
        with workdir("conv-neb-align"):
            self._emit(misalign_replica_3=True)

            steps, source = conv.collect_neb_steps()

            self.assertIn("按 STEP NUMBER 对齐", source)
            self.assertEqual([s for s, _ in steps], [1, 2, 3])
            for _, row in steps:
                self.assertEqual(len(row), 3, "每个 step 都必须凑齐 3 个镜像")

    def test_falls_back_to_index_alignment_with_warning(self):
        with workdir("conv-neb-index"):
            # 没有 STEP NUMBER 标记 → 只能按行号对齐，且来源说明里带告警
            for replica, energies in ((1, [-10.0, -9.9]), (2, [-10.0, -9.8])):
                write(f"cp2k-BAND{replica}.out",
                      "".join(f" ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] : {e:.8f}\n"
                              for e in energies))

            steps, source = conv.collect_neb_steps()

            self.assertIn("退回按行号对齐", source)
            self.assertEqual(steps, [(0, [-10.0, -10.0]), (1, [-9.9, -9.8])])

    def test_neb_out_step_blocks_take_priority(self):
        with workdir("conv-neb-main"):
            write("neb.out",
                  " STEP NUMBER =   1\n ENERGIES [au] =  -10.0 -9.9 -10.1\n BAND TOTAL ENERGY\n"
                  " STEP NUMBER =   2\n ENERGIES [au] =  -10.0 -9.8 -10.1\n BAND TOTAL ENERGY\n")
            write("cp2k-BAND1.out", " ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] : -9.9\n")

            steps, source = conv.collect_neb_steps()

            self.assertIn("neb.out", source)
            self.assertEqual([s for s, _ in steps], [1, 2])

    def test_other_named_main_log_is_found(self):
        """主日志被改名（如 path.out）时也应能找到，而不是盲信最新的 .out。"""
        with workdir("conv-neb-renamed"):
            write("something.out", "this is not a band log\n")
            write("path.out",
                  " STEP NUMBER =   1\n ENERGIES [au] =  -10.0 -9.9 -10.1\n BAND TOTAL ENERGY\n")

            steps, source = conv.collect_neb_steps()

            self.assertIn("path.out", source)
            self.assertEqual([s for s, _ in steps], [1])

    def test_log_without_band_blocks_is_skipped(self):
        with workdir("conv-neb-noband"):
            write("aaa.out", "no band data here\n")
            write("cp2k-BAND1.out", " ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] : -9.9\n")
            write("cp2k-BAND2.out", " ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] : -9.8\n")

            steps, source = conv.collect_neb_steps()

            self.assertIn("BAND", source)

    def test_workflow_prints_barrier_and_exports_json(self):
        with workdir("conv-neb-report"):
            self._emit()
            _, output = run_silently(conv.run_neb_energy_workflow, 2)

            self.assertIn("Barrier(eV)", output)
            self.assertIn("TS#", output)
            self.assertIn("势垒/TS 定位", output)
            with open("neb_energy.json", encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual(len(payload["steps"]), 3)
            self.assertIn("recommended", payload)
            self.assertTrue(payload["recommended"]["step"] in (1, 2, 3))
            for entry in payload["steps"]:
                self.assertIn("barrier_eV", entry)
                self.assertIn("ts_index", entry)


class ConvergencePressureColumnTests(unittest.TestCase):
    CELL_OPT_LOG = """ OPT|********************************************************************************
 OPT|  Step number                    1
 OPT|  Total energy [hartree]                       -76.1234567890
 OPT|  Internal pressure [bar]                       1234.5678
 OPT|  Pressure is converged                                  NO
 OPT|  Maximum step size                            0.0105821341
 OPT|  Maximum step size is converged                          NO
 OPT|  RMS step size                                0.0033463738
 OPT|  RMS step size is converged                              NO
 OPT|  Maximum gradient                             0.0073208554
 OPT|  Maximum gradient is converged                           NO
 OPT|  RMS gradient                                 0.0012345678
 OPT|  RMS gradient is converged                               NO
"""

    def test_pressure_column_present_for_cell_opt(self):
        with workdir("conv-pressure"):
            write("cell_opt.out", self.CELL_OPT_LOG)
            _, output = run_silently(conv.run_convergence_workflow)

            self.assertIn("Internal pressure [bar]", output)
            self.assertIn("1234.5678 [NO]", output)

    def test_pressure_is_na_for_geo_opt(self):
        with workdir("conv-no-pressure"):
            write("geo_opt.out", self.CELL_OPT_LOG.replace(
                " OPT|  Internal pressure [bar]                       1234.5678\n"
                " OPT|  Pressure is converged                                  NO\n", ""))
            _, output = run_silently(conv.run_convergence_workflow)

            self.assertIn("N/A", output)


class AimdConstraintInheritanceTests(unittest.TestCase):
    PARENT = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE GEO_OPT
&END GLOBAL
&FORCE_EVAL
  &DFT
    CHARGE 0
    MULTIPLICITY 3
    UKS .TRUE.
    &QS
      EPS_DEFAULT 1.0E-10
    &END QS
    &SCF
      EPS_SCF 1.0E-5
      &OT ON
      &END OT
    &END SCF
  &END DFT
  &SUBSYS
    &CELL
      A 5.0 0.0 0.0
      B 0.0 5.0 0.0
      C 0.0 0.0 5.0
    &END CELL
    &COORD
      Fe       0.00000000       0.00000000       0.00000000
    &END COORD
  &END SUBSYS
&END FORCE_EVAL
&MOTION
  &CONSTRAINT
    &FIXED_ATOMS
      LIST 1
    &END FIXED_ATOMS
  &END CONSTRAINT
  &GEO_OPT
    MAX_ITER 200
  &END GEO_OPT
&END MOTION
"""

    def _rebuild(self, **overrides):
        kwargs = dict(
            orig_lines=self.PARENT.splitlines(keepends=True),
            current_atoms=Atoms("Fe", positions=[(0.0, 0.0, 0.0)]),
            steps=100, timestep=1.0, temp=300.0, ensemble="NVT", scf_choice="keep",
            final_charge=0, final_mult=3, inherited_uks=True, print_forces=True,
            print_freq=10, restart_freq=1000, backup_copies=2, csvr_timecon="50.0",
            eps_scf_val="1.0E-6",
        )
        kwargs.update(overrides)
        return "".join(rebuild_inp_for_aimd(**kwargs))

    def test_constraint_is_preserved(self):
        out = self._rebuild()

        self.assertIn("&CONSTRAINT", out)
        self.assertIn("&FIXED_ATOMS", out)
        self.assertIn("LIST 1", out)
        self.assertNotIn("&GEO_OPT", out)      # 几何优化段仍必须被替换掉
        self.assertIn("&MD", out)

    def test_constraint_is_untouched_by_velocity_blocks(self):
        out = self._rebuild(ensemble="NPT")

        self.assertIn("&CONSTRAINT", out)
        self.assertIn("&BAROSTAT", out)


class TaskCountTests(unittest.TestCase):
    def test_ntasks_wins(self):
        lines = ["#SBATCH -N 4\n", "#SBATCH --ntasks-per-node=8\n", "#SBATCH --ntasks=64\n"]

        self.assertEqual(slurmgen.read_task_count(lines, 1), 64)

    def test_nodes_times_per_node(self):
        lines = ["#SBATCH -N 2\n", "#SBATCH --ntasks-per-node=32\n"]

        self.assertEqual(slurmgen.read_task_count(lines, 1), 64)

    def test_short_n_flag(self):
        self.assertEqual(slurmgen.read_task_count(["#SBATCH -n 16\n"], 1), 16)

    def test_default_when_nothing_declared(self):
        self.assertEqual(slurmgen.read_task_count(["#!/bin/bash\n"], 7), 7)


class RestartBackupRotationTests(unittest.TestCase):
    SCRIPT = ("#!/bin/bash\n#SBATCH -J cp2k\n#SBATCH -t 1:00:00\n"
              "INPUT_FILE=\"aimd.inp\"\nOUTPUT_FILE=\"aimd.out\"\n")

    def _fixture(self):
        write("cp2k_slurm.sh", self.SCRIPT)
        write("aimd-1.restart", "# restart\n")
        write("aimd.out", "# NEWEST LOG\n")
        write("aimd.out.bak", "# PREVIOUS LOG\n")

    def test_previous_backup_is_rotated_not_deleted(self):
        with workdir("restart-rotate"):
            self._fixture()
            _, output = run_silently(restart.run_restart_workflow)

            # 固定名 .bak 仍是缝合锚点，内容换成"当前主日志"
            self.assertEqual(read("aimd.out.bak"), "# NEWEST LOG\n")
            # 上一份备份被轮转成时间戳文件，而不是被删掉
            rotated = [n for n in os.listdir(".") if n.startswith("aimd.out.bak.") and n.endswith(".bak")]
            self.assertEqual(len(rotated), 1, os.listdir("."))
            self.assertEqual(read(rotated[0]), "# PREVIOUS LOG\n")
            self.assertIn("轮转", output)


if __name__ == "__main__":
    unittest.main()
