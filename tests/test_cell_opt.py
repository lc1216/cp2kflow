"""cell 工作流回归：势函数名后缀、RUN_TYPE、磁性注入、Multiwfn 陈旧产物守卫。"""

import json
import os
import re
import unittest

from helpers import (
    CELL_OPT_ANSWERS_GTH,
    CELL_OPT_ANSWERS_UZH,
    MULTIWFN_CP2K_TEMPLATE,
    fake_cp2k_data,
    fake_multiwfn,
    multiwfn_cp2k_template,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
    write_multiwfn_output,
    write_poscar,
)

from flows.opt import cell_opt
from flows.common import ChargeSpinError


class _NeedsFakeData(unittest.TestCase):
    """cell 工作流现在会自动探测 CP2K data 目录，测试用假目录替代真安装。"""

    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)


def _write_template(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


def _write_template_with(run_type):
    def writer(cmd, stream, cwd):
        write_multiwfn_output(stream, multiwfn_cp2k_template(run_type))
    return writer


def _write_nothing(cmd, stream, cwd):
    return None


class CellOptTests(_NeedsFakeData):
    def test_potential_and_basis_names_are_not_doubled(self):
        with workdir("cellopt-potential"):
            write_poscar()
            with fake_multiwfn(_write_template), patched_inputs(CELL_OPT_ANSWERS_UZH):
                run_silently(cell_opt.run_cell_opt_workflow)

            out = read("cell_opt.inp")
            self.assertIn("POTENTIAL GTH-PBE-q16", out)
            self.assertIn("POTENTIAL GTH-PBE-q7", out)
            self.assertNotIn("-q16-q16", out)
            self.assertNotIn("-q7-q7", out)
            self.assertIn("BASIS_SET DZVP-MOLOPT-PBE-GTH-q16", out)

    def test_gth_protocol_keeps_basis_and_potential_untouched(self):
        with workdir("cellopt-gth"):
            write_poscar()
            with fake_multiwfn(_write_template), patched_inputs(CELL_OPT_ANSWERS_GTH):
                run_silently(cell_opt.run_cell_opt_workflow)

            out = read("cell_opt.inp")
            self.assertIn("BASIS_SET DZVP-MOLOPT-SR-GTH-q16", out)
            self.assertIn("POTENTIAL GTH-PBE-q16", out)
            # 数据目录由 config 自动探测（测试里是假目录），这里校验协议集选择正确
            basis_line = next(l for l in out.splitlines() if "BASIS_SET_FILE_NAME" in l)
            potential_line = next(l for l in out.splitlines() if "POTENTIAL_FILE_NAME" in l)
            self.assertTrue(basis_line.strip().endswith("BASIS_MOLOPT"), basis_line)
            self.assertTrue(potential_line.strip().endswith("POTENTIAL"), potential_line)
            self.assertNotIn("UZH", basis_line)
            self.assertNotIn("UZH", potential_line)

    def test_run_type_is_forced_to_cell_opt(self):
        with workdir("cellopt-runtype"):
            write_poscar()
            # 故意让模板写成 ENERGY，验证 cell 命令会强制改回 CELL_OPT
            with fake_multiwfn(_write_template_with("ENERGY")), patched_inputs(CELL_OPT_ANSWERS_UZH):
                _, output = run_silently(cell_opt.run_cell_opt_workflow)

            out = read("cell_opt.inp")
            self.assertEqual(len(re.findall(r"^\s*RUN_TYPE\s+CELL_OPT\s*$", out, re.M)), 1)
            self.assertNotIn("RUN_TYPE ENERGY", out)
            self.assertIn("任务锁定", output)

    def test_spin_and_hubbard_blocks_are_injected(self):
        with workdir("cellopt-spin"):
            write_poscar()
            with fake_multiwfn(_write_template), patched_inputs(CELL_OPT_ANSWERS_UZH):
                run_silently(cell_opt.run_cell_opt_workflow)

            out = read("cell_opt.inp")
            # Fe 默认 MAG=4 → Σ未成对 = 4 → MULT=5；再按 23 价电子奇偶修正为 6
            self.assertRegex(out, r"MULTIPLICITY\s+6\b")
            self.assertIn("UKS  .TRUE.", out)
            self.assertIn("MAGNETIZATION 4.0", out)
            self.assertIn("&DFT_PLUS_U", out)
            self.assertIn("U_MINUS_J [eV] 3.0", out)
            self.assertIn("STRESS_TENSOR ANALYTICAL", out)
            self.assertIn("&CELL_OPT", out)
            self.assertIn("TRUST_RADIUS 0.1", out)

    def test_stale_generated_input_is_backed_up_before_multiwfn(self):
        with workdir("cellopt-stale"):
            write_poscar()
            write("cell_opt.inp", "# STALE CONTENT\n")
            with fake_multiwfn(_write_template), patched_inputs(CELL_OPT_ANSWERS_UZH):
                run_silently(cell_opt.run_cell_opt_workflow)

            self.assertTrue(os.path.exists("cell_opt.inp.bak"), "旧产物应先被归档")
            self.assertIn("STALE CONTENT", read("cell_opt.inp.bak"))
            self.assertNotIn("STALE CONTENT", read("cell_opt.inp"))

    def test_failure_when_multiwfn_writes_nothing(self):
        with workdir("cellopt-no-output"):
            write_poscar()
            write("cell_opt.inp", "# STALE CONTENT\n")
            with fake_multiwfn(_write_nothing), patched_inputs(CELL_OPT_ANSWERS_UZH):
                with self.assertRaises(SystemExit) as ctx:
                    run_silently(cell_opt.run_cell_opt_workflow)

            self.assertEqual(ctx.exception.code, 1)
            # 绝不能拿陈旧文件继续做文本手术
            self.assertFalse(os.path.exists("cell_opt.inp"))


class CellOptChargeSpinTests(_NeedsFakeData):
    """Phase 2：cell 的 CHARGE/MULTIPLICITY/UKS 必须由统一裁决函数产出。"""

    def test_spin_override_skips_prompt_and_locks_uks(self):
        with workdir("cellopt-spin-flag"):
            write_poscar(symbols=("Fe", "Cl", "Cl"), positions=((0, 0, 0), (1, 0, 0), (0, 1, 0)))
            # spin=True（提问处已点名）后不再询问自旋；净电荷/自旋多重度仍在提问，
            # 答案序列相应含这两项（都回车 = 继承母版 0 / 由 MAG 推导）
            with fake_multiwfn(_write_template), \
                 patched_inputs(["1", "", "", "y", "", "", "", "", "1", "1", ""]):
                run_silently(cell_opt.run_cell_opt_workflow, spin=True)

            out = read("cell_opt.inp")
            self.assertIn("UKS  .TRUE.", out)
            self.assertRegex(out, r"CHARGE\s+0\b")

    def test_no_spin_with_odd_electron_count_is_refused(self):
        with workdir("cellopt-odd-rks"):
            write_poscar()  # Fe + Cl → 23 个价电子（奇数）
            # spin=False → 不问 UKS、也不问 MAG/U；净电荷 / 自旋多重度仍问（都回车）
            with fake_multiwfn(_write_template), \
                 patched_inputs(["1", "", "", "", "", "", "", "1", "1", ""]):
                with self.assertRaises(ChargeSpinError) as ctx:
                    run_silently(cell_opt.run_cell_opt_workflow, spin=False)

            message = str(ctx.exception)
            self.assertIn("净电荷 CHARGE", message)
            self.assertIn("自旋极化 UKS", message)

    def test_no_spin_with_even_electron_count_is_closed_shell(self):
        with workdir("cellopt-even-rks"):
            write_poscar(symbols=("Fe", "Cl", "Cl"), positions=((0, 0, 0), (1, 0, 0), (0, 1, 0)))
            with fake_multiwfn(_write_template), \
                 patched_inputs(["1", "", "", "", "", "", "", "1", "1", ""]):
                run_silently(cell_opt.run_cell_opt_workflow, spin=False)

            out = read("cell_opt.inp")
            self.assertIn("UKS  .FALSE.", out)
            self.assertRegex(out, r"MULTIPLICITY\s+1\b")
            self.assertRegex(out, r"CHARGE\s+0\b")

    def test_explicit_charge_resolves_odd_electron_without_spin(self):
        with workdir("cellopt-charge-flag"):
            write_poscar()
            # charge=1 由调用方点名 → 不再问 CHARGE，只问自旋多重度（回车 = 由 MAG 推导）
            with fake_multiwfn(_write_template), \
                 patched_inputs(["1", "", "", "", "", "", "1", "1", ""]):
                run_silently(cell_opt.run_cell_opt_workflow, spin=False, charge=1)

            out = read("cell_opt.inp")
            self.assertIn("UKS  .FALSE.", out)
            self.assertRegex(out, r"MULTIPLICITY\s+1\b")
            self.assertRegex(out, r"CHARGE\s+1\b")

    def test_explicit_mult_is_honoured_when_parity_allows(self):
        with workdir("cellopt-mult-flag"):
            write_poscar()
            # 只给 mult，自旋仍走交互提问，故需要完整答案序列
            with fake_multiwfn(_write_template), patched_inputs(CELL_OPT_ANSWERS_UZH):
                run_silently(cell_opt.run_cell_opt_workflow, mult=8)

            out = read("cell_opt.inp")
            self.assertRegex(out, r"MULTIPLICITY\s+8\b")
            self.assertIn("UKS  .TRUE.", out)

    def test_job_params_json_is_written(self):
        with workdir("cellopt-jobjson"):
            write_poscar()
            with fake_multiwfn(_write_template), patched_inputs(CELL_OPT_ANSWERS_UZH):
                run_silently(cell_opt.run_cell_opt_workflow)

            with open("cell_opt.job.json", encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual(payload["workflow"], "cell")
            self.assertEqual(payload["charge_spin"]["multiplicity"], 6)
            self.assertTrue(payload["charge_spin"]["uks"])


if __name__ == "__main__":
    unittest.main()
