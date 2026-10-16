"""守护接入回归：`ui.daemonize` 的接线与"前台/守护同一份实现"。

分两层证明（不依赖真实 fork）：

1. **接线**：各工作流必须把**同一个模块级回调**交给 `ui.daemonize`，并给出守护日志路径；
2. **同一份实现**：把那个回调**直接当函数调**（= 前台模式的实际执行体）与
   走完整工作流（经 `daemonize`）产出的文件树**逐字节相同**——
   说明书里"C 方案只有一份实现、不是两份会漂移的代码"由此可验证。

本机（Windows）`daemonize` 必然降级为前台阻塞，因此这两条在离线环境里都能真跑。
"""

import os
import unittest
from unittest import mock

import numpy as np
from ase import Atoms
from ase.io import write as ase_write

from core import slurm
from flows.aimd import aimd_grad, aimd_single
from flows.neb import neb
import ui

from helpers import (
    MULTIWFN_NEB_TEMPLATE,
    SLURM_TEMPLATE,
    fake_multiwfn,
    patched_inputs,
    run_silently,
    workdir,
    write,
    write_cp2k_trajectory,
    write_multiwfn_output,
)
from test_neb_workflow import FS_XYZ, GEO_OPT_TEMPLATE, IS_XYZ, NEB_ANSWERS
from test_aimd_workflows import AIMD_GRAD_ANSWERS, AIMD_SINGLE_ANSWERS, FRAME

NEB_CALLBACK = "neb._wait_endpoints_then_build_and_submit_path"
GRAD_CALLBACK = "aimd_grad._submit_gradient_waves"
SINGLE_CALLBACK = "aimd_single._submit_single_aimd"


def _prepare_neb():
    write("geo_opt.inp", GEO_OPT_TEMPLATE)
    write("cp2k_slurm.sh", SLURM_TEMPLATE)
    atoms = Atoms("Fe2Cl4",
                  positions=[(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0), (4, 0, 0), (5, 0, 0)],
                  cell=6.0 * np.eye(3), pbc=True)
    ase_write("CONTCAR", atoms, format="vasp", direct=True)
    write(os.path.join("neb", "IS", "cp2k-pos-1.xyz"), IS_XYZ)
    write(os.path.join("neb", "FS", "cp2k-pos-1.xyz"), FS_XYZ)


def _prepare_aimd():
    write("geo_opt.inp", GEO_OPT_TEMPLATE)
    write("cp2k_slurm.sh", SLURM_TEMPLATE)
    write_cp2k_trajectory("cp2k", cells=[(1, 0.0, (6.0, 0, 0, 0, 6.0, 0, 0, 0, 6.0))], frames=[FRAME])


def snapshots(root):
    """快照一棵目录树（相对路径 → 内容），用来逐字节比较两条路径的产物。"""
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            with open(path, "rb") as handle:
                out[rel] = handle.read()
    return out


class DaemonWiringTests(unittest.TestCase):
    """三个工作流都必须把模块级回调交给 `ui.daemonize`（而不是各自内联一份等待逻辑）。"""

    def setUp(self):
        ui.set_submit_enabled(True)
        self.addCleanup(ui.set_submit_enabled, True)

    def _spy_daemonize(self, seen):
        def fake_daemonize(callback, *args, log_file=None, **kwargs):
            seen.append({"callback": callback, "args": args,
                         "log_file": log_file, "kwargs": kwargs})
            # 真实 daemonize 在"没有 os.fork"的平台上就是前台同步执行——
            # 这里显式模拟它，让工作流继续走完（不改任何用户可见行为）。
            if not ui.submission_enabled():
                return None
            return callback(*args, log_file_path=os.path.abspath(log_file or "x.log"), **kwargs)
        return fake_daemonize

    def test_neb_hand_off_is_the_module_level_callback(self):
        seen = []
        with workdir("daemon-neb-wiring"):
            _prepare_neb()
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit", side_effect=lambda d, **kw: "12345"), \
                 mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True), \
                 mock.patch.object(ui, "daemonize", side_effect=self._spy_daemonize(seen)):
                run_silently(neb.run_neb_workflow, "neb")

        self.assertEqual(len(seen), 1, "必须恰好注入一次守护")
        self.assertIs(seen[0]["callback"], neb._wait_endpoints_then_build_and_submit_path,
                      "交给 daemonize 的必须是模块级回调本体（同一份实现）")
        self.assertTrue(seen[0]["log_file"].endswith("neb.daemon.log"))
        self.assertEqual(seen[0]["kwargs"]["is_dir"], os.path.join("neb", "IS"))
        self.assertEqual(seen[0]["kwargs"]["fs_dir"], os.path.join("neb", "FS"))

    def test_aimd_grad_hand_off_is_the_module_level_callback(self):
        seen = []
        with workdir("daemon-grad-wiring"):
            _prepare_aimd()
            with fake_multiwfn(lambda c, s, w: None), patched_inputs(AIMD_GRAD_ANSWERS), \
                 mock.patch.object(ui, "daemonize", side_effect=self._spy_daemonize(seen)):
                run_silently(aimd_grad.run_aimd_grad_workflow, "grad")

        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0]["callback"], aimd_grad._submit_gradient_waves)
        self.assertTrue(seen[0]["log_file"].endswith("aimd_grad.daemon.log"))
        self.assertTrue(seen[0]["kwargs"]["sub_dirs"], "批量提交目录清单必须传进去")

    def test_aimd_single_hand_off_is_the_module_level_callback(self):
        seen = []
        with workdir("daemon-single-wiring"):
            _prepare_aimd()
            with fake_multiwfn(lambda c, s, w: None), patched_inputs(AIMD_SINGLE_ANSWERS), \
                 mock.patch.object(ui, "daemonize", side_effect=self._spy_daemonize(seen)):
                run_silently(aimd_single.run_aimd_single_workflow, "md")

        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0]["callback"], aimd_single._submit_single_aimd)
        self.assertTrue(seen[0]["log_file"].endswith("aimd_single.daemon.log"))

    def test_submission_disabled_skips_the_hand_off_entirely(self):
        """`--no-submit`（全局开关关闭）：`daemonize` 不 fork、不守护，只同步跑一遍。"""
        seen = []
        ui.set_submit_enabled(False)
        with workdir("daemon-neb-nosubmit"):
            _prepare_neb()
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True), \
                 mock.patch.object(ui, "_fork", mock.Mock()) as fork:
                run_silently(neb.run_neb_workflow, "neb", dry_run=True)

            self.assertEqual(fork.call_count, 0, "--no-submit 下绝不 fork")


class SharedImplementationTests(unittest.TestCase):
    """同一份"等待 + 后处理"：前台直调与走工作流（经 daemonize）产出必须逐字节相同。"""

    def setUp(self):
        ui.set_submit_enabled(True)
        self.addCleanup(ui.set_submit_enabled, True)

    def test_neb_callback_is_the_only_wait_implementation(self):
        with workdir("daemon-neb-shared") as root:
            # ---- 路径 A：完整工作流（本机 daemonize 降级为前台阻塞）
            _prepare_neb()
            with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                 patched_inputs(NEB_ANSWERS), \
                 mock.patch.object(slurm, "submit", side_effect=lambda d, **kw: "12345"), \
                 mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                _, workflow_out = run_silently(neb.run_neb_workflow, "neb")
            workflow_files = snapshots("neb")

            # ---- 路径 B：同一份回调，直接当函数调（= 前台模式的实际执行体）
            alt = os.path.join(root, "alt")
            os.makedirs(alt)
            old = os.getcwd()
            try:
                os.chdir(alt)
                _prepare_neb()
                # 回调假定端点输入已经建档（那是 run_neb_workflow 的 Stage 1 干的）；
                # 这里补齐最小前置：把母版拷进 IS/FS。
                for role in ("IS", "FS"):
                    write(os.path.join("neb", role, "geo_opt.inp"), GEO_OPT_TEMPLATE)
                with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_NEB_TEMPLATE)), \
                     patched_inputs(NEB_ANSWERS), \
                     mock.patch.object(slurm, "submit", side_effect=lambda d, **kw: "12345"), \
                     mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
                     mock.patch.object(neb, "check_opt_convergence", return_value=True):
                    neb._wait_endpoints_then_build_and_submit_path(
                        "neb", is_dir=os.path.join("neb", "IS"),
                        fs_dir=os.path.join("neb", "FS"), job_is="12345", job_fs="12345",
                        n_replicas=3, ci_neb=False, ci_steps=5,
                        # 与工作流默认（受力阈值 0.05 eV/Å）推导出的收敛门禁一致：
                        # 这样两条路径写出的 neb.inp 才应当逐字节相同。
                        max_force="9.72E-04", rms_force="6.48E-04",
                        max_dr="4.32E-04", rms_dr="2.16E-04",
                        log_file_path=os.path.abspath(os.path.join("neb", "direct.log")))
            finally:
                os.chdir(old)

            direct_files = snapshots(os.path.join(alt, "neb"))

        # 只比较**回调自己产出的那棵子树**（`neb/path/**`）：`neb/IS|FS` 是
        # run_neb_workflow 的 Stage 1（建档/提交）产物，两条路径的前置不同，不属于
        # "等待 + 后处理"的产物；守护日志同样不在回调产出之列。
        def callback_artifacts(files):
            return {name: data for name, data in files.items() if name.startswith("path/")}

        workflow_path = callback_artifacts(workflow_files)
        direct_path = callback_artifacts(direct_files)

        self.assertEqual(sorted(workflow_path), sorted(direct_path),
                         "两条路径必须产出同一组后处理文件")
        for name in sorted(direct_path):
            self.assertEqual(workflow_path[name], direct_path[name],
                             f"{name} 的内容必须在两条路径下逐字节相同")
        self.assertIn("path/neb.inp", direct_path, "插值建档是回调的产物")
        self.assertIn("path/xyz/reactant.xyz", direct_path)
