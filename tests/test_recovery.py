"""失败分类与自动恢复（core/recovery.py）回归。

最要紧的两条安全性质：
1. **只有 SCF 未收敛才改输入**；
2. **超时/内存/磁盘一律不自动重投**（盲目重投会掩盖真实故障、白烧机时）。
"""

import os
import unittest
from unittest import mock

from helpers import captured, patched_inputs, read, run_silently, workdir, write

import cp2kflow
from core import recovery, slurm

INPUT = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE ENERGY
&END GLOBAL
&FORCE_EVAL
  &DFT
    &SCF
      SCF_GUESS ATOMIC
      MAX_SCF 100
      EPS_SCF 1.0E-6
    &END SCF
  &END DFT
&END FORCE_EVAL
"""

SCF_FAILED = " *** SCF run NOT converged ***\n ABORT\n"
TIMEOUT_LOG = " slurmstepd: error: *** JOB 123 ON node01 CANCELLED AT ... DUE TO TIME LIMIT ***\n"
MEMORY_LOG = " slurmstepd: error: Detected 1 oom-kill event(s)\n Out of memory\n"
DISK_LOG = " write error: No space left on device\n"
NODE_LOG = " slurmstepd: error: Node failure on node07\n"
OK_LOG = " SCF run converged in 12 steps\n PROGRAM ENDED AT 2026-01-01 00:00:00\n"
SCRIPTS = "#!/bin/bash\nINPUT_FILE=\"cp2k.inp\"\nOUTPUT_FILE=\"cp2k.out\"\n"


class ClassifyTests(unittest.TestCase):
    def test_state_takes_priority_over_log(self):
        failure = recovery.classify_failure("OUT_OF_MEMORY", SCF_FAILED)

        self.assertEqual(failure.category, "memory")   # 内存不足不该被当成 SCF 问题
        self.assertFalse(failure.scf_retryable)

    def test_timeout(self):
        for state, text in (("TIMEOUT", ""), (None, TIMEOUT_LOG)):
            with self.subTest(state=state):
                self.assertEqual(recovery.classify_failure(state, text).category, "timeout")

    def test_memory_and_disk_and_node(self):
        self.assertEqual(recovery.classify_failure(None, MEMORY_LOG).category, "memory")
        self.assertEqual(recovery.classify_failure(None, DISK_LOG).category, "disk")
        self.assertEqual(recovery.classify_failure(None, NODE_LOG).category, "node")

    def test_scf(self):
        failure = recovery.classify_failure("FAILED", SCF_FAILED)

        self.assertEqual(failure.category, "scf")
        self.assertTrue(failure.scf_retryable)
        self.assertIn("SCF run NOT converged", failure.evidence)

    def test_completed_state_is_none(self):
        self.assertEqual(recovery.classify_failure("COMPLETED", OK_LOG).category, "none")

    def test_unknown_when_nothing_matches(self):
        self.assertEqual(recovery.classify_failure("FAILED", "some other crash\n").category, "unknown")

    def test_advice_never_tells_you_to_upgrade_scf_for_timeout(self):
        failure = recovery.classify_failure("TIMEOUT", TIMEOUT_LOG)

        self.assertIn("不要", failure.advice)
        self.assertNotIn("升级 &SCF", failure.advice)


class RecoverDirectoryTests(unittest.TestCase):
    def _fixture(self, log=SCF_FAILED):
        write("cp2k.inp", INPUT)
        write("cp2k.out", log)
        write("cp2k_slurm.sh", SCRIPTS)

    def test_scf_failure_escalates_and_resubmits(self):
        with workdir("rec-scf"):
            self._fixture()
            with mock.patch.object(slurm, "submit", return_value="777"):
                result = recovery.recover_directory(".", attempts_left=3, submit=True)

            self.assertEqual(result["action"], "escalate_resubmit")
            self.assertEqual(result["level"], 1)
            self.assertEqual(result["job_id"], "777")
            self.assertNotEqual(read("cp2k.inp"), INPUT)          # 输入被升级
            self.assertEqual(read(result["backup"]), INPUT)       # 原输入留档

    def test_scf_backoff_gives_up_at_top_of_ladder(self):
        with workdir("rec-scf-top"):
            self._fixture()
            with mock.patch.object(slurm, "submit") as submit:
                first = recovery.recover_directory(".", attempts_left=3, submit=True)
                second = recovery.recover_directory(".", attempts_left=3, submit=True)
                third = recovery.recover_directory(".", attempts_left=3, submit=True)
                fourth = recovery.recover_directory(".", attempts_left=3, submit=True)

            self.assertEqual([first["level"], second["level"], third["level"]], [1, 2, 3])
            self.assertEqual(fourth["action"], "give_up")
            self.assertEqual(submit.call_count, 3)

    def test_scf_without_attempts_changes_nothing(self):
        with workdir("rec-scf-noatt"):
            self._fixture()
            with mock.patch.object(slurm, "submit") as submit:
                result = recovery.recover_directory(".", attempts_left=0, submit=True)

            self.assertEqual(result["action"], "give_up")
            submit.assert_not_called()
            self.assertEqual(read("cp2k.inp"), INPUT)

    def test_transient_node_failure_resubmits_unchanged_input(self):
        with workdir("rec-node"):
            self._fixture(log=NODE_LOG)
            with mock.patch.object(slurm, "submit", return_value="888"):
                result = recovery.recover_directory(".", attempts_left=3, submit=True)

            self.assertEqual(result["action"], "resubmit_same")
            self.assertEqual(result["job_id"], "888")
            self.assertEqual(read("cp2k.inp"), INPUT)             # 输入一字不改

    def test_timeout_never_auto_resubmits(self):
        with workdir("rec-timeout"):
            self._fixture(log=TIMEOUT_LOG)
            with mock.patch.object(slurm, "submit") as submit:
                result = recovery.recover_directory(".", attempts_left=3, submit=True)

            self.assertEqual(result["action"], "manual")
            submit.assert_not_called()
            self.assertEqual(read("cp2k.inp"), INPUT)

    def test_memory_and_disk_are_manual(self):
        for name, log in (("rec-mem", MEMORY_LOG), ("rec-disk", DISK_LOG)):
            with self.subTest(log=log.strip()), workdir(name):
                self._fixture(log=log)
                with mock.patch.object(slurm, "submit") as submit:
                    result = recovery.recover_directory(".", attempts_left=3, submit=True)

                self.assertEqual(result["action"], "manual")
                submit.assert_not_called()

    def test_healthy_run_is_noop(self):
        with workdir("rec-ok"):
            self._fixture(log=OK_LOG)
            result = recovery.recover_directory(".", state="COMPLETED")

            self.assertEqual(result["action"], "none")

    def test_dry_submit_reports_without_submitting(self):
        with workdir("rec-nosubmit"):
            self._fixture()
            with mock.patch.object(slurm, "submit") as submit:
                result = recovery.recover_directory(".", attempts_left=2, submit=False)

            submit.assert_not_called()
            self.assertEqual(result["action"], "escalate_resubmit")
            self.assertIsNone(result["job_id"])


class RecoverCliTests(unittest.TestCase):
    """CLI 层：控制全靠提问（次数 / 是否按 Slurm 状态判定），不再有开关。"""

    def _fixture(self, log=SCF_FAILED):
        write("cp2k.inp", INPUT)
        write("cp2k.out", log)
        write("cp2k_slurm.sh", SCRIPTS)

    def test_cli_reports_classification_without_submitting(self):
        with workdir("rec-cli"):
            self._fixture(log=TIMEOUT_LOG)
            # 提问：允许的恢复次数 3 / 是否按 Slurm 状态判定 → 否（读日志）
            with patched_inputs(["3", ""]):
                _, output = run_silently(cp2kflow.main, ["recover", "."])

            self.assertIn("timeout", output)
            self.assertIn("不要", output)

    def test_cli_escalates_on_scf_and_prints_resubmit(self):
        with workdir("rec-cli-scf"):
            self._fixture()
            with mock.patch.object(slurm, "submit") as submit, patched_inputs(["3", ""]):
                _, output = run_silently(cp2kflow.main, ["recover", ".", "--no-submit"])

            submit.assert_not_called()          # --no-submit：只升级 + 回显手动命令
            self.assertIn("已升级", output)
            self.assertIn("sbatch", output)

    def test_cli_escalates_on_scf_and_resubmits_by_default(self):
        with workdir("rec-cli-scf-default"):
            self._fixture()
            with mock.patch.object(slurm, "submit", return_value="4242") as submit, \
                 patched_inputs(["3", ""]):
                _, output = run_silently(cp2kflow.main, ["recover", "."])

            submit.assert_called_once_with(".")     # 默认提交，不需要任何"确认提交"开关
            self.assertIn("4242", output)
            self.assertIn("已重投", output)

    def test_cli_state_override_wins(self):
        with workdir("rec-cli-state"):
            self._fixture(log=SCF_FAILED)
            # 提问：次数回车（默认 1）/ 按 Slurm 状态判定 = y / 状态 = OUT_OF_MEMORY
            with mock.patch.object(slurm, "submit") as submit, \
                 patched_inputs(["", "y", "OUT_OF_MEMORY"]):
                _, output = run_silently(cp2kflow.main, ["recover", "."])

            submit.assert_not_called()
            self.assertIn("memory", output)
            self.assertEqual(read("cp2k.inp"), INPUT)

    def test_cli_missing_log_is_an_error(self):
        with workdir("rec-cli-nolog"):
            write("cp2k.inp", INPUT)
            with captured() as buf, patched_inputs(["", ""]):   # 次数默认 / 不按状态判定
                code = cp2kflow.main(["recover", "."])

            self.assertEqual(code, 1)
            self.assertIn("没找到日志", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
