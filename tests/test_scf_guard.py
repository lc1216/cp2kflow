"""SCF 失败自动降级（scf_guard）回归：诊断 → 升级 → 备份 → 可重投。"""

import os
import unittest
from unittest import mock

from helpers import captured, patched_inputs, read, run_silently, workdir, write

import cp2kflow
from core import cp2kinp
from core import scf_guard
from core import slurm

INPUT = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE ENERGY
&END GLOBAL
&FORCE_EVAL
  &DFT
    &SCF
      SCF_GUESS ATOMIC
      MAX_SCF 100
      EPS_SCF 1.0E-6
    &END SCF
  &END DFT
&END FORCE_EVAL
"""

LOG_FAILED = """ CP2K| version string: CP2K version 2025.1
 SCF WAVEFUNCTION OPTIMIZATION
 *** SCF run NOT converged ***
 ABORT
"""

LOG_OK = """ CP2K| version string: CP2K version 2025.1
 SCF run converged in     17 steps
 PROGRAM ENDED AT 2026-01-01 00:00:00
"""

LOG_TRUNCATED = """ CP2K| version string: CP2K version 2025.1
 SCF WAVEFUNCTION OPTIMIZATION
"""

LOG_OTHER = """ CP2K| version string: CP2K version 2025.1
 SCF run did not converge after 100 iterations
"""


class DetectTests(unittest.TestCase):
    def test_detects_not_converged(self):
        result = scf_guard.detect_scf_failure(LOG_FAILED)

        self.assertTrue(result["failed"])
        self.assertIn("NOT converged", result["reason"])
        self.assertIn("SCF run NOT converged", result["evidence"])

    def test_detects_did_not_converge_wording(self):
        self.assertTrue(scf_guard.detect_scf_failure(LOG_OTHER)["failed"])

    def test_healthy_log_is_not_flagged(self):
        result = scf_guard.detect_scf_failure(LOG_OK)

        self.assertFalse(result["failed"])
        self.assertTrue(result["completed"])

    def test_truncated_log_does_not_claim_scf_failure(self):
        """只"没跑完"不能当成 SCF 失败（可能是超时/被杀），否则会盲目升级。"""
        result = scf_guard.detect_scf_failure(LOG_TRUNCATED)

        self.assertFalse(result["failed"])
        self.assertFalse(result["completed"])


class PlanTests(unittest.TestCase):
    def test_escalates_step_by_step(self):
        self.assertEqual(scf_guard.plan_recovery(LOG_FAILED, 0)["next_level"], 1)
        self.assertEqual(scf_guard.plan_recovery(LOG_FAILED, 1)["next_level"], 2)
        self.assertEqual(scf_guard.plan_recovery(LOG_FAILED, 2)["next_level"], 3)

    def test_stops_at_top_of_ladder(self):
        plan = scf_guard.plan_recovery(LOG_FAILED, scf_guard.MAX_LEVEL)

        self.assertIsNone(plan["next_level"])
        self.assertEqual(plan["action"], "investigate")

    def test_truncated_log_says_investigate(self):
        plan = scf_guard.plan_recovery(LOG_TRUNCATED, 0)

        self.assertEqual(plan["action"], "investigate")
        self.assertIn("超时", plan["action_text"])

    def test_healthy_log_needs_nothing(self):
        self.assertEqual(scf_guard.plan_recovery(LOG_OK, 0)["action"], "none")


class ApplyLevelTests(unittest.TestCase):
    def test_level_bodies_are_valid_and_keep_eps(self):
        for level in sorted(scf_guard.SCF_LEVELS):
            with self.subTest(level=level):
                with workdir(f"scf-apply-{level}"):
                    write("cp2k.inp", INPUT)
                    applied = scf_guard.apply_level("cp2k.inp", level)
                    doc = cp2kinp.parse(read("cp2k.inp"))

                    self.assertEqual(doc.find_deep("SCF").get("EPS_SCF"), "1.0E-6")
                    self.assertTrue(applied["backup"])
                    self.assertEqual(read(applied["backup"]), INPUT)

    def test_level_one_uses_ot_diis_with_outer_scf(self):
        with workdir("scf-level1"):
            write("cp2k.inp", INPUT)
            scf_guard.apply_level("cp2k.inp", 1)
            scf = cp2kinp.parse(read("cp2k.inp")).find_deep("SCF")

            self.assertEqual(scf.first("OT").get("MINIMIZER"), "DIIS")
            self.assertIsNotNone(scf.first("OUTER_SCF"))
            self.assertIsNone(scf.first("SMEAR"))

    def test_level_two_switches_to_cg_with_line_search(self):
        with workdir("scf-level2"):
            write("cp2k.inp", INPUT)
            scf_guard.apply_level("cp2k.inp", 2)
            ot = cp2kinp.parse(read("cp2k.inp")).find_deep("SCF").first("OT")

            self.assertEqual(ot.get("MINIMIZER"), "CG")
            self.assertEqual(ot.get("LINE_SEARCH"), "2PNT")

    def test_level_three_turns_ot_off_and_smears(self):
        with workdir("scf-level3"):
            write("cp2k.inp", INPUT)
            scf_guard.apply_level("cp2k.inp", 3)
            scf = cp2kinp.parse(read("cp2k.inp")).find_deep("SCF")

            self.assertEqual(scf.first("OT").arg.upper(), "OFF")
            self.assertEqual(scf.first("SMEAR").get("METHOD"), "FERMI_DIRAC")
            self.assertEqual(scf.first("MIXING").get("METHOD"), "BROYDEN_MIXING")

    def test_unknown_level_is_rejected(self):
        with workdir("scf-bad-level"):
            write("cp2k.inp", INPUT)
            with self.assertRaises(ValueError):
                scf_guard.apply_level("cp2k.inp", 9)

    def test_missing_scf_section_is_reported(self):
        with workdir("scf-no-scf"):
            write("cp2k.inp", "&GLOBAL\n&END GLOBAL\n")
            with self.assertRaises(ValueError) as ctx:
                scf_guard.apply_level("cp2k.inp", 1)

            self.assertIn("找不到 &SCF", str(ctx.exception))


class DetectCurrentLevelTests(unittest.TestCase):
    def test_plain_input_is_level_zero(self):
        self.assertEqual(scf_guard.detect_current_level(INPUT.splitlines(keepends=True)), 0)

    def test_round_trip_through_levels(self):
        with workdir("scf-detect"):
            write("cp2k.inp", INPUT)
            for level in (1, 2, 3):
                scf_guard.apply_level("cp2k.inp", level)
                self.assertEqual(
                    scf_guard.detect_current_level(read("cp2k.inp").splitlines(keepends=True)),
                    level, f"级别 {level} 应能被识别")


class DiscoveryTests(unittest.TestCase):
    def test_find_log_prefers_project_log_over_slurm(self):
        with workdir("scf-find-log"):
            write("cp2k.out", LOG_FAILED)
            write("slurm-1234.out", "slurm stuff")
            os.utime("slurm-1234.out", (1_800_000_000, 1_800_000_000))   # 更新的 slurm 日志

            self.assertTrue(scf_guard.find_log().endswith("cp2k.out"))

    def test_find_input_matches_log_stem(self):
        with workdir("scf-find-inp"):
            write("cp2k.out", LOG_FAILED)
            write("cp2k.inp", INPUT)
            write("other.inp", INPUT)

            self.assertTrue(scf_guard.find_input(".", "cp2k.out").endswith("cp2k.inp"))


class CliTests(unittest.TestCase):
    def _fixture(self):
        write("cp2k.inp", INPUT)
        write("cp2k.out", LOG_FAILED)
        write("cp2k_slurm.sh", "#!/bin/bash\nINPUT_FILE=\"cp2k.inp\"\nOUTPUT_FILE=\"cp2k.out\"\n")

    def test_no_submit_upgrades_but_never_submits(self):
        """`--no-submit`：照样升级 &SCF 并留档，但不提交。"""
        with workdir("scf-cli-dry"):
            self._fixture()
            with mock.patch.object(slurm, "submit") as submit, patched_inputs([""]):
                _, output = run_silently(cp2kflow.main, ["scf", ".", "--no-submit"])

            submit.assert_not_called()
            self.assertIn("SCF run NOT converged", output)
            self.assertIn("升级到级别 1", output)
            self.assertIn("sbatch", output)                    # 回显手动提交命令
            self.assertNotEqual(read("cp2k.inp"), INPUT)       # 流程照跑：输入已升级

    def test_escalates_and_prints_resubmit_command(self):
        with workdir("scf-cli-apply"):
            self._fixture()
            with mock.patch.object(slurm, "submit") as submit, patched_inputs([""]):
                _, output = run_silently(cp2kflow.main, ["scf", ".", "--no-submit"])

            submit.assert_not_called()          # --no-submit：只升级不提交
            self.assertIn("已升级", output)
            self.assertIn("sbatch", output)
            self.assertNotEqual(read("cp2k.inp"), INPUT)
            # 原输入按时间戳留档（不覆盖历史备份）
            backups = [n for n in os.listdir(".") if n.startswith("cp2k.inp.") and n.endswith(".bak")]
            self.assertEqual(len(backups), 1, os.listdir("."))
            self.assertEqual(read(backups[0]), INPUT)

    def test_explicit_level_is_honoured(self):
        with workdir("scf-cli-level"):
            self._fixture()
            # 默认会真的提交，这里把 sbatch 桩掉（本用例只关心升级级别）
            # 提问：是否强制指定升级级别 = y → 级别 3
            with mock.patch.object(slurm, "submit", return_value="1"), \
                 patched_inputs(["y", "3"]):
                run_silently(cp2kflow.main, ["scf", "."])
            scf = cp2kinp.parse(read("cp2k.inp")).find_deep("SCF")

            self.assertEqual(scf.first("OT").arg.upper(), "OFF")

    def test_healthy_log_exits_zero_without_changes(self):
        with workdir("scf-cli-ok"):
            self._fixture()
            write("cp2k.out", LOG_OK)
            with captured() as buf:
                code = cp2kflow.main(["scf", "."])

            self.assertEqual(code, 0)
            self.assertIn("无需降级", buf.getvalue())
            self.assertEqual(read("cp2k.inp"), INPUT)

    def test_missing_log_is_an_error(self):
        with workdir("scf-cli-nolog"):
            write("cp2k.inp", INPUT)
            with captured() as buf:
                code = cp2kflow.main(["scf", "."])

            self.assertEqual(code, 1)
            self.assertIn("没找到日志", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
