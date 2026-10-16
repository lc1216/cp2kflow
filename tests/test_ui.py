"""ui.py 回归：提问助手、**唯一的提交出口**（默认提交 / --no-submit 不提交）、
后台守护 daemonize 与队列存活三态判定。"""

import os
import sys
import unittest
from unittest import mock

from core import slurm
from helpers import captured, patched_inputs, read, run_silently, workdir, write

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


# --------------------------------------------------------------------------
# 后台守护 daemonize
# --------------------------------------------------------------------------
class _ForkRecorder:
    """假 fork：第 1 次调用返回"父进程看到的子进程 PID"，第 2 次返回 0（子进程侧）。

    纯函数、无副作用，因此 `daemonize` 里父子两条路径可以各调一次而不互相干扰。
    """

    def __init__(self, child_pid=4321):
        self.calls = 0
        self.child_pid = child_pid

    def __call__(self):
        self.calls += 1
        return self.child_pid if self.calls == 1 else 0


class DaemonizeTests(unittest.TestCase):
    """daemonize 的契约：fork 序列 / 平台降级 / 签名校验 / --no-submit 不注入守护。"""

    def setUp(self):
        # 全局提交开关是模块级状态：每个用例前后都要复原，否则会漏给后面的用例
        ui.set_submit_enabled(True)
        self.addCleanup(ui.set_submit_enabled, True)

    def test_submission_enabled_by_default(self):
        self.assertTrue(ui.submission_enabled())

    def test_set_submit_enabled_false_prints_dry_run_banner(self):
        with captured() as buf:
            ui.set_submit_enabled(False)

        self.assertFalse(ui.submission_enabled())
        self.assertIn("DRY-RUN", buf.getvalue())
        self.assertIn("--no-submit", buf.getvalue())

    @staticmethod
    def _body(work_dir, log_file_path, log):
        """被测回调：记录实参并把两行写进日志文件（证明真的跑过）。"""
        with open(log_file_path, "a", encoding="utf-8") as handle:
            handle.write(f"ran in {work_dir}\n")
        log(work_dir)

    def _spy(self, calls):
        """真实函数形态的"间谍"回调（Mock 的签名是 *args/**kwargs，不够真实）。"""
        def spy(work_dir, log_file_path, log):
            calls.append((work_dir, log_file_path))
            return self._body(work_dir, log_file_path, log)
        return spy

    def test_fork_sequence_and_immediate_return(self):
        """POSIX 分支：fork → 父进程立刻返回；子进程 setsid → 第二次 fork → 重定向 stdio → 回调。

        同一个进程里不可能"又当父又当孙"，所以用**两次调用**分别走两条分支：
        先让 `_fork` 返回非 0（= 父分支）验证"立刻返回守护 PID 且不跑回调"；
        再让 `_fork` 返回 0（= 子分支）验证 double-fork / setsid / stdio 重定向 / 回调。
        """
        order = []
        recorder = _ForkRecorder(child_pid=4321)
        closed = []
        phase = {"done_parent": False}

        def fake_fork():
            order.append(f"fork#{recorder.calls + 1}")
            if not phase["done_parent"]:
                return recorder()            # 第一次 fork：父进程看到的非 0 PID
            recorder()                       # 之后每次都走"子进程"分支（真实 fork 返回 0）
            return 0

        real_close = os.close

        def fake_close(fd):
            closed.append(fd)
            real_close(fd)

        calls = []
        with workdir("ui-daemon-seq") as path:
            log_path = os.path.join(path, "seq.log")

            with mock.patch.object(ui, "_fork", fake_fork), \
                 mock.patch.object(ui, "_setsid", lambda: order.append("setsid")), \
                 mock.patch.object(ui, "_exit", mock.Mock()), \
                 mock.patch.object(ui.os, "close", side_effect=fake_close), \
                 mock.patch.object(ui.os, "dup2",
                                   side_effect=lambda src, dst: order.append(f"dup2({dst})")), \
                 captured() as buf:
                # ---- 父分支：fork 返回非 0 → 立刻返回守护 PID，回调一次都不跑
                pid = ui.daemonize(self._spy(calls), ".", log_file=log_path)
                phase["done_parent"] = True

                self.assertEqual(pid, 4321, "父进程必须返回守护 PID")
                self.assertEqual(calls, [], "父进程不得执行回调体")
                self.assertEqual(order, ["fork#1"], "父进程只 fork 一次就返回")
                self.assertIn("已后台分离", buf.getvalue())

                # ---- 子分支：fork 返回 0 → double-fork + setsid + stdio 重定向 + 回调
                order.clear()
                result = ui.daemonize(self._spy(calls), ".", log_file=log_path)

            self.assertIsNone(result, "子/孙进程侧没有守护 PID 可返回")
            self.assertEqual(order, ["fork#2", "setsid", "fork#3", "dup2(0)", "dup2(1)", "dup2(2)"],
                             "子进程必须 setsid 后再 fork 一次，最后把 0/1/2 重定向到日志")
            self.assertEqual(len(calls), 1, "回调必须在孙进程里跑一次")
            self.assertEqual(calls[0][1], log_path)
            self.assertTrue(os.path.exists(log_path))
            # 父分支关掉写端（管道另一头读 PID），子/孙分支重定向后关掉日志 fd
            self.assertTrue(closed, "stdio 重定向必须把临时 fd 关掉")

    def test_signature_validation_rejects_callback_without_log_file_path(self):
        def bad_callback(work_dir):
            raise AssertionError("不该被调用")

        with workdir("ui-daemon-badsig") as path:
            with mock.patch.object(ui, "_fork", _ForkRecorder()) as fork:
                with self.assertRaises(TypeError) as ctx:
                    ui.daemonize(bad_callback, ".", log_file=os.path.join(path, "x.log"))

            self.assertIn("log_file_path", str(ctx.exception))
            self.assertEqual(fork.calls, 0, "签名不合法必须在 fork 之前就报错")

    def test_foreground_degradation_without_fork(self):
        """无 os.fork 的平台（本机 Windows）：前台阻塞执行，日志文件照样落盘。"""
        with workdir("ui-daemon-foreground") as path:
            with mock.patch.object(ui, "_fork", None), captured() as buf:
                result = ui.daemonize(self._body, ".", log_file=os.path.join(path, "fg.log"))

            log_path = os.path.join(path, "fg.log")
            self.assertIsNone(result, "前台降级没有守护 PID 可返回")
            self.assertTrue(os.path.exists(log_path), "日志文件必须被创建")
            self.assertIn("ran in .", read(log_path))
            self.assertIn("没有 os.fork", buf.getvalue())
            self.assertIn("前台阻塞", buf.getvalue())

    def test_foreground_degradation_defaults_log_next_to_work_dir(self):
        """log_file=None：默认日志 = `<work_dir>/<work_dir 名>.<回调名>.daemon.log`。"""
        with workdir("ui-daemon-default") as path:
            work = os.path.join(path, "gradient_md")

            def body(work_dir, log_file_path, log):
                with open(log_file_path, "a", encoding="utf-8") as handle:
                    handle.write("hi\n")

            with mock.patch.object(ui, "_fork", None), captured():
                ui.daemonize(body, work)

            expected = os.path.join(work, "gradient_md.body.daemon.log")
            self.assertTrue(os.path.exists(expected),
                            f"默认日志路径应为 {expected}")

    def test_submission_disabled_never_forks_and_runs_inline(self):
        """skill Common Mistake 2：`--no-submit` 必须连守护一起挡掉（fork 一次都不能发生）。"""
        fork = _ForkRecorder()
        calls = []
        ui.set_submit_enabled(False)

        with workdir("ui-daemon-nosubmit") as path:
            log_path = os.path.join(path, "dry.log")
            with mock.patch.object(ui, "_fork", fork), captured() as buf:
                result = ui.daemonize(self._spy(calls), ".", log_file=log_path)

            self.assertEqual(fork.calls, 0, "--no-submit 下绝不 fork")
            self.assertIsNone(result)
            self.assertEqual(len(calls), 1, "演练模式仍然当轮同步执行回调")
            self.assertEqual(calls[0][1], log_path)
            self.assertIn("提交开关已关闭", buf.getvalue())
            self.assertTrue(os.path.exists(log_path))

    def test_parent_returns_before_the_grandchild_body_runs(self):
        """父进程路径里不执行回调体：返回值必须先于孙进程工作出现。"""
        seen = []

        def body(work_dir, log_file_path, log):
            seen.append("body")

        with workdir("ui-daemon-order") as path:
            with mock.patch.object(ui, "_fork", _ForkRecorder(child_pid=99)), \
                 mock.patch.object(ui, "_setsid", lambda: None), \
                 mock.patch.object(ui, "_exit", mock.Mock()), captured():
                pid = ui.daemonize(body, ".", log_file=os.path.join(path, "o.log"))

            self.assertEqual(pid, 99)
            # 父分支返回时孙进程体尚未跑（真实分离场景里它有自己的进程）
            self.assertEqual(seen[:1], [], "父进程不该在返回前执行回调体")


# --------------------------------------------------------------------------
# 队列存活三态判定（`ui.job_is_running`）
# --------------------------------------------------------------------------
def _py_command(code):
    """把一段 Python 代码包成可注入的队列命令（与 test_slurm_injection.py 同一套 stub 机制）。"""
    return '"{}" -c "{}"'.format(sys.executable, code)


class JobIsRunningTests(unittest.TestCase):
    """`ui.job_is_running` 的四条判据（skill 的三态语义 + 空作业号）。"""

    def _ask(self, job_id, **env):
        with mock.patch.dict(os.environ, env), captured() as buf:
            answer = ui.job_is_running(job_id, retries=2, interval=0, sleep=lambda _s: None)
        return answer, buf.getvalue()

    def test_empty_job_id_is_not_running(self):
        for job_id in (None, "", "?"):
            with self.subTest(job_id=job_id):
                answer, _out = self._ask(job_id)
                self.assertFalse(answer)

    def test_invalid_job_id_is_not_running(self):
        answer, _out = self._ask(
            "4242",
            FLOW_SQUEUE_CMD=_py_command("print('slurm_load_jobs error: Invalid job id specified')"),
            FLOW_SACCT_CMD=_py_command("pass"),
        )
        self.assertFalse(answer, "Invalid job id = 作业已出队")

    def test_successful_query_without_the_job_is_not_running(self):
        answer, _out = self._ask(
            "7", FLOW_SQUEUE_CMD=_py_command("pass"), FLOW_SACCT_CMD=_py_command("pass"))
        self.assertFalse(answer)

    def test_active_job_is_running(self):
        answer, _out = self._ask(
            "7", FLOW_SQUEUE_CMD=_py_command("print('RUNNING')"),
            FLOW_SACCT_CMD=_py_command("pass"))
        self.assertTrue(answer)

    def test_failed_query_is_conservatively_running_with_a_warning(self):
        """查询本身失败：重试 retries 次后保守返回 True 并告警（绝不谎报完成）。"""
        slept = []
        with mock.patch.dict(os.environ, {"FLOW_SQUEUE_CMD": "no-such-queue-binary-xyz",
                                          "FLOW_SACCT_CMD": "no-such-queue-binary-xyz"}):
            with captured() as buf:
                answer = ui.job_is_running("7", retries=2, interval=4, sleep=slept.append)

        self.assertTrue(answer, "查询失败必须保守判为仍在运行")
        self.assertEqual(slept, [4, 4], "重试次数 = retries")
        self.assertIn("队列查询连续 3 次失败", buf.getvalue())
        self.assertIn("保守判定", buf.getvalue())
        self.assertIn("仍在运行", buf.getvalue())

    def test_caller_supplied_retry_policy_is_honoured(self):
        slept = []
        with mock.patch.dict(os.environ, {"FLOW_SQUEUE_CMD": "no-such-queue-binary-xyz",
                                          "FLOW_SACCT_CMD": "no-such-queue-binary-xyz"}), captured():
            self.assertTrue(ui.job_is_running("7", retries=0, interval=9, sleep=slept.append))

        self.assertEqual(slept, [], "retries=0 表示只查一次")

    def test_job_is_finished_is_conservative_too(self):
        with mock.patch.dict(os.environ, {"FLOW_SQUEUE_CMD": "no-such-queue-binary-xyz",
                                          "FLOW_SACCT_CMD": "no-such-queue-binary-xyz"}), captured():
            self.assertFalse(ui.job_is_finished("7", retries=0, sleep=lambda _s: None),
                             "查询失败不得被视为已结束")

        with mock.patch.dict(os.environ, {"FLOW_SQUEUE_CMD": _py_command("print('COMPLETED')")}), captured():
            self.assertTrue(ui.job_is_finished("7", retries=0, sleep=lambda _s: None))


if __name__ == "__main__":
    unittest.main()
