"""AIMD 定向晶胞弛豫（&MD/&BAROSTAT/VIRIAL）回归。

事实依据（已核对 CP2K 手册，勿凭印象改动）：
- `&BAROSTAT` 的关键字只有 PRESSURE / TEMPERATURE / TEMP_TOL / TIMECON / VIRIAL，
  **没有** TYPE 关键字；
- `VIRIAL` 是枚举 XYZ / X / Y / Z / XY / XZ / YZ，默认 XYZ，含义是
  "screen virial components to relax the cell only along given axes"，且**仅 NPT_F 支持**；
- 因此定向（非 XYZ）弛豫必须换挡到 NPT_F；非定压系综（NVE/NVT…）下 VIRIAL 无意义，
  只能打印警告并忽略，绝不能改进程系综或写出非法关键字。
"""

import json
import os
import unittest
from unittest import mock

from ase import Atoms

import ui

from core import cp2kinp
from core import slurm
from flows.aimd import aimd_single
from flows.aimd.utils import BAROSTAT_VIRIAL_LEGAL, rebuild_inp_for_aimd
from helpers import (
    SLURM_TEMPLATE,
    captured,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
    write_cp2k_trajectory,
)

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


def barostat_of(inp_text):
    return cp2kinp.parse(inp_text).find("MOTION/MD/BAROSTAT")


class DefaultVirialTests(unittest.TestCase):
    def test_default_writes_no_virial_and_keeps_npt_to_npt_i(self):
        out = rebuild(ensemble="NPT")

        self.assertNotIn("VIRIAL", out)
        self.assertIn("ENSEMBLE NPT_I", out)
        self.assertIn("&BAROSTAT", out)

    def test_default_output_is_identical_to_explicit_xyz(self):
        """默认值必须与历史版本逐字节一致：不写 VIRIAL 行。"""
        self.assertEqual(rebuild(ensemble="NPT"), rebuild(ensemble="NPT", barostat_virial="XYZ"))

    def test_none_means_default_xyz(self):
        self.assertNotIn("VIRIAL", rebuild(ensemble="NPT", barostat_virial=None))


class DirectionalVirialTests(unittest.TestCase):
    def test_x_on_npt_forces_npt_f_and_prints_switch_note(self):
        with captured() as buf:
            out = rebuild(ensemble="NPT", barostat_virial="X")
        stdout = buf.getvalue()

        self.assertIn("ENSEMBLE NPT_F", out)
        self.assertNotIn("NPT_I", out)                 # NPT_I 不能留在输入里
        barostat = barostat_of(out)
        self.assertIsNotNone(barostat)
        self.assertEqual(barostat.get("VIRIAL"), "X")
        # 换挡必须有明确的一行说明
        self.assertIn("NPT_F", stdout)
        self.assertIn("已切换为 NPT_F", stdout)
        self.assertIn("仅 NPT_F 支持", stdout)

    def test_xy_and_yz_are_accepted(self):
        for virial in ("XY", "YZ"):
            with self.subTest(virial=virial):
                out = rebuild(ensemble="NPT_F", barostat_virial=virial)

                self.assertIn("ENSEMBLE NPT_F", out)
                self.assertEqual(barostat_of(out).get("VIRIAL"), virial)

    def test_lowercase_value_is_normalised(self):
        out = rebuild(ensemble="NPT", barostat_virial="xy")

        self.assertIn("ENSEMBLE NPT_F", out)
        self.assertEqual(barostat_of(out).get("VIRIAL"), "XY")

    def test_npe_f_with_virial_is_also_forced_to_npt_f(self):
        with captured() as buf:
            out = rebuild(ensemble="NPE_F", barostat_virial="XY")

        self.assertIn("ENSEMBLE NPT_F", out)
        self.assertEqual(barostat_of(out).get("VIRIAL"), "XY")
        # NPE_F 无控温，换到 NPT_F 后 CP2K 需要控温段
        self.assertIn("&THERMOSTAT", out)
        self.assertIn("已切换为 NPT_F", buf.getvalue())

    def test_already_npt_f_keeps_single_ensemble_without_switch_note(self):
        with captured() as buf:
            out = rebuild(ensemble="NPT_F", barostat_virial="Z")

        self.assertEqual(out.count("ENSEMBLE"), 1)
        self.assertIn("ENSEMBLE NPT_F", out)
        self.assertEqual(barostat_of(out).get("VIRIAL"), "Z")
        self.assertNotIn("已切换为 NPT_F", buf.getvalue())   # 本来就在 NPT_F，没有"切换"


class NonConstantPressureVirialTests(unittest.TestCase):
    def test_nvt_with_virial_warns_and_ignores_it(self):
        with captured() as buf:
            out = rebuild(ensemble="NVT", barostat_virial="X")
        stdout = buf.getvalue()

        self.assertIn("ENSEMBLE NVT", out)
        self.assertNotIn("VIRIAL", out)
        self.assertNotIn("&BAROSTAT", out)
        self.assertIn("警告", stdout)
        self.assertIn("已忽略 VIRIAL X", stdout)

    def test_nve_with_virial_warns_and_keeps_ensemble(self):
        with captured() as buf:
            out = rebuild(ensemble="NVE", barostat_virial="YZ")

        self.assertIn("ENSEMBLE NVE", out)
        self.assertNotIn("VIRIAL", out)
        self.assertIn("警告", buf.getvalue())


class InvalidVirialTests(unittest.TestCase):
    def test_invalid_value_raises_naming_legal_values(self):
        for bad in ("A", "XX", "XYZW", "XYZQ", "11", "x y"):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError) as ctx:
                    rebuild(ensemble="NPT", barostat_virial=bad)

                message = str(ctx.exception)
                self.assertIn("合法取值", message)
                for legal in BAROSTAT_VIRIAL_LEGAL:
                    self.assertIn(legal, message)

    def test_blank_string_is_invalid_not_default(self):
        """显式传空白属于非法输入，不能静默当默认值（默认值是 "XYZ" 或 None）。"""
        with self.assertRaises(ValueError):
            rebuild(ensemble="NPT", barostat_virial="   ")


class BarostatKeywordTests(unittest.TestCase):
    def test_barostat_has_no_type_and_keeps_pressure_and_timecon(self):
        for virial in ("XYZ", "X", "XY"):
            with self.subTest(virial=virial):
                out = rebuild(ensemble="NPT", barostat_virial=virial)
                barostat = barostat_of(out)

                self.assertIsNone(barostat.get("TYPE"))          # 手册：&BAROSTAT 没有 TYPE
                self.assertRegex(out, r"PRESSURE \[bar\] 1\.0")
                self.assertEqual(barostat.get("TIMECON"), "100.0")

    def test_virial_only_lives_inside_md_barostat(self):
        """回归护栏：VIRIAL 只能出现在 &MOTION/&MD/&BAROSTAT 里，不污染其它段。"""
        doc = cp2kinp.parse(rebuild(ensemble="NPT", barostat_virial="X"))

        self.assertIsNotNone(doc.find("MOTION/MD/BAROSTAT").line_of("VIRIAL"))
        self.assertIsNone(doc.find("MOTION/MD").line_of("VIRIAL"))
        self.assertIsNone(doc.require("MOTION").line_of("VIRIAL"))


# --------------------------------------------------------------------------
# 交互路径：run_aimd_single_workflow
# --------------------------------------------------------------------------
FRAME = [("Fe", 0.0, 0.0, 0.0)]


def _prepare_workflow_fixture():
    write("geo_opt.inp", BASE)
    write("cp2k_slurm.sh", SLURM_TEMPLATE)
    write_cp2k_trajectory("cp2k", cells=[(1, 0.0, (5.0, 0, 0, 0, 5.0, 0, 0, 0, 5.0))],
                          frames=[FRAME])


#: 提问顺序：删原子 y/n(=n) → 净电荷 CHARGE(回车) → 自旋多重度 MULTIPLICITY(回车)
#:            → SCF 策略(1) → STEPS → TIMESTEP → TEMPERATURE → ENSEMBLE
#:            → VIRIAL（仅定压系综）→ 初速度沿用 y/n → SEED → 打印/重启/备份/CSVR/
#:            PRESSURE/BAROSTAT TIMECON/EPS_SCF → 受力 y/n → Slurm 墙钟
AIMD_NPT_ANSWERS = ["n", "", "", "1", "", "", "", "NPT", "X"] + [""] * 11
AIMD_NPT_LOCKED_ANSWERS = ["n", "", "", "1", "", "", "", "NPT"] + [""] * 11
AIMD_NVT_ANSWERS = ["n", "", "", "1", "", "", "", "NVT"] + [""] * 11


class InteractiveVirialTests(unittest.TestCase):
    def test_interactive_answer_writes_virial_and_switches_to_npt_f(self):
        with workdir("aimd-npt-interactive"):
            _prepare_workflow_fixture()

            with patched_inputs(AIMD_NPT_ANSWERS):
                _, output = run_silently(aimd_single.run_aimd_single_workflow, "md",
                                         dry_run=True)

            aimd_inp = read(os.path.join("md", "aimd.inp"))
            self.assertIn("ENSEMBLE NPT_F", aimd_inp)
            self.assertNotIn("NPT_I", aimd_inp)
            self.assertEqual(barostat_of(aimd_inp).get("VIRIAL"), "X")
            self.assertIn("已接受 VIRIAL X", output)          # 回显接受的取值
            self.assertIn("已切换为 NPT_F", output)           # 换挡说明

            with open(os.path.join("md", "aimd.job.json"), encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual(payload["md"]["barostat_virial"], "X")

    def test_caller_value_skips_the_prompt(self):
        """答案表长度按"不提问"配平：若仍去提问，patched_inputs 会因超用而报错。"""
        with workdir("aimd-npt-locked"):
            _prepare_workflow_fixture()

            with patched_inputs(AIMD_NPT_LOCKED_ANSWERS):
                _, output = run_silently(aimd_single.run_aimd_single_workflow, "md",
                                         dry_run=True, barostat_virial="YZ")

            aimd_inp = read(os.path.join("md", "aimd.inp"))
            self.assertIn("ENSEMBLE NPT_F", aimd_inp)
            self.assertEqual(barostat_of(aimd_inp).get("VIRIAL"), "YZ")
            self.assertIn("调用方已锁定 barostat_virial=YZ", output)
            self.assertNotIn("已接受 VIRIAL", output)

    def test_bad_interactive_answer_is_reasked(self):
        with workdir("aimd-npt-reask"):
            _prepare_workflow_fixture()

            # 净电荷 / 自旋多重度回车，VIRIAL 先给非法值再给 XY
            answers = ["n", "", "", "1", "", "", "", "NPT", "Q", "XY"] + [""] * 11
            with patched_inputs(answers):
                _, output = run_silently(aimd_single.run_aimd_single_workflow, "md",
                                         dry_run=True)

            aimd_inp = read(os.path.join("md", "aimd.inp"))
            self.assertEqual(barostat_of(aimd_inp).get("VIRIAL"), "XY")
            self.assertIn("合法取值", output)                 # 非法输入被拒绝并列出合法取值
            self.assertIn("已接受 VIRIAL XY", output)

    def test_non_constant_pressure_ensemble_is_not_asked_and_writes_nothing(self):
        with workdir("aimd-nvt-interactive"):
            _prepare_workflow_fixture()

            with patched_inputs(AIMD_NVT_ANSWERS):
                _, output = run_silently(aimd_single.run_aimd_single_workflow, "md",
                                         dry_run=True)

            aimd_inp = read(os.path.join("md", "aimd.inp"))
            self.assertIn("ENSEMBLE NVT", aimd_inp)
            self.assertNotIn("VIRIAL", aimd_inp)
            self.assertIn("跳过定向弛豫提问", output)

    def test_invalid_caller_value_is_rejected_before_any_file_is_written(self):
        with workdir("aimd-npt-bad"):
            _prepare_workflow_fixture()

            with self.assertRaises(ValueError), patched_inputs(AIMD_NPT_LOCKED_ANSWERS):
                run_silently(aimd_single.run_aimd_single_workflow, "md",
                             dry_run=True, barostat_virial="Q")

            self.assertFalse(os.path.exists(os.path.join("md", "aimd.inp")))


class SingleJobSubmissionRoutingTests(unittest.TestCase):
    """A1：单任务提交必须走 ui.submit_task（唯一的提交出口）。"""

    def test_submission_goes_through_ui_submit_task(self):
        with workdir("aimd-submit-routing"):
            _prepare_workflow_fixture()

            with patched_inputs(AIMD_NVT_ANSWERS), \
                 mock.patch.object(ui, "submit_task", return_value=None) as submit_task, \
                 mock.patch.object(slurm, "submit") as raw_submit:
                run_silently(aimd_single.run_aimd_single_workflow, "md")

            submit_task.assert_called_once_with("md", dry_run=False, submit=True)
            raw_submit.assert_not_called()

    def test_dry_run_is_forwarded_to_ui_submit_task(self):
        with workdir("aimd-submit-dry"):
            _prepare_workflow_fixture()

            with patched_inputs(AIMD_NVT_ANSWERS), \
                 mock.patch.object(ui, "submit_task", return_value=None) as submit_task, \
                 mock.patch.object(slurm, "submit") as raw_submit:
                run_silently(aimd_single.run_aimd_single_workflow, "md", dry_run=True)

            submit_task.assert_called_once_with("md", dry_run=True, submit=True)
            raw_submit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
