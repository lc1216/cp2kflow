"""Slurm 作业层回归（Phase 4）：提交、状态判定、等待、批量分波。

全部通过替换 slurm._run 完成，不依赖真实集群，也不会真的 sleep。
"""

import os
import sys
import unittest
from unittest import mock

from core import slurm

from helpers import captured, workdir, write


class FakeCompleted:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _empty_query_command():
    """一个"跑得起来、但什么都不输出"的队列命令 stub（= 查询成功但无记录）。

    用仓库既有的 `FLOW_SQUEUE_CMD` / `FLOW_SACCT_CMD` 注入机制（见 test_slurm_injection.py），
    这样"查不到"走的是**真实子进程**，与"查询失败（命令不存在）"彻底分开。
    """
    return '"{}" -c "pass"'.format(sys.executable)


def make_runner(*, squeue="", sacct="", sbatch_stdout="Submitted batch job 4242",
                sbatch_rc=0, missing=None):
    """造一个假的 slurm._run；missing 里的命令返回 None（模拟没装/不可用）。"""
    calls = []
    missing = set(missing or ())

    def fake_run(cmd, cwd=None):
        calls.append((list(cmd), cwd))
        program = cmd[0]
        if program in missing:
            return None
        if program == slurm.SQUEUE_CMD:
            return FakeCompleted(0, squeue)
        if program == slurm.SACCT_CMD:
            return FakeCompleted(0, sacct)
        if program == slurm.SBATCH_CMD:
            return FakeCompleted(sbatch_rc, sbatch_stdout, "" if sbatch_rc == 0 else "sbatch: error")
        if program == slurm.SCANCEL_CMD:
            return FakeCompleted(0, "")
        return None

    return fake_run, calls


class SubmitTests(unittest.TestCase):
    def test_submit_parses_job_id(self):
        fake_run, calls = make_runner()
        with workdir("slurm-submit"):
            write("cp2k_slurm.sh", "#!/bin/bash\n")
            with mock.patch.object(slurm, "_run", fake_run), captured() as buf:
                job_id = slurm.submit(".")

        self.assertEqual(job_id, "4242")
        self.assertEqual(calls[0][0][0], "sbatch")
        self.assertIn("Job ID: 4242", buf.getvalue())

    def test_missing_script_is_reported(self):
        fake_run, calls = make_runner()
        with workdir("slurm-no-script"):
            with mock.patch.object(slurm, "_run", fake_run), captured() as buf:
                job_id = slurm.submit(".")

        self.assertIsNone(job_id)
        self.assertEqual(calls, [], "脚本不存在时不应调用 sbatch")
        self.assertIn("未找到提交脚本", buf.getvalue())

    def test_dependency_and_array_flags(self):
        args = slurm.build_submit_args("cp2k_slurm.sh", dependency=["11", "22"], array="0-4%2")

        self.assertEqual(args, ["sbatch", "--dependency=afterok:11:22", "--array=0-4%2", "cp2k_slurm.sh"])

    def test_dry_run_prints_command_and_does_not_submit(self):
        fake_run, calls = make_runner()
        with mock.patch.object(slurm, "_run", fake_run), captured() as buf, workdir("slurm-dry"):
            write("cp2k_slurm.sh", "#!/bin/bash\n")
            job_id = slurm.submit(".", dry_run=True)

        self.assertIsNone(job_id)
        self.assertEqual(calls, [])
        self.assertIn("[只生成]", buf.getvalue())      # 命令行开关现在叫 --no-submit
        self.assertIn("sbatch cp2k_slurm.sh", buf.getvalue())

    def test_missing_sbatch_is_reported(self):
        fake_run, _ = make_runner(missing={"sbatch"})
        with workdir("slurm-nosbatch"):
            write("cp2k_slurm.sh", "#!/bin/bash\n")
            with mock.patch.object(slurm, "_run", fake_run), captured() as buf:
                job_id = slurm.submit(".")

        self.assertIsNone(job_id)
        self.assertIn("无法执行 sbatch", buf.getvalue())
        self.assertIn("--no-submit", buf.getvalue())

    def test_failed_submission_shows_stderr(self):
        fake_run, _ = make_runner(sbatch_rc=1)
        with workdir("slurm-failsubmit"):
            write("cp2k_slurm.sh", "#!/bin/bash\n")
            with mock.patch.object(slurm, "_run", fake_run), captured() as buf:
                job_id = slurm.submit(".")

        self.assertIsNone(job_id)
        self.assertIn("提交失败", buf.getvalue())


class JobStateTests(unittest.TestCase):
    def test_squeue_state_wins(self):
        fake_run, _ = make_runner(squeue="RUNNING\n", sacct="COMPLETED\n")
        with mock.patch.object(slurm, "_run", fake_run):
            self.assertEqual(slurm.job_state("7"), "RUNNING")
            self.assertTrue(slurm.job_is_active("7"))
            self.assertFalse(slurm.job_is_finished("7"))

    def test_sacct_is_used_when_not_in_queue(self):
        fake_run, _ = make_runner(squeue="", sacct="FAILED\n")
        with mock.patch.object(slurm, "_run", fake_run):
            self.assertEqual(slurm.job_state("7"), "FAILED")
            self.assertTrue(slurm.job_is_finished("7"))
            self.assertFalse(slurm.job_is_active("7"))

    def test_unknown_when_nothing_found(self):
        fake_run, _ = make_runner(squeue="", sacct="")
        with mock.patch.object(slurm, "_run", fake_run):
            self.assertEqual(slurm.job_state("7"), slurm.UNKNOWN_STATE)

    def test_squeue_missing_does_not_crash(self):
        fake_run, _ = make_runner(missing={"squeue", "sacct"})
        with mock.patch.object(slurm, "_run", fake_run):
            self.assertEqual(slurm.job_state("7"), slurm.UNKNOWN_STATE)

    def test_job_report_uses_sacct(self):
        fake_run, _ = make_runner(sacct="4242  FAILED  1:0  00:12:34\n")
        with mock.patch.object(slurm, "_run", fake_run):
            report = slurm.job_report("4242")

        self.assertIn("4242", report)
        self.assertIn("FAILED", report)


class WaitForTests(unittest.TestCase):
    def test_returns_immediately_when_finished(self):
        slept = []
        states = iter(["COMPLETED", "COMPLETED"])
        with mock.patch.object(slurm, "job_state", lambda jid: next(states)):
            result = slurm.wait_for(["1", "2"], sleep=slept.append)

        self.assertFalse(result.timed_out)
        self.assertTrue(result.all_successful())
        self.assertEqual(slept, [], "已结束就不该再睡")

    def test_unknown_needs_grace_cycles(self):
        """连续 grace 次**查询成功但查不到**（队列空、sacct 也空）才算结束。

        注意与下一条的区别：这里 `job_state` 与两条队列查询**都成功**（只是没有记录），
        所以走的是"宽限期"路径；查询**失败**则完全不消耗宽限次数。
        """
        slept = []
        clock = iter([0.0, 0.0, 0.0, 0.0])
        with mock.patch.object(slurm, "job_state", lambda jid: slurm.UNKNOWN_STATE), \
             mock.patch.dict(os.environ,
                             {"FLOW_SQUEUE_CMD": _empty_query_command(),
                              "FLOW_SACCT_CMD": _empty_query_command()}), \
             mock.patch.object(slurm.time, "monotonic", lambda: next(clock)):
            result = slurm.wait_for(["1"], grace_cycles=2, poll_seconds=5, sleep=slept.append)

        self.assertEqual(slept, [5], "第一次 UNKNOWN 应先等待一次再复查")
        self.assertFalse(result.timed_out)

    def test_query_failure_does_not_end_the_wait_as_finished(self):
        """**本次语义变更的核心**：查询本身失败 ≠ 作业跑完了。

        旧行为：`job_state` 的 UNKNOWN（无论是"查不到"还是"查询失败"）连续 grace 次
        就被当成"作业已离开队列"，`wait_for` 返回 `timed_out=False` —— 控制节点抖动
        会让后处理读到半成品。新行为：查询失败不消耗宽限次数、只告警并继续等，
        出口是 `timeout` 或"连续失败轮数上限"，**且必须标成 timed_out=True**。
        """
        fake_run, calls = make_runner(missing={"squeue", "sacct"})
        slept = []
        clock = iter([0.0, 100.0, 100.0, 100.0])
        with mock.patch.object(slurm, "_run", fake_run), \
             mock.patch.object(slurm.time, "monotonic", lambda: next(clock)), \
             captured() as buf:
            result = slurm.wait_for(["7"], poll_seconds=3, grace_cycles=1, timeout=30,
                                    query_failure_limit=1, sleep=slept.append)

            self.assertTrue(result.timed_out, "查询失败不能结束等待，只能超时/失败上限收尾")
            self.assertEqual(result.states, {"7": slurm.UNKNOWN_STATE})
            self.assertFalse(result.all_successful())
            self.assertEqual(slept, [], "查询失败不消耗宽限次数：grace_cycles=1 时直接走失败上限")
            self.assertIn("队列查询失败", buf.getvalue())
            self.assertIn("保守判定", buf.getvalue())
            self.assertIn("停止等待", buf.getvalue())
        self.assertTrue(calls, "查询失败期间仍应继续轮询队列")

    def test_query_failure_budget_is_separate_from_grace_cycles(self):
        """查询失败有独立预算：同一轮里"查不到"的宽限照样生效，失败则不消耗宽限。"""
        fake_run, _calls = make_runner(squeue="", sacct="")
        slept = []
        with mock.patch.object(slurm, "_run", fake_run), captured():
            result = slurm.wait_for(["7"], grace_cycles=3, poll_seconds=2, sleep=slept.append)

        self.assertFalse(result.timed_out, "查询成功但查不到：走宽限期，正常结束")
        self.assertEqual(slept, [2, 2], "grace_cycles=3 → 前两轮等待后复查")

    def test_query_failure_limit_stops_an_endless_daemon(self):
        """查询一直失败时守护进程仍然有限退出（不会被拖成僵尸，也不谎报完成）。"""
        fake_run, _calls = make_runner(missing={"squeue", "sacct"})
        slept = []
        with mock.patch.object(slurm, "_run", fake_run), captured() as buf:
            result = slurm.wait_for(["7"], poll_seconds=1, grace_cycles=5,
                                    query_failure_limit=3, sleep=slept.append)

        self.assertTrue(result.timed_out)
        self.assertEqual(slept, [1, 1], "失败 3 轮后停止（每轮之间等待一次）")
        self.assertIn("停止等待", buf.getvalue())
        self.assertIn("不能据此认为作业已完成", buf.getvalue())

    def test_timeout_while_still_running(self):
        clock = iter([0.0, 0.0, 100.0, 100.0, 100.0])
        slept = []
        with mock.patch.object(slurm, "job_state", lambda jid: "RUNNING"), \
             mock.patch.object(slurm.time, "monotonic", lambda: next(clock)):
            result = slurm.wait_for(["1"], poll_seconds=5, timeout=60, sleep=slept.append)

        self.assertTrue(result.timed_out)
        self.assertEqual(result.unfinished, ["1"])

    def test_failed_jobs_are_listed(self):
        with mock.patch.object(slurm, "job_state", lambda jid: "FAILED"):
            result = slurm.wait_for(["1"])

        self.assertEqual(result.failed, ["1"])
        self.assertFalse(result.all_successful())

    def test_on_tick_receives_states(self):
        seen = []
        with mock.patch.object(slurm, "job_state", lambda jid: "COMPLETED"):
            slurm.wait_for(["1"], on_tick=lambda states, elapsed: seen.append(dict(states)))

        self.assertEqual(seen, [{"1": "COMPLETED"}])

    def test_no_job_ids_returns_empty(self):
        result = slurm.wait_for([None, ""])

        self.assertEqual(result.states, {})
        self.assertFalse(result.timed_out)


class SubmitManyTests(unittest.TestCase):
    def test_submits_every_directory(self):
        with workdir("slurm-many") as root:
            for name in ("a", "b", "c"):
                write(f"{name}/cp2k_slurm.sh", "#!/bin/bash\n")

            with mock.patch.object(slurm, "submit",
                                   side_effect=lambda d, *a, **k: f"job-{os.path.basename(d)}") as m:
                result = slurm.submit_many([root + "/a", root + "/b", root + "/c"])

            self.assertEqual(m.call_count, 3)
            self.assertEqual(sorted(result.values()), ["job-a", "job-b", "job-c"])

    def test_max_parallel_waves_wait_between(self):
        dirs = [f"/tmp/grad_{i:02d}" for i in range(5)]
        waits = []

        with mock.patch.object(slurm, "submit", side_effect=lambda d, *a, **k: "j" + d[-2:]), \
             mock.patch.object(slurm, "wait_for",
                               side_effect=lambda ids, **kw: waits.append(list(ids)) or slurm.WaitResult(
                                   states={j: "COMPLETED" for j in ids})):
            slurm.submit_many(dirs, max_parallel=2)

        self.assertEqual(len(waits), 3)          # 2 + 2 + 1
        self.assertEqual([len(w) for w in waits], [2, 2, 1])

    def test_dry_run_submits_nothing(self):
        with mock.patch.object(slurm, "submit") as m, captured():
            result = slurm.submit_many(["/tmp/a", "/tmp/b"], dry_run=True)

        self.assertEqual(result, {"/tmp/a": None, "/tmp/b": None})
        self.assertEqual(m.call_count, 2)
        self.assertTrue(all(call.kwargs.get("dry_run") for call in m.call_args_list))


class CancelTests(unittest.TestCase):
    def test_cancel_ok(self):
        fake_run, calls = make_runner()
        with mock.patch.object(slurm, "_run", fake_run):
            self.assertTrue(slurm.cancel("4242"))

        self.assertEqual(calls[0][0][0], "scancel")


if __name__ == "__main__":
    unittest.main()
