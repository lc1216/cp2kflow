"""CLI 路由回归：可测试的 main()、惰性导入、已取消开关的大声报错、异常兜底。

⚠️ 本文件只测**分发/编排**这一层：执行向导里"按需才问"的配置项
（CP2K data 目录 / Multiwfn / 自定义 MAG-U 表 / 自定义 profile）由
`tests/test_runtime_options.py` 单独覆盖，这里一律把它短路（`_prepare_command`），
这样答案序列只对应编排提问，不受"这台机器探没探测到 data 目录"影响。
"""

import contextlib
import json
import unittest
from unittest import mock

from helpers import (RuntimeOptionIsolationMixin, captured, patched_inputs, workdir, write)

from flows import recovery
from flows import scf_guard
from core import spec as core_spec
from flows import aimd
from flows import conv
import cp2kflow
from flows.neb import neb
from flows import opt

import ui
import wizard


#: 已取消的开关 → 该开关是否带取值。
#: 每条都必须**大声报错退出 1**，而且它的取值绝不能被当成目录名（否则
#: `neb --profile gpu` 会拿 `gpu` 当目录静默跑下去）。
REMOVED_SWITCHES = (
    ("--profile", True), ("--max-parallel", True), ("--poll", True),
    ("--ci-neb", False), ("--no-ci-neb", False), ("--ci-steps", True),
    ("--npt-virial", True), ("--scf-fallback", True),
    ("--level", True), ("--attempts", True), ("--state", True),
    ("--spin", False), ("--no-spin", False), ("--charge", True), ("--mult", True),
    ("--print", False), ("--input", True), ("--output", True), ("--job-name", True),
    ("--no-wait", False), ("--skip-endpoints", False), ("--legacy-poscar", False),
    ("--dry-run", False), ("--submit", False),
)

#: 取一个"最容易被误当成目录名"的取值做回归
REMOVED_SWITCH_VALUE = "gpu"


class CliDispatchTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    @contextlib.contextmanager
    def _wizard_short_circuit(self):
        """关掉"按需才问"的配置向导：本类只关心分发与编排提问。

        向导自身（data 目录 / Multiwfn / 自定义表 / 自定义 profile）的覆盖在
        `tests/test_runtime_options.py`，那里的断言才是它该有的强度。
        """
        # 向导已下沉到根目录的 `wizard.py`：调用点走模块对象，补丁必须打在属主模块上
        with mock.patch.object(wizard, "_prepare_command"):
            yield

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
        # 执行向导会先问：跳过端点 / 立即返回 / 提交配方 / 恢复次数
        with self._wizard_short_circuit(), \
             mock.patch.object(neb, "run_neb_workflow", lambda d, **kw: seen.append(d)):
            with patched_inputs([""] * 4):
                cp2kflow.main(["neb", "my_neb_dir"])
            with patched_inputs([""] * 4):
                cp2kflow.main(["neb"])

        self.assertEqual(seen, ["my_neb_dir", "neb"])

    def test_neb_prompts_carry_the_orchestration_controls(self):
        """原来靠 --no-wait/--skip-endpoints/--profile/--scf-fallback 传的值，改为回答提问。"""
        seen = []
        with self._wizard_short_circuit(), \
             mock.patch.object(neb, "run_neb_workflow", lambda d, **kw: seen.append(kw)):
            # profile=gpu / 跳过端点=否 / 立即返回=是 / 恢复次数=2
            with patched_inputs(["", "y", "2", "2"]):
                cp2kflow.main(["neb"])
            # 跳过端点=是 → 不再问"立即返回"
            with patched_inputs(["y", "1", ""]):
                cp2kflow.main(["neb", "--no-submit"])

        self.assertEqual(seen[0]["no_wait"], True)
        self.assertEqual(seen[0]["skip_endpoints"], False)
        self.assertEqual(seen[0]["profile"], "gpu")
        self.assertEqual(seen[0]["recover_attempts"], 2)
        self.assertEqual(seen[1]["skip_endpoints"], True)
        self.assertFalse(seen[1]["no_wait"])
        self.assertEqual(seen[1]["profile"], "cpu")
        self.assertEqual(seen[1]["recover_attempts"], 0)
        self.assertTrue(seen[1]["dry_run"])

    def test_conv_shortcuts_are_routed(self):
        seen = []
        with mock.patch.object(conv, "run_neb_energy_workflow", lambda: seen.append("energy")), \
             mock.patch.object(conv, "run_neb_force_workflow", lambda: seen.append("force")), \
             mock.patch.object(conv, "run_convergence_workflow", lambda: seen.append("basic")):
            cp2kflow.main(["conv", "e"])
            cp2kflow.main(["conv", "neb_force"])
            cp2kflow.main(["conv"])

        self.assertEqual(seen, ["energy", "force", "basic"])

    def test_unexpected_workflow_error_always_shows_the_traceback(self):
        """CP2KFLOW_DEBUG 已取消：未处理异常**总是**打印完整堆栈（栈走 stderr）。

        隐藏环境变量比直接显示栈更糟——用户看不到栈就没法报错，也猜不到还有这么个开关。
        """
        def boom(**kwargs):
            raise RuntimeError("模拟 Multiwfn 崩溃")

        with self._wizard_short_circuit(), \
             mock.patch.object(opt, "run_cell_opt_workflow", boom):
            with captured() as buf, contextlib.redirect_stderr(buf):
                code = cp2kflow.main(["cell"])

        self.assertEqual(code, 1)
        output = buf.getvalue()
        self.assertIn("RuntimeError", output)
        self.assertIn("模拟 Multiwfn 崩溃", output)
        self.assertIn("Traceback (most recent call last)", output)

    def test_cancelled_debug_env_var_prints_the_loud_notice(self):
        """CP2KFLOW_DEBUG=1 不再改变行为，但必须在命令开始时被大声点名。"""
        with self._wizard_short_circuit(), \
             mock.patch.dict("os.environ", {"CP2KFLOW_DEBUG": "1"}):
            with captured() as buf:
                code = cp2kflow.main(["help"])

        self.assertEqual(code, 0)
        self.assertIn("已取消的环境变量 CP2KFLOW_DEBUG", buf.getvalue())

    def test_keyboard_interrupt_is_handled(self):
        def boom(**kwargs):
            raise KeyboardInterrupt()

        with self._wizard_short_circuit(), \
             mock.patch.object(opt, "run_geo_opt_workflow", boom):
            with patched_inputs([""]):        # geo 的"是否覆盖 POSCAR"提问
                with captured() as buf:
                    code = cp2kflow.main(["geo"])

        self.assertEqual(code, 130)
        self.assertIn("中断", buf.getvalue())


class RemovedSwitchTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    """⚠️ 已取消的开关必须**大声报错**，绝不能静默忽略。

    静默忽略是最危险的失败模式：`neb --profile gpu` 里的 `gpu` 会被当成目录名，
    整个工作流会在错误的目录上跑下去。这里对每个开关都验证：
      1. 退出码 1；
      2. **错误信息是唯一输出**（取值 token 没被当成目录名、也没有别的横幅）；
      3. 消息里点名"已取消"。
    """

    def _run(self, argv):
        # 关掉"按需才问"的配置向导：这里要的是"已取消开关的错误信息是唯一输出"
        # 向导已下沉到根目录的 `wizard.py`：调用点走模块对象，补丁必须打在属主模块上
        with mock.patch.object(wizard, "_prepare_command"):
            with captured() as buf:
                code = cp2kflow.main(argv)
        return code, buf.getvalue()

    def test_every_removed_switch_errors_loudly(self):
        for name, takes_value in REMOVED_SWITCHES:
            # 第二组刻意在开关后面跟一个"像目录名"的取值：即便开关本身不取值，
            # 这个 token 也绝不能被当成目录名去跑工作流。
            for argv in ([name] if not takes_value else [name, REMOVED_SWITCH_VALUE],
                         ["neb", name, REMOVED_SWITCH_VALUE]):
                with self.subTest(argv=argv):
                    code, output = self._run(argv)
                    lines = output.strip().splitlines()

                    self.assertEqual(code, 1, output)
                    self.assertEqual(len(lines), 1,
                                     f"错误信息必须是唯一输出（取值没被当成目录名），实际: {output!r}")
                    self.assertTrue(lines[0].startswith(f"[错误] {name} 已取消"), lines[0])

    def test_equals_form_is_rejected_too(self):
        for name, takes_value in REMOVED_SWITCHES:
            if not takes_value:
                continue
            argv = ["neb", f"{name}={REMOVED_SWITCH_VALUE}"]
            with self.subTest(argv=argv):
                code, output = self._run(argv)

                self.assertEqual(code, 1, output)
                self.assertEqual(len(output.strip().splitlines()), 1, output)
                self.assertIn(f"[错误] {name} 已取消", output)

    def test_removed_value_is_never_taken_as_a_directory(self):
        """最危险的一条：取值走到哪里都不能变成工作目录。"""
        seen = []
        with mock.patch.object(neb, "run_neb_workflow", lambda d, **kw: seen.append(d)):
            for argv in (["neb", "--profile", "gpu"],
                         ["neb", "--profile=gpu"],
                         ["neb", "--state", "gpu"],
                         ["aimd_grad", "--max-parallel", "4"]):
                with self.subTest(argv=argv):
                    code, output = self._run(argv)

                    self.assertEqual(code, 1)
                    self.assertNotIn("目录不存在", output)
        self.assertEqual(seen, [], "已取消开关的取值绝不能被当成目录名去跑工作流")

    def test_unknown_switch_is_rejected_as_well(self):
        """未知开关同样不许被静默跳过（否则它的取值也会变成目录名）。"""
        code, output = self._run(["neb", "--frobnicate", "somedir"])

        self.assertEqual(code, 1)
        self.assertEqual(len(output.strip().splitlines()), 1, output)
        self.assertIn("[错误] 未知开关 --frobnicate", output)
        self.assertIn("--no-submit", output)

    def test_only_no_submit_survives(self):
        """命令行只剩 --no-submit：它必须照常生效（只生成不提交）。"""
        seen = []
        with mock.patch.object(aimd, "run_aimd_single_workflow", lambda d, **kw: seen.append(kw)):
            with patched_inputs([""]):                     # 提交配方提问
                code, _ = self._run(["aimd_single", "--no-submit"])

        self.assertEqual(code, 0)
        self.assertTrue(seen[0]["dry_run"])

    def test_spec_template_flag_is_still_allowed(self):
        """--template 不算控制开关：它是 spec 的位置参数区分符。"""
        with captured() as buf:
            code = cp2kflow.main(["spec", "--template", "cell"])

        self.assertEqual(code, 0, buf.getvalue())

    def test_spec_template_is_rejected_for_other_commands(self):
        code, output = self._run(["cell", "--template"])

        self.assertEqual(code, 1)
        self.assertIn("--template 只对 spec 有效", output)


class SubmissionControlTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    """提交控制收敛为一个开关：默认提交；`--no-submit` 只生成不提交。

    这里断言的是**分发层交给工作流的决策**（dry_run/submit），不看工作流内部实现。
    注意：执行向导会先问若干问题（提交配方等），所以每个用例都要把答案准备好；
    "按需才问"的配置向导（data 目录 / Multiwfn / 自定义表）由
    `tests/test_runtime_options.py` 覆盖，这里把它短路以固定答案序列。
    """

    _TARGETS = {
        "neb": ("flows.neb.neb", "run_neb_workflow", 4),
        "aimd_single": ("flows.aimd", "run_aimd_single_workflow", 1),
        "aimd_grad": ("flows.aimd", "run_aimd_grad_workflow", 2),
    }

    def _capture(self, command, argv, answers=None):
        module_name, func_name, prompt_count = self._TARGETS[command]
        module = __import__(module_name, fromlist=[func_name])
        seen = {}
        with mock.patch.object(module, func_name, lambda *a, **kw: seen.update(kw)), \
             mock.patch.object(wizard, "_prepare_command"), \
             patched_inputs(answers if answers is not None else [""] * prompt_count):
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

    def test_aimd_grad_max_parallel_comes_from_the_prompt(self):
        """原来 --max-parallel 8 的位置现在由提问回答（第 2 条提问）。"""
        seen = self._capture("aimd_grad", ["aimd_grad", "--no-submit"], answers=["", "8"])

        self.assertEqual(seen["max_parallel"], 8)
        self.assertIs(seen["dry_run"], True)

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

    def test_spec_template_without_workflow_asks(self):
        """`spec --template` 不给 workflow → 列出可选项并提问（回车 = cell）。"""
        with patched_inputs([""]):
            with captured() as buf:
                code = cp2kflow.main(["spec", "--template"])

        output = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("可用 workflow", output)
        payload = json.loads(output[output.index("{"):])
        self.assertEqual(payload["workflow"], "cell")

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
        with workdir("cli-scf-submit"), self._scf_cli() as (submit_task, apply_level), \
             patched_inputs([""]):            # 是否强制指定升级级别 → 否（按阶梯自动推导）
            cp2kflow.main(["scf", "."])

            apply_level.assert_called_once()
            submit_task.assert_called_once_with(".", dry_run=False)

    def test_scf_no_submit_upgrades_but_asks_for_no_submission(self):
        with workdir("cli-scf-nosubmit"), self._scf_cli() as (submit_task, apply_level), \
             patched_inputs([""]):
            cp2kflow.main(["scf", ".", "--no-submit"])

            apply_level.assert_called_once()                 # 流程照跑：输入照样升级
            submit_task.assert_called_once_with(".", dry_run=True)

    def test_recover_default_submits_and_no_submit_does_not(self):
        outcome = {"category": "none", "reason": "无需恢复", "message": "无失败",
                   "action": "none", "job_id": None}
        for argv, expected in ((["recover", "."], True),
                               (["recover", ".", "--no-submit"], False)):
            with self.subTest(argv=argv), workdir("cli-recover-submit"):
                with mock.patch.object(recovery, "recover_directory",
                                       return_value=dict(outcome)) as recover_directory, \
                     patched_inputs(["", "y", "NODE_FAIL"]):   # 次数 / 按状态判定=是 / 状态
                    code = cp2kflow.main(argv)

                self.assertEqual(code, 0)
                self.assertIs(recover_directory.call_args.kwargs["submit"], expected)


if __name__ == "__main__":
    unittest.main()
