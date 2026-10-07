"""电荷/自旋单一真相源回归：解析 &KIND 账本 + 多重度判定 + 命令行覆盖。"""

import sys
import unittest

from helpers import REPO_ROOT  # noqa: F401  （顺带把仓库根加入 sys.path）

from flows.common import (
    ChargeSpinError,
    cli_overrides,
    compute_charge_multiplicity,
    load_inherited_config,
    parse_kind_blocks,
)

#: Li8Fe4Cl8 型母版：N = 8*3 + 4*16 + 8*7 = 144（偶数），Fe MAG=4 → 母版 MULT=17
PARENT_INP = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE CELL_OPT
&END GLOBAL
&FORCE_EVAL
  &DFT
    BASIS_SET_FILE_NAME  /data/BASIS_MOLOPT_UZH
    POTENTIAL_FILE_NAME  /data/POTENTIAL_UZH
    CHARGE 0
    MULTIPLICITY 17
    UKS .TRUE.
    &MGRID
      CUTOFF 500
      REL_CUTOFF 60
    &END MGRID
    &SCF
      EPS_SCF 1.0E-5
      &OUTER_SCF
        EPS_SCF 1.0E-4
      &END OUTER_SCF
    &END SCF
  &END DFT
  &SUBSYS
    &KIND Fe
      BASIS_SET DZVP-MOLOPT-PBE-GTH-q16
      POTENTIAL GTH-PBE-q16
      MAGNETIZATION 4.0
      &DFT_PLUS_U
        L 2
        U_MINUS_J [eV] 3.0
      &END DFT_PLUS_U
    &END KIND
    &KIND Cl
      BASIS_SET DZVP-MOLOPT-PBE-GTH-q7
      POTENTIAL GTH-PBE-q7
    &END KIND
    &KIND Li
      BASIS_SET DZVP-MOLOPT-PBE-GTH-q3
      POTENTIAL GTH-PBE-q3
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
"""

PARENT_LINES = PARENT_INP.splitlines(keepends=True)
FULL = ["Li"] * 8 + ["Fe"] * 4 + ["Cl"] * 8


def _cfg(**overrides):
    cfg = load_inherited_config(PARENT_LINES)
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def _decide(symbols, **kwargs):
    cfg = kwargs.pop("cfg", None) or _cfg()
    return compute_charge_multiplicity(
        symbols, cfg.kinds,
        parent_charge=cfg.charge, parent_mult=cfg.multiplicity, parent_uks=cfg.uks,
        **kwargs,
    )


def _drop(symbols, elem):
    out = list(symbols)
    out.remove(elem)
    return out


class ParseKindTests(unittest.TestCase):
    def test_kind_ledger_is_parsed(self):
        kinds = parse_kind_blocks(PARENT_LINES)

        self.assertEqual(set(kinds), {"FE", "CL", "LI"})
        fe = kinds["FE"]
        self.assertEqual(fe.q, 16)
        self.assertEqual(fe.basis_set, "DZVP-MOLOPT-PBE-GTH-q16")
        self.assertEqual(fe.potential, "GTH-PBE-q16")
        self.assertEqual(fe.magnetization, 4.0)
        self.assertEqual(fe.hubbard_u, 3.0)
        self.assertEqual(fe.hubbard_l, 2)
        self.assertIsNone(kinds["CL"].magnetization)
        self.assertIsNone(kinds["LI"].hubbard_u)

    def test_q_falls_back_to_potential_suffix(self):
        lines = ["&KIND Na\n", "  BASIS_SET DZVP-MOLOPT-SR-GTH\n", "  POTENTIAL GTH-PBE-q9\n", "&END KIND\n"]
        kinds = parse_kind_blocks(lines)

        self.assertEqual(kinds["NA"].q, 9)

    def test_inherited_config(self):
        cfg = load_inherited_config(PARENT_LINES)

        self.assertEqual(cfg.charge, 0)
        self.assertEqual(cfg.multiplicity, 17)
        self.assertTrue(cfg.uks)
        self.assertEqual(cfg.run_type, "CELL_OPT")
        self.assertEqual(cfg.eps_scf, "1.0E-5")      # 必须取内层 SCF，而不是 OUTER_SCF
        self.assertEqual(cfg.cutoff, "500")
        self.assertEqual(cfg.basis_set_file, "/data/BASIS_MOLOPT_UZH")


class MultiplicityRuleTests(unittest.TestCase):
    def test_intact_cell_uses_magnetization_sum(self):
        d = _decide(FULL)

        self.assertEqual(d.unpaired, 16.0)
        self.assertEqual(d.multiplicity, 17)          # 16+1，且奇偶自洽
        self.assertTrue(d.uks)
        self.assertEqual(d.n_electrons, 144)

    def test_deleting_a_transition_metal_lowers_multiplicity(self):
        d = _decide(_drop(FULL, "Fe"))

        self.assertEqual(d.n_electrons, 128)
        self.assertEqual(d.unpaired, 12.0)
        self.assertEqual(d.multiplicity, 13)          # 老实现会压成 1 或 2

    def test_deleting_a_nonmagnetic_atom_keeps_spin_and_fixes_parity(self):
        d = _decide(_drop(FULL, "Li"))

        self.assertEqual(d.n_electrons, 141)          # 奇数电子
        self.assertEqual(d.multiplicity, 18)          # 17 → +1 修正奇偶
        self.assertTrue(d.uks)
        self.assertTrue(any("奇偶" in n for n in d.notes))

    def test_no_magnetization_falls_back_to_parent_multiplicity(self):
        cfg = _cfg()
        for info in cfg.kinds.values():
            info.magnetization = None
        d = compute_charge_multiplicity(FULL, cfg.kinds, parent_charge=0, parent_mult=17, parent_uks=True)

        self.assertEqual(d.multiplicity, 17)
        self.assertIn("继承母版", d.source)

    def test_explicit_mult_conflicting_with_parity_is_refused(self):
        """语义变更（Fix 1）：显式 --mult 与电子数奇偶冲突时报错，不再静默 +1。

        改前断言：`d = _decide(FULL, mult_override=16)` → `d.multiplicity == 17`
        （旧行为把用户点名的 16 静默改成 17）。改后：抛 ChargeSpinError。
        """
        with self.assertRaises(ChargeSpinError) as ctx:
            _decide(FULL, mult_override=16)

        message = str(ctx.exception)
        self.assertIn("MULTIPLICITY 16", message)      # 请求值
        self.assertIn("144 个电子", message)           # 电子数
        self.assertIn("偶数", message)                 # 电子数奇偶
        self.assertIn("17/15/13", message)             # 合法邻近值

    def test_explicit_mult_with_matching_parity_is_honoured(self):
        d = _decide(FULL, mult_override=17)

        self.assertEqual(d.multiplicity, 17)
        self.assertIn("--mult", d.source)

    def test_unknown_q_skips_parity_check_with_note(self):
        # 同时抹掉 -qN 后缀与 MAGNETIZATION：此时多重度只能沿用母版，
        # 且因为电子数不可知，必须跳过奇偶修正（否则 16 会被强行改成 17）。
        lines = [l for l in PARENT_LINES
                 if "MAGNETIZATION" not in l]
        lines = [l.replace("-q16", "").replace("-q7", "").replace("-q3", "") for l in lines]
        cfg = load_inherited_config(lines)
        d = compute_charge_multiplicity(FULL, cfg.kinds, parent_charge=0, parent_mult=16, parent_uks=True)

        self.assertFalse(d.valence_known)
        self.assertEqual(set(d.missing_elements), {"FE", "CL", "LI"})
        self.assertEqual(d.multiplicity, 16)          # 不猜奇偶，保留母版
        self.assertTrue(any("奇偶校验" in n for n in d.notes))


class ClosedShellTests(unittest.TestCase):
    def test_even_electron_closed_shell_is_fine(self):
        d = _decide(FULL, spin_override=False)

        self.assertFalse(d.uks)
        self.assertEqual(d.multiplicity, 1)
        self.assertEqual(d.charge, 0)

    def test_odd_electron_closed_shell_raises_with_actionable_message(self):
        with self.assertRaises(ChargeSpinError) as ctx:
            _decide(_drop(FULL, "Li"), spin_override=False)

        message = str(ctx.exception)
        self.assertIn("--charge", message)
        self.assertIn("--no-spin", message)

    def test_explicit_charge_resolves_odd_electron(self):
        d = _decide(_drop(FULL, "Li"), spin_override=False, charge_override=1)

        self.assertEqual(d.charge, 1)
        self.assertEqual(d.n_electrons, 140)
        self.assertEqual(d.multiplicity, 1)
        self.assertFalse(d.uks)

    def test_no_silent_mult2_with_uks_false(self):
        """历史 bug：非自旋 + 奇数电子曾写成 MULTIPLICITY 2 且 UKS .FALSE.。"""
        with self.assertRaises(ChargeSpinError):
            _decide(_drop(FULL, "Li"), spin_override=False)


class CliOverrideTests(unittest.TestCase):
    def test_flags_are_parsed(self):
        over = cli_overrides(["cell", "--no-spin", "--charge", "1", "--mult=9"])

        self.assertIs(over["spin"], False)
        self.assertEqual(over["charge"], 1)
        self.assertEqual(over["mult"], 9)

    def test_defaults_are_none(self):
        over = cli_overrides(["neb", "mydir"])

        self.assertEqual(over, {"spin": None, "charge": None, "mult": None})

    def test_bad_number_is_reported(self):
        with self.assertRaises(ChargeSpinError):
            cli_overrides(["cell", "--charge", "abc"])


if __name__ == "__main__":
    unittest.main()
