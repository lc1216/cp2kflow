"""全局物理量覆盖开关（--spin / --charge / --mult）的有效性回归。

帮助菜单承诺它们"可附加在 cell / neb / aimd_single / aimd_grad 之后"，
所以必须同时满足两层：
  1. 分发层把三个值按原样透传给工作流；
  2. 工作流内部真的把它们落到产物（inp）上，而不是被继承值覆盖。

最终三条断言守住"开关到底有没有用"：
  - 显式 --mult 与电子数奇偶**冲突** → 必须报错，绝不静默改成别的值；
  - 显式 --mult 与奇偶**相容** → 原样落进产物，并打印一行锁定提示；
  - **派生**路径（ΣMAG + 1，没有 --mult）→ 保留 ±1 奇偶微调（那是估计容差）。
"""

import os
import unittest
from unittest import mock

from helpers import (
    MULTIWFN_CP2K_TEMPLATE,
    fake_cp2k_data,
    fake_multiwfn,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
    write_multiwfn_output,
    write_poscar,
)

import cp2kflow
from flows.aimd import run_aimd_grad_workflow, run_aimd_single_workflow
from flows.neb import neb

CELL_ANSWERS = ["1", "y", "", "", "", "", "1", "1", ""]     # 协议/自旋 y/MAG-U/.../收敛力


def _writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


class DispatchPassthroughTests(unittest.TestCase):
    """第一层：分发层必须把值透传（不看工作流内部实现）。"""

    def _capture(self, command, argv):
        seen = {}
        target = {
            "cell": ("flows.opt", "run_cell_opt_workflow"),
            "neb": ("flows.neb.neb", "run_neb_workflow"),
            "aimd_single": ("flows.aimd", "run_aimd_single_workflow"),
            "aimd_grad": ("flows.aimd", "run_aimd_grad_workflow"),
        }[command]
        module = __import__(target[0], fromlist=[target[1]])
        with mock.patch.object(module, target[1], lambda *a, **kw: seen.update(kw)):
            cp2kflow.main(argv)
        return seen

    def test_all_four_commands_receive_spin_charge_mult(self):
        cases = {
            "cell": ["cell", "--spin", "--charge", "2", "--mult", "5"],
            "neb": ["neb", "neb", "--no-spin", "--charge", "1", "--mult", "3"],
            "aimd_single": ["aimd_single", "md", "--charge", "2", "--mult", "5"],
            "aimd_grad": ["aimd_grad", "grad", "--charge", "2", "--mult", "5"],
        }
        for command, argv in cases.items():
            with self.subTest(command=command):
                seen = self._capture(command, argv)

                self.assertEqual(seen.get("charge"), int(argv[argv.index("--charge") + 1]))
                self.assertEqual(seen.get("mult"), int(argv[argv.index("--mult") + 1]))
                if "--spin" in argv:
                    self.assertIs(seen.get("spin"), True)
                if "--no-spin" in argv:
                    self.assertIs(seen.get("spin"), False)

    def test_equals_form_is_accepted_too(self):
        seen = self._capture("cell", ["cell", "--charge=3", "--mult=4"])

        self.assertEqual((seen.get("charge"), seen.get("mult")), (3, 4))

    def test_defaults_are_none_so_workflows_still_ask_or_inherit(self):
        seen = self._capture("cell", ["cell"])

        self.assertEqual((seen.get("spin"), seen.get("charge"), seen.get("mult")),
                         (None, None, None))


class CellHonoursOverridesTests(unittest.TestCase):
    """第二层：产物必须体现覆盖值，而不是继承母版。"""

    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def _run_captured(self, argv, answers=None):
        """跑一次 cell 工作流，返回 (退出码, stdout, 产物文本)。"""
        with workdir("flags-cell"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer), patched_inputs(answers or CELL_ANSWERS):
                code, output = run_silently(cp2kflow.main, argv)

            text = read("cell_opt.inp") if os.path.exists("cell_opt.inp") else ""
            return code, output, text

    def _run(self, argv, answers=None):
        return self._run_captured(argv, answers)[2]

    def test_conflicting_explicit_mult_errors_and_is_never_silently_changed(self):
        # 模板 Fe q16 + Cl q7 = 23 价电子，charge +2 → 21 个电子（奇数），只能配偶数
        # 多重度，故 --mult 5 无法满足。旧行为（characterization）把它静默改成 6；
        # 现在必须报错，并且**不许**留下任何被篡改的多重度。
        code, output, text = self._run_captured(["cell", "--spin", "--charge", "2", "--mult", "5"])

        self.assertEqual(code, 1, "显式 --mult 与电子数奇偶冲突必须失败，而不是静默改数")
        self.assertIn("21 个电子", output)          # 电子数
        self.assertIn("奇数", output)               # 电子数奇偶
        self.assertIn("6/4/2", output)              # 合法邻近值
        self.assertNotRegex(text, r"MULTIPLICITY\s+6\b",
                            "请求值 5 被静默改成 6 —— 这个开关就被悄悄吞掉了")
        self.assertNotRegex(text, r"MULTIPLICITY\s+5\b")

    def test_compatible_explicit_mult_is_locked_and_visible(self):
        code, output, text = self._run_captured(["cell", "--spin", "--charge", "2", "--mult", "6"])

        self.assertEqual(code, 0)
        self.assertRegex(text, r"MULTIPLICITY\s+6\b")     # 原样落进产物
        self.assertIn("[自旋锁定] MULTIPLICITY 由命令行锁定为 6", output)

    def test_derived_multiplicity_still_autofixes_parity(self):
        """派生路径（ΣMAG + 1，无 --mult）保留 ±1 奇偶微调：那是估计容差，不是用户请求。"""
        code, output, text = self._run_captured(["cell", "--spin"])

        self.assertEqual(code, 0)
        # Fe 默认 MAG=4 → Σ未成对 4 → MULT=5，再按 23 价电子奇偶自动 +1 成 6
        self.assertRegex(text, r"MULTIPLICITY\s+6\b")
        self.assertIn("奇偶冲突", output)
        self.assertNotIn("[自旋锁定]", output)      # 没点名 --mult 就不该有锁定提示

    def test_no_spin_forces_rks(self):
        text = self._run(["cell", "--no-spin"])

        self.assertRegex(text, r"UKS\s+(\.FALSE\.|F\b)")   # CP2K 同时接受 .FALSE. 与 F
        self.assertRegex(text, r"MULTIPLICITY\s+1\b")

    def test_mult_without_spin_is_never_silently_downgraded(self):
        """最像"开关没用"的失败模式：给了 --mult 却静默产出 MULTIPLICITY 1。

        允许两种正确结局：要么在工作流里明确报错，要么产物里真的写上该多重度
        （此时 UKS 必须为真）。
        """
        with workdir("flags-cell-rks-mult"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer), patched_inputs(CELL_ANSWERS):
                _, output = run_silently(cp2kflow.main,
                                         ["cell", "--no-spin", "--mult", "5"])
            text = read("cell_opt.inp") if os.path.exists("cell_opt.inp") else ""

        raised = "错误" in output or "ChargeSpinError" in output or "自旋" in output
        honoured = "MULTIPLICITY 5" in text and "UKS .TRUE." in text
        self.assertTrue(raised or honoured,
                        "既没报错、产物里也没写 MULTIPLICITY 5 —— 这个开关就被静默吞掉了")


if __name__ == "__main__":
    unittest.main()
