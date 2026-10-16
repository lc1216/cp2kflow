"""队列命令注入（FLOW_SBATCH_CMD / FLOW_SQUEUE_CMD / FLOW_SACCT_CMD）：离线走**真实**提交路径。

与 `test_slurm_jobs.py` 的分工（后者一个字符都不改）：

- `test_slurm_jobs.py`：替换 `slurm._run` / `slurm.submit`，覆盖编排、分波、状态分支；
- 本文件：**既不替换 `_run`、也不 mock `slurm.submit`**，只把队列命令指向真正的 stub 进程，
  于是 `cwd=work_dir`、Job ID 解析、退出码处理、状态查询全部跑在真实代码 + 真实子进程上。

stub 机制（Windows 本机与 Linux CI 通用；两种都覆盖，互为补充）：

1. `FLOW_SBATCH_CMD = sys.executable` + `script_name="stub_sbatch.py"`
   —— `submit()` 会把脚本名作为最后一个参数递给它，于是 stub 是一次真进程调用；
   脚本名是**相对路径**，只有 `cwd` 真的等于工作目录时才找得到，cwd 契约因此被钉死。
2. `FLOW_SBATCH_CMD = '"<python>" -c "<代码>"'`（见 `_py_command`）
   —— 覆盖"注入的命令可以带参数"：Windows 走 `posix=False` + 剥外层引号，
   Linux CI 走 `shlex` 的 POSIX 分支（`_split_command(..., posix=True)` 单独断言）。
"""

import os
import sys
import unittest
from unittest import mock

from core import slurm
import ui

from helpers import captured, read, workdir, write


STUB_SBATCH = """\
import os

with open('sbatch_called.marker', 'w', encoding='utf-8') as fh:
    fh.write(os.getcwd())
print('Submitted batch job 4242')
"""

STUB_SBATCH_NO_JOB_ID = """\
import os

with open('sbatch_called.marker', 'w', encoding='utf-8') as fh:
    fh.write(os.getcwd())
"""

STUB_SBATCH_FAILS = """\
import os
import sys

with open('sbatch_called.marker', 'w', encoding='utf-8') as fh:
    fh.write(os.getcwd())
sys.exit(3)
"""

MARKER = "sbatch_called.marker"


def _py_command(code):
    """把一段 Python 代码包成可注入的命令串（带参数，只用单引号，跨平台安全）。"""
    return '"{}" -c "{}"'.format(sys.executable, code)


def _same_path(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


class CommandAccessorTests(unittest.TestCase):
    """三个访问器 + 环境变量名 + 默认值（不碰子进程）。"""

    ENV_VARS = ("FLOW_SBATCH_CMD", "FLOW_SQUEUE_CMD", "FLOW_SACCT_CMD")

    def test_env_var_names_are_the_documented_ones(self):
        self.assertEqual(slurm.ENV_SBATCH_CMD, "FLOW_SBATCH_CMD")
        self.assertEqual(slurm.ENV_SQUEUE_CMD, "FLOW_SQUEUE_CMD")
        self.assertEqual(slurm.ENV_SACCT_CMD, "FLOW_SACCT_CMD")

    def test_defaults_are_todays_binaries(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in self.ENV_VARS:
                os.environ.pop(name, None)

            self.assertEqual(slurm.sbatch_command(), "sbatch")
            self.assertEqual(slurm.squeue_command(), "squeue")
            self.assertEqual(slurm.sacct_command(), "sacct")
            # 默认路径下 argv 与改动前完全一致
            self.assertEqual(slurm.build_submit_args("cp2k_slurm.sh"), ["sbatch", "cp2k_slurm.sh"])

    def test_env_var_is_read_at_call_time(self):
        with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": "/opt/stub/sbatch",
                                          "FLOW_SQUEUE_CMD": "/opt/stub/squeue",
                                          "FLOW_SACCT_CMD": "/opt/stub/sacct"}):
            self.assertEqual(slurm.sbatch_command(), "/opt/stub/sbatch")
            self.assertEqual(slurm.squeue_command(), "/opt/stub/squeue")
            self.assertEqual(slurm.sacct_command(), "/opt/stub/sacct")

            # 设置后再读一次仍然生效（= 调用时读，不是 import 时读死）
            os.environ["FLOW_SBATCH_CMD"] = "/opt/stub/sbatch-v2"
            self.assertEqual(slurm.sbatch_command(), "/opt/stub/sbatch-v2")
            self.assertEqual(slurm.build_submit_args("cp2k_slurm.sh"),
                             ["/opt/stub/sbatch-v2", "cp2k_slurm.sh"])

    def test_empty_value_falls_back_to_the_default(self):
        with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": "", "FLOW_SQUEUE_CMD": "",
                                          "FLOW_SACCT_CMD": ""}):
            self.assertEqual(slurm.sbatch_command(), "sbatch")
            self.assertEqual(slurm.squeue_command(), "squeue")
            self.assertEqual(slurm.sacct_command(), "sacct")

    def test_monkeypatching_the_accessor_is_enough(self):
        with mock.patch.object(slurm, "sbatch_command", lambda: "my-sbatch"):
            self.assertEqual(slurm.build_submit_args("cp2k_slurm.sh"), ["my-sbatch", "cp2k_slurm.sh"])

    def test_available_follows_the_injected_command(self):
        with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": sys.executable}):
            self.assertTrue(slurm.available(), "注入了真实可执行文件就该判定为可用")
        with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": "no-such-queue-binary-xyz"}):
            self.assertFalse(slurm.available())

    def test_split_command_keeps_the_interpreter_path_intact(self):
        """默认分支（本机按平台选择）必须原样保住可执行文件路径。"""
        command = _py_command("print('x')")

        self.assertEqual(slurm._split_command(command), [sys.executable, "-c", "print('x')"])

    def test_split_command_posix_branch_is_what_linux_ci_runs(self):
        """Linux CI 上 `os.name != 'nt'`，走的就是这条 POSIX 分支。"""
        self.assertEqual(slurm._split_command('"/opt/py 3/bin/python3" -c "print(1)"', posix=True),
                         ["/opt/py 3/bin/python3", "-c", "print(1)"])
        self.assertEqual(slurm._split_command("sbatch", posix=True), ["sbatch"])

    def test_split_command_windows_branch_does_not_eat_backslashes(self):
        """Windows 上 POSIX 语义会把 `D:\\path` 的反斜杠当转义吃掉，故用剥引号分支。"""
        self.assertEqual(slurm._split_command('"D:\\anaconda\\envs\\ml\\python.exe" -c "print(1)"',
                                              posix=False),
                         ["D:\\anaconda\\envs\\ml\\python.exe", "-c", "print(1)"])


class RealSubmitPathTests(unittest.TestCase):
    """真实提交路径：真子进程、真 cwd、真退出码（不 mock slurm.submit / slurm._run）。"""

    def test_parses_job_id_and_runs_in_the_work_dir(self):
        with workdir("inject-submit") as path:
            write("stub_sbatch.py", STUB_SBATCH)
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": sys.executable}):
                with captured() as buf:
                    job_id = slurm.submit(".", script_name="stub_sbatch.py")

                self.assertEqual(job_id, "4242")
                self.assertIn("Job ID: 4242", buf.getvalue())
                # stub 用相对路径写标记：落到工作目录 == 子进程 cwd 就是工作目录
                self.assertTrue(os.path.exists(MARKER), "stub 没被调用（或 cwd 不是工作目录）")
                self.assertTrue(_same_path(read(MARKER), path),
                                "stub 打印的 cwd 必须等于工作目录: {} != {}".format(read(MARKER), path))

    def test_injected_command_may_carry_arguments(self):
        """`FLOW_SBATCH_CMD` 允许是带参数的命令串（`python -c "..."`）。"""
        code = ("import os;"
                "open('sbatch_called.marker','w').write(os.getcwd());"
                "print('Submitted batch job 4242')")
        with workdir("inject-args") as path:
            write("cp2k_slurm.sh", "#!/bin/bash\n")
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": _py_command(code)}):
                with captured() as buf:
                    job_id = slurm.submit(".")

                self.assertEqual(job_id, "4242")
                self.assertIn("Job ID: 4242", buf.getvalue())
                self.assertTrue(os.path.exists(MARKER))
                self.assertTrue(_same_path(read(MARKER), path))

    def test_nonzero_exit_yields_none(self):
        with workdir("inject-exit3") as path:
            write("stub_sbatch.py", STUB_SBATCH_FAILS)
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": sys.executable}):
                with captured() as buf:
                    job_id = slurm.submit(".", script_name="stub_sbatch.py")

                self.assertIsNone(job_id)
                self.assertTrue(os.path.exists(MARKER), "stub 应该真的跑过")
            self.assertIn("提交失败", buf.getvalue())
            self.assertTrue(_same_path(read(os.path.join(path, MARKER)), path))

    def test_output_without_job_id_yields_none(self):
        with workdir("inject-nojid") as path:
            write("stub_sbatch.py", STUB_SBATCH_NO_JOB_ID)
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": sys.executable}):
                with captured() as buf:
                    job_id = slurm.submit(".", script_name="stub_sbatch.py")

                self.assertIsNone(job_id)
                self.assertTrue(os.path.exists(MARKER))

            self.assertIn("无法从 sbatch 输出解析 Job ID", buf.getvalue())

    def test_unrunnable_command_yields_none_and_names_the_injected_command(self):
        with workdir("inject-missing"):
            write("cp2k_slurm.sh", "#!/bin/bash\n")
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": "no-such-queue-binary-xyz"}):
                with captured() as buf:
                    job_id = slurm.submit(".")

            self.assertIsNone(job_id)
            self.assertIn("无法执行 no-such-queue-binary-xyz", buf.getvalue())
            self.assertIn("--no-submit", buf.getvalue())


class SubmitSwitchTests(unittest.TestCase):
    """`--no-submit` / `dry_run=True` 必须在真实派发**之前**拦截（stub 一次都不能被调用）。"""

    def test_dry_run_never_invokes_the_stub(self):
        with workdir("inject-dry") as path:
            write("stub_sbatch.py", STUB_SBATCH)
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": sys.executable}):
                with captured() as buf:
                    job_id = slurm.submit(".", script_name="stub_sbatch.py", dry_run=True)

                self.assertIsNone(job_id)
                self.assertFalse(os.path.exists(MARKER), "dry_run 不该调用 sbatch")
                self.assertFalse(os.path.exists(os.path.join(path, MARKER)))
            self.assertIn("[只生成]", buf.getvalue())

    def test_submit_many_dry_run_never_invokes_the_stub(self):
        with workdir("inject-many-dry") as path:
            for name in ("a", "b"):
                write("{}/stub_sbatch.py".format(name), STUB_SBATCH)
            dirs = [os.path.join(path, "a"), os.path.join(path, "b")]
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": sys.executable}):
                with captured() as buf:
                    result = slurm.submit_many(dirs, script_name="stub_sbatch.py", dry_run=True)

                self.assertEqual(result, {d: None for d in dirs})
                self.assertFalse(os.path.exists(os.path.join(dirs[0], MARKER)))
                self.assertFalse(os.path.exists(os.path.join(dirs[1], MARKER)))
            self.assertEqual(buf.getvalue().count("[只生成]"), 2)

    def test_ui_no_submit_never_invokes_the_stub(self):
        """`ui` 层的 `--no-submit` 等价路径（`dry_run=True`）同样在派发前短路。"""
        with workdir("inject-ui-dry") as path:
            write("stub_sbatch.py", STUB_SBATCH)
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": sys.executable}):
                with captured() as buf:
                    job_id = ui.submit_task(".", dry_run=True, script="stub_sbatch.py")

                self.assertIsNone(job_id)
                self.assertFalse(os.path.exists(MARKER), "--no-submit 不该调用 sbatch")
                self.assertFalse(os.path.exists(os.path.join(path, MARKER)))
            self.assertIn("未提交", buf.getvalue())

    def test_ui_submit_false_never_invokes_the_stub(self):
        with workdir("inject-ui-false") as path:
            write("stub_sbatch.py", STUB_SBATCH)
            with mock.patch.dict(os.environ, {"FLOW_SBATCH_CMD": sys.executable}):
                with captured() as buf:
                    job_id = ui.submit_task(".", submit=False, script="stub_sbatch.py")

                self.assertIsNone(job_id)
                self.assertFalse(os.path.exists(MARKER))
                self.assertFalse(os.path.exists(os.path.join(path, MARKER)))
            self.assertIn("未提交", buf.getvalue())


class InjectedJobStateTests(unittest.TestCase):
    """`FLOW_SQUEUE_CMD` / `FLOW_SACCT_CMD` 注入下的 `job_state`（三种既有语义逐条证明）。

    注意：本仓库**没有** `job_is_running(job_id, retries, interval)` 这个函数，
    对应能力由 `job_state` + `job_is_active` + `wait_for(grace_cycles=...)` 组合提供，
    且第三种语义（查询本身失败 → 保守判为在跑 + 重试）**与 skill 的契约不一致**——
    下面只证明现有行为，不改行为。
    """

    def test_squeue_state_is_injected_and_used(self):
        with mock.patch.dict(os.environ,
                             {"FLOW_SQUEUE_CMD": _py_command("print('RUNNING')"),
                              "FLOW_SACCT_CMD": _py_command("print('COMPLETED')")}):
            self.assertEqual(slurm.job_state("7"), "RUNNING")
            self.assertTrue(slurm.job_is_active("7"))
            self.assertFalse(slurm.job_is_finished("7"))

    def test_sacct_fallback_is_injected_and_used(self):
        with mock.patch.dict(os.environ,
                             {"FLOW_SQUEUE_CMD": _py_command("pass"),
                              "FLOW_SACCT_CMD": _py_command("print('COMPLETED')")}):
            self.assertEqual(slurm.job_state("7"), "COMPLETED")
            self.assertTrue(slurm.job_is_finished("7"))
            self.assertFalse(slurm.job_is_active("7"))

    def test_invalid_job_id_means_not_running(self):
        """情形 1：`Invalid job id` → **不在跑**。

        现有实现**没有**对这句话做特判：squeue 退出码 0 且输出非空时，它把该行
        原样大写后当成状态返回（`'SLURM_LOAD_JOBS ERROR: INVALID JOB ID SPECIFIED'`）。
        契约层面（"不在跑"）成立，状态字符串层面与 skill 的 `job_is_running` 不同。
        """
        with mock.patch.dict(os.environ,
                             {"FLOW_SQUEUE_CMD": _py_command(
                                 "print('slurm_load_jobs error: Invalid job id specified')"),
                              "FLOW_SACCT_CMD": _py_command("pass")}):
            state = slurm.job_state("4242")

            self.assertEqual(state, "SLURM_LOAD_JOBS ERROR: INVALID JOB ID SPECIFIED")
            self.assertNotIn(state, slurm.ACTIVE_STATES)
            self.assertNotIn(state, slurm.FINISHED_STATES)
            self.assertFalse(slurm.job_is_active("4242"), "Invalid job id 必须是'不在跑'")
            self.assertFalse(slurm.job_is_finished("4242"))

    def test_invalid_job_id_with_slurm_exit_code_1_means_not_running(self):
        """情形 1 的真实形态：真实 squeue 是非 0 退出 → 回落 sacct，两个都空 → UNKNOWN。"""
        with mock.patch.dict(os.environ,
                             {"FLOW_SQUEUE_CMD": _py_command("import sys; sys.exit(1)"),
                              "FLOW_SACCT_CMD": _py_command("pass")}):
            self.assertEqual(slurm.job_state("4242"), slurm.UNKNOWN_STATE)
            self.assertFalse(slurm.job_is_active("4242"))

    def test_empty_lists_mean_not_running(self):
        """情形 2：队列空、sacct 也空 → **不在跑**（UNKNOWN，不是 active）。"""
        with mock.patch.dict(os.environ,
                             {"FLOW_SQUEUE_CMD": _py_command("pass"),
                              "FLOW_SACCT_CMD": _py_command("pass")}):
            self.assertEqual(slurm.job_state("7"), slurm.UNKNOWN_STATE)
            self.assertFalse(slurm.job_is_active("7"))
            self.assertFalse(slurm.job_is_finished("7"))

    def test_query_failure_is_not_conservative_but_wait_for_retries(self):
        """情形 3（查询本身失败）：**与 skill 契约不同**，这里只证明现状。

        - `job_is_active` 返回 `False`（**不是**保守的 True）；
        - `wait_for` 会按 `grace_cycles` 重试（每次之间 `sleep(poll_seconds)`），
          宽限用尽后直接把作业当成"已离开队列"返回（`timed_out=False`）。
        也就是说控制节点抖动时可能被误判成"跑完了"。按任务要求**不修改行为**。
        """
        env = {"FLOW_SQUEUE_CMD": "no-such-queue-binary-xyz",
               "FLOW_SACCT_CMD": "no-such-queue-binary-xyz"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(slurm.job_state("7"), slurm.UNKNOWN_STATE)
            self.assertFalse(slurm.job_is_active("7"),
                             "现有实现查询失败时并不保守返回'在跑'")

            slept = []
            result = slurm.wait_for(["7"], poll_seconds=7, grace_cycles=3, sleep=slept.append)

            self.assertEqual(slept, [7, 7], "UNKNOWN 每轮都要重试一次再复查")
            self.assertFalse(result.timed_out)
            self.assertEqual(result.states, {"7": slurm.UNKNOWN_STATE})
            self.assertFalse(result.all_successful())

    def test_query_failure_does_not_loop_forever(self):
        """重试有上限：不会因为查询一直失败而无限轮询。"""
        with mock.patch.dict(os.environ,
                            {"FLOW_SQUEUE_CMD": "no-such-queue-binary-xyz",
                              "FLOW_SACCT_CMD": "no-such-queue-binary-xyz"}):
            slept = []
            slurm.wait_for(["7"], poll_seconds=1, grace_cycles=1, sleep=slept.append)

            self.assertEqual(slept, [], "grace_cycles=1 时第一轮 UNKNOWN 就返回")

    def test_job_report_uses_the_injected_sacct(self):
        with mock.patch.dict(os.environ,
                             {"FLOW_SACCT_CMD": _py_command(
                                 "print('4242  FAILED  1:0  00:12:34')")}):
            report = slurm.job_report("4242")

        self.assertIn("4242", report)
        self.assertIn("FAILED", report)


if __name__ == "__main__":
    unittest.main()
