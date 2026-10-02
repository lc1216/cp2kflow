"""CLI 路由回归：可测试的 main()、惰性导入、参数转发、异常兜底。"""

import contextlib
import unittest
from unittest import mock

from helpers import captured

from flows import aimd
from flows import conv
import cp2kflow
from flows.neb import neb
from flows import opt


class CliDispatchTests(unittest.TestCase):
    def test_help_returns_zero(self):
        with captured() as buf:
            code = cp2kflow.main(["help"])

        self.assertEqual(code, 0)
        self.assertIn("OPT 模块", buf.getvalue())

    def test_unknown_command_returns_one(self):
        with captured() as buf:
            code = cp2kflow.main(["definitely-not-a-command"])

        self.assertEqual(code, 1)
        self.assertIn("OPT 模块", buf.getvalue())

    def test_lazy_import_keeps_help_ase_free(self):
        """help 分支不应触发任何工作流模块的导入。"""
        with mock.patch.dict("sys.modules", {"opt": None, "neb": None, "aimd": None, "conv": None,
                                             "convert": None, "esc": None, "restart": None}):
            with captured():
                code = cp2kflow.main(["help"])

        self.assertEqual(code, 0)

    def test_neb_directory_argument_is_forwarded(self):
        seen = []
        with mock.patch.object(neb, "run_neb_workflow", lambda d, **kw: seen.append(d)):
            cp2kflow.main(["neb", "my_neb_dir"])
            cp2kflow.main(["neb"])

        self.assertEqual(seen, ["my_neb_dir", "neb"])

    def test_global_flags_are_not_taken_as_directory(self):
        seen = []
        with mock.patch.object(aimd, "run_aimd_single_workflow",
                               lambda d, **kw: seen.append((d, kw))):
            cp2kflow.main(["aimd_single", "--no-spin"])
            cp2kflow.main(["aimd_single", "my_md", "--charge", "1", "--mult", "7"])
            cp2kflow.main(["aimd_single", "my_md", "--npt-virial", "X"])

        self.assertEqual(seen[0], ("md", {"spin": False, "charge": None, "mult": None,
                                          "dry_run": False, "profile": "cpu",
                                          "barostat_virial": None}))
        self.assertEqual(seen[1], ("my_md", {"spin": None, "charge": 1, "mult": 7,
                                             "dry_run": False, "profile": "cpu",
                                             "barostat_virial": None}))
        # --npt-virial 必须原样透传（大小写由工作流层归一化）
        self.assertEqual(seen[2][1]["barostat_virial"], "X")

    def test_value_flags_are_not_taken_as_directory(self):
        """--max-parallel 4 的数值 4 不能被当成目录名。"""
        seen = []
        with mock.patch.object(aimd, "run_aimd_grad_workflow",
                               lambda d, **kw: seen.append((d, kw))):
            cp2kflow.main(["aimd_grad", "--submit", "--max-parallel", "4"])
            cp2kflow.main(["aimd_grad", "my_grad", "--max-parallel=8", "--dry-run"])

        self.assertEqual(seen[0][0], "gradient_md")
        self.assertEqual(seen[0][1]["max_parallel"], 4)
        self.assertTrue(seen[0][1]["submit"])
        self.assertEqual(seen[1][0], "my_grad")
        self.assertEqual(seen[1][1]["max_parallel"], 8)
        self.assertTrue(seen[1][1]["dry_run"])

    def test_neb_orchestration_flags_are_forwarded(self):
        seen = []
        with mock.patch.object(neb, "run_neb_workflow", lambda d, **kw: seen.append((d, kw))):
            cp2kflow.main(["neb", "--dry-run", "--no-wait"])

        self.assertEqual(seen[0][0], "neb")
        self.assertTrue(seen[0][1]["dry_run"])
        self.assertTrue(seen[0][1]["no_wait"])
        self.assertFalse(seen[0][1]["skip_endpoints"])

    def test_bad_max_parallel_is_reported(self):
        with captured() as buf:
            code = cp2kflow.main(["aimd_grad", "--max-parallel", "abc"])

        self.assertEqual(code, 1)
        self.assertIn("--max-parallel", buf.getvalue())

    def test_bad_override_value_is_reported(self):
        with captured() as buf:
            code = cp2kflow.main(["cell", "--charge", "not-a-number"])

        self.assertEqual(code, 1)
        self.assertIn("ChargeSpinError", buf.getvalue())

    def test_conv_shortcuts_are_routed(self):
        seen = []
        with mock.patch.object(conv, "run_neb_energy_workflow", lambda: seen.append("energy")), \
             mock.patch.object(conv, "run_neb_force_workflow", lambda: seen.append("force")), \
             mock.patch.object(conv, "run_convergence_workflow", lambda: seen.append("basic")):
            cp2kflow.main(["conv", "e"])
            cp2kflow.main(["conv", "neb_force"])
            cp2kflow.main(["conv"])

        self.assertEqual(seen, ["energy", "force", "basic"])

    def test_unexpected_workflow_error_is_reported_without_traceback(self):
        def boom(**kwargs):
            raise RuntimeError("模拟 Multiwfn 崩溃")

        with mock.patch.object(opt, "run_cell_opt_workflow", boom):
            with captured() as buf:
                code = cp2kflow.main(["cell"])

        self.assertEqual(code, 1)
        output = buf.getvalue()
        self.assertIn("RuntimeError", output)
        self.assertIn("模拟 Multiwfn 崩溃", output)
        self.assertNotIn("Traceback (most recent call last)", output)

    def test_debug_env_enables_traceback(self):
        def boom(**kwargs):
            raise RuntimeError("模拟 Multiwfn 崩溃")

        with mock.patch.object(opt, "run_cell_opt_workflow", boom), \
             mock.patch.dict("os.environ", {"CP2KFLOW_DEBUG": "1"}):
            # traceback.print_exc() 走的是 stderr
            with captured() as buf, contextlib.redirect_stderr(buf):
                code = cp2kflow.main(["cell"])

        self.assertEqual(code, 1)
        self.assertIn("Traceback (most recent call last)", buf.getvalue())

    def test_keyboard_interrupt_is_handled(self):
        def boom(**kwargs):
            raise KeyboardInterrupt()

        with mock.patch.object(opt, "run_geo_opt_workflow", boom):
            with captured() as buf:
                code = cp2kflow.main(["geo"])

        self.assertEqual(code, 130)
        self.assertIn("中断", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
