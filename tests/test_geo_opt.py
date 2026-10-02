"""geo 工作流回归：不得覆盖原始 POSCAR；母版缝合结果正确。"""

import os
import unittest

from helpers import (
    MULTIWFN_CP2K_TEMPLATE,
    fake_multiwfn,
    read,
    run_silently,
    workdir,
    write,
    write_cp2k_trajectory,
    write_multiwfn_output,
    write_poscar,
)

from flows.opt import geo_opt

#: 只有几何信息的最小 Multiwfn 产物：既有的 &CELL / &COORD 才是被缝合的对象
MULTIWFN_GEOMETRY_TEMPLATE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE ENERGY
&END GLOBAL
&FORCE_EVAL
  &SUBSYS
    &CELL
      A 6.00000000 0.00000000 0.00000000
      B 0.00000000 6.00000000 0.00000000
      C 0.00000000 0.00000000 6.00000000
    &END CELL
    &COORD
      Fe       0.25000000       0.25000000       0.25000000
      Cl       0.75000000       0.75000000       0.75000000
    &END COORD
  &END SUBSYS
&END FORCE_EVAL
"""


class GeoOptTests(unittest.TestCase):
    def _prepare(self):
        write_poscar()  # 原始输入结构（cell = 5.0）
        write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
        # cell_opt 轨迹：末帧晶胞 5.5，坐标刻意与原始 POSCAR 不同
        write_cp2k_trajectory(
            "cell_opt",
            cells=[(1, 0.0, (5.0, 0, 0, 0, 5.0, 0, 0, 0, 5.0)),
                   (2, 10.0, (5.5, 0, 0, 0, 5.5, 0, 0, 0, 5.5))],
            frames=[[("Fe", 0.0, 0.0, 0.0), ("Cl", 1.0, 0.0, 0.0)],
                    [("Fe", 0.05, 0.05, 0.05), ("Cl", 4.9, 4.9, 4.9)]],
        )

    def test_original_poscar_is_not_overwritten(self):
        with workdir("geo-poscar"):
            self._prepare()
            poscar_before = read("POSCAR")

            def writer(cmd, stream, cwd):
                write_multiwfn_output(stream, MULTIWFN_GEOMETRY_TEMPLATE)

            with fake_multiwfn(writer) as calls:
                run_silently(geo_opt.run_geo_opt_workflow)

            self.assertEqual(read("POSCAR"), poscar_before, "原始 POSCAR 不得被覆盖")
            self.assertTrue(os.path.exists("POSCAR.relaxed"), "松弛结构应另存为 POSCAR.relaxed")

            structure_file = calls[0][1].splitlines()[0]
            self.assertTrue(structure_file.endswith("POSCAR.relaxed"),
                            "送入 Multiwfn 的应是 POSCAR.relaxed，实际为 " + structure_file)

    def test_geo_opt_input_is_stitched_from_template(self):
        with workdir("geo-stitch"):
            self._prepare()

            def writer(cmd, stream, cwd):
                write_multiwfn_output(stream, MULTIWFN_GEOMETRY_TEMPLATE)

            with fake_multiwfn(writer):
                run_silently(geo_opt.run_geo_opt_workflow)

            out = read("geo_opt.inp")
            self.assertIn("RUN_TYPE GEO_OPT", out)
            self.assertNotIn("RUN_TYPE CELL_OPT", out)
            self.assertIn("&GEO_OPT", out)
            self.assertNotIn("&CELL_OPT", out)
            self.assertNotIn("STRESS_TENSOR", out)
            # 缝合进来的几何信息来自 Multiwfn 产物
            self.assertIn("A 6.00000000 0.00000000 0.00000000", out)
            self.assertIn("0.25000000", out)
            # &KIND 等其余物理参数原样保留
            self.assertIn("&KIND Fe", out)
            self.assertIn("POTENTIAL GTH-PBE-q16", out)
            self.assertFalse(os.path.exists("tmp_multiwfn.inp"), "临时元文件应被清理")


    def test_job_params_json_is_written(self):
        with workdir("geo-jobjson"):
            self._prepare()

            def writer(cmd, stream, cwd):
                write_multiwfn_output(stream, MULTIWFN_GEOMETRY_TEMPLATE)

            with fake_multiwfn(writer):
                run_silently(geo_opt.run_geo_opt_workflow)

            import json
            with open("geo_opt.job.json", encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual(payload["workflow"], "geo")
            self.assertEqual(payload["structure_source"], "cell_opt 轨迹末帧")
            self.assertEqual(payload["n_atoms"], 2)
            self.assertEqual(payload["inherited_charge_spin"]["multiplicity"], 1)


if __name__ == "__main__":
    unittest.main()
