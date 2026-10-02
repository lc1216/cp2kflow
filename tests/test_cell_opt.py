"""cell 工作流回归：势函数名后缀、RUN_TYPE、磁性注入、Multiwfn 陈旧产物守卫。"""

import os
import re
import unittest

from helpers import (
    CELL_OPT_ANSWERS_GTH,
    CELL_OPT_ANSWERS_UZH,
    MULTIWFN_CP2K_TEMPLATE,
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

from opt import cell_opt


def _write_template(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


def _write_template_with(run_type):
    def writer(cmd, stream, cwd):
        write_multiwfn_output(stream, multiwfn_cp2k_template(run_type))
    return writer


def _write_nothing(cmd, stream, cwd):
    return None


class CellOptTests(unittest.TestCase):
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
            self.assertIn("BASIS_SET_FILE_NAME  /home/user/conda3/cp2k-2025.1/data/BASIS_MOLOPT", out)
            self.assertIn("POTENTIAL_FILE_NAME  /home/user/conda3/cp2k-2025.1/data/POTENTIAL", out)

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


if __name__ == "__main__":
    unittest.main()
