"""`slurm` 的 INPUT_FILE 自动探测、生成阶段的缺失告警、cell/geo 的下一步提示。

背景（现场故障）：目录里只有 POSCAR 时 `slurm` 硬默认 `cp2k.inp`；随后 `cell` 只生成
`cell_opt.inp`（从不提交），用户 `sbatch cp2k_slurm.sh` 后在队列里立刻 exit 1。
这里把三件事钉死：默认值按目录内容/job.json 探测、缺输入在生成阶段就告警、
`cell`/`geo` 结束时明确告诉用户下一步该填哪个输入文件名。
"""

import builtins
import contextlib
import unittest
from unittest import mock

from cli import handlers, wizard
from cli.cli_args import REMOVED_FLAGS
from helpers import (
    CELL_OPT_ANSWERS_UZH,
    MULTIWFN_CP2K_TEMPLATE,
    captured,
    fake_cp2k_data,
    fake_multiwfn,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
    write_cp2k_trajectory,
    write_multiwfn_output,
    write_poscar,
)

from flows.opt import cell_opt, geo_opt


#: slurm 生成器的五个提问（profile / 输入 / 输出 / 作业名 / 只打印）全回车。
SLURM_ENTER_ANSWERS = ["", "", "", "", ""]

#: cell 的下一步提示（逐字断言：文件名必须是 cell_opt.inp，且只引导到 slurm）。
CELL_NEXT_STEP = ("➔ 下一步：python cp2kflow.py slurm      "
                  "# 输入文件名填 cell_opt.inp，再 sbatch cp2k_slurm.sh")
CELL_NEXT_STEP_NOTE = ("   （cell 只生成 cell_opt.inp，不提交作业；"
                       "提交前确认脚本里的 INPUT_FILE 是 cell_opt.inp。）")

#: geo 的下一步提示：文件名换成 geo_opt.inp，并说明它继承自 cell_opt.inp 母版。
GEO_NEXT_STEP = ("➔ 下一步：python cp2kflow.py slurm      "
                 "# 输入文件名填 geo_opt.inp，再 sbatch cp2k_slurm.sh")
GEO_NEXT_STEP_NOTE = ("   （geo 只生成 geo_opt.inp，不提交作业；"
                      "它继承自 cell_opt.inp 母版，两者都要在目录里。）")

#: 只有几何信息的最小 Multiwfn 产物（geo 缝合用）。
MULTIWFN_GEOMETRY_TEMPLATE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE ENERGY
&END GLOBAL
&FORCE_EVAL
  &SUBSYS
    &CELL
      A 6.00000000 0.00000000 0.00000000
      B 0.00000000 6.00000000 0.00000000
      C 0.00000000 0.00000000 6.00000000
    &END CELL
    &COORD
      Fe       0.25000000       0.25000000       0.25000000
      Cl       0.75000000       0.75000000       0.75000000
    &END COORD
  &END SUBSYS
&END FORCE_EVAL
"""


@contextlib.contextmanager
def _recorded_inputs(answers):
    """像 helpers.patched_inputs 一样喂答案，但同时记下每条 input() 的 prompt 文本。"""
    iterator = iter(answers)
    prompts = []
    original = builtins.input

    def fake_input(prompt=""):
        prompts.append(prompt)
        try:
            return next(iterator)
        except StopIteration:
            raise AssertionError("测试未预期到的 input() 调用: {!r}".format(prompt))

    builtins.input = fake_input
    try:
        yield prompts
    finally:
        builtins.input = original


def _run_slurm(answers=SLURM_ENTER_ANSWERS):
    """进程内跑一遍 `slurm` 生成器（一路回车），返回 (退出码, stdout, prompts, 脚本文本)。"""
    with mock.patch.object(wizard, "_prepare_command"), \
         _recorded_inputs(list(answers)) as prompts, captured() as buf:
        code = handlers._generate_slurm_script([])
    return code, buf.getvalue(), prompts, read("cp2k_slurm.sh")


def _cell_writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


def _geo_writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_GEOMETRY_TEMPLATE)


def _prepared_geo_session():
    """geo 的前置现场：POSCAR + cell_opt.inp 母版 + cell_opt 轨迹末帧。"""
    write_poscar()                                   # 原始结构（cell = 5.0）
    write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
    write_cp2k_trajectory(
        "cell_opt",
        cells=[(1, 0.0, (5.0, 0, 0, 0, 5.0, 0, 0, 0, 5.0)),
               (2, 10.0, (5.5, 0, 0, 0, 5.5, 0, 0, 0, 5.5))],
        frames=[[("Fe", 0.0, 0.0, 0.0), ("Cl", 1.0, 0.0, 0.0)],
                [("Fe", 0.05, 0.05, 0.05), ("Cl", 4.9, 4.9, 4.9)]],
    )


class DetectInputFileTests(unittest.TestCase):
    """六条探测优先级：既断言 `_detect_input_file` 的返回值，也断言"回车即默认"落盘结果。"""

    def _enter_through_default(self, expected_name):
        code, output, prompts, script = _run_slurm()
        self.assertEqual(code, 0)
        self.assertIn('INPUT_FILE="{}"'.format(expected_name), script)
        return output, prompts

    def test_cell_job_json_and_input_win(self):
        with workdir("detect-cell"):
            write("cell_opt.inp", "&GLOBAL\n")
            write("cell_opt.job.json", '{"workflow": "cell"}')
            write("cp2k.inp", "&GLOBAL\n")           # 第 4 条也命中 → 证明 job.json 优先

            self.assertEqual(handlers._detect_input_file("."),
                             ("cell_opt.inp", "自动探测：由 cell_opt.job.json 判定"))
            output, prompts = self._enter_through_default("cell_opt.inp")
            self.assertIn("[自动探测：由 cell_opt.job.json 判定]", prompts[1])
            self.assertIn("[默认 cell_opt.inp]", prompts[1])
            self.assertIn("✓ 输入文件已就位", output)

    def test_geo_job_json_and_input_win(self):
        with workdir("detect-geo"):
            write("geo_opt.inp", "&GLOBAL\n")
            write("geo_opt.job.json", '{"workflow": "geo"}')
            write("cp2k.inp", "&GLOBAL\n")

            self.assertEqual(handlers._detect_input_file("."),
                             ("geo_opt.inp", "自动探测：由 geo_opt.job.json 判定"))
            output, prompts = self._enter_through_default("geo_opt.inp")
            self.assertIn("[自动探测：由 geo_opt.job.json 判定]", prompts[1])
            self.assertIn("✓ 输入文件已就位", output)

    def test_aimd_job_json_and_input_win(self):
        with workdir("detect-aimd"):
            write("aimd.inp", "&GLOBAL\n")
            write("aimd.job.json", '{"workflow": "aimd"}')
            write("cp2k.inp", "&GLOBAL\n")

            self.assertEqual(handlers._detect_input_file("."),
                             ("aimd.inp", "自动探测：由 aimd.job.json 判定"))
            output, prompts = self._enter_through_default("aimd.inp")
            self.assertIn("[自动探测：由 aimd.job.json 判定]", prompts[1])
            self.assertIn("✓ 输入文件已就位", output)

    def test_plain_cp2k_inp_is_used_when_present(self):
        with workdir("detect-plain"):
            write("cp2k.inp", "&GLOBAL\n")

            self.assertEqual(handlers._detect_input_file("."),
                             ("cp2k.inp", "自动探测：目录里有 cp2k.inp"))
            output, prompts = self._enter_through_default("cp2k.inp")
            self.assertIn("[自动探测：目录里有 cp2k.inp]", prompts[1])
            self.assertIn("✓ 输入文件已就位", output)

    def test_single_unrelated_inp_is_used_without_job_json(self):
        with workdir("detect-single"):
            write("foo.inp", "&GLOBAL\n")

            self.assertEqual(handlers._detect_input_file("."),
                             ("foo.inp", "目录里唯一的 .inp"))
            output, prompts = self._enter_through_default("foo.inp")
            self.assertIn("[目录里唯一的 .inp]", prompts[1])
            self.assertIn("✓ 输入文件已就位", output)

    def test_two_unrelated_inp_files_fall_back_to_cp2k_inp(self):
        with workdir("detect-ambiguous"):
            write("alpha.inp", "&GLOBAL\n")
            write("beta.inp", "&GLOBAL\n")

            self.assertEqual(handlers._detect_input_file("."), ("cp2k.inp", "默认"))
            output, prompts = self._enter_through_default("cp2k.inp")
            self.assertIn("[默认]", prompts[1])
            self.assertIn("⚠️  [警告] 目标目录里没有 cp2k.inp", output)

    def test_stale_job_json_without_its_input_is_ignored(self):
        """job.json 只有在对应 .inp 真的存在时才采信（过期凭证不许指路）。"""
        with workdir("detect-stale-jobjson"):
            write("cell_opt.job.json", '{"workflow": "cell"}')
            write("bar.inp", "&GLOBAL\n")

            self.assertEqual(handlers._detect_input_file("."),
                             ("bar.inp", "目录里唯一的 .inp"))

    def test_missing_target_directory_falls_back_to_cp2k_inp(self):
        self.assertEqual(handlers._detect_input_file("no-such-dir"),
                         ("cp2k.inp", "默认"))


class InputPresenceReportTests(unittest.TestCase):
    """缺输入必须在**生成阶段**大声告警；存在则给一行确认——但不阻断、不追问。"""

    def test_missing_input_warns_before_writing_the_script(self):
        with workdir("presence-missing"):
            code, output, prompts, script = _run_slurm()

            self.assertEqual(code, 0, "缺输入不阻断生成：脚本仍要落盘，只是当场告警")
            self.assertIn("⚠️  [警告] 目标目录里没有 cp2k.inp", output)
            self.assertIn("该脚本一旦提交会在队列里立刻 exit 1。", output)
            self.assertIn("先运行对应的生成命令（例如 `python cp2kflow.py cell`）", output)
            self.assertIn("这里填的就是脚本里的 INPUT_FILE，可重新运行本命令修正", output)
            self.assertNotIn("✓ 输入文件已就位", output)
            self.assertIn('INPUT_FILE="cp2k.inp"', script)
            # 告警不新增提问：答案序列仍是固定的五条
            self.assertEqual(len(prompts), 5)

    def test_present_input_is_confirmed_without_warning(self):
        with workdir("presence-present"):
            write("cp2k.inp", "&GLOBAL\n")
            code, output, prompts, script = _run_slurm()

            self.assertEqual(code, 0)
            self.assertIn("✓ 输入文件已就位", output)
            self.assertIn("cp2k.inp", output)
            self.assertNotIn("⚠️  [警告]", output)
            self.assertEqual(len(prompts), 5)

    def test_answer_that_names_a_missing_file_is_reported_verbatim(self):
        """用户手填的名字同样要当场对账（不是只看探测到的默认值）。"""
        with workdir("presence-typed"):
            write("cp2k.inp", "&GLOBAL\n")
            code, output, prompts, script = _run_slurm(["", "myspecial.inp", "", "", ""])

            self.assertEqual(code, 0)
            self.assertIn("⚠️  [警告] 目标目录里没有 myspecial.inp", output)
            self.assertIn('INPUT_FILE="myspecial.inp"', script)
            self.assertIn('OUTPUT_FILE="myspecial.out"', script,
                          "输出文件默认值仍由输入文件名派生")


class NextStepHintTests(unittest.TestCase):
    """`cell` / `geo` 结束后必须给出"下一步 + 准确文件名"，且不得提任何已取消开关。"""

    @staticmethod
    def _tail(output, count=2):
        return [line for line in output.splitlines() if line.strip()][-count:]

    def _assert_no_removed_switch(self, lines):
        text = "\n".join(lines)
        for flag in REMOVED_FLAGS:
            self.assertNotIn(flag, text, "下一步提示里不该出现已取消的开关 {}".format(flag))

    def test_cell_prints_next_step_with_its_input_name(self):
        with workdir("hint-cell"), fake_cp2k_data():
            write_poscar()
            with fake_multiwfn(_cell_writer), patched_inputs(CELL_OPT_ANSWERS_UZH):
                _, output = run_silently(cell_opt.run_cell_opt_workflow)

        tail = self._tail(output)
        self.assertEqual(tail, [CELL_NEXT_STEP, CELL_NEXT_STEP_NOTE])
        self.assertIn("cell_opt.inp", tail[0])
        self.assertIn("不提交作业", output)
        self._assert_no_removed_switch(tail)

    def test_geo_prints_next_step_with_its_input_name(self):
        with workdir("hint-geo"):
            _prepared_geo_session()
            with fake_multiwfn(_geo_writer):
                _, output = run_silently(geo_opt.run_geo_opt_workflow)

        tail = self._tail(output)
        self.assertEqual(tail, [GEO_NEXT_STEP, GEO_NEXT_STEP_NOTE])
        self.assertIn("geo_opt.inp", tail[0])
        self.assertIn("cell_opt.inp", tail[1], "要说明 geo 继承自 cell_opt.inp 母版")
        self.assertIn("不提交作业", output)
        self._assert_no_removed_switch(tail)


if __name__ == "__main__":
    unittest.main()
