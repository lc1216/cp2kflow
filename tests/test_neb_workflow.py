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

from flows.neb import neb
from core import slurm
import ui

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

#: target_elem / idx_start / idx_target / spin / 净电荷 CHARGE(回车) / 自旋多重度(回车)
#: / n_replicas / nsteps_it / k_spring
#: / interp / opt_type / ci_neb / conv / walltime
NEB_ANSWERS = ["Fe", "1", "2", "", "", "", "3", "", "", "", "", "", "", ""]

#: 失败的端点日志：明确命中 SCF 未收敛签名（唯一允许改输入的类别）
SCF_FAILED_LOG = " *** SCF run NOT converged ***\n ABORT\n"

#: 去掉 &OT 策略后的母版：&SCF 只有 EPS_SCF/MAX_SCF → 恢复阶梯从 0 级起步，
#: 第一次 SCF 恢复必须升级到级别 1（OT + MINIMIZER DIIS + OUTER_SCF）。
GEO_OPT_TEMPLATE_NO_OT = GEO_OPT_TEMPLATE.replace("      &OT ON\n", "").replace(
    "      &END OT\n", "")


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def _unique_submit(submitted, base=1000):
    """记录提交目录并返回各不相同的 Job ID（真实集群也不会复用 ID）。"""
    def _submit(directory, **kwargs):
        submitted.append(directory)
        return str(base + len(submitted))
    return _submit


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

    def _run(self, *, job_state="COMPLETED", answers=None, **kwargs):
        def writer(cmd, stream, cwd):
            write_multiwfn_output(stream, MULTIWFN_NEB_TEMPLATE)

        with fake_multiwfn(writer), patched_inputs(answers or NEB_ANSWERS), \
             mock.patch.object(slurm, "job_state", return_value=job_state), \
             mock.patch.object(neb, "check_opt_convergence", return_value=True):
            _, output = run_silently(neb.run_neb_workflow, "neb", **kwargs)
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
                 mock.patch.object(slurm, "submit",
                                   side_effect=lambda d, **kw: submitted.append(d) or "12345"), \
                 mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                run_silently(neb.run_neb_workflow, "neb")

            names = [os.path.basename(d) for d in submitted]
            self.assertEqual(names[:2], ["IS", "FS"])
            self.assertEqual(names[-1], "path")

    def test_ci_neb_section_injected_when_requested(self):
        with workdir("neb-cineb"):
            self._prepare()
            # opt_type=DIIS 路径：多一个"最大步数"提问，CI 走交互并给 7 步
            answers = ["Fe", "1", "2", "", "", "", "3", "", "", "",
                       "2", "500", "y", "7", "", ""]
            self._run(answers=answers)

            neb_inp = read(os.path.join("neb", "path", "neb.inp"))
            self.assertIn("&CI_NEB", neb_inp)
            self.assertIn("NSTEPS_IT 7", neb_inp)
            # 段必须落在 &BAND 之内
            band_start = neb_inp.index("&BAND")
            band_end = neb_inp.index("&END BAND")
            self.assertTrue(band_start < neb_inp.index("&CI_NEB") < band_end)

    def test_ci_neb_absent_by_default_and_dropped_when_disabled(self):
        with workdir("neb-nocineb"):
            self._prepare()
            # 母版里预置一个旧的 &CI_NEB，默认关闭时必须被清掉（幂等）
            write("neb.inp", MULTIWFN_NEB_TEMPLATE.replace(
                "  &END BAND\n",
                "    &CI_NEB\n      NSTEPS_IT 99\n    &END CI_NEB\n  &END BAND\n"))
            self._run()

            neb_inp = read(os.path.join("neb", "path", "neb.inp"))
            self.assertNotIn("&CI_NEB", neb_inp)
            self.assertNotIn("NSTEPS_IT 99", neb_inp)

    def test_ci_neb_forced_by_flag_skips_prompts(self):
        with workdir("neb-cineb-flag"):
            self._prepare()
            # 两个 CI 相关提问都被开关跳过，因此答案序列回到 13 条
            self._run(ci_neb=True, ci_steps=3,
                      answers=["Fe", "1", "2", "", "", "", "3", "", "", "", "", "", ""])

            neb_inp = read(os.path.join("neb", "path", "neb.inp"))
            self.assertIn("&CI_NEB", neb_inp)
            self.assertIn("NSTEPS_IT 3", neb_inp)

    def test_failed_endpoint_job_is_reported(self):
        with workdir("neb-failed"):
            self._prepare()
            with mock.patch.object(slurm, "job_report", return_value="Job 12345: FAILED"), \
                 mock.patch.object(slurm, "job_state", return_value="FAILED"):
                output = self._run(job_state="FAILED")

            self.assertIn("端点作业异常结束", output)
            self.assertIn("FAILED", output)

    # ------------------------------------------------------------------
    # B1：端点失败后的自动恢复（--scf-fallback N → recover_attempts）
    #   · 只有 SCF 未收敛允许改输入后重投；
    #   · NODE_FAIL 等瞬时故障原样重投（输入一字不改）；
    #   · 超时/内存/磁盘只打印建议，绝不自动重投；
    #   · recover_attempts=0（默认）完全不介入 = 原行为。
    # ------------------------------------------------------------------
    def _failure_logs(self, text=SCF_FAILED_LOG):
        """给 IS/FS 端点目录各放一份失败日志（等价于端点作业的输出文件）。"""
        for role in ("IS", "FS"):
            write(os.path.join("neb", role, "geo_opt.out"), text)

    def _snapshotting_recover(self, before):
        """包一层 core.recovery.recover_directory，在被调用前抓取端点输入快照。"""
        real_recover = neb.recovery.recover_directory

        def spy(directory, **kwargs):
            before[os.path.basename(os.path.normpath(directory))] = read_bytes(
                os.path.join(directory, "geo_opt.inp"))
            return real_recover(directory, **kwargs)

        return spy

    def test_scf_failure_escalates_endpoint_input_and_resubmits(self):
        with workdir("neb-scf-recover"):
            self._prepare()
            # 基线 &SCF 里没有 &OT 策略 → 阶梯 0 级，第一次恢复应升到 1 级（OT+DIIS+OUTER_SCF）
            write("geo_opt.inp", GEO_OPT_TEMPLATE_NO_OT)
            self._failure_logs()

            submitted = []

            def fake_converged(work_dir, out_file="geo_opt.out"):
                # 只有 &SCF 被升级过（出现 MINIMIZER DIIS）才算收敛
                return "MINIMIZER DIIS" in read(os.path.join(work_dir, "geo_opt.inp"))

            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit", side_effect=_unique_submit(submitted)), \
                 mock.patch.object(slurm, "job_state",
                                   side_effect=["FAILED", "FAILED", "COMPLETED", "COMPLETED"]), \
                 mock.patch.object(slurm, "job_report",
                                   side_effect=lambda jid: f"Job {jid}: FAILED"), \
                 mock.patch.object(neb, "check_opt_convergence", side_effect=fake_converged):
                output = run_silently(neb.run_neb_workflow, "neb", recover_attempts=2)[1]

            names = [os.path.basename(d) for d in submitted]
            self.assertEqual(names, ["IS", "FS", "IS", "FS", "path"],
                             "两个端点都应被升级并第二次提交")

            for role in ("IS", "FS"):
                endpoint = read(os.path.join("neb", role, "geo_opt.inp"))
                self.assertIn("&OT ON", endpoint, role)
                self.assertIn("MINIMIZER DIIS", endpoint, role)
                self.assertIn("&OUTER_SCF", endpoint, role)
                backups = [n for n in os.listdir(os.path.join("neb", role))
                           if n.endswith(".bak")]
                self.assertTrue(backups, f"{role} 升级前必须时间戳留档原输入")

            self.assertIn("[恢复]", output)
            self.assertIn("第 1 次尝试 [IS]", output)
            self.assertIn("类别 scf", output)
            self.assertIn("动作 escalate_resubmit", output)

    def test_timeout_recovery_advises_only_and_never_resubmits(self):
        with workdir("neb-timeout-recover"):
            self._prepare()

            submitted = []
            before = {}

            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit", side_effect=_unique_submit(submitted)), \
                 mock.patch.object(slurm, "job_state", return_value="TIMEOUT"), \
                 mock.patch.object(neb.recovery, "recover_directory",
                                   side_effect=self._snapshotting_recover(before)), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                output = run_silently(neb.run_neb_workflow, "neb", recover_attempts=2)[1]

            names = [os.path.basename(d) for d in submitted]
            self.assertEqual(names, ["IS", "FS", "path"],
                             "超时不属于可重投类别：端点不得出现额外提交")
            for role in ("IS", "FS"):
                endpoint = os.path.join("neb", role, "geo_opt.inp")
                self.assertEqual(read_bytes(endpoint), before[role],
                                 f"{role} 超时后输入必须逐字节不变")
                self.assertIn("&OT ON", read(endpoint), role)
                self.assertNotIn("MINIMIZER", read(endpoint), role)

            self.assertIn("[恢复]", output)
            self.assertIn("类别 timeout", output)
            self.assertIn("动作 manual", output)
            self.assertIn("墙钟", output)
            self.assertNotIn("已升级", output)

    def test_recover_attempts_zero_keeps_current_behaviour(self):
        with workdir("neb-no-recover"):
            self._prepare()
            self._failure_logs()

            submitted = []
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit", side_effect=_unique_submit(submitted)), \
                 mock.patch.object(slurm, "job_state", return_value="FAILED"), \
                 mock.patch.object(slurm, "job_report",
                                   side_effect=lambda jid: f"Job {jid}: FAILED"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                # 不传 recover_attempts：默认 0 = 完全不介入
                output = run_silently(neb.run_neb_workflow, "neb")[1]

            self.assertNotIn("[恢复]", output)
            self.assertEqual([os.path.basename(d) for d in submitted], ["IS", "FS", "path"])
            self.assertIn("端点作业异常结束", output)
            for role in ("IS", "FS"):
                endpoint = read(os.path.join("neb", role, "geo_opt.inp"))
                self.assertIn("&OT ON", endpoint, role)
                self.assertNotIn("MINIMIZER", endpoint, role)
                self.assertNotIn("&OUTER_SCF", endpoint, role)

    def test_node_failure_resubmits_with_unchanged_input(self):
        with workdir("neb-node-recover"):
            self._prepare()

            submitted = []
            before = {}

            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit", side_effect=_unique_submit(submitted)), \
                 mock.patch.object(slurm, "job_state",
                                   side_effect=["NODE_FAIL", "NODE_FAIL",
                                                "COMPLETED", "COMPLETED"]), \
                 mock.patch.object(slurm, "job_report",
                                   side_effect=lambda jid: f"Job {jid}: NODE_FAIL"), \
                 mock.patch.object(neb.recovery, "recover_directory",
                                   side_effect=self._snapshotting_recover(before)), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                output = run_silently(neb.run_neb_workflow, "neb", recover_attempts=1)[1]

            names = [os.path.basename(d) for d in submitted]
            self.assertEqual(names, ["IS", "FS", "IS", "FS", "path"],
                             "瞬时故障应原样重投一次")
            for role in ("IS", "FS"):
                endpoint = os.path.join("neb", role, "geo_opt.inp")
                self.assertEqual(read_bytes(endpoint), before[role],
                                 f"{role} 瞬时故障重投不得改输入")
                self.assertNotIn("MINIMIZER", read(endpoint), role)
                self.assertNotIn("&OUTER_SCF", read(endpoint), role)

            self.assertIn("类别 node", output)
            self.assertIn("动作 resubmit_same", output)
            self.assertIn("输入保持不变", output)

    def test_recovery_loop_is_bounded_even_if_the_cluster_keeps_failing(self):
        """病态集群（永远 NODE_FAIL）不得把守护循环拖成死循环。"""
        with workdir("neb-recover-bounded"):
            self._prepare()

            submitted = []
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit", side_effect=_unique_submit(submitted)), \
                 mock.patch.object(slurm, "job_state", return_value="NODE_FAIL"), \
                 mock.patch.object(slurm, "job_report",
                                   side_effect=lambda jid: f"Job {jid}: NODE_FAIL"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                output = run_silently(neb.run_neb_workflow, "neb", recover_attempts=99)[1]

            names = [os.path.basename(d) for d in submitted]
            self.assertEqual(names.count("IS"), 1 + neb.MAX_RECOVER_ROUNDS,
                             "硬上限必须生效：额度再大也不能无限重投")
            self.assertEqual(names.count("FS"), 1 + neb.MAX_RECOVER_ROUNDS)
            self.assertIn("停止自动恢复", output)
            self.assertIn(f"单目录上限 {neb.MAX_RECOVER_ROUNDS} 轮", output)

    def test_final_neb_job_is_submitted_through_ui_submit_task(self):
        """A1：最终 NEB 单作业提交必须走 ui.submit_task（唯一提交出口）。"""
        with workdir("neb-submit-routing"):
            self._prepare()

            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(ui, "submit_task", return_value="9999") as submit_task, \
                 mock.patch.object(slurm, "submit", side_effect=_unique_submit([])) as raw_submit, \
                 mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                run_silently(neb.run_neb_workflow, "neb")

            submit_task.assert_called_once_with(os.path.join("neb", "path"),
                                                dry_run=False, submit=True)
            self.assertEqual([call.args[0] for call in raw_submit.call_args_list],
                             [os.path.join("neb", "IS"), os.path.join("neb", "FS")],
                             "端点仍是成对提交（多作业流程），不并入单作业出口")

    def test_failed_final_submission_only_advises(self):
        """路径作业投递失败：只诊断（[恢复] 行），绝不改输入、不自动重投。"""
        with workdir("neb-path-submit-failed"):
            self._prepare()

            submitted = []
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(ui, "submit_task", return_value=None), \
                 mock.patch.object(slurm, "submit", side_effect=_unique_submit(submitted)), \
                 mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                output = run_silently(neb.run_neb_workflow, "neb", recover_attempts=2)[1]

            path_inp = os.path.join("neb", "path", "neb.inp")
            self.assertIn("&SCF", read(path_inp))
            self.assertNotIn("MINIMIZER", read(path_inp), "投递失败不得升级 neb.inp")
            self.assertEqual([os.path.basename(d) for d in submitted], ["IS", "FS"],
                             "路径作业不得被自动重投")
            self.assertIn("[恢复]", output)
            self.assertIn("类别 unknown", output)
            self.assertIn("动作 manual", output)

    def test_dry_run_generates_inputs_without_submitting(self):
        with workdir("neb-dry"):
            self._prepare()

            submitted = []
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit",
                                   side_effect=lambda d, **kw: submitted.append((d, kw.get("dry_run")))):
                output = run_silently(neb.run_neb_workflow, "neb", dry_run=True)[1]

            self.assertTrue(submitted, "dry-run 也必须走一遍提交调用（只是不真提交）")
            self.assertTrue(all(is_dry for _, is_dry in submitted))
            self.assertIn("[--no-submit]", output)
            self.assertIn("未真正提交作业", output)
            self.assertTrue(os.path.exists(os.path.join("neb", "IS", "geo_opt.inp")))
            self.assertFalse(os.path.exists(os.path.join("neb", "path", "neb.inp")),
                             "dry-run 应在端点阶段就返回，不进入插值")

    def test_no_wait_returns_after_submission_with_resume_hint(self):
        with workdir("neb-nowait"):
            self._prepare()

            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "job_state", side_effect=AssertionError("不应进入等待")):
                output = run_silently(neb.run_neb_workflow, "neb", no_wait=True)[1]

            self.assertIn("[不等待]", output)
            self.assertIn("跳过端点", output)          # 提示接力时该回答什么
            self.assertFalse(os.path.exists(os.path.join("neb", "path", "neb.inp")))

    def test_skip_endpoints_goes_straight_to_interpolation(self):
        with workdir("neb-skip"):
            self._prepare()
            # 先造出"上一轮已经跑过"的端点输入
            for role, xyz in (("IS", IS_XYZ), ("FS", FS_XYZ)):
                write(os.path.join("neb", role, "geo_opt.inp"), GEO_OPT_TEMPLATE)
                write(os.path.join("neb", role, "cp2k-pos-1.xyz"), xyz)

            submitted = []
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit",
                                   side_effect=lambda d, **kw: submitted.append(d) or "12345"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                output = run_silently(neb.run_neb_workflow, "neb", skip_endpoints=True)[1]

            self.assertEqual([os.path.basename(d) for d in submitted], ["path"],
                             "跳过端点后只应提交最终 NEB 作业")
            self.assertIn("[跳过端点]", output)
            self.assertTrue(os.path.exists(os.path.join("neb", "path", "neb.inp")))


if __name__ == "__main__":
    unittest.main()
