"""CLI 路由回归：可测试的 main()、惰性导入、参数转发、异常兜底。"""

import contextlib
import unittest
from unittest import mock

from helpers import captured, workdir, write

from core import recovery
from core import scf_guard
from core import spec as core_spec
from flows import aimd
from flows import conv
import cp2kflow
from flows.neb import neb
from flows import opt

import ui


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


class SubmissionControlTests(unittest.TestCase):
    """提交控制收敛为一个开关：默认提交；`--no-submit` 只生成不提交。

    `--dry-run` 是 `--no-submit` 的等价别名，`--submit` 是无副作用的兼容别名。
    这里断言的是**分发层交给工作流的决策**（dry_run/submit），不看工作流内部实现。
    """

    _TARGETS = {
        "neb": ("flows.neb.neb", "run_neb_workflow"),
        "aimd_single": ("flows.aimd", "run_aimd_single_workflow"),
        "aimd_grad": ("flows.aimd", "run_aimd_grad_workflow"),
    }

    def _capture(self, command, argv):
        module_name, func_name = self._TARGETS[command]
        module = __import__(module_name, fromlist=[func_name])
        seen = {}
        with mock.patch.object(module, func_name, lambda *a, **kw: seen.update(kw)):
            cp2kflow.main(argv)
        return seen

    def test_default_invokes_workflow_with_dry_run_false(self):
        for command in self._TARGETS:
            with self.subTest(command=command):
                seen = self._capture(command, [command])

                self.assertIs(seen["dry_run"], False, "默认必须真的提交（dry_run=False）")

    def test_no_submit_invokes_workflow_with_dry_run_true(self):
        for command in self._TARGETS:
            with self.subTest(command=command):
                seen = self._capture(command, [command, "--no-submit"])

                self.assertIs(seen["dry_run"], True, "--no-submit 必须只生成不提交")
                if command == "aimd_grad":
                    self.assertIs(seen["submit"], False, "aimd_grad 批量提交必须被 --no-submit 压住")

    def test_dry_run_is_an_identical_alias_of_no_submit(self):
        for command in self._TARGETS:
            with self.subTest(command=command):
                self.assertEqual(self._capture(command, [command, "--dry-run"]),
                                 self._capture(command, [command, "--no-submit"]))

    def test_submit_is_accepted_and_changes_nothing(self):
        for command in self._TARGETS:
            with self.subTest(command=command):
                self.assertEqual(self._capture(command, [command, "--submit"]),
                                 self._capture(command, [command]),
                                 "--submit 是兼容别名，不得改变任何行为")

    def test_no_submit_wins_over_submit(self):
        seen = self._capture("aimd_grad", ["aimd_grad", "--submit", "--no-submit"])

        self.assertIs(seen["dry_run"], True)
        self.assertIs(seen["submit"], False)

    def test_spec_forwards_no_submit_into_spec_runner(self):
        seen = {}
        with mock.patch.object(core_spec, "run_spec_file",
                               lambda path, **kw: seen.update(kw, path=path)):
            cp2kflow.main(["spec", "job.json"])
            cp2kflow.main(["spec", "job.json", "--no-submit"])

        self.assertEqual(seen["path"], "job.json")
        self.assertIs(seen["dry_run"], True, "spec 也要能只生成不提交")

    def test_spec_does_not_force_dry_run_by_default(self):
        seen = {}
        with mock.patch.object(core_spec, "run_spec_file",
                               lambda path, **kw: seen.update(kw)):
            cp2kflow.main(["spec", "job.json"])

        self.assertIsNone(seen["dry_run"], "默认不得给 spec 注入 dry_run")

    @contextlib.contextmanager
    def _scf_cli(self):
        """装好 scf 分支的桩，yield (submit_task 桩, apply_level 桩)。"""
        write("cp2k.inp", "&GLOBAL\n  RUN_TYPE ENERGY\n&END GLOBAL\n")
        plan = {"reason": "SCF 未收敛", "evidence": "", "action": "escalate",
                "action_text": "升级", "next_level": 1}
        applied = {"level": 1, "label": "OT+DIIS", "eps_scf": "1.0E-5", "backup": None}
        with mock.patch.object(scf_guard, "find_log", return_value="cp2k.out"), \
             mock.patch.object(scf_guard, "find_input", return_value="cp2k.inp"), \
             mock.patch.object(scf_guard, "read_log", return_value="SCF run NOT converged"), \
             mock.patch.object(scf_guard, "detect_current_level", return_value=0), \
             mock.patch.object(scf_guard, "plan_recovery", return_value=plan), \
             mock.patch.object(scf_guard, "apply_level", return_value=applied) as apply_level, \
             mock.patch.object(ui, "submit_task") as submit_task:
            yield submit_task, apply_level

    def test_scf_default_submits_after_upgrade(self):
        with workdir("cli-scf-submit"), self._scf_cli() as (submit_task, apply_level):
            cp2kflow.main(["scf", "."])

            apply_level.assert_called_once()
            submit_task.assert_called_once_with(".", dry_run=False)

    def test_scf_no_submit_upgrades_but_asks_for_no_submission(self):
        with workdir("cli-scf-nosubmit"), self._scf_cli() as (submit_task, apply_level):
            cp2kflow.main(["scf", ".", "--no-submit"])

            apply_level.assert_called_once()                 # 流程照跑：输入照样升级
            submit_task.assert_called_once_with(".", dry_run=True)

    def test_recover_default_submits_and_no_submit_does_not(self):
        outcome = {"category": "none", "reason": "无需恢复", "message": "无失败",
                   "action": "none", "job_id": None}
        for argv, expected in ((["recover", ".", "--state", "NODE_FAIL"], True),
                               (["recover", ".", "--state", "NODE_FAIL", "--no-submit"], False)):
            with self.subTest(argv=argv), workdir("cli-recover-submit"):
                with mock.patch.object(recovery, "recover_directory",
                                       return_value=dict(outcome)) as recover_directory:
                    code = cp2kflow.main(argv)

                self.assertEqual(code, 0)
                self.assertIs(recover_directory.call_args.kwargs["submit"], expected)


if __name__ == "__main__":
    unittest.main()
