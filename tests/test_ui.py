"""ui.py 回归：提问助手与**唯一的提交出口**。"""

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


class SubmissionTests(unittest.TestCase):
    def _fixture(self):
        write("cp2k_slurm.sh", "#!/bin/bash\n")

    def test_dry_run_never_submits(self):
        with workdir("ui-dry"):
            self._fixture()
            with mock.patch.object(slurm, "submit", autospec=True) as submit:
                _, output = run_silently(ui.submit_task, ".", dry_run=True)

            submit.assert_not_called()
            self.assertIn("未提交", output)
            self.assertIn("sbatch", output)          # 给出手动提交命令

    def test_non_interactive_defaults_to_no_submit(self):
        with workdir("ui-nontty"):
            self._fixture()
            with mock.patch.object(ui, "interactive", return_value=False):
                with mock.patch.object(slurm, "submit", autospec=True) as submit:
                    _, output = run_silently(ui.submit_task, ".")

            submit.assert_not_called()
            self.assertIn("非交互环境", output)

    def test_interactive_confirmation_submits(self):
        with workdir("ui-confirm"):
            self._fixture()
            with mock.patch.object(ui, "interactive", return_value=True), \
                 patched_inputs(["y"]), \
                 mock.patch.object(slurm, "submit", autospec=True, return_value="4321"):
                _, output = run_silently(ui.submit_task, ".")

            self.assertIn("4321", output)
            self.assertIn("已提交", output)

    def test_interactive_refusal_does_not_submit(self):
        with workdir("ui-refuse"):
            self._fixture()
            with mock.patch.object(ui, "interactive", return_value=True), \
                 patched_inputs([""]), \
                 mock.patch.object(slurm, "submit") as submit:
                ui.submit_task(".")

            submit.assert_not_called()

    def test_explicit_submit_true_skips_the_prompt(self):
        with workdir("ui-forced"):
            self._fixture()
            with mock.patch.object(slurm, "submit", autospec=True, return_value="99") as submit:
                run_silently(ui.submit_task, ".", submit=True)

            submit.assert_called_once()
            # 关键：调用的关键字必须真实存在（autospec 会拦住 script= 这类签名错误）
            _args, kwargs = submit.call_args
            self.assertEqual(set(kwargs), {"script_name"})

    def test_missing_script_is_reported(self):
        with workdir("ui-noscript"):
            with mock.patch.object(slurm, "submit", autospec=True) as submit:
                _, output = run_silently(ui.submit_task, ".", submit=True)

            submit.assert_not_called()
            self.assertIn("找不到提交脚本", output)


if __name__ == "__main__":
    unittest.main()
