"""neb 工作流端到端回归：端点缺陷态的电荷/自旋 + 能带输入缝合。

覆盖两件事：
  1. Phase 2：删掉一个 Fe 后，端点 geo_opt.inp 的多重度必须由剩余磁矩推导（5），
     而不是被压成 1/2。
  2. neb 的整条流水线（端点建档 -> 插值 -> Multiwfn 缝合 -> 提交）在桩环境下可跑通。
"""

import json
import os
import unittest
from unittest import mock

import numpy as np
from ase import Atoms
from ase.io import write as ase_write

from helpers import (
    MULTIWFN_NEB_TEMPLATE,
    SLURM_TEMPLATE,
    fake_multiwfn,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
    write_multiwfn_output,
)

from neb import neb

GEO_OPT_TEMPLATE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE GEO_OPT
&END GLOBAL
&FORCE_EVAL
  METHOD Quickstep
  &DFT
    BASIS_SET_FILE_NAME  /data/BASIS_MOLOPT_UZH
    POTENTIAL_FILE_NAME  /data/POTENTIAL_UZH
    CHARGE 0
    MULTIPLICITY 9
    UKS .TRUE.
    &SCF
      EPS_SCF 1.0E-5
      MAX_SCF 100
      &OT ON
      &END OT
    &END SCF
  &END DFT
  &SUBSYS
    &CELL
      A 6.00000000 0.00000000 0.00000000
      B 0.00000000 6.00000000 0.00000000
      C 0.00000000 0.00000000 6.00000000
    &END CELL
    &COORD
      Fe       0.00000000       0.00000000       0.00000000
      Fe       1.00000000       0.00000000       0.00000000
      Cl       2.00000000       0.00000000       0.00000000
      Cl       3.00000000       0.00000000       0.00000000
      Cl       4.00000000       0.00000000       0.00000000
      Cl       5.00000000       0.00000000       0.00000000
    &END COORD
    &KIND Fe
      BASIS_SET DZVP-MOLOPT-PBE-GTH-q16
      POTENTIAL GTH-PBE-q16
      MAGNETIZATION 4.0
      &DFT_PLUS_U
        L 2
        U_MINUS_J [eV] 3.0
      &END DFT_PLUS_U
    &END KIND
    &KIND Cl
      BASIS_SET DZVP-MOLOPT-PBE-GTH-q7
      POTENTIAL GTH-PBE-q7
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
&MOTION
  &GEO_OPT
    MAX_ITER 200
  &END GEO_OPT
&END MOTION
"""

IS_XYZ = """     5
 i =        1, time =        0.000, E =      -10.0
 Fe       0.00000000       0.00000000       0.00000000
 Cl       2.00000000       0.00000000       0.00000000
 Cl       3.00000000       0.00000000       0.00000000
 Cl       4.00000000       0.00000000       0.00000000
 Cl       5.00000000       0.00000000       0.00000000
"""

FS_XYZ = """     5
 i =        1, time =        0.000, E =      -10.0
 Fe       1.00000000       0.00000000       0.00000000
 Cl       2.00000000       0.00000000       0.00000000
 Cl       3.00000000       0.00000000       0.00000000
 Cl       4.00000000       0.00000000       0.00000000
 Cl       5.00000000       0.00000000       0.00000000
"""

#: target_elem / idx_start / idx_target / spin / n_replicas / nsteps_it / k_spring
#: / interp / opt_type / conv / walltime
NEB_ANSWERS = ["Fe", "1", "2", "", "3", "", "", "", "", "", ""]


class NebWorkflowTests(unittest.TestCase):
    def _prepare(self):
        write("geo_opt.inp", GEO_OPT_TEMPLATE)
        write("cp2k_slurm.sh", SLURM_TEMPLATE)
        atoms = Atoms("Fe2Cl4",
                      positions=[(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0), (4, 0, 0), (5, 0, 0)],
                      cell=6.0 * np.eye(3), pbc=True)
        ase_write("CONTCAR", atoms, format="vasp", direct=True)
        # 模拟"端点几何优化已收敛"：IS/FS 目录里各自留下 5 原子的收敛轨迹
        write(os.path.join("neb", "IS", "cp2k-pos-1.xyz"), IS_XYZ)
        write(os.path.join("neb", "FS", "cp2k-pos-1.xyz"), FS_XYZ)

    def _run(self):
        def writer(cmd, stream, cwd):
            write_multiwfn_output(stream, MULTIWFN_NEB_TEMPLATE)

        with fake_multiwfn(writer), patched_inputs(NEB_ANSWERS), \
             mock.patch.object(neb, "submit_slurm_job", return_value="12345"), \
             mock.patch.object(neb, "is_job_running", return_value=False), \
             mock.patch.object(neb, "check_opt_convergence", return_value=True):
            _, output = run_silently(neb.run_neb_workflow, "neb")
        return output

    def test_endpoint_spin_follows_remaining_magnetization(self):
        with workdir("neb-endpoint-spin"):
            self._prepare()
            self._run()

            for role in ("IS", "FS"):
                endpoint = read(os.path.join("neb", role, "geo_opt.inp"))
                # Fe1Cl4：N=44，剩余 Fe MAG=4 → MULT=5
                self.assertRegex(endpoint, r"MULTIPLICITY\s+5\b", role)
                self.assertIn("UKS  .TRUE.", endpoint)
                self.assertIn("MAGNETIZATION 4.0", endpoint)
                coord_lines = [l for l in endpoint.splitlines() if l.strip().startswith(("Fe", "Cl"))]
                self.assertEqual(len(coord_lines), 5, role)

                with open(os.path.join("neb", role, "endpoint.job.json"), encoding="utf-8") as fh:
                    payload = json.load(fh)
                self.assertEqual(payload["role"], role)
                self.assertEqual(payload["charge_spin"]["multiplicity"], 5)
                self.assertEqual(payload["charge_spin"]["n_electrons"], 44)

    def test_neb_input_is_stitched(self):
        with workdir("neb-input"):
            self._prepare()
            self._run()

            path_dir = os.path.join("neb", "path")
            neb_inp = read(os.path.join(path_dir, "neb.inp"))
            self.assertIn("NUMBER_OF_REPLICA 3", neb_inp)
            self.assertIn("&CONVERGENCE_CONTROL", neb_inp)
            self.assertIn("xyz/reactant.xyz", neb_inp)
            self.assertIn("xyz/product.xyz", neb_inp)
            self.assertNotIn("old_replica_1.xyz", neb_inp)
            self.assertIn("RUN_TYPE BAND", neb_inp)

            for name in ("reactant.xyz", "replica_01.xyz", "product.xyz"):
                self.assertTrue(os.path.exists(os.path.join(path_dir, "xyz", name)), name)

    def test_endpoint_optimizations_are_submitted(self):
        with workdir("neb-submit"):
            self._prepare()

            submitted = []
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(neb, "submit_slurm_job",
                                   side_effect=lambda d, **kw: submitted.append(os.path.basename(d)) or "12345"), \
                 mock.patch.object(neb, "is_job_running", return_value=False), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                run_silently(neb.run_neb_workflow, "neb")

            self.assertEqual(submitted[:2], ["IS", "FS"])
            self.assertTrue(submitted[-1].endswith("path") or submitted[-1] == "path")


if __name__ == "__main__":
    unittest.main()
