"""ui.py 回归：提问助手与**唯一的提交出口**（默认提交 / --no-submit 不提交）。"""

import os
import unittest
from unittest import mock

from core import slurm
from helpers import captured, patched_inputs, run_silently, workdir, write

import ui


class AskTests(unittest.TestCase):
    def test_default_used_on_empty_input(self):
        with patched_inputs([""]):
            self.assertEqual(ui.ask("值", "abc"), "abc")

    def test_explicit_value_wins(self):
        with patched_inputs(["xyz"]):
            self.assertEqual(ui.ask("值", "abc"), "xyz")

    def test_ask_int_reasks_on_bad_input(self):
        with patched_inputs(["abc", "3"]):
            with captured() as buf:
                value = ui.ask_int("整数", 1)

        self.assertEqual(value, 3)
        self.assertIn("需要整数", buf.getvalue())

    def test_ask_int_enforces_bounds(self):
        with patched_inputs(["0", "9", "5"]):
            self.assertEqual(ui.ask_int("整数", 1, minimum=1, maximum=6), 5)

    def test_ask_float(self):
        with patched_inputs(["1.5"]):
            self.assertEqual(ui.ask_float("浮点", 1.0), 1.5)

    def test_yes_no_defaults_false(self):
        with patched_inputs([""]):
            self.assertFalse(ui.ask_yes_no("提交吗"))
        for answer in ("y", "yes", "是", "T"):
            with self.subTest(answer=answer), patched_inputs([answer]):
                self.assertTrue(ui.ask_yes_no("提交吗"))

    def test_ask_choice_maps_key_to_value(self):
        with patched_inputs(["2"]):
            self.assertEqual(ui.ask_choice("层级", {"1": "G0W0", "2": "evGW0"}, "1"), "evGW0")


class PlanSubmissionTests(unittest.TestCase):
    """提交决策表：默认提交；dry_run（= --no-submit）与 submit=False 都不提交。"""

    def test_decision_table(self):
        cases = [
            ({}, True, "默认提交作业"),
            ({"submit": True}, True, "默认提交作业"),
            ({"dry_run": True}, False, "只生成不提交（--no-submit）"),
            ({"submit": False}, False, "调用方指定不提交"),
            ({"dry_run": True, "submit": True}, False, "只生成不提交（--no-submit）"),
        ]
        for kwargs, expected, reason in cases:
            with self.subTest(kwargs=kwargs):
                should_submit, path, got_reason = ui.plan_submission(".", **kwargs)

                self.assertEqual(should_submit, expected)
                self.assertEqual(got_reason, reason)
                self.assertEqual(path, os.path.join(".", "cp2k_slurm.sh"))


class SubmissionTests(unittest.TestCase):
    def _fixture(self):
        write("cp2k_slurm.sh", "#!/bin/bash\n")

    def test_default_submits(self):
        """submit=None（默认）就是提交：不再有交互确认，也不再问 tty。"""
        with workdir("ui-default"):
            self._fixture()
            with mock.patch.object(slurm, "submit", autospec=True, return_value="4321") as submit:
                job_id, output = run_silently(ui.submit_task, ".")

            self.assertEqual(job_id, "4321")
            submit.assert_called_once()
            # 关键：调用的关键字必须真实存在（autospec 会拦住 script= 这类签名错误）
            _args, kwargs = submit.call_args
            self.assertEqual(kwargs, {"script_name": "cp2k_slurm.sh"})
            self.assertIn("已提交", output)
            self.assertIn("4321", output)

    def test_default_submits_without_tty(self):
        """CI/管道里不再特判：默认照样提交（旧行为是"非交互一律不提交"）。"""
        with workdir("ui-nontty"):
            self._fixture()
            with mock.patch.object(slurm, "submit", autospec=True, return_value="7") as submit:
                _, output = run_silently(ui.submit_task, ".")

            submit.assert_called_once()
            self.assertNotIn("非交互环境", output)

    def test_dry_run_alias_never_submits_and_prints_manual_command(self):
        with workdir("ui-dry"):
            self._fixture()
            with mock.patch.object(slurm, "submit", autospec=True) as submit:
                job_id, output = run_silently(ui.submit_task, ".", dry_run=True)

            self.assertIsNone(job_id)
            submit.assert_not_called()
            self.assertIn("未提交", output)
            self.assertIn("--no-submit", output)
            self.assertIn("sbatch", output)          # 给出手动提交命令

    def test_explicit_submit_false_never_submits(self):
        with workdir("ui-nosubmit"):
            self._fixture()
            with mock.patch.object(slurm, "submit", autospec=True) as submit:
                job_id, output = run_silently(ui.submit_task, ".", submit=False)

            self.assertIsNone(job_id)
            submit.assert_not_called()
            self.assertIn("未提交", output)
            self.assertIn("sbatch", output)

    def test_missing_job_id_is_reported(self):
        with workdir("ui-nojobid"):
            self._fixture()
            with mock.patch.object(slurm, "submit", autospec=True, return_value=None):
                job_id, output = run_silently(ui.submit_task, ".")

            self.assertIsNone(job_id)
            self.assertIn("未返回 Job ID", output)
            self.assertIn("squeue", output)

    def test_missing_script_is_reported_before_submitting(self):
        with workdir("ui-noscript"):
            with mock.patch.object(slurm, "submit", autospec=True) as submit:
                _, output = run_silently(ui.submit_task, ".")

            submit.assert_not_called()
            self.assertIn("找不到提交脚本", output)


if __name__ == "__main__":
    unittest.main()
