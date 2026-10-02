"""dos 工作流回归：结构底相选择必须优先取松弛后的晶胞。

P0-4 之后 geo 不再覆盖 POSCAR，如果这里不显式优先 POSCAR.relaxed，
DOS 会在未松弛的原始晶胞上计算（静默算错）。
"""

import os
import unittest

from ase.io import read as ase_read

from helpers import (
    MULTIWFN_CP2K_TEMPLATE,
    SLURM_TEMPLATE,
    fake_cp2k_data,
    fake_multiwfn,
    read,
    run_silently,
    workdir,
    write,
    write_multiwfn_output,
    write_poscar,
)

import esc


def _writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


class DosStructureSelectionTests(unittest.TestCase):
    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def _base_fixture(self):
        write("cp2k_slurm.sh", SLURM_TEMPLATE)
        write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)

    def test_relaxed_poscar_is_preferred_over_original(self):
        with workdir("dos-relaxed"):
            self._base_fixture()
            write_poscar("POSCAR", cell=5.0)            # 用户原始输入
            write_poscar("POSCAR.relaxed", cell=6.0)    # geo 产出的松弛结构
            before = read("POSCAR")

            with fake_multiwfn(_writer):
                _, output = run_silently(esc.run_pdos_workflow)

            self.assertIn("POSCAR.relaxed", output)
            atoms = ase_read("dos/POSCAR")
            self.assertAlmostEqual(atoms.cell.array[0][0], 6.0, places=6)
            self.assertEqual(read("POSCAR"), before, "原始 POSCAR 不得被改动")

    def test_contcar_still_wins(self):
        with workdir("dos-contcar"):
            self._base_fixture()
            write_poscar("POSCAR", cell=5.0)
            write_poscar("POSCAR.relaxed", cell=6.0)
            write_poscar("CONTCAR", cell=7.0)

            with fake_multiwfn(_writer):
                run_silently(esc.run_pdos_workflow)

            atoms = ase_read("dos/POSCAR")
            self.assertAlmostEqual(atoms.cell.array[0][0], 7.0, places=6)

    def test_missing_structure_is_reported(self):
        with workdir("dos-missing"):
            self._base_fixture()
            with self.assertRaises(SystemExit) as ctx:
                run_silently(esc.run_pdos_workflow)

            self.assertEqual(ctx.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
