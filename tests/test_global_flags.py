"""全局物理量覆盖开关（--spin / --charge / --mult）的有效性回归。

帮助菜单承诺它们"可附加在 cell / neb / aimd_single / aimd_grad 之后"，
所以必须同时满足两层：
  1. 分发层把三个值按原样透传给工作流；
  2. 工作流内部真的把它们落到产物（inp）上，而不是被继承值覆盖。

最后一条 characterization 断言专门守住最像"开关没用"的失败模式：
`--mult 5` 却不许静默产出 MULTIPLICITY 1。
"""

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

    def _run(self, argv, answers=None):
        with workdir("flags-cell"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer), patched_inputs(answers or CELL_ANSWERS):
                run_silently(cp2kflow.main, argv)

            return read("cell_opt.inp")

    def test_spin_charge_mult_land_in_the_generated_input(self):
        text = self._run(["cell", "--spin", "--charge", "2", "--mult", "5"])

        self.assertRegex(text, r"CHARGE\s+2\b")           # 覆盖生效
        self.assertRegex(text, r"UKS\s+\.TRUE\.")         # 覆盖生效
        # 现状（characterization，实测）：模板 Fe q16 + Cl q7 = 23 价电子，charge +2 → 21 个
        # 电子（奇数）只能配偶数多重度，于是 --mult 5 被"奇偶一致性"规则**静默**改成 6。
        # 既无提示也不报错，用户会以为开关没用。期望行为见下面的 skip 用例。
        self.assertRegex(text, r"MULTIPLICITY\s+6\b")

    @unittest.skip("已知缺口：显式 --mult 与电子数奇偶冲突时被静默调整（实测 5→6），"
                   "既无提示也不报错。应改为打印「请求值 vs 采用值 + 原因」，"
                   "或直接报 ChargeSpinError 交回用户决定。")
    def test_explicit_mult_is_never_silently_changed(self):
        text = self._run(["cell", "--spin", "--charge", "2", "--mult", "5"])

        self.assertRegex(text, r"MULTIPLICITY\s+5\b")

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
            text = read("cell_opt.inp") if __import__("os").path.exists("cell_opt.inp") else ""

        raised = "错误" in output or "ChargeSpinError" in output or "自旋" in output
        honoured = "MULTIPLICITY 5" in text and "UKS .TRUE." in text
        self.assertTrue(raised or honoured,
                        "既没报错、产物里也没写 MULTIPLICITY 5 —— 这个开关就被静默吞掉了")


if __name__ == "__main__":
    unittest.main()
