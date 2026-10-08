"""物理量覆盖（自旋 / 电荷 / 多重度）的有效性回归。

命令行开关已全部取消（只剩 `--no-submit`），非交互通道是 `spec` 的 `options`
（= 工作流函数的关键字参数）。所以这里跑两层：
  1. `options` 必须把值原样透传给工作流；
  2. 工作流内部真的把它们落到产物（inp）上，而不是被继承值覆盖。

最终三条断言守住"显式点名到底有没有用"：
  - 显式多重度与电子数奇偶**冲突** → 必须报错，绝不静默改成别的值；
  - 显式多重度与奇偶**相容** → 原样落进产物，并打印一行锁定提示；
  - **派生**路径（ΣMAG + 1，没有显式点名）→ 保留 ±1 奇偶微调（那是估计容差）。
"""

import contextlib
import io
import os
import unittest
from unittest import mock

from helpers import (
    MULTIWFN_CP2K_TEMPLATE,
    fake_cp2k_data,
    fake_multiwfn,
    read,
    workdir,
    write,
    write_multiwfn_output,
    write_poscar,
)

from core import spec as core_spec

#: cell 的提问序列（spin 通过 options 给出，故不含"是否自旋"那条）：
#: 协议集 / 净电荷 CHARGE（回车）/ 自旋多重度 MULTIPLICITY（回车）/
#: MAG-U / MAX_ITER / TRUST_RADIUS / EPS_SCF / MAX_SCF / SCF 算法 / OT 加速器 / 收敛力
CELL_ANSWERS = ["1", "", "", "", "", "", "", "", "1", "1", ""]


def _writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


class SpecOptionPassthroughTests(unittest.TestCase):
    """第一层：`spec` 的 options（函数关键字参数）必须原样透传。

    这取代了旧版"分发层解析 --spin/--charge/--mult"的回归——那些开关已取消，
    非交互控制的唯一通道就是 options。
    """

    def _capture(self, workflow, options):
        """用真实签名做校验、用替身接住调用，返回替身收到的关键字参数。"""
        seen = {}

        def recorder(*args, **kwargs):
            seen.update(kwargs)

        real_resolve = core_spec.resolve_workflow

        def fake_resolve(name):
            _func, accepted = real_resolve(name)          # 真实签名：options 仍会被校验
            return recorder, accepted

        with mock.patch.object(core_spec, "resolve_workflow", fake_resolve):
            with contextlib.redirect_stdout(io.StringIO()):
                core_spec.run_spec({"workflow": workflow, "options": options,
                                    "answers": []})
        return seen

    def test_all_four_workflows_receive_spin_charge_mult(self):
        cases = {
            "cell": {"spin": True, "charge": 2, "mult": 5},
            "neb": {"base_dir": "neb", "spin": False, "charge": 1, "mult": 3},
            "aimd_single": {"target_dir": "md", "charge": 2, "mult": 5},
            "aimd_grad": {"target_dir": "grad", "charge": 2, "mult": 5},
        }
        for workflow, options in cases.items():
            with self.subTest(workflow=workflow):
                seen = self._capture(workflow, options)

                self.assertEqual(seen.get("charge"), options["charge"])
                self.assertEqual(seen.get("mult"), options["mult"])
                if "spin" in options:
                    self.assertIs(seen.get("spin"), options["spin"])

    def test_orchestration_and_submit_options_reach_the_workflow(self):
        """原来靠开关传的编排控制，现在都必须能从 options 传进来。"""
        seen = self._capture("neb", {"base_dir": "neb", "profile": "gpu", "ci_neb": True,
                                     "ci_steps": 7, "recover_attempts": 2,
                                     "no_wait": True, "skip_endpoints": True})

        self.assertEqual(seen["profile"], "gpu")
        self.assertIs(seen["ci_neb"], True)
        self.assertEqual(seen["ci_steps"], 7)
        self.assertEqual(seen["recover_attempts"], 2)
        self.assertIs(seen["no_wait"], True)
        self.assertIs(seen["skip_endpoints"], True)

    def test_frame_index_and_barostat_virial_options_reach_the_workflow(self):
        seen_aimd = self._capture("aimd_single", {"target_dir": "md",
                                                  "barostat_virial": "X"})
        seen_grad = self._capture("aimd_grad", {"target_dir": "grad", "max_parallel": 4})

        self.assertEqual(seen_aimd["barostat_virial"], "X")
        self.assertEqual(seen_grad["max_parallel"], 4)

    def test_absent_options_leave_the_controls_to_the_workflow_prompts(self):
        seen = self._capture("cell", {})

        self.assertEqual((seen.get("spin"), seen.get("charge"), seen.get("mult")),
                         (None, None, None))


class CellHonoursOverridesTests(unittest.TestCase):
    """第二层：产物必须体现点名值，而不是继承母版。

    通过 `spec` 的 options 驱动（命令行开关已取消），异常按 CLI 的兜底方式转成退出码 1，
    这样"报错而不是静默改数"仍然用退出码 + 输出断言守住。
    """

    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def _run_captured(self, options, answers=None):
        """跑一次 cell 工作流，返回 (退出码, stdout, 产物文本)。"""
        buf = io.StringIO()
        code = 0
        with workdir("flags-cell"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer), contextlib.redirect_stdout(buf):
                try:
                    core_spec.run_spec({"workflow": "cell", "options": options,
                                        "answers": answers or CELL_ANSWERS})
                except Exception as exc:                      # 与 cp2kflow.main 的兜底一致
                    print(f"\n[错误] 工作流执行失败: {type(exc).__name__}: {exc}")
                    code = 1

            text = read("cell_opt.inp") if os.path.exists("cell_opt.inp") else ""
            return code, buf.getvalue(), text

    def _run(self, options, answers=None):
        return self._run_captured(options, answers)[2]

    def test_conflicting_explicit_mult_errors_and_is_never_silently_changed(self):
        # 模板 Fe q16 + Cl q7 = 23 价电子，charge +2 → 21 个电子（奇数），只能配偶数
        # 多重度，故显式 mult 5 无法满足。旧行为（characterization）把它静默改成 6；
        # 现在必须报错，并且**不许**留下任何被篡改的多重度。
        code, output, text = self._run_captured({"spin": True, "charge": 2, "mult": 5})

        self.assertEqual(code, 1, "显式多重度与电子数奇偶冲突必须失败，而不是静默改数")
        self.assertIn("21 个电子", output)          # 电子数
        self.assertIn("奇数", output)               # 电子数奇偶
        self.assertIn("6/4/2", output)              # 合法邻近值
        self.assertNotRegex(text, r"MULTIPLICITY\s+6\b",
                            "请求值 5 被静默改成 6 —— 这个控制就被悄悄吞掉了")
        self.assertNotRegex(text, r"MULTIPLICITY\s+5\b")

    def test_compatible_explicit_mult_is_locked_and_visible(self):
        code, output, text = self._run_captured({"spin": True, "charge": 2, "mult": 6})

        self.assertEqual(code, 0)
        self.assertRegex(text, r"MULTIPLICITY\s+6\b")     # 原样落进产物
        self.assertIn("[自旋锁定] MULTIPLICITY 已按指定值锁定为 6", output)

    def test_derived_multiplicity_still_autofixes_parity(self):
        """派生路径（ΣMAG + 1，没有显式点名）保留 ±1 奇偶微调：那是估计容差，不是用户请求。"""
        code, output, text = self._run_captured({"spin": True})

        self.assertEqual(code, 0)
        # Fe 默认 MAG=4 → Σ未成对 4 → MULT=5，再按 23 价电子奇偶自动 +1 成 6
        self.assertRegex(text, r"MULTIPLICITY\s+6\b")
        self.assertIn("奇偶冲突", output)
        self.assertNotIn("[自旋锁定]", output)      # 没显式点名就不该有锁定提示

    def test_no_spin_forces_rks(self):
        text = self._run({"spin": False})

        self.assertRegex(text, r"UKS\s+(\.FALSE\.|F\b)")   # CP2K 同时接受 .FALSE. 与 F
        self.assertRegex(text, r"MULTIPLICITY\s+1\b")

    def test_mult_without_spin_is_never_silently_downgraded(self):
        """最像"控制没用"的失败模式：显式给了 mult 却静默产出 MULTIPLICITY 1。

        允许两种正确结局：要么在工作流里明确报错，要么产物里真的写上该多重度
        （此时 UKS 必须为真）。
        """
        buf = io.StringIO()
        with workdir("flags-cell-rks-mult"):
            write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
            write_poscar("POSCAR", cell=5.0)
            with fake_multiwfn(_writer), contextlib.redirect_stdout(buf):
                try:
                    core_spec.run_spec({"workflow": "cell",
                                        "options": {"spin": False, "mult": 5},
                                        "answers": CELL_ANSWERS})
                except Exception as exc:
                    print(f"\n[错误] 工作流执行失败: {type(exc).__name__}: {exc}")
            text = read("cell_opt.inp") if os.path.exists("cell_opt.inp") else ""

        output = buf.getvalue()
        raised = "错误" in output or "ChargeSpinError" in output or "自旋" in output
        honoured = "MULTIPLICITY 5" in text and "UKS .TRUE." in text
        self.assertTrue(raised or honoured,
                        "既没报错、产物里也没写 MULTIPLICITY 5 —— 这个控制就被静默吞掉了")


if __name__ == "__main__":
    unittest.main()
