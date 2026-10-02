"""convert 模块回归：不得覆盖 CP2K 原生轨迹，输出改名并自动备份。"""

import glob
import os
import unittest

from helpers import patched_inputs, read, run_silently, workdir, write, write_pdb

from flows import convert

FRAMES = [
    [("Fe", 0.0, 0.0, 0.0), ("Cl", 1.0, 0.0, 0.0)],
    [("Fe", 0.1, 0.1, 0.1), ("Cl", 4.9, 4.9, 4.9)],
]


class PdbConvertTests(unittest.TestCase):
    def test_native_xyz_trajectory_is_preserved(self):
        with workdir("convert-native"):
            write_pdb("cell_opt-pos-1", FRAMES)
            write("cell_opt-pos-1.xyz", "NATIVE-XYZ-CONTENT\n")

            with patched_inputs(["1"]):
                run_silently(convert.run_pdb_to_cell_xyz_workflow)

            self.assertEqual(read("cell_opt-pos-1.xyz"), "NATIVE-XYZ-CONTENT\n",
                             "原生 CP2K 位置轨迹不得被覆盖")
            out_xyz = "cell_opt-pos-1-from-pdb.xyz"
            out_cell = "cell_opt-pos-1-from-pdb.cell"
            self.assertTrue(os.path.exists(out_xyz))
            self.assertTrue(os.path.exists(out_cell))
            text = read(out_xyz)
            self.assertEqual(text.count(" i ="), 2, "应导出两帧")

    def test_existing_target_is_backed_up(self):
        with workdir("convert-backup"):
            write_pdb("cell_opt-pos-1", FRAMES)
            write("cell_opt-pos-1-from-pdb.xyz", "OLD-TARGET\n")

            with patched_inputs(["1"]):
                run_silently(convert.run_pdb_to_cell_xyz_workflow)

            backups = glob.glob("cell_opt-pos-1-from-pdb.xyz.*.bak")
            self.assertTrue(backups, "已存在的输出应先备份")
            self.assertEqual(read(backups[0]), "OLD-TARGET\n")

    def test_contcar_is_not_overwritten(self):
        with workdir("convert-contcar"):
            write_pdb("cell_opt-pos-1", FRAMES)
            write("CONTCAR", "EXISTING-CONTCAR\n")

            with patched_inputs(["1"]):
                run_silently(convert.run_pdb_to_contcar_workflow)

            self.assertEqual(read("CONTCAR"), "EXISTING-CONTCAR\n", "既有 CONTCAR 不得被覆盖")
            self.assertTrue(os.path.exists("CONTCAR.from-pdb"))
            from ase.io import read as ase_read
            atoms = ase_read("CONTCAR.from-pdb")
            self.assertEqual(len(atoms), 2)


if __name__ == "__main__":
    unittest.main()
