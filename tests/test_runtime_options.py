"""已取消的环境变量 → 按需提问 / 运行时选项 / spec options 的回归。

本次改动的三条通道，这里各守一遍：

1. **大声点名 + 忽略**：设了 `CP2KFLOW_*` 就在命令开始时逐条警告，且**不再生效**；
2. **按需提问**：data 目录只在自动探测失败时问、Multiwfn 只在不在 PATH 上时问、
   自定义 MAG/U 表与自定义 profile 先问 y/N（默认 N，回车即现状）；
3. **非交互通道**：`spec` 的 `options` 写同名键即可驱动全部运行时选项，
   且只在本次运行内生效（跑完/异常后都恢复原值）。
"""

import builtins
import contextlib
import json
import os
import unittest
from unittest import mock

from helpers import (
    MULTIWFN_CP2K_TEMPLATE,
    RuntimeOptionIsolationMixin,
    TMP_ROOT,
    captured,
    fake_multiwfn,
    read,
    workdir,
    write,
    write_multiwfn_output,
    write_poscar,
)

import cp2kflow
import wizard
from core import config
from core import slurm
from core import slurmgen
from core import spec as core_spec

#: cell 的提问序列（spin 由 options 给出，故不含"是否自旋"那条；
#: 第 2/3 条是净电荷 CHARGE / 自旋多重度 MULTIPLICITY，都回车 = 不点名）
CELL_ANSWERS = ["1", "", "", "", "", "", "", "", "1", "1", ""]


def _data_dir(name, files=("BASIS_MOLOPT", "POTENTIAL", "BASIS_MOLOPT_UZH", "POTENTIAL_UZH")):
    root = os.path.join(TMP_ROOT, name)
    os.makedirs(root, exist_ok=True)
    for fname in files:
        with open(os.path.join(root, fname), "w", encoding="utf-8") as fh:
            fh.write("# fake data file for tests\n")
    return root


@contextlib.contextmanager
def recorded_inputs(answers):
    """可记录的 input() 替身：yield 出提问列表；答案不够立刻失败（不静默）。"""
    prompts = []
    it = iter(answers)
    original = builtins.input

    def fake_input(prompt=""):
        prompts.append(prompt)
        try:
            return next(it)
        except StopIteration:
            raise AssertionError("测试未预期到的 input() 调用: {!r}".format(prompt))

    builtins.input = fake_input
    try:
        yield prompts
    finally:
        builtins.input = original


def _asked(prompts, keyword):
    return any(keyword in prompt for prompt in prompts)


class CancelledEnvVarNoticeTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    """设了已取消的环境变量就必须**大声点名**，绝不静默忽略。"""

    CANCELLED = ("CP2KFLOW_DATA_DIR", "CP2K_DATA_DIR", "CP2KFLOW_MULTIWFN",
                 "CP2KFLOW_WALLTIME", "CP2KFLOW_TM_TABLE", "CP2KFLOW_SLURM_PROFILES",
                 "CP2KFLOW_DEBUG", "CP2KFLOW_LEGACY_POSCAR", "CP2KFLOW_CP2K_BIN")

    def test_one_line_per_variable_and_each_names_itself(self):
        env = {name: "1" for name in self.CANCELLED}
        with mock.patch.dict(os.environ, env):
            with captured() as buf:
                cp2kflow._announce_cancelled_env_vars()

        lines = buf.getvalue().splitlines()
        self.assertEqual(len(lines), len(self.CANCELLED), buf.getvalue())
        for name, line in zip(self.CANCELLED, lines):
            self.assertTrue(line.startswith(f"  ⚠️ 已取消的环境变量 {name}："), line)
            hint = config.CANCELLED_ENV_VARS[name]
            self.assertTrue(hint.strip())
        # 除"彻底取消、无需替代"的 CP2KFLOW_DEBUG 外，每行都要给出非交互替代通道
        for line in lines:
            if "CP2KFLOW_DEBUG" in line:
                continue
            self.assertIn("spec 的 options", line, line)

    def test_unset_variables_print_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in self.CANCELLED:
                os.environ.pop(name, None)
            with captured() as buf:
                cp2kflow._announce_cancelled_env_vars()

        self.assertEqual(buf.getvalue(), "")

    def test_notice_is_printed_by_a_real_command_and_value_is_ignored(self):
        """CLI 端到端：点名之后那个值一点作用都没有（墙钟仍是内置默认）。"""
        with mock.patch.dict(os.environ, {"CP2KFLOW_WALLTIME": "24:00:00"}):
            with captured() as buf:
                code = cp2kflow.main(["help"])

        self.assertEqual(code, 0)
        self.assertIn("已取消的环境变量 CP2KFLOW_WALLTIME", buf.getvalue())
        self.assertEqual(config.default_walltime(), "120:00:00",
                         "已取消的 CP2KFLOW_WALLTIME 不得影响默认墙钟")

    def test_cp2k_bin_env_var_is_announced_and_ignored(self):
        """FIX A 端到端：`CP2KFLOW_CP2K_BIN=/x/y` → 大声点名，且提交脚本里的二进制不受影响。"""
        profile = slurmgen.get_profile("cpu")
        with mock.patch.dict(os.environ, {"CP2KFLOW_CP2K_BIN": "/x/y"}):
            with captured() as buf:
                code = cp2kflow.main(["help"])

            self.assertIsNone(config.runtime_option("cp2k_bin"))
            binary = slurmgen.resolve_cp2k_binary(profile)

        self.assertEqual(code, 0)
        self.assertIn("已取消的环境变量 CP2KFLOW_CP2K_BIN", buf.getvalue())
        self.assertNotEqual(binary, "/x/y", "已取消的 CP2KFLOW_CP2K_BIN 绝不能生效")
        self.assertIn("options.cp2k_bin", config.CANCELLED_ENV_VARS["CP2KFLOW_CP2K_BIN"])


class WizardPromptTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    """配置向导：只问这条命令真的需要、而且真的需要问的东西。"""

    def _prepare(self, cmd, answers=(), data_dir=None, multiwfn_available=True,
                 generates_script=None):
        # 向导已下沉到根目录的 `wizard.py`：调用点走模块对象，补丁必须打在属主模块上
        with mock.patch.object(config, "find_cp2k_data_dir", return_value=data_dir), \
             mock.patch.object(wizard, "_multiwfn_found", return_value=multiwfn_available), \
             recorded_inputs(list(answers)) as prompts:
            with captured() as buf:
                wizard._prepare_command(cmd, generates_script=generates_script)
        return buf.getvalue(), prompts

    # ---- CP2K data 目录 -------------------------------------------------
    def test_data_dir_prompt_appears_only_when_detection_fails(self):
        found = _data_dir("wizard-data-found")
        output, prompts = self._prepare("cell", answers=[""], data_dir=found)

        self.assertNotIn("未能自动探测到 CP2K data 目录", output)
        self.assertFalse(_asked(prompts, "CP2K data 目录"), prompts)

        output, prompts = self._prepare("cell", answers=["", ""], data_dir=None)

        self.assertIn("未能自动探测到 CP2K data 目录", output)
        self.assertTrue(_asked(prompts, "CP2K data 目录"), prompts)
        self.assertIn("回车 = 跳过（保持未探测到的现状，脚本里仍写路径占位）", output)

    def test_data_dir_prompt_enter_skips_and_keeps_detection_status(self):
        output, _ = self._prepare("cell", answers=["", ""], data_dir=None)

        self.assertIsNone(config.runtime_option("data_dir"))
        self.assertIn("跳过：未设置 data 目录", output)

    def test_data_dir_answer_is_validated_and_locked(self):
        answer_dir = _data_dir("wizard-data-answer")
        # 第 1 个答案故意给不存在的目录（要求重问），第 2 个才是真目录
        output, prompts = self._prepare(
            "cell", answers=[os.path.join(TMP_ROOT, "definitely-absent"), answer_dir, ""],
            data_dir=None)

        self.assertIn("目录不存在", output)
        self.assertTrue(_asked(prompts, "CP2K data 目录"))
        self.assertEqual(config.runtime_option("data_dir"), os.path.abspath(answer_dir))
        self.assertIn("已锁定 data 目录", output)

    def test_data_dir_is_only_asked_for_commands_that_need_it(self):
        for cmd in sorted(cp2kflow.DATA_DIR_COMMANDS):
            with self.subTest(cmd=cmd):
                # generates_script=True：restart 只有真的会接力（生成提交脚本）时才算消费者
                _, prompts = self._prepare(cmd, answers=[""] * 5, data_dir=None,
                                           generates_script=True if cmd == "restart" else None)
                self.assertTrue(_asked(prompts, "CP2K data 目录"), f"{cmd} 应该问 data 目录")

        for cmd in ("geo", "convert", "conv", "scf", "recover", "slurm", "spec", "help"):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=[""] * 5, data_dir=None)
                self.assertFalse(_asked(prompts, "CP2K data 目录"), f"{cmd} 不该问 data 目录")

    def test_data_dir_commands_are_exactly_the_real_consumers(self):
        """集合成员 = 真实的 data 目录消费者（多一个就是无谓摩擦，少一个就是功能缺口）。

        `cell`/`dos` 自己解析 BASIS/POTENTIAL；`neb`/`neb3`/`aimd_*`/`restart` 会生成
        提交脚本、脚本里要 `export CP2K_DATA_DIR`。`geo` 只继承母版路径，不在列。
        """
        self.assertEqual(cp2kflow.DATA_DIR_COMMANDS,
                         frozenset({"cell", "dos", "neb", "neb3", "aimd_single",
                                    "aimd_grad", "restart"}))

    def test_geo_does_not_ask_for_a_data_dir(self):
        """geo 不解析基组/势文件（路径从 cell_opt 母版继承）：不该再被问。"""
        output, prompts = self._prepare("geo", answers=[""] * 5, data_dir=None)

        self.assertNotIn("未能自动探测到 CP2K data 目录", output)
        self.assertFalse(_asked(prompts, "CP2K data 目录"), prompts)

    def test_neb3_and_restart_ask_for_a_data_dir_only_when_detection_fails(self):
        """FIX C：两者都要写 `export CP2K_DATA_DIR`，探测失败时才问（零摩擦路径不变）。"""
        for cmd in ("neb3", "restart"):
            with self.subTest(cmd=cmd, detected=True):
                _, prompts = self._prepare(cmd, answers=[""] * 5,
                                           data_dir=_data_dir(f"wizard-dd-{cmd}-ok"),
                                           generates_script=True)
                self.assertFalse(_asked(prompts, "CP2K data 目录"), prompts)

            with self.subTest(cmd=cmd, detected=False):
                output, prompts = self._prepare(cmd, answers=[""] * 5, data_dir=None,
                                                generates_script=True)
                self.assertTrue(_asked(prompts, "CP2K data 目录"), prompts)
                self.assertIn("回车 = 跳过（保持未探测到的现状，脚本里仍写路径占位）", output)

    def test_restart_does_not_ask_for_a_data_dir_when_it_generates_no_script(self):
        """纯清洗 / 没断点的 restart 不生成脚本，data 目录没有消费者。"""
        _, prompts = self._prepare("restart", answers=[""] * 5, data_dir=None,
                                   generates_script=False)

        self.assertFalse(_asked(prompts, "CP2K data 目录"), prompts)

    # ---- Multiwfn ------------------------------------------------------
    def test_multiwfn_prompt_appears_only_when_not_on_path(self):
        _, prompts = self._prepare("cell", answers=["", ""], data_dir=_data_dir("wizard-mw-ok"),
                                   multiwfn_available=True)

        self.assertFalse(_asked(prompts, "Multiwfn 可执行名"), prompts)

        output, prompts = self._prepare("cell", answers=["", "", ""],
                                        data_dir=_data_dir("wizard-mw-missing"),
                                        multiwfn_available=False)

        self.assertTrue(_asked(prompts, "Multiwfn 可执行名"), prompts)
        self.assertIn("未在 PATH 上找到 Multiwfn", output)

    def test_multiwfn_answer_is_locked_and_enter_keeps_the_default(self):
        _, _ = self._prepare("cell", answers=["/opt/Multiwfn/bin/Multiwfn", ""],
                             data_dir=_data_dir("wizard-mw-set"), multiwfn_available=False)
        self.assertEqual(config.runtime_option("multiwfn"), "/opt/Multiwfn/bin/Multiwfn")

        config.clear_runtime_options()
        self._prepare("cell", answers=["", ""], data_dir=_data_dir("wizard-mw-default"),
                      multiwfn_available=False)
        self.assertIsNone(config.runtime_option("multiwfn"),
                          "回车 = 保持默认 Multiwfn，不该往运行时选项里写值")

    def test_multiwfn_is_only_asked_for_commands_that_call_it(self):
        for cmd in sorted(cp2kflow.MULTIWFN_COMMANDS):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=["", "", ""],
                                           data_dir=_data_dir("wizard-mw-cmd"),
                                           multiwfn_available=False)
                self.assertTrue(_asked(prompts, "Multiwfn 可执行名"), f"{cmd} 应该问 Multiwfn")

        for cmd in ("aimd_single", "aimd_grad", "neb3", "slurm", "restart", "help"):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=["", "", ""],
                                           data_dir=_data_dir("wizard-mw-cmd"),
                                           multiwfn_available=False)
                self.assertFalse(_asked(prompts, "Multiwfn 可执行名"), f"{cmd} 不该问 Multiwfn")

    # ---- 自定义 MAG/U 表 ------------------------------------------------
    def test_tm_table_is_opt_in_and_defaults_to_the_builtin_table(self):
        output, prompts = self._prepare("cell", answers=["", ""],
                                        data_dir=_data_dir("wizard-tm-no"))

        self.assertTrue(_asked(prompts, "MAG/U 表"), prompts)
        self.assertIn("[y/N]", "\n".join(prompts), "opt-in 提问必须显示 y/N（默认 N）")
        self.assertIsNone(config.runtime_option("tm_table"))

    def test_tm_table_yes_takes_a_validated_path(self):
        tm_json = os.path.join(TMP_ROOT, "wizard-tm.json")
        write(tm_json, json.dumps({"Fe": {"U": 4.2}}))
        output, prompts = self._prepare(
            "cell", answers=["y", tm_json], data_dir=_data_dir("wizard-tm-yes"))

        self.assertEqual(config.runtime_option("tm_table"), os.path.abspath(tm_json))
        self.assertIn("已锁定自定义MAG/U 表", output)

        config.clear_runtime_options()
        output, prompts = self._prepare(
            "cell", answers=["y", os.path.join(TMP_ROOT, "no-such-tm.json"), ""],
            data_dir=_data_dir("wizard-tm-missing"))

        self.assertIn("文件不存在", output)
        self.assertIsNone(config.runtime_option("tm_table"))

    def test_tm_table_is_only_asked_by_cell(self):
        """只有结构优化路径（cell → cell_opt）真的消费 transition_metal_table()。"""
        for cmd in sorted(cp2kflow.TM_TABLE_COMMANDS):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=["", ""],
                                           data_dir=_data_dir("wizard-tm-cmd"))
                self.assertTrue(_asked(prompts, "MAG/U 表"), f"{cmd} 应该问 MAG/U 表")

        for cmd in ("geo", "dos", "neb", "neb3", "aimd_single", "restart", "slurm", "help"):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=["", "", ""],
                                           data_dir=_data_dir("wizard-tm-cmd"))
                self.assertFalse(_asked(prompts, "MAG/U 表"), f"{cmd} 不该问 MAG/U 表")

    def test_tm_table_commands_are_exactly_the_real_consumers(self):
        self.assertEqual(cp2kflow.TM_TABLE_COMMANDS, frozenset({"cell"}))

    # ---- 自定义 profile --------------------------------------------------
    def test_profile_question_is_asked_only_where_a_script_is_generated(self):
        for cmd in sorted(cp2kflow.SUBMIT_SCRIPT_COMMANDS):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=["", "", ""],
                                           data_dir=_data_dir("wizard-prof-cmd"))
                self.assertTrue(_asked(prompts, "提交脚本 profile"), f"{cmd} 应该问自定义 profile")

        # restart 只有真的会生成/改写接力脚本时才问
        _, prompts = self._prepare("restart", answers=["", "", ""],
                                   data_dir=_data_dir("wizard-prof-cmd"),
                                   generates_script=False)
        self.assertFalse(_asked(prompts, "提交脚本 profile"), prompts)

        _, prompts = self._prepare("restart", answers=["", "", ""],
                                   data_dir=_data_dir("wizard-prof-cmd"),
                                   generates_script=True)
        self.assertTrue(_asked(prompts, "提交脚本 profile"), prompts)

        for cmd in ("cell", "geo", "convert", "conv", "scf", "recover", "help"):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=["", "", ""],
                                           data_dir=_data_dir("wizard-prof-cmd"))
                self.assertFalse(_asked(prompts, "提交脚本 profile"), f"{cmd} 不该问 profile")

    def test_profile_yes_extends_the_available_recipes(self):
        profiles = os.path.join(TMP_ROOT, "wizard-profiles.json")
        write(profiles, json.dumps({"myprof": {"partition": "normal"}}))
        # 答案序列：自定义 profile 提问（y）→ JSON 路径 → 自定义 CP2K 路径提问（回车 = N）
        output, _ = self._prepare("neb", answers=["y", profiles, ""],
                                  data_dir=_data_dir("wizard-prof-yes"))

        self.assertEqual(config.runtime_option("slurm_profiles"), os.path.abspath(profiles))
        self.assertIn("已锁定自定义提交脚本 profile", output)
        self.assertIn("myprof", slurmgen.profiles())

    # ---- 自定义 CP2K 可执行文件路径（最后一个被取消的环境变量） -----------
    def test_cp2k_bin_prompt_is_opt_in_and_enter_keeps_auto_detection(self):
        output, prompts = self._prepare("dos", answers=["", ""],
                                        data_dir=_data_dir("wizard-bin-no"))

        self.assertTrue(_asked(prompts, "CP2K 可执行文件路径"), prompts)
        self.assertIn("[y/N]", "\n".join(prompts), "opt-in 提问必须显示 y/N（默认 N）")
        self.assertTrue(any("是否自定义 CP2K 可执行文件路径" in p for p in prompts), prompts)
        self.assertIsNone(config.runtime_option("cp2k_bin"))

    def test_cp2k_bin_yes_locks_the_path_without_requiring_it_to_exist(self):
        """答 y 才问路径；只校验"像个路径"，**不要求本机存在**（二进制在集群上）。

        答案序列：自定义 profile 提问（回车 = N）→ 自定义 CP2K 路径提问（y）→ 路径。
        """
        output, prompts = self._prepare(
            "slurm", answers=["", "y", "/opt/cp2k/exe/local/cp2k.psmp"],
            data_dir=_data_dir("wizard-bin-yes"))

        self.assertEqual(config.runtime_option("cp2k_bin"), "/opt/cp2k/exe/local/cp2k.psmp")
        self.assertIn("已锁定 CP2K 可执行文件", output)
        self.assertIn("不在本机校验存在性", output)

        config.clear_runtime_options()
        output, _ = self._prepare("slurm", answers=["", "y", ""],
                                  data_dir=_data_dir("wizard-bin-empty"))

        self.assertIsNone(config.runtime_option("cp2k_bin"))
        self.assertIn("跳过：未自定义 CP2K 可执行文件路径", output)

    def test_cp2k_bin_rejects_values_that_do_not_look_like_a_path(self):
        output, prompts = self._prepare(
            "dos", answers=["", "y", "/opt/my cp2k/bin", "/opt/cp2k/bin/cp2k.psmp"],
            data_dir=_data_dir("wizard-bin-bad"))

        self.assertIn("这不像一个可执行文件路径", output)
        self.assertEqual(config.runtime_option("cp2k_bin"), "/opt/cp2k/bin/cp2k.psmp")

    def test_cp2k_bin_is_only_asked_where_a_script_is_generated(self):
        for cmd in sorted(cp2kflow.SUBMIT_SCRIPT_COMMANDS):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=["", "", ""],
                                           data_dir=_data_dir("wizard-bin-cmd"))
                self.assertTrue(_asked(prompts, "CP2K 可执行文件路径"),
                                f"{cmd} 应该问 CP2K 可执行文件路径")

        # restart 只有真的会生成/改写接力脚本时才问
        _, prompts = self._prepare("restart", answers=["", "", ""],
                                   data_dir=_data_dir("wizard-bin-cmd"),
                                   generates_script=False)
        self.assertFalse(_asked(prompts, "CP2K 可执行文件路径"), prompts)

        _, prompts = self._prepare("restart", answers=["", "", ""],
                                   data_dir=_data_dir("wizard-bin-cmd"),
                                   generates_script=True)
        self.assertTrue(_asked(prompts, "CP2K 可执行文件路径"), prompts)

        for cmd in ("cell", "geo", "convert", "conv", "scf", "recover", "help"):
            with self.subTest(cmd=cmd):
                _, prompts = self._prepare(cmd, answers=["", "", ""],
                                           data_dir=_data_dir("wizard-bin-cmd"))
                self.assertFalse(_asked(prompts, "CP2K 可执行文件路径"),
                                 f"{cmd} 不该问 CP2K 可执行文件路径")

    def test_all_enter_answers_change_nothing(self):
        """零摩擦路径：一路回车 = 旧版不设任何环境变量时的行为。"""
        output, _ = self._prepare("dos", answers=["", "", "", ""],
                                  data_dir=None, multiwfn_available=False)

        self.assertIsNone(config.runtime_option("data_dir"))
        self.assertIsNone(config.runtime_option("multiwfn"))
        self.assertIsNone(config.runtime_option("tm_table"))
        self.assertIsNone(config.runtime_option("slurm_profiles"))
        self.assertIsNone(config.runtime_option("cp2k_bin"))
        self.assertIn("未能自动探测到 CP2K data 目录", output)   # 只是问了，没改任何东西


class SpecRuntimeOptionChannelTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    """`spec` 的 options 是唯一的非交互通道：6 个运行时选项都必须能从这里驱动。"""

    def test_options_route_runtime_keys_into_config_and_restore_after(self):
        seen = {}

        def recorder(**kwargs):
            seen.update(kwargs)
            seen["_runtime"] = {name: config.runtime_option(name)
                                for name in config.RUNTIME_OPTION_NAMES}

        with mock.patch.object(core_spec, "resolve_workflow",
                               lambda workflow: (recorder, {"profile"})):
            with captured():
                core_spec.run_spec({"workflow": "x", "options": {
                    "profile": "gpu",
                    "data_dir": "/tmp/dd",
                    "multiwfn": "/opt/Multiwfn",
                    "walltime": "24:00:00",
                    "tm_table": "/tmp/tm.json",
                    "slurm_profiles": "/tmp/profiles.json",
                    "cp2k_bin": "/tmp/cp2k.psmp",
                }})

        self.assertEqual(seen["profile"], "gpu")               # 工作流参数照旧透传
        self.assertEqual(seen["_runtime"], {
            "data_dir": "/tmp/dd", "multiwfn": "/opt/Multiwfn", "walltime": "24:00:00",
            "tm_table": "/tmp/tm.json", "slurm_profiles": "/tmp/profiles.json",
            "cp2k_bin": "/tmp/cp2k.psmp"})
        for name in config.RUNTIME_OPTION_NAMES:               # 跑完恢复原值
            self.assertIsNone(config.runtime_option(name))

    def test_spec_cp2k_bin_drives_the_submit_script_binary(self):
        """`options.cp2k_bin` 的消费者是 slurmgen：用替身工作流核对透传效果。"""
        seen = {}

        def recorder(**kwargs):
            seen["option"] = config.runtime_option("cp2k_bin")
            seen["binary"] = slurmgen.resolve_cp2k_binary(slurmgen.get_profile("cpu"))

        with mock.patch.object(core_spec, "resolve_workflow",
                               lambda workflow: (recorder, set())):
            with captured():
                core_spec.run_spec({"workflow": "x",
                                    "options": {"cp2k_bin": "/cluster/cp2k.psmp"}})

        self.assertEqual(seen["option"], "/cluster/cp2k.psmp")
        self.assertEqual(seen["binary"], "/cluster/cp2k.psmp")
        self.assertIsNone(config.runtime_option("cp2k_bin"), "跑完必须恢复原值")

    def test_runtime_options_are_restored_even_when_the_workflow_raises(self):
        def boom(**kwargs):
            raise RuntimeError("工作流炸了")

        with mock.patch.object(core_spec, "resolve_workflow", lambda workflow: (boom, set())):
            with self.assertRaises(RuntimeError):
                core_spec.run_spec({"workflow": "x", "options": {"data_dir": "/tmp/dd"}})

        self.assertIsNone(config.runtime_option("data_dir"))

    def test_non_string_runtime_option_is_rejected(self):
        with mock.patch.object(core_spec, "resolve_workflow",
                               lambda workflow: (lambda **kw: None, set())):
            with self.assertRaises(core_spec.SpecError) as ctx:
                core_spec.run_spec({"workflow": "x", "options": {"data_dir": 123}})

        self.assertIn("必须是字符串", str(ctx.exception))

    def test_unknown_option_error_names_the_runtime_channel(self):
        with self.assertRaises(core_spec.SpecError) as ctx:
            core_spec.run_spec({"workflow": "cell", "options": {"data_dirr": "/x"}})

        message = str(ctx.exception)
        self.assertIn("不接受这些参数", message)
        self.assertIn("data_dir", message)

    def test_template_lists_the_runtime_options(self):
        template = core_spec.build_template("cell")

        for name in config.RUNTIME_OPTION_NAMES:
            self.assertIn(name, template["options"])
            self.assertIsNone(template["options"][name])

    # ---- 每个被迁移的控制各驱动一次真实工作流 ---------------------------
    def _writer(self, cmd, stream, cwd):
        write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)

    def _run_cell(self, options, answers=None):
        """跑一次真实的 cell（spec 驱动），返回 (产物文本, multiwfn 调用记录)。"""
        with workdir("runtime-opt-cell"):
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(self._writer) as calls:
                with captured():
                    core_spec.run_spec({"workflow": "cell",
                                        "options": dict({"spin": True}, **options),
                                        "answers": answers or CELL_ANSWERS})
            text = read("cell_opt.inp") if os.path.exists("cell_opt.inp") else ""
        return text, calls

    def test_spec_data_dir_drives_the_basis_set_lookup(self):
        root = _data_dir("spec-data-dir")
        text, _ = self._run_cell({"data_dir": root})

        self.assertIn(os.path.join(root, "BASIS_MOLOPT_UZH"), text)
        self.assertIn(os.path.join(root, "POTENTIAL_UZH"), text)

    def test_spec_multiwfn_drives_the_bash_command(self):
        root = _data_dir("spec-multiwfn")
        _, calls = self._run_cell({"data_dir": root, "multiwfn": "/opt/custom/Multiwfn"})

        labels = [call[0][2] for call in calls if list(call[0][:2]) == ["bash", "-ic"]]
        self.assertEqual(labels, ["/opt/custom/Multiwfn"])

    def test_spec_tm_table_drives_the_mag_u_override(self):
        root = _data_dir("spec-tm-table")
        tm_json = os.path.join(root, "tm.json")
        write(tm_json, json.dumps({"Fe": {"U": 4.2}}))
        text, _ = self._run_cell({"data_dir": root, "tm_table": tm_json})

        self.assertIn("U_MINUS_J [eV] 4.2", text)

    def test_spec_slurm_profiles_and_walltime_reach_slurmgen_and_slurm(self):
        """这两个控制的消费者是 slurmgen / slurm 默认值，用替身工作流核对透传效果。"""
        profiles_path = os.path.join(TMP_ROOT, "spec-profiles.json")
        write(profiles_path, json.dumps({"myprof": {"partition": "normal",
                                                    "walltime": "00:10:00"}}))
        seen = {}

        def recorder(**kwargs):
            seen["profiles"] = sorted(slurmgen.profiles())
            seen["partition"] = slurmgen.get_profile("myprof").partition
            seen["walltime"] = config.default_walltime()
            seen["normalized"] = slurm.normalize_walltime("48")

        with mock.patch.object(core_spec, "resolve_workflow",
                               lambda workflow: (recorder, set())):
            with captured():
                core_spec.run_spec({"workflow": "x", "options": {
                    "slurm_profiles": profiles_path,
                    "walltime": "48:00:00",
                }})

        self.assertIn("myprof", seen["profiles"])
        self.assertEqual(seen["partition"], "normal")
        self.assertEqual(seen["walltime"], "48:00:00")
        self.assertEqual(seen["normalized"], "48:00:00")

    def test_spec_legacy_poscar_option_is_still_the_geo_channel(self):
        """`legacy_poscar` 本来就是工作流参数（不是运行时选项）：这条通道不能断。"""
        seen = {}

        def recorder(legacy_poscar=False):
            seen["legacy_poscar"] = legacy_poscar

        with mock.patch.object(core_spec, "resolve_workflow",
                               lambda workflow: (recorder, {"legacy_poscar"})):
            with captured():
                core_spec.run_spec({"workflow": "geo", "options": {"legacy_poscar": True}})

        self.assertIs(seen["legacy_poscar"], True)


if __name__ == "__main__":
    unittest.main()
