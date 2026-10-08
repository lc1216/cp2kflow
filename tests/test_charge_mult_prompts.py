"""CHARGE / MULTIPLICITY 交互提问回归（取消开关后**漏掉**的控制）。

背景（本次修复的回归）：`--charge` / `--mult` 随其余开关一起取消时，假定"执行过程中的提问
已经覆盖了它们"——但工作流里从来没有这两条提问，`cp2kflow.py` 也不给任何工作流传
`charge=` / `mult=`。结果带电/缺陷单胞（Li/Na 脱嵌）除了改母版 `.inp` 或走 `spec` 的
`options` 之外，没有任何入口能在执行过程中给出净电荷或自旋多重度。

本文件守住五件事：
  1. **消费者集合**：只有签名里真的接受 `charge` / `mult` 的四个命令提问
     （`cell` / `neb` / `aimd_single` / `aimd_grad`）；`geo` / `dos` 从母版继承、
     签名里没有这两个参数，因此一个提问都不加；
  2. **回车 = 不点名**：一路回车的产物与"根本没有这条提问"（= 改动前的代码路径）
     **逐字节一致**；
  3. **点名值原样落地**：提问里填 2 / 6 → 产物里出现 `CHARGE 2` / `MULTIPLICITY 6`，
     多重度还带既有的 `[自旋锁定]` 提示；
  4. **提问不预判奇偶**：与电子数奇偶冲突的显式多重度照旧由
     `compute_charge_multiplicity` 抛 `ChargeSpinError`（列出合法邻近值），
     提问处既不拦、也不静默改数；
  5. **非交互通道不受影响**：`spec` 的 `options.charge` / `options.mult` 给了就
     **不问**（`answers` 因此少两项，少一项就会立刻报"answers 不足"）。
"""

import builtins
import contextlib
import inspect
import os
import unittest
from unittest import mock

import numpy as np
from ase import Atoms
from ase.io import write as ase_write

from helpers import (
    MULTIWFN_CP2K_TEMPLATE,
    MULTIWFN_NEB_TEMPLATE,
    SLURM_TEMPLATE,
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

from core import slurm
from core import spec as core_spec
from flows import esc
from flows.aimd import aimd_grad, aimd_single
from flows.common import ChargeSpinError, ask_charge_multiplicity
from flows.neb import neb
from flows.opt import cell_opt, geo_opt

#: 两条提问的**固定文本**（`ui.ask` 会在末尾补 ": "）。
CHARGE_PROMPT = "净电荷 CHARGE [回车默认继承母版 0]: "
MULT_PROMPT = "自旋多重度 MULTIPLICITY [回车默认由母版/MAG 推导]: "

#: 一处按 `ui.ask` 约定补全后的提问前缀（用于"没有被问到"的断言）
CHARGE_LABEL = "净电荷 CHARGE [回车默认继承母版"
MULT_LABEL = "自旋多重度 MULTIPLICITY [回车默认由母版/MAG 推导]"

#: cell 的完整交互答案（含 UKS）：
#: 协议集 / UKS / 净电荷(回车) / 自旋多重度(回车) / 沿用默认 MAG-U / MAX_ITER /
#: TRUST_RADIUS / EPS_SCF / MAX_SCF / SCF 算法 / OT 加速器 / 收敛力
CELL_ENTER_ANSWERS = ["1", "y", "", "", "y", "", "", "", "", "1", "1", ""]

#: 改动前（没有这两条提问）的 cell 答案：长度少两项，用来跑"无提问"基线
CELL_PROMPT_FREE_ANSWERS = ["1", "y", "y", "", "", "", "", "1", "1", ""]

#: aimd_single：不删原子 / 净电荷(回车) / 自旋多重度(回车) / SCF 策略 / 其余全默认
AIMD_SINGLE_ENTER_ANSWERS = ["n", "", "", "1"] + [""] * 15

#: aimd_grad：Fe 每次扣 1，其余全默认（两条新提问在**最后**：循环之前只问一次）
AIMD_GRAD_ENTER_ANSWERS = ["Fe", "1"] + [""] * 19

#: neb：元素 / 起点 / 终点 / UKS / 净电荷(回车) / 自旋多重度(回车) / 其余全默认
NEB_ENTER_ANSWERS = ["Fe", "1", "2", "", "", "", "3", "", "", "", "", "", "", ""]

#: Fe2Cl4 母版：N = 2*16 + 4*7 = 60，Σ MAG = 8 → 母版 MULT = 9
MOTHER_TEMPLATE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE GEO_OPT
&END GLOBAL
&FORCE_EVAL
  METHOD Quickstep
  &DFT
    BASIS_SET_FILE_NAME  /data/BASIS_MOLOPT_UZH
    POTENTIAL_FILE_NAME  /data/POTENTIAL_UZH
    CHARGE 0
    MULTIPLICITY 9
    UKS .TRUE.
    &SCF
      EPS_SCF 1.0E-5
      MAX_SCF 100
      &OT ON
      &END OT
    &END SCF
  &END DFT
  &SUBSYS
    &CELL
      A 6.0 0.0 0.0
      B 0.0 6.0 0.0
      C 0.0 0.0 6.0
    &END CELL
    &COORD
      Fe       0.00000000       0.00000000       0.00000000
      Fe       1.00000000       0.00000000       0.00000000
      Cl       2.00000000       0.00000000       0.00000000
      Cl       3.00000000       0.00000000       0.00000000
      Cl       4.00000000       0.00000000       0.00000000
      Cl       5.00000000       0.00000000       0.00000000
    &END COORD
    &KIND Fe
      BASIS_SET DZVP-MOLOPT-PBE-GTH-q16
      POTENTIAL GTH-PBE-q16
      MAGNETIZATION 4.0
    &END KIND
    &KIND Cl
      BASIS_SET DZVP-MOLOPT-PBE-GTH-q7
      POTENTIAL GTH-PBE-q7
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
&MOTION
  &GEO_OPT
    MAX_ITER 200
  &END GEO_OPT
&END MOTION
"""

FRAME = [("Fe", 0.0, 0.0, 0.0), ("Fe", 1.0, 0.0, 0.0),
         ("Cl", 2.0, 0.0, 0.0), ("Cl", 3.0, 0.0, 0.0),
         ("Cl", 4.0, 0.0, 0.0), ("Cl", 5.0, 0.0, 0.0)]

XYZ_HEAD = """     5
 i =        1, time =        0.000, E =      -10.0
"""
IS_XYZ = XYZ_HEAD + """ Fe       0.00000000       0.00000000       0.00000000
 Cl       2.00000000       0.00000000       0.00000000
 Cl       3.00000000       0.00000000       0.00000000
 Cl       4.00000000       0.00000000       0.00000000
 Cl       5.00000000       0.00000000       0.00000000
"""
FS_XYZ = XYZ_HEAD + """ Fe       1.00000000       0.00000000       0.00000000
 Cl       2.00000000       0.00000000       0.00000000
 Cl       3.00000000       0.00000000       0.00000000
 Cl       4.00000000       0.00000000       0.00000000
 Cl       5.00000000       0.00000000       0.00000000
"""


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------
def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


@contextlib.contextmanager
def recorded_inputs(answers):
    """可记录的 input() 替身：yield 出提问文本列表；答案不够立刻失败（不静默）。"""
    prompts = []
    iterator = iter(answers)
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


@contextlib.contextmanager
def prompts_disabled(module):
    """把某个工作流里的提问步骤换成"直接沿用入参"= 改动前的代码路径。

    改动前这四个工作流根本没有 charge/mult 提问，因此"把这一步短路"就是改动前的行为；
    用它跑出的产物就是本文件比对用的**基线**（不依赖 git，也不随机器路径漂移）。
    """
    with mock.patch.object(module, "ask_charge_multiplicity",
                           lambda charge, mult, **kwargs: (charge, mult)):
        yield


def _cell_writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


def _neb_writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_NEB_TEMPLATE)


def _prepare_aimd_session(mother=MOTHER_TEMPLATE):
    write("geo_opt.inp", mother)
    write("cp2k_slurm.sh", SLURM_TEMPLATE)
    write_cp2k_trajectory("cp2k", cells=[(1, 0.0, (6.0, 0, 0, 0, 6.0, 0, 0, 0, 6.0))],
                          frames=[FRAME])


def _prepare_neb_session():
    write("geo_opt.inp", MOTHER_TEMPLATE)
    write("cp2k_slurm.sh", SLURM_TEMPLATE)
    atoms = Atoms("Fe2Cl4",
                  positions=[(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0), (4, 0, 0), (5, 0, 0)],
                  cell=6.0 * np.eye(3), pbc=True)
    ase_write("CONTCAR", atoms, format="vasp", direct=True)
    write(os.path.join("neb", "IS", "cp2k-pos-1.xyz"), IS_XYZ)
    write(os.path.join("neb", "FS", "cp2k-pos-1.xyz"), FS_XYZ)


# --------------------------------------------------------------------------
# 1) 提问文本与"回车 = 不点名"
# --------------------------------------------------------------------------
class PromptSemanticsTests(unittest.TestCase):
    def test_prompt_text_is_exact_and_shows_the_inherited_charge(self):
        with recorded_inputs(["", ""]) as prompts:
            result = ask_charge_multiplicity(None, None, parent_charge=0)

        self.assertEqual(prompts, [CHARGE_PROMPT, MULT_PROMPT])
        self.assertEqual(result, (None, None), "回车必须返回 None（不点名），而不是继承值的显式拷贝")

    def test_prompt_shows_the_value_inherited_from_the_mother_template(self):
        with recorded_inputs(["", ""]) as prompts:
            ask_charge_multiplicity(None, None, parent_charge=1)

        self.assertEqual(prompts[0], "净电荷 CHARGE [回车默认继承母版 1]: ")

    def test_explicit_numbers_are_returned_as_ints(self):
        with recorded_inputs(["2", "6"]):
            result = ask_charge_multiplicity(None, None, parent_charge=0)

        self.assertEqual(result, (2, 6))

    def test_garbage_is_reasked_for_both_questions(self):
        with recorded_inputs(["甲", "2", "乙", "0", "6"]) as prompts:
            result = ask_charge_multiplicity(None, None, parent_charge=0)

        self.assertEqual(result, (2, 6))
        self.assertEqual(len(prompts), 5, "非法输入必须重问，不能吞掉")
        self.assertEqual(prompts.count(CHARGE_PROMPT), 2)
        self.assertEqual(prompts.count(MULT_PROMPT), 3)

    def test_caller_named_values_are_not_asked_at_all(self):
        with patched_inputs([]):        # 只要有 input() 调用就会 AssertionError
            result = ask_charge_multiplicity(2, 6, parent_charge=0)

        self.assertEqual(result, (2, 6))

    def test_empty_charge_keeps_none_so_the_inherited_value_is_used(self):
        """回车 = 不点名：返回 None，裁决函数因此走"继承/推导"分支（不是显式锁定）。"""
        with recorded_inputs(["", ""]):
            charge, mult = ask_charge_multiplicity(None, None, parent_charge=3)

        self.assertIsNone(charge)
        self.assertIsNone(mult)


# --------------------------------------------------------------------------
# 2) 只有真正的消费者提问（geo / dos 签名里没有这两个参数）
# --------------------------------------------------------------------------
class ConsumerSetTests(unittest.TestCase):
    def test_only_the_four_consumers_use_the_prompt(self):
        found = set()
        flows_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 "flows")
        for root, _dirs, files in os.walk(flows_dir):
            for name in files:
                if not name.endswith(".py"):
                    continue
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    if "ask_charge_multiplicity(" in fh.read():
                        found.add(name)

        self.assertEqual(found, {"common.py", "cell_opt.py", "neb.py",
                                 "aimd_single.py", "aimd_grad.py"})

    def test_geo_and_dos_have_no_charge_or_mult_parameter(self):
        """签名证据：geo/dos 继承母版，没有 charge/mult 形参 → 不给它们加提问。"""
        for name, func in (("geo", geo_opt.run_geo_opt_workflow),
                           ("dos", esc.run_pdos_workflow)):
            with self.subTest(workflow=name):
                accepted = inspect.signature(func).parameters
                self.assertNotIn("charge", accepted)
                self.assertNotIn("mult", accepted)

    def test_geo_asks_nothing_about_charge_or_mult(self):
        with workdir("cm-geo"):
            write_poscar()
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_cp2k_trajectory(
                "cell_opt",
                cells=[(1, 0.0, (5.0, 0, 0, 0, 5.0, 0, 0, 0, 5.0))],
                frames=[[("Fe", 0.0, 0.0, 0.0), ("Cl", 1.0, 0.0, 0.0)]],
            )

            def writer(cmd, stream, cwd):
                write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)

            with fake_multiwfn(writer), recorded_inputs([]) as prompts:
                _, output = run_silently(geo_opt.run_geo_opt_workflow)

        self.assertEqual(prompts, [], "geo 不该有任何提问")
        self.assertNotIn(CHARGE_LABEL, output)
        self.assertNotIn(MULT_LABEL, output)


# --------------------------------------------------------------------------
# 3) 回车 = 与改动前逐字节一致（四个命令各一次）
# --------------------------------------------------------------------------
def _cell_artifact(answers, disable_prompts=False):
    with workdir("cm-cell"):
        write_poscar("POSCAR", cell=5.0)
        context = prompts_disabled(cell_opt) if disable_prompts else contextlib.nullcontext()
        with fake_cp2k_data(), fake_multiwfn(_cell_writer), patched_inputs(answers):
            with context, captured() as buf:
                cell_opt.run_cell_opt_workflow()
        return read_bytes("cell_opt.inp"), buf.getvalue()


def _aimd_single_artifact(answers, disable_prompts=False, mother=MOTHER_TEMPLATE):
    with workdir("cm-aimd-single"):
        _prepare_aimd_session(mother)
        context = prompts_disabled(aimd_single) if disable_prompts else contextlib.nullcontext()
        with patched_inputs(answers):
            with context, captured() as buf:
                aimd_single.run_aimd_single_workflow("md", dry_run=True)
        return read_bytes(os.path.join("md", "aimd.inp")), buf.getvalue()


def _aimd_grad_artifacts(answers, disable_prompts=False):
    with workdir("cm-aimd-grad"):
        _prepare_aimd_session()
        context = prompts_disabled(aimd_grad) if disable_prompts else contextlib.nullcontext()
        with patched_inputs(answers):
            with context, captured() as buf:
                aimd_grad.run_aimd_grad_workflow("grad", submit=False)
        stages = sorted(name for name in os.listdir("grad") if name.startswith("grad_"))
        blobs = [read_bytes(os.path.join("grad", stage, "aimd.inp")) for stage in stages]
        return blobs, buf.getvalue()


def _neb_artifacts(answers, disable_prompts=False):
    with workdir("cm-neb"):
        _prepare_neb_session()
        context = prompts_disabled(neb) if disable_prompts else contextlib.nullcontext()
        with fake_multiwfn(_neb_writer), patched_inputs(answers), \
             mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
             mock.patch.object(neb, "check_opt_convergence", return_value=True):
            with context, captured():
                neb.run_neb_workflow("neb")
        return (read_bytes(os.path.join("neb", "IS", "geo_opt.inp")),
                read_bytes(os.path.join("neb", "FS", "geo_opt.inp")))


class EnterThroughIsByteIdenticalTests(unittest.TestCase):
    """一路回车必须复现改动前的产物：**逐字节**比较。"""

    def test_cell_enter_through_matches_the_prompt_free_path(self):
        prompted, _ = _cell_artifact(CELL_ENTER_ANSWERS)
        baseline, _ = _cell_artifact(CELL_PROMPT_FREE_ANSWERS, disable_prompts=True)

        self.assertEqual(prompted, baseline)

    def test_aimd_single_enter_through_matches_the_prompt_free_path(self):
        prompted, _ = _aimd_single_artifact(AIMD_SINGLE_ENTER_ANSWERS)
        # 无提问基线少两项答案（改动前根本没有这两条提问）
        baseline, _ = _aimd_single_artifact(["n"] + [""] * 16, disable_prompts=True)

        self.assertEqual(prompted, baseline)

    def test_aimd_grad_enter_through_matches_the_prompt_free_path(self):
        prompted, _ = _aimd_grad_artifacts(AIMD_GRAD_ENTER_ANSWERS)
        # 无提问基线：目标元素 / 扣取个数 + 17 条默认答案（改动前没有这两条提问）
        baseline, _ = _aimd_grad_artifacts(["Fe", "1"] + [""] * 17, disable_prompts=True)

        self.assertEqual(prompted, baseline)
        self.assertEqual(len(prompted), 3, "应生成 3 个梯度阶段（0/1/2）")

    def test_neb_enter_through_matches_the_prompt_free_path(self):
        prompted = _neb_artifacts(NEB_ENTER_ANSWERS)
        baseline = _neb_artifacts(["Fe", "1", "2", "", "3", "", "", "", "", "", "", ""],
                                  disable_prompts=True)

        self.assertEqual(prompted, baseline)


# --------------------------------------------------------------------------
# 4) 提问顺序（每命令一次）
# --------------------------------------------------------------------------
class PromptOrderTests(unittest.TestCase):
    def test_cell_asks_charge_and_mult_right_after_the_uks_question(self):
        with workdir("cm-order-cell"):
            write_poscar("POSCAR", cell=5.0)
            with fake_cp2k_data(), fake_multiwfn(_cell_writer), \
                 recorded_inputs(CELL_ENTER_ANSWERS) as prompts:
                with captured():
                    cell_opt.run_cell_opt_workflow()

        self.assertIn("自旋极化 (UKS)", prompts[1])
        self.assertEqual(prompts[2], CHARGE_PROMPT)
        self.assertEqual(prompts[3], MULT_PROMPT)
        self.assertIn("是否直接沿用", prompts[4])

    def test_neb_asks_charge_and_mult_right_after_the_uks_question(self):
        with workdir("cm-order-neb"):
            _prepare_neb_session()
            with fake_multiwfn(_neb_writer), recorded_inputs(NEB_ENTER_ANSWERS) as prompts, \
                 mock.patch.object(slurm, "job_state", return_value="COMPLETED"), \
                 mock.patch.object(neb, "check_opt_convergence", return_value=True):
                with captured():
                    neb.run_neb_workflow("neb")

        self.assertIn("自旋极化 (UKS)", prompts[3])
        self.assertEqual(prompts[4], CHARGE_PROMPT)
        self.assertEqual(prompts[5], MULT_PROMPT)
        self.assertIn("NUMBER_OF_REPLICA", prompts[6])

    def test_aimd_single_asks_charge_and_mult_before_the_decision(self):
        """aimd_* 没有 UKS 提问（UKS 继承母版）：两条提问紧跟删原子、在电荷/自旋裁决之前。"""
        with workdir("cm-order-single"):
            _prepare_aimd_session()
            with recorded_inputs(AIMD_SINGLE_ENTER_ANSWERS) as prompts:
                with captured():
                    aimd_single.run_aimd_single_workflow("md", dry_run=True)

        self.assertIn("剔除", prompts[0])
        self.assertEqual(prompts[1], CHARGE_PROMPT)
        self.assertEqual(prompts[2], MULT_PROMPT)
        self.assertIn("自洽流重组策略", prompts[3])

    def test_aimd_grad_asks_charge_and_mult_exactly_once_before_the_loop(self):
        with workdir("cm-order-grad"):
            _prepare_aimd_session()
            with recorded_inputs(AIMD_GRAD_ENTER_ANSWERS) as prompts:
                with captured():
                    aimd_grad.run_aimd_grad_workflow("grad", submit=False)

        self.assertEqual(sum(1 for p in prompts if p.startswith(CHARGE_LABEL)), 1)
        self.assertEqual(sum(1 for p in prompts if p == MULT_PROMPT), 1)
        self.assertEqual(prompts[-2], CHARGE_PROMPT)
        self.assertEqual(prompts[-1], MULT_PROMPT)


# --------------------------------------------------------------------------
# 5) 点名值落地 / 奇偶冲突报错 / spec 通道
# --------------------------------------------------------------------------
class ExplicitValuesTests(unittest.TestCase):
    def test_explicit_charge_and_mult_land_in_cell_input(self):
        """Fe q16 + Cl q7 = 23 价电子；charge 2 → 21（奇数），多重度 6 与之相容。"""
        answers = list(CELL_ENTER_ANSWERS)
        answers[2] = "2"          # 净电荷 CHARGE
        answers[3] = "6"          # 自旋多重度 MULTIPLICITY

        text, output = _cell_artifact(answers)

        self.assertRegex(text.decode("utf-8"), r"CHARGE\s+2\b")
        self.assertRegex(text.decode("utf-8"), r"MULTIPLICITY\s+6\b")
        self.assertIn("[自旋锁定] MULTIPLICITY 已按指定值锁定为 6", output)

    def test_explicit_charge_lands_in_aimd_single_input(self):
        answers = list(AIMD_SINGLE_ENTER_ANSWERS)
        answers[1] = "2"          # 净电荷 CHARGE
        answers[2] = "5"          # 自旋多重度：Fe2Cl4 扣 0 个 → N=58（偶数），只能配奇数

        text, output = _aimd_single_artifact(answers)

        text = text.decode("utf-8")
        self.assertRegex(text, r"CHARGE\s+2\b")
        self.assertRegex(text, r"MULTIPLICITY\s+5\b")
        self.assertIn("[自旋锁定] MULTIPLICITY 已按指定值锁定为 5", output)

    def test_empty_charge_inherits_the_mother_value(self):
        """母版 CHARGE 1 → 提问里显示它；回车 = 沿用，产物必须是 CHARGE 1。"""
        mother = MOTHER_TEMPLATE.replace("CHARGE 0", "CHARGE 1")

        with workdir("cm-inherit-charge"):
            _prepare_aimd_session(mother)
            with recorded_inputs(["n", "", "", "1"] + [""] * 15) as prompts:
                with captured():
                    aimd_single.run_aimd_single_workflow("md", dry_run=True)
            text = read(os.path.join("md", "aimd.inp"))

        self.assertEqual(prompts[1], "净电荷 CHARGE [回车默认继承母版 1]: ")
        self.assertRegex(text, r"CHARGE\s+1\b")

    def test_garbage_answers_are_reasked_and_the_named_values_land(self):
        answers = ["1", "y", "abc", "2", "xyz", "0", "6",
                   "y", "", "", "", "", "1", "1", ""]

        text, output = _cell_artifact(answers)
        text = text.decode("utf-8")

        self.assertIn("净电荷需要整数", output)
        self.assertIn("自旋多重度需要整数", output)
        self.assertIn("自旋多重度是 2S+1，必须 ≥ 1", output)
        self.assertRegex(text, r"CHARGE\s+2\b")
        self.assertRegex(text, r"MULTIPLICITY\s+6\b")

    def test_parity_conflicting_mult_is_refused_with_legal_neighbours(self):
        """Fe+Cl → 23 个价电子（奇数），显式 MULTIPLICITY 5 无法满足：必须大声报错。"""
        answers = list(CELL_ENTER_ANSWERS)
        answers[3] = "5"          # 自旋多重度（净电荷仍回车 = 0）

        with workdir("cm-parity-cell"):
            write_poscar("POSCAR", cell=5.0)
            with fake_cp2k_data(), fake_multiwfn(_cell_writer), \
                 patched_inputs(answers):
                with self.assertRaises(ChargeSpinError) as ctx, captured():
                    cell_opt.run_cell_opt_workflow()
            text = read("cell_opt.inp")

        message = str(ctx.exception)
        self.assertIn("MULTIPLICITY 5", message)
        self.assertIn("23 个电子", message)
        self.assertIn("奇数", message)                 # 电子数奇偶
        self.assertIn("6/4/2", message)                # 合法邻近值
        self.assertNotRegex(text, r"MULTIPLICITY\s+5\b")
        self.assertNotRegex(text, r"MULTIPLICITY\s+6\b",
                            "冲突的显式多重度不得被静默 +1 成合法值")

    def test_spec_options_bypass_the_prompts_entirely(self):
        """`options.charge` / `options.mult` 是非交互等价：给了就不问，answers 少两项。"""
        with workdir("cm-spec-cell"):
            write_poscar("POSCAR", cell=5.0)
            with fake_cp2k_data(), fake_multiwfn(_cell_writer), captured() as buf:
                core_spec.run_spec({"workflow": "cell",
                                    "options": {"spin": True, "charge": 2, "mult": 6},
                                    "answers": ["1", "", "", "", "", "", "1", "1", ""]})
            text = read("cell_opt.inp")

        output = buf.getvalue()
        self.assertNotIn(CHARGE_LABEL, output)
        self.assertNotIn(MULT_LABEL, output)
        self.assertIn("净电荷 CHARGE 已按点名值锁定为 2", output)
        self.assertIn("自旋多重度 MULTIPLICITY 已按点名值锁定为 6", output)
        self.assertRegex(text, r"CHARGE\s+2\b")
        self.assertRegex(text, r"MULTIPLICITY\s+6\b")
        self.assertIn("[自旋锁定] MULTIPLICITY 已按指定值锁定为 6", output)


if __name__ == "__main__":
    unittest.main()
