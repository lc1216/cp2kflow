"""AIMD 工作流端到端回归：删原子后的 CHARGE / MULTIPLICITY / UKS 必须物理自洽。

历史 bug：aimd_single / aimd_grad 只看价电子奇偶，把母版由 &KIND MAGNETIZATION
推导出的多重度（如 Fe₂Cl₄ 的 9）压成 1 或 2，导致 DFT+U 体系从非磁态起算。
"""

import json
import os
import unittest

from helpers import (
    SLURM_TEMPLATE,
    fake_multiwfn,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
    write_cp2k_trajectory,
)

from flows.aimd import aimd_grad, aimd_single

#: Fe2Cl4：N = 2*16 + 4*7 = 60（偶数），Σ MAG = 8 → 母版 MULT = 9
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
    &QS
      EPS_DEFAULT 1.0E-10
    &END QS
    &MGRID
      CUTOFF 500
      REL_CUTOFF 60
    &END MGRID
    &SCF
      SCF_GUESS ATOMIC
      EPS_SCF 1.0E-5
      MAX_SCF 100
      &OT ON
      &END OT
    &END SCF
  &END DFT
  &SUBSYS
    &CELL
      A 6.0 0.0 0.0
      B 0.0 6.0 0.0
      C 0.0 0.0 6.0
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

FRAME = [("Fe", 0.0, 0.0, 0.0), ("Fe", 1.0, 0.0, 0.0),
         ("Cl", 2.0, 0.0, 0.0), ("Cl", 3.0, 0.0, 0.0),
         ("Cl", 4.0, 0.0, 0.0), ("Cl", 5.0, 0.0, 0.0)]


def _prepare_session():
    write("geo_opt.inp", GEO_OPT_TEMPLATE)
    write("cp2k_slurm.sh", SLURM_TEMPLATE)
    write_cp2k_trajectory("cp2k", cells=[(1, 0.0, (6.0, 0, 0, 0, 6.0, 0, 0, 0, 6.0))], frames=[FRAME])


#: aimd_single 交互答案：删 1 个 Fe（指定序号 1），其余全默认。
#: 提问顺序见 spec.PROMPT_ORDERS["aimd_single"]（第 6/7 条是净电荷/自旋多重度，
#: 第 13/14 条是初速度提问）；两个新提问都回车 = 不点名，与改动前等价。
AIMD_SINGLE_ANSWERS = ["y", "Fe", "1", "2", "1", "", "", "1"] + [""] * 15


class AimdSingleSpinTests(unittest.TestCase):
    def test_deleting_iron_keeps_physical_multiplicity(self):
        with workdir("aimd-single-fe"):
            _prepare_session()

            with fake_multiwfn(lambda c, s, w: None), patched_inputs(AIMD_SINGLE_ANSWERS):
                _, output = run_silently(aimd_single.run_aimd_single_workflow, "md")

            aimd_inp = read(os.path.join("md", "aimd.inp"))
            # Fe1Cl4：N = 44，剩余 Fe MAG = 4 → MULT = 5（旧实现会写成 1 或 2）
            self.assertRegex(aimd_inp, r"MULTIPLICITY\s+5\b")
            self.assertRegex(aimd_inp, r"UKS\s+\.TRUE\.")
            self.assertIn("RUN_TYPE MD", aimd_inp)
            self.assertIn("MAGNETIZATION 4.0", aimd_inp)

            coord_lines = [l for l in aimd_inp.splitlines() if l.strip().startswith(("Fe", "Cl"))]
            self.assertEqual(len(coord_lines), 5, "应只保留 5 个原子")

            with open(os.path.join("md", "aimd.job.json"), encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual(payload["deleted_atoms"], [1])
            self.assertEqual(payload["n_atoms"], 5)
            self.assertEqual(payload["charge_spin"]["multiplicity"], 5)
            self.assertEqual(payload["charge_spin"]["n_electrons"], 44)
            self.assertIn("对账单", output)

    def test_no_spin_override_on_even_defect_state(self):
        with workdir("aimd-single-nospin"):
            _prepare_session()
            # 同上，但用 --no-spin 锁死闭壳层；Fe1Cl4 是偶数电子，允许
            with fake_multiwfn(lambda c, s, w: None), patched_inputs(AIMD_SINGLE_ANSWERS):
                run_silently(aimd_single.run_aimd_single_workflow, "md_nospin", spin=False)

            aimd_inp = read(os.path.join("md_nospin", "aimd.inp"))
            self.assertRegex(aimd_inp, r"UKS\s+\.FALSE\.")
            self.assertRegex(aimd_inp, r"MULTIPLICITY\s+1\b")


#: aimd_grad 交互答案：Fe 每次扣 1 => 阶段 0/1/2，然后全默认。
#: 提问顺序见 spec.PROMPT_ORDERS["aimd_grad"]（净电荷/自旋多重度在**最后**：
#: 逐阶段循环之前只问一次，回车 = 不点名）
AIMD_GRAD_ANSWERS = ["Fe", "1"] + [""] * 19


class AimdGradSpinTests(unittest.TestCase):
    def test_multiplicity_follows_remaining_iron(self):
        with workdir("aimd-grad-fe"):
            _prepare_session()

            with fake_multiwfn(lambda c, s, w: None), patched_inputs(AIMD_GRAD_ANSWERS):
                run_silently(aimd_grad.run_aimd_grad_workflow, "grad")

            stages = sorted(d for d in os.listdir("grad") if d.startswith("grad_"))
            self.assertTrue(stages, "应生成梯度阶段目录")

            mults = []
            for stage in stages:
                with open(os.path.join("grad", stage, "aimd.job.json"), encoding="utf-8") as fh:
                    payload = json.load(fh)
                mults.append(payload["charge_spin"]["multiplicity"])

            # 阶段 0：Σ MAG=8 → 9；扣 1 个 Fe：Σ=4 → 5；扣光 Fe：磁性中心消失 → 单重态
            self.assertEqual(len(mults), 3)
            self.assertEqual(mults[0], 9)
            self.assertEqual(mults[1], 5)
            self.assertEqual(mults[2], 1)


if __name__ == "__main__":
    unittest.main()
