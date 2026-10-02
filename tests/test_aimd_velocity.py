"""AIMD 初速度与系综段结构回归。

事实依据（已核对 CP2K 手册/源码，勿凭印象改动）：
- `&VELOCITY` 是 `FORCE_EVAL > SUBSYS > VELOCITY`，装的是**显式速度数据**（vx vy vz），
  本身没有温度关键字；按温度生成初速度由 `&MD` 的 `TEMPERATURE` 控制；
- `&VELOCITY` **不是** `&MOTION` 的子段（MOTION 的子段只有 BAND/CELL_OPT/CONSTRAINT/
  DRIVER/FLEXIBLE_PARTITIONING/FREE_ENERGY/GEO_OPT/MC/MD/PINT/PRINT/SHELL_OPT/TMC）；
- 可复现随机初速度用 `&GLOBAL/SEED`（整数，可 1 个或 6 个正整数，默认 2000）；
- 定压系综合法值：NPT_I / NPT_F / NPT_IA / NPE_F / NPE_I；`&BAROSTAT` 没有 TYPE 关键字。
"""

import unittest

from ase import Atoms

from core import cp2kinp
from flows.aimd.utils import rebuild_inp_for_aimd

BASE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE GEO_OPT
&END GLOBAL
&FORCE_EVAL
  &DFT
    CHARGE 0
    MULTIPLICITY 1
    UKS .FALSE.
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
    &VELOCITY
      0.10 0.20 0.30
    &END VELOCITY
  &END SUBSYS
&END FORCE_EVAL
&MOTION
  &GEO_OPT
    MAX_ITER 200
  &END GEO_OPT
&END MOTION
"""


def rebuild(**overrides):
    kwargs = dict(
        orig_lines=BASE.splitlines(keepends=True),
        current_atoms=Atoms("Fe", positions=[(0.0, 0.0, 0.0)]),
        steps=100, timestep=1.0, temp=300.0, ensemble="NVT", scf_choice="keep",
        final_charge=0, final_mult=1, inherited_uks=False, print_forces=False,
        print_freq=10, restart_freq=1000, backup_copies=2, csvr_timecon="50.0",
        eps_scf_val="1.0E-6",
    )
    kwargs.update(overrides)
    return "".join(rebuild_inp_for_aimd(**kwargs))


class InheritedVelocityTests(unittest.TestCase):
    def test_inherited_subsys_velocity_is_dropped_by_default(self):
        out = rebuild()

        self.assertNotIn("&VELOCITY", out)
        self.assertNotIn("0.10 0.20 0.30", out)
        # 初速度改由 &MD 的 TEMPERATURE 决定
        self.assertIn("TEMPERATURE 300.0", out)

    def test_inherited_velocity_kept_when_requested(self):
        out = rebuild(keep_inherited_velocity=True)

        self.assertIn("&VELOCITY", out)
        self.assertIn("0.10 0.20 0.30", out)

    def test_velocity_is_never_emitted_under_motion(self):
        """回归护栏：&VELOCITY 属于 SUBSYS，绝不能写进 &MOTION（非法输入）。"""
        for keep in (False, True):
            with self.subTest(keep_inherited_velocity=keep):
                doc = cp2kinp.parse(rebuild(keep_inherited_velocity=keep))

                self.assertIsNone(doc.find("MOTION/VELOCITY"))
                self.assertEqual(doc.drop_sections("VELOCITY", path="MOTION"), 0)


class SeedTests(unittest.TestCase):
    def test_seed_written_when_given(self):
        out = rebuild(velocity_seed=4242)

        self.assertRegex(out, r"SEED\s+4242")
        doc = cp2kinp.parse(out)
        self.assertEqual(doc.require("GLOBAL").get("SEED"), "4242")

    def test_seed_absent_by_default(self):
        self.assertNotIn("SEED", rebuild())

    def test_stale_seed_is_replaced_not_duplicated(self):
        # 母版残留的旧 SEED 必须被覆盖，而不是留下两个 SEED（CP2K 会报重复关键字）
        stale = BASE.replace("  RUN_TYPE GEO_OPT\n", "  RUN_TYPE GEO_OPT\n  SEED 2000\n")
        out = rebuild(orig_lines=stale.splitlines(keepends=True), velocity_seed=7)

        self.assertEqual(out.count("SEED"), 1)
        self.assertRegex(out, r"SEED\s+7")


class EnsembleStructureTests(unittest.TestCase):
    def test_npt_maps_to_npt_i_with_barostat_and_thermostat(self):
        out = rebuild(ensemble="NPT")

        self.assertIn("ENSEMBLE NPT_I", out)
        self.assertIn("&BAROSTAT", out)
        self.assertIn("PRESSURE [bar] 1.0", out)
        self.assertIn("&THERMOSTAT", out)
        self.assertIn("TYPE CSVR", out)
        self.assertIn("&CSVR", out)
        # &BAROSTAT 没有 TYPE 关键字（手册核对结论）
        doc = cp2kinp.parse(out)
        self.assertIsNone(doc.find("MOTION/MD/BAROSTAT").get("TYPE"))

    def test_npt_f_also_gets_barostat(self):
        out = rebuild(ensemble="NPT_F")

        self.assertIn("ENSEMBLE NPT_F", out)
        self.assertIn("&BAROSTAT", out)
        self.assertIn("&THERMOSTAT", out)

    def test_npe_f_gets_barostat_but_no_thermostat(self):
        out = rebuild(ensemble="NPE_F")

        self.assertIn("ENSEMBLE NPE_F", out)
        self.assertIn("&BAROSTAT", out)
        self.assertNotIn("&THERMOSTAT", out)

    def test_nve_has_neither_barostat_nor_thermostat(self):
        out = rebuild(ensemble="NVE")

        self.assertIn("ENSEMBLE NVE", out)
        self.assertNotIn("&BAROSTAT", out)
        self.assertNotIn("&THERMOSTAT", out)

    def test_barostat_thermostat_nesting_is_not_invented(self):
        """&BAROSTAT 自带的 &THERMOSTAT 我们不去碰，除非显式需要。"""
        doc = cp2kinp.parse(rebuild(ensemble="NPT"))

        self.assertIsNotNone(doc.find("MOTION/MD/BAROSTAT"))
        self.assertIsNone(doc.find("MOTION/MD/BAROSTAT/THERMOSTAT"))


if __name__ == "__main__":
    unittest.main()
