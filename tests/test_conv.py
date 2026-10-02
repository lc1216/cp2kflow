"""conv 模块回归：缺 neb.inp 时给出明确提示而不是 IndexError。"""

import unittest

from helpers import captured, workdir, write

from flows import conv

_REPLICA_XYZ = "     2\n i =        1, time =        0.000\n Fe  0.0 0.0 0.0\n Cl  1.0 0.0 0.0\n"


class NebTrajGuardTests(unittest.TestCase):
    def test_missing_inp_is_reported_not_crashed(self):
        with workdir("conv-noinp"):
            write("cp2k-pos-Replica_nr_1-1.xyz", _REPLICA_XYZ)

            with captured() as buf:
                with self.assertRaises(SystemExit) as ctx:
                    conv.run_neb_traj_workflow("-1")

            self.assertEqual(ctx.exception.code, 1)
            self.assertIn(".inp", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
