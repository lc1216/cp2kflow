"""dos（GW-DOS）面板回归。

关键事实（CP2K 手册核对，勿凭印象改）：
- `&RI_RPA` 与 `&GW` 都是**段行 lone keyword** 式开关（SECTION_PARAMETERS，默认 F）：
  写成裸段 `&RI_RPA` / `&GW` 等于**没启用** —— 必须是 `&RI_RPA .TRUE.` / `&GW .TRUE.`。
  这是本文件最要紧的护栏。
- `SELF_CONSISTENCY` 合法值只有 G0W0 / evGW0 / evGW（默认 G0W0；没有 scGW/scGW0）。
- `QUADRATURE_POINTS` 属于 `&RI_RPA`；`CORR_MOS_OCC`/`CORR_MOS_VIRT`/`EV_GW_ITER` 属于 `&GW`；
  `CUTOFF`/`EPS_FILTER` 属于 `&WF_CORRELATION/&INTEGRALS/&WFC_GPW`，**不在 &GW 下**。
"""

import re
import unittest

from helpers import (
    MULTIWFN_CP2K_TEMPLATE,
    fake_cp2k_data,
    fake_multiwfn,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
    write_multiwfn_output,
    write_poscar,
)

from core import cp2kinp
from flows import esc

#: 面板：自洽层级选 2(evGW0) + 其余五项默认；高级选项答 n
PANEL_ANSWERS_DEFAULT = ["2", "", "", "", "", "", "n"]
#: 高级选项答 y 后依次是 EV_GW_ITER / ADDED_MOS / WFC_GPW CUTOFF / REL_CUTOFF / EPS_FILTER
PANEL_ANSWERS_ADVANCED = ["1", "", "20", "30", "", "", "y", "10", "", "400", "20", "1.0E-8"]


def _writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


class PanelCollectionTests(unittest.TestCase):
    def test_settings_override_defaults(self):
        merged = esc.collect_gw_settings({"self_consistency": "G0W0", "pdos_nlumo": "50"})

        self.assertEqual(merged["self_consistency"], "G0W0")
        self.assertEqual(merged["pdos_nlumo"], "50")
        self.assertEqual(merged["quadrature_points"], esc.GW_DEFAULTS["quadrature_points"])

    def test_none_values_do_not_wipe_defaults(self):
        merged = esc.collect_gw_settings({"wfc_gpw_cutoff": None, "self_consistency": "evGW"})

        self.assertEqual(merged["self_consistency"], "evGW")
        self.assertNotIn("wfc_gpw_cutoff", merged)

    def test_interactive_enum_mapping(self):
        for answer, expected in (("1", "G0W0"), ("2", "EVGW0"), ("3", "EVGW"), ("", esc.GW_DEFAULTS["self_consistency"])):
            with self.subTest(answer=answer):
                with patched_inputs([answer] + [""] * 5 + ["n"]):
                    merged = esc.collect_gw_settings()

                self.assertEqual(merged["self_consistency"], expected)

    def test_advanced_answers_are_collected(self):
        with patched_inputs(PANEL_ANSWERS_ADVANCED):
            merged = esc.collect_gw_settings()

        self.assertEqual(merged["corr_mos_occ"], "20")
        self.assertEqual(merged["corr_mos_virt"], "30")
        self.assertEqual(merged["ev_gw_iter"], "10")
        self.assertEqual(merged["wfc_gpw_cutoff"], "400")
        self.assertEqual(merged["wfc_gpw_rel_cutoff"], "20")
        self.assertEqual(merged["wfc_gpw_eps_filter"], "1.0E-8")
        self.assertNotIn("added_mos", merged)      # 官方输入都不写，留空即不写出

    def test_advanced_skipped_keeps_keys_absent(self):
        with patched_inputs(PANEL_ANSWERS_DEFAULT):
            merged = esc.collect_gw_settings()

        self.assertNotIn("ev_gw_iter", merged)
        self.assertNotIn("wfc_gpw_cutoff", merged)


class GeneratedGwBlockTests(unittest.TestCase):
    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def _run(self, settings):
        write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
        write_poscar("POSCAR", cell=5.0)
        with fake_multiwfn(_writer):
            run_silently(esc.run_pdos_workflow, gw_settings=settings)
        return read("dos/dos.inp")

    def test_sections_are_explicitly_activated(self):
        with workdir("gw-activated"):
            text = self._run({})
            doc = cp2kinp.parse(text)

            # 裸段即"未启用"：必须带 .TRUE.
            self.assertIn("&RI_RPA .TRUE.", text)
            self.assertIn("&GW .TRUE.", text)
            self.assertNotRegex(text, r"^\s*&RI_RPA\s*$", )
            self.assertEqual(doc.require("FORCE_EVAL/DFT/XC/WF_CORRELATION/RI_RPA").arg.upper(), ".TRUE.")
            self.assertEqual(doc.require("FORCE_EVAL/DFT/XC/WF_CORRELATION/RI_RPA/GW").arg.upper(), ".TRUE.")

    def test_defaults_and_overrides_land_in_the_right_sections(self):
        with workdir("gw-knobs"):
            text = self._run({"self_consistency": "G0W0", "quadrature_points": "44",
                              "corr_mos_occ": "12", "corr_mos_virt": "34", "ev_gw_iter": "9",
                              "wfc_gpw_cutoff": "450", "wfc_gpw_eps_filter": "1.0E-8"})
            doc = cp2kinp.parse(text)
            gw = doc.require("FORCE_EVAL/DFT/XC/WF_CORRELATION/RI_RPA/GW")
            ri_rpa = doc.require("FORCE_EVAL/DFT/XC/WF_CORRELATION/RI_RPA")

            self.assertEqual(gw.get("SELF_CONSISTENCY"), "G0W0")
            self.assertEqual(gw.get("CORR_MOS_OCC"), "12")
            self.assertEqual(gw.get("CORR_MOS_VIRT"), "34")
            self.assertEqual(gw.get("EV_GW_ITER"), "9")
            self.assertEqual(ri_rpa.get("QUADRATURE_POINTS"), "44")
            # 截断/过滤必须落在 &INTEGRALS/&WFC_GPW，而不是 &GW 下
            wfc_gpw = doc.require("FORCE_EVAL/DFT/XC/WF_CORRELATION/INTEGRALS/WFC_GPW")
            self.assertEqual(wfc_gpw.get("CUTOFF"), "450")
            self.assertEqual(wfc_gpw.get("EPS_FILTER"), "1.0E-8")
            self.assertIsNone(gw.get("CUTOFF"))
            self.assertIsNone(doc.find("FORCE_EVAL/DFT/XC/WF_CORRELATION/RI_RPA/GW/WFC_GPW"))

    def test_wfc_gpw_block_omitted_when_not_requested(self):
        with workdir("gw-no-wfc"):
            text = self._run({})

            self.assertNotIn("&WFC_GPW", text)
            self.assertNotIn("&INTEGRALS", text)

    def test_no_unverified_self_consistency_value(self):
        """scGW / scGW0 等并不存在（手册只有 G0W0/evGW0/evGW），不得被写出。"""
        with workdir("gw-enum"):
            text = self._run({"self_consistency": "EVGW"})

            self.assertIn("SELF_CONSISTENCY EVGW", text)
            self.assertNotIn("SCGW", text.upper().replace("SELF_CONSISTENCY", ""))

    def test_interactive_panel_end_to_end(self):
        with workdir("gw-interactive"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer), patched_inputs(PANEL_ANSWERS_ADVANCED):
                _, output = run_silently(esc.run_pdos_workflow)

            self.assertIn("GW / PDOS 参数面板", output)
            text = read("dos/dos.inp")
            self.assertIn("SELF_CONSISTENCY G0W0", text)
            self.assertIn("CORR_MOS_OCC 20", text)

    def test_exchange_fraction_block_matches_official_inputs(self):
        """官方 19/19 GW 输入都在 &RI_RPA 下写 &HF FRACTION 1.0 + &SCREENING。"""
        with workdir("gw-hf"):
            text = self._run({})
            doc = cp2kinp.parse(text)
            hf = doc.require("FORCE_EVAL/DFT/XC/WF_CORRELATION/RI_RPA/HF")
            screening = doc.require("FORCE_EVAL/DFT/XC/WF_CORRELATION/RI_RPA/HF/SCREENING")

            self.assertEqual(hf.get("FRACTION"), "1.0000000")
            self.assertEqual(screening.get("EPS_SCHWARZ"), "1.0E-6")
            self.assertEqual(screening.get("SCREEN_ON_INITIAL_P"), "FALSE")

    def test_ot_is_not_forced(self):
        """官方 GW 输入都不指定 SCF 算法；强制 &OT 与官方做法不一致。"""
        with workdir("gw-no-ot"):
            text = self._run({})
            scf = cp2kinp.parse(text).require("FORCE_EVAL/DFT/SCF")

            self.assertIsNone(scf.first("OT"))
            self.assertIsNone(scf.first("DIAGONALIZATION"))
            self.assertEqual(scf.get("SCF_GUESS"), "ATOMIC")

    def test_added_mos_only_when_asked(self):
        with workdir("gw-added-mos"):
            self.assertNotIn("ADDED_MOS", self._run({}))
            self.assertIn("ADDED_MOS 64", self._run({"added_mos": "64"}))

    def test_pdos_is_a_direct_child_of_print_for_pre_2026_2(self):
        """≤2026.1：&PRINT/&PDOS 是直接子段（关键词 APPEND/COMPONENTS/NLUMO 已逐条核实）。"""
        with workdir("gw-pdos-form"):
            text = self._run({"pdos_nlumo": "77"})
            doc = cp2kinp.parse(text)
            pdos = doc.require("FORCE_EVAL/DFT/PRINT/PDOS")

            self.assertEqual(pdos.get("NLUMO"), "77")
            self.assertIsNotNone(pdos.get("APPEND"))
            self.assertIsNotNone(pdos.get("COMPONENTS"))
            self.assertIsNone(doc.find("FORCE_EVAL/DFT/PRINT/DOS"))

    def test_ri_aux_prerequisite_is_reported(self):
        """母版 KIND 缺 RI 辅助基组时必须提示（官方 GW 输入每类元素都带 RI_AUX）。"""
        with workdir("gw-ri-aux-missing"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)     # 该模板没有 RI_AUX
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer):
                _, output = run_silently(esc.run_pdos_workflow, gw_settings={})

            self.assertIn("缺少 RI 辅助基组", output)
            self.assertIn("RI_DZVP-GTH", output)

    def test_ri_aux_present_is_silent(self):
        # 给模板里**每一类**元素都补上 RI 辅助基组
        parent = re.sub(r"(\n(\s*)BASIS_SET [^\n]*\n)",
                        lambda m: m.group(1) + f"{m.group(2)}BASIS_SET RI_AUX RI_DZVP-GTH\n",
                        MULTIWFN_CP2K_TEMPLATE)
        with workdir("gw-ri-aux-ok"):
            write("cell_opt.inp", parent)
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer):
                _, output = run_silently(esc.run_pdos_workflow, gw_settings={})

            self.assertNotIn("缺少 RI 辅助基组", output)
            self.assertIn("BASIS_SET RI_AUX RI_DZVP-GTH", read("dos/dos.inp"))

    def test_loose_accuracy_is_flagged(self):
        parent = MULTIWFN_CP2K_TEMPLATE.replace("EPS_SCF 1.0E-6", "EPS_SCF 1.0E-4")
        with workdir("gw-loose-eps"):
            write("cell_opt.inp", parent)
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer):
                _, output = run_silently(esc.run_pdos_workflow, gw_settings={})

            self.assertIn("[GW 精度]", output)

    def test_version_hint_warns_for_2026_2_layout(self):
        with workdir("gw-version"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_poscar("POSCAR", cell=5.0)
            write("cp2k_slurm.sh", "export CP2K_BIN=$HOME/cp2k-2026.2/exe/local/cp2k.psmp\n")
            with fake_multiwfn(_writer):
                _, output = run_silently(esc.run_pdos_workflow, gw_settings={})

            self.assertIn("PDOS 已迁到", output)

    def test_version_hint_silent_for_2026_1(self):
        with workdir("gw-version-ok"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_poscar("POSCAR", cell=5.0)
            write("cp2k_slurm.sh", "export CP2K_BIN=$HOME/cp2k-2026.1/exe/local/cp2k.psmp\n")
            with fake_multiwfn(_writer):
                _, output = run_silently(esc.run_pdos_workflow, gw_settings={})

            self.assertNotIn("PDOS 已迁到", output)


if __name__ == "__main__":
    unittest.main()
