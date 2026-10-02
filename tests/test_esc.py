"""dos 工作流回归：结构底相选择必须优先取松弛后的晶胞。

P0-4 之后 geo 不再覆盖 POSCAR，如果这里不显式优先 POSCAR.relaxed，
DOS 会在未松弛的原始晶胞上计算（静默算错）。
"""

import functools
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

from flows import esc

#: 本文件只关心结构底相选择与产物拼接，GW 参数走非交互默认值（面板本身见 test_esc_gw.py）
RUN_DOS = functools.partial(esc.run_pdos_workflow, gw_settings={})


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
                _, output = run_silently(RUN_DOS)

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
                run_silently(RUN_DOS)

            atoms = ase_read("dos/POSCAR")
            self.assertAlmostEqual(atoms.cell.array[0][0], 7.0, places=6)

    def test_missing_structure_is_reported(self):
        with workdir("dos-missing"):
            self._base_fixture()
            with self.assertRaises(SystemExit) as ctx:
                run_silently(RUN_DOS)

            self.assertEqual(ctx.exception.code, 1)

    def test_generated_dos_inp_inherits_and_stitches(self):
        """dos.inp 必须：几何来自 Multiwfn 产物、磁性与 U 从母版结构化继承、GW/PDOS 骨架齐全。"""
        parent = MULTIWFN_CP2K_TEMPLATE.replace(
            "      POTENTIAL GTH-PBE-q16\n",
            "      POTENTIAL GTH-PBE-q16\n      MAGNETIZATION 4.0\n"
            "      &DFT_PLUS_U\n        L 2\n        U_MINUS_J [eV] 3.0\n      &END DFT_PLUS_U\n",
        )
        with workdir("dos-content"):
            self._base_fixture()
            write("cell_opt.inp", parent)
            write_poscar("POSCAR", cell=6.0)

            with fake_multiwfn(_writer):
                run_silently(RUN_DOS)

            text = read("dos/dos.inp")
            # 骨架
            self.assertIn("RUN_TYPE ENERGY", text)
            self.assertIn("&WF_CORRELATION", text)
            self.assertIn("SELF_CONSISTENCY EVGW0", text)
            self.assertIn("&PDOS", text)
            self.assertNotIn("&MOTION", text)          # 单点任务不该带运动段
            # 几何来自 Multiwfn 产物
            self.assertIn("A 5.00000000 0.00000000 0.00000000", text)
            self.assertIn("Fe       0.00000000", text)
            # 磁性账本结构化继承（含嵌套的 &DFT_PLUS_U）
            self.assertIn("&KIND Fe", text)
            self.assertIn("MAGNETIZATION 4.0", text)
            self.assertIn("&DFT_PLUS_U", text)
            self.assertIn("U_MINUS_J [eV] 3.0", text)
            # 生成的 dos.inp 自身可以被结构化解析（段闭合完整）
            from core import cp2kinp
            cp2kinp.parse(text)


if __name__ == "__main__":
    unittest.main()
