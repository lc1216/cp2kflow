"""AIMD 输入改写器回归：正常路径可用 + 模板缺段时给出明确错误（而非 IndexError）。"""

import unittest

from ase import Atoms

from helpers import MULTIWFN_TEMPLATE_NO_MOTION, workdir

from flows.aimd.utils import rebuild_inp_for_aimd

PARENT_TEMPLATE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE GEO_OPT
&END GLOBAL
&FORCE_EVAL
  METHOD Quickstep
  &DFT
    BASIS_SET_FILE_NAME  /data/BASIS_MOLOPT
    POTENTIAL_FILE_NAME  /data/POTENTIAL
    CHARGE 0
    MULTIPLICITY 3
    UKS .TRUE.
    &QS
      EPS_DEFAULT 1.0E-10
      EXTRAPOLATION PS
    &END QS
    &SCF
      SCF_GUESS ATOMIC
      EPS_SCF 1.0E-5
      MAX_SCF 100
      &OT ON
      &END OT
      &PRINT
        &RESTART OFF
        &END RESTART
      &END PRINT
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
  &GEO_OPT
    MAX_ITER 200
  &END GEO_OPT
&END MOTION
"""


def _rebuild(lines, **overrides):
    kwargs = dict(
        orig_lines=lines,
        current_atoms=Atoms("Fe", positions=[(0.0, 0.0, 0.0)]),
        steps=100,
        timestep=1.0,
        temp=300.0,
        ensemble="NVT",
        scf_choice="keep",
        final_charge=0,
        final_mult=3,
        inherited_uks=True,
        print_forces=True,
        print_freq=10,
        restart_freq=1000,
        backup_copies=2,
        csvr_timecon="50.0",
        eps_scf_val="3.67E-7",
    )
    kwargs.update(overrides)
    return "".join(rebuild_inp_for_aimd(**kwargs))


class RebuildAimdInputTests(unittest.TestCase):
    def test_normal_rewrite(self):
        out = _rebuild(PARENT_TEMPLATE.splitlines(keepends=True))

        self.assertIn("RUN_TYPE MD", out)
        self.assertNotIn("RUN_TYPE GEO_OPT", out)
        self.assertIn("ENSEMBLE NVT", out)
        self.assertIn("STEPS 100", out)
        self.assertIn("TIMESTEP 1.0", out)
        self.assertIn("TEMPERATURE 300.0", out)
        self.assertIn("&THERMOSTAT", out)
        self.assertIn("TYPE CSVR", out)
        self.assertIn("EXTRAPOLATION ASPC", out)
        self.assertNotIn("EXTRAPOLATION PS", out)
        self.assertIn("&RESTART_HISTORY OFF", out)
        self.assertIn("&END MOTION", out)
        self.assertNotIn("&GEO_OPT", out)
        self.assertIn("EPS_SCF 3.67E-7", out)
        # SCF 内部的 &PRINT 应被剥离，避免 MD 期间反复写 wfn
        self.assertNotIn("&RESTART OFF", out)

    def test_charge_multiplicity_and_uks_injected_once(self):
        out = _rebuild(PARENT_TEMPLATE.splitlines(keepends=True),
                       final_charge=1, final_mult=4, inherited_uks=False)
        self.assertEqual(out.count("MULTIPLICITY"), 1)
        self.assertEqual(out.count("CHARGE"), 1)
        self.assertEqual(out.count("UKS"), 1)
        # 迁移到 cp2kinp 后保留母版原有的分隔宽度，因此用正则而不是硬编码空格数
        self.assertRegex(out, r"CHARGE\s+1\b")
        self.assertRegex(out, r"MULTIPLICITY\s+4\b")
        self.assertRegex(out, r"UKS\s+\.FALSE\.")

    def test_npt_ensemble_adds_barostat(self):
        out = _rebuild(PARENT_TEMPLATE.splitlines(keepends=True), ensemble="NPT")
        self.assertIn("ENSEMBLE NPT_I", out)
        self.assertIn("&BAROSTAT", out)

    def test_missing_motion_section_raises_clear_error(self):
        with workdir("aimd-no-motion"):
            lines = MULTIWFN_TEMPLATE_NO_MOTION.splitlines(keepends=True)
            with self.assertRaises(ValueError) as ctx:
                _rebuild(lines, source="geo_opt.inp")
            self.assertIn("&MOTION", str(ctx.exception))

    def test_unterminated_motion_section_raises_clear_error(self):
        with workdir("aimd-bad-motion"):
            lines = [l for l in PARENT_TEMPLATE.splitlines(keepends=True)
                     if not l.strip().upper().startswith("&END MOTION")]
            with self.assertRaises(ValueError) as ctx:
                _rebuild(lines, source="geo_opt.inp")
            self.assertIn("&END MOTION", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
