"""restart 统一自动识别入口（裸 `restart`）的回归。

覆盖：自动识别体检摘要、按序执行所有适用动作、非破坏/幂等、
不碰主日志、显式覆盖句柄（pos/out/continue/md）与位置参数分发规则。
"""

import io
import os
import unittest
from unittest import mock

from helpers import captured, read, run_silently, workdir, write

import cp2kflow
from flows import restart

SCRIPT = ("#!/bin/bash\n#SBATCH -J cp2k\n#SBATCH -t 1:00:00\n"
          "INPUT_FILE=\"aimd.inp\"\nOUTPUT_FILE=\"aimd.out\"\n")

SUMMARY_CLEAN = ("  [自动识别] pos 重叠: 无 | frc: 无 | cell: 无 | ener: 无 | "
                 "主日志+备份可缝合: 无 | 断点: 0 个")


# --------------------------------------------------------------------------
# 夹具
# --------------------------------------------------------------------------
def xyz_frame(step):
    """一帧 CP2K pos/frc 轨迹（2 原子），注释行带 `i = <step>`。"""
    return ("{:>8d}\n".format(2)
            + " i = {:>8d}, time = {:>12.3f}, E = {:>20.10f}\n".format(step, float(step), -1.0 - step)
            + " {:<2s}        {:>14.10f}        {:>14.10f}        {:>14.10f}\n".format("Fe", 0.0, 0.0, 0.0)
            + " {:<2s}        {:>14.10f}        {:>14.10f}        {:>14.10f}\n".format("Cl", 1.0, 0.0, 0.0))


def write_pos_overlap(name="aimd-pos-1.xyz"):
    """含续跑重叠帧（i = 2 出现两次）的位置轨迹。"""
    return write(name, xyz_frame(1) + xyz_frame(2) + xyz_frame(2))


def write_with_bom(name, content):
    """按 Windows 编辑器 / PowerShell 5.1 `Set-Content -Encoding utf8` 的写法落盘。

    首行因此带 UTF-8 BOM（`\\ufeff`）——正是"首行原子数读不出来"的触发条件。
    """
    path = os.path.abspath(name)
    with io.open(path, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(content)
    return path


def write_pos_overlap_with_bom(name="aimd-pos-1.xyz"):
    """同 write_pos_overlap，但整份轨迹带 UTF-8 BOM。"""
    return write_with_bom(name, xyz_frame(1) + xyz_frame(2) + xyz_frame(2))


def write_cell_overlap(name="aimd-1.cell"):
    return write(name, "# Step Time\n1 0.0\n2 1.0\n2 1.0\n")


def write_ener_overlap(name="aimd-1.ener"):
    return write(name, "# Step Nr. Time E\n1 -1.0\n2 -2.0\n2 -2.0\n")


def write_stitchable_log(out_name="aimd.out"):
    """主日志（Step 5 起）+ 备份（Step 1..5），可切片缝合。"""
    write(out_name, "MD| Step number    5\nMD| Step number    6\n")
    write(out_name + ".bak",
          "MD| Step number    1\nMD| Step number    2\nMD| Step number    3\n"
          "MD| Step number    4\nMD| Step number    5\n")
    return out_name


def snapshot():
    """当前目录的文件清单 + 内容快照（用于幂等比对）。"""
    return {name: read_norm(name) for name in sorted(os.listdir(".")) if os.path.isfile(name)}


def read_norm(path):
    """本工具产物用默认 newline 写出（Windows 上是 \\r\\n），比对前统一成 \\n。"""
    return read(path).replace("\r\n", "\n")


def count_xyz_frames(path):
    return read(path).count(", time =")


# --------------------------------------------------------------------------
# 自动识别模式
# --------------------------------------------------------------------------
class AutoModeTests(unittest.TestCase):
    def test_clean_directory_reports_and_writes_nothing(self):
        with workdir("auto-clean"):
            code, output = run_silently(restart.run_auto_workflow)

            self.assertEqual(code, 0)
            self.assertIn(SUMMARY_CLEAN, output)
            self.assertIn("未检测到任何可处理的断点或重叠数据", output)
            self.assertIn("未写入任何文件", output)
            self.assertEqual(os.listdir("."), [], "干净目录下不得落任何文件")

    def test_pos_overlap_is_cleaned_and_reported(self):
        with workdir("auto-pos"):
            write_pos_overlap()

            code, output = run_silently(restart.run_auto_workflow)

            self.assertEqual(code, 0)
            self.assertIn("  [自动识别] pos 重叠: 有 | frc: 无 | cell: 无 | ener: 无 | "
                          "主日志+备份可缝合: 无 | 断点: 0 个", output)
            self.assertIn("[自动动作 1/1] 位置轨迹重叠清洗 (pos)", output)
            self.assertTrue(os.path.exists("aimd-pos-1-restart.xyz"))
            self.assertIn("aimd-pos-1-restart.xyz", output)
            self.assertEqual(count_xyz_frames("aimd-pos-1-restart.xyz"), 2)   # 3 帧 -> 去重剩 2
            self.assertFalse(os.path.exists("cp2k_restart.sh"))
            self.assertTrue(os.path.exists("aimd-pos-1.xyz"), "原轨迹必须保持原样")

    def test_main_log_with_backup_is_stitched(self):
        with workdir("auto-out"):
            write_stitchable_log()

            code, output = run_silently(restart.run_auto_workflow)

            self.assertEqual(code, 0)
            self.assertIn("主日志+备份可缝合: 有", output)
            self.assertIn("aimd-restart.out", output)
            # 备份 1..4 + 新日志 5..6 精确合龙
            self.assertEqual(read_norm("aimd-restart.out"),
                             "MD| Step number    1\nMD| Step number    2\nMD| Step number    3\n"
                             "MD| Step number    4\nMD| Step number    5\nMD| Step number    6\n")

    def test_without_restart_file_the_main_log_is_never_archived(self):
        with workdir("auto-no-restart"):
            write_stitchable_log()

            run_silently(restart.run_auto_workflow)

            self.assertEqual(read("aimd.out"), "MD| Step number    5\nMD| Step number    6\n")
            self.assertEqual(read("aimd.out.bak"),
                             "MD| Step number    1\nMD| Step number    2\nMD| Step number    3\n"
                             "MD| Step number    4\nMD| Step number    5\n")
            self.assertEqual([n for n in os.listdir(".") if n.startswith("aimd.out.bak.")], [],
                             "没有断点就不该轮转备份")
            self.assertFalse(os.path.exists("cp2k_restart.sh"))

    def test_restart_file_triggers_both_cleaning_and_continue(self):
        with workdir("auto-both"):
            write("cp2k_slurm.sh", SCRIPT)
            write("aimd-1.restart", "# restart payload\n")
            write("aimd.out", "# old main log\n")
            write_pos_overlap()

            code, output = run_silently(restart.run_auto_workflow)

            self.assertEqual(code, 0)
            self.assertIn("  [自动识别] pos 重叠: 有 | frc: 无 | cell: 无 | ener: 无 | "
                          "主日志+备份可缝合: 无 | 断点: 1 个", output)
            self.assertIn("[自动动作 1/2] 位置轨迹重叠清洗 (pos)", output)
            self.assertIn("[自动动作 2/2] 断点接力续跑 (continue)", output)
            self.assertTrue(os.path.exists("aimd-pos-1-restart.xyz"), "接力时也必须清洗")
            generated = read("cp2k_restart.sh")
            self.assertIn('INPUT_FILE="aimd-1.restart"', generated)
            self.assertIn('OUTPUT_FILE="aimd.out"', generated)
            self.assertEqual(read("aimd.out.bak"), "# old main log\n")

    def test_cleaning_happens_before_the_log_is_archived(self):
        """顺序契约：缝合要用归档前的 (主日志, .bak)，所以清洗必须排在接力之前。"""
        with workdir("auto-order"):
            write("cp2k_slurm.sh", SCRIPT)
            write("aimd-1.restart", "# restart payload\n")
            write("aimd.out", "MD| Step number    5\nMD| Step number    6\n")
            write("aimd.out.bak", "MD| Step number    1\nMD| Step number    5\n")

            run_silently(restart.run_auto_workflow)

            self.assertEqual(read_norm("aimd-restart.out"),
                             "MD| Step number    1\nMD| Step number    5\nMD| Step number    6\n")
            self.assertEqual(read("aimd.out.bak"), "MD| Step number    5\nMD| Step number    6\n")

    def test_running_twice_is_idempotent(self):
        with workdir("auto-twice"):
            write("cp2k_slurm.sh", SCRIPT)
            write("aimd-1.restart", "# restart payload\n")
            write("aimd.out", "# old main log\n")
            write("aimd.out.bak", "# previous log\n")
            write_pos_overlap()

            first_code, _ = run_silently(restart.run_auto_workflow)
            after_first = snapshot()
            second_code, _ = run_silently(restart.run_auto_workflow)
            after_second = snapshot()

            self.assertEqual((first_code, second_code), (0, 0))
            self.assertEqual(after_first, after_second, "第二次跑不得新增/损坏任何产物")

    def test_bom_encoded_pos_overlap_is_still_detected_and_cleaned(self):
        """回归：轨迹带 UTF-8 BOM 时首行原子数读不出来（Fix 3 前：静默漏检/错位）。

        旧行为实测：`_internal_xyz_has_duplicates` 会因首行 `\\ufeff` 解析失败而错位滑动，
        清理流还会把第一帧当成"多余块"丢掉 —— 报着"已清洗"却只导出 1 帧，
        或者在别的重叠形态下直接报"无重叠"跳过清洗。现在按 utf-8-sig 读，行为与无 BOM 一致。
        """
        with workdir("auto-pos-bom"):
            write_pos_overlap_with_bom()

            code, output = run_silently(restart.run_auto_workflow)

            self.assertEqual(code, 0)
            self.assertIn("  [自动识别] pos 重叠: 有 | frc: 无 | cell: 无 | ener: 无 | "
                          "主日志+备份可缝合: 无 | 断点: 0 个", output)
            self.assertIn("[自动动作 1/1] 位置轨迹重叠清洗 (pos)", output)
            self.assertTrue(os.path.exists("aimd-pos-1-restart.xyz"),
                            "带 BOM 的重叠轨迹也必须被清洗（Fix 3 前这里会静默跳过）")
            self.assertEqual(count_xyz_frames("aimd-pos-1-restart.xyz"), 2)   # 3 帧 -> 去重剩 2
            self.assertEqual(count_xyz_frames("aimd-pos-1.xyz"), 3, "原轨迹必须保持原样")

    def test_bom_encoded_overlap_on_the_first_step_is_not_reported_as_clean(self):
        """最隐蔽的漏检形态：重叠正好发生在首帧（i = 1 出现两次）。

        Fix 3 前首行 BOM 让第一帧整个解析不出来，探测器只看得到一帧 → 报"无重叠"、
        不写任何产物（这正是"静默漏检"）。BOM 容错后必须照常探测并清洗。
        """
        with workdir("auto-pos-bom-first-step"):
            write_with_bom("aimd-pos-1.xyz", xyz_frame(1) + xyz_frame(1))

            code, output = run_silently(restart.run_auto_workflow)

            self.assertEqual(code, 0)
            self.assertIn("pos 重叠: 有", output)
            self.assertTrue(os.path.exists("aimd-pos-1-restart.xyz"))
            self.assertEqual(count_xyz_frames("aimd-pos-1-restart.xyz"), 1)

    def test_all_five_cleanings_can_fire_in_one_pass(self):
        with workdir("auto-five"):
            write_pos_overlap()
            write("aimd-frc-1.xyz", xyz_frame(1) + xyz_frame(1))
            write_cell_overlap()
            write_ener_overlap()
            write_stitchable_log()

            _, output = run_silently(restart.run_auto_workflow)

            self.assertIn("pos 重叠: 有 | frc: 有 | cell: 有 | ener: 有", output)
            for name in ("aimd-pos-1-restart.xyz", "aimd-frc-1-restart.xyz",
                         "aimd-1-restart.cell", "aimd-1-restart.ener", "aimd-restart.out"):
                self.assertTrue(os.path.exists(name), name)


# --------------------------------------------------------------------------
# 显式覆盖句柄（旧脚本/旧习惯必须原样可用）
# --------------------------------------------------------------------------
class ExplicitSubcommandTests(unittest.TestCase):
    def _fixture(self):
        write("cp2k_slurm.sh", SCRIPT)
        write("aimd-1.restart", "# restart payload\n")
        write("aimd.out", "# old main log\n")
        write_pos_overlap()

    def test_pos_only_cleans_and_never_touches_the_log(self):
        with workdir("explicit-pos"):
            self._fixture()

            code, output = run_silently(restart.run_restart_command, 'pos', '.')

            self.assertEqual(code, 0)
            self.assertIn("restart pos", output)
            self.assertTrue(os.path.exists("aimd-pos-1-restart.xyz"))
            self.assertFalse(os.path.exists("cp2k_restart.sh"))
            self.assertEqual(read("aimd.out"), "# old main log\n")

    def test_out_only_stitches_and_never_generates_the_script(self):
        with workdir("explicit-out"):
            self._fixture()
            write_stitchable_log("aimd.out")

            code, _ = run_silently(restart.run_restart_command, 'out', '.')

            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists("aimd-restart.out"))
            self.assertFalse(os.path.exists("aimd-pos-1-restart.xyz"))
            self.assertFalse(os.path.exists("cp2k_restart.sh"))

    def test_continue_is_exactly_the_old_bare_restart(self):
        with workdir("explicit-continue"):
            self._fixture()

            code, output = run_silently(restart.run_restart_command, 'continue', '.')

            self.assertEqual(code, 0)
            self.assertIn("CP2K 通用前缀重启引擎", output)
            self.assertIn('INPUT_FILE="aimd-1.restart"', read("cp2k_restart.sh"))
            self.assertEqual(read("aimd.out.bak"), "# old main log\n")
            self.assertFalse(os.path.exists("aimd-pos-1-restart.xyz"), "continue 不做任何清洗")

    def test_md_runs_all_cleanings_without_continue(self):
        with workdir("explicit-md"):
            self._fixture()
            write_cell_overlap()
            write_ener_overlap()

            code, _ = run_silently(restart.run_restart_command, 'md', '.')

            self.assertEqual(code, 0)
            for name in ("aimd-pos-1-restart.xyz", "aimd-1-restart.cell", "aimd-1-restart.ener"):
                self.assertTrue(os.path.exists(name), name)
            self.assertFalse(os.path.exists("cp2k_restart.sh"))


# --------------------------------------------------------------------------
# 位置参数解析与 CLI 分发
# --------------------------------------------------------------------------
class DispatchTests(unittest.TestCase):
    def test_resolution_rule(self):
        cases = [
            ([], (None, ".")),
            (["md"], ("md", ".")),
            (["continue"], ("continue", ".")),
            (["./somewhere"], (None, "./somewhere")),
            (["./somewhere", "md"], ("md", "./somewhere")),
            (["pos", "./somewhere"], ("pos", "./somewhere")),
            (["MD"], ("md", ".")),                       # 子命令大小写不敏感
        ]
        for args, expected in cases:
            self.assertEqual(restart.resolve_restart_args(args), expected, args)

    def test_ambiguous_or_unknown_arguments_are_rejected(self):
        with self.assertRaises(ValueError):
            restart.resolve_restart_args(["pos", "a", "b"])
        with self.assertRaises(ValueError):
            restart.resolve_restart_args(["somedir", "bogus"])

    def test_cli_forwards_dir_and_subcommand(self):
        with workdir("dispatch-args"):
            os.makedirs("somewhere", exist_ok=True)
            seen = []

            def fake_command(sub_command=None, target_dir=".", profile="cpu"):
                seen.append((sub_command, target_dir))
                return 0

            with mock.patch.object(restart, "run_restart_command", fake_command):
                with captured():
                    self.assertEqual(cp2kflow.main(["restart", "md"]), 0)
                    self.assertEqual(cp2kflow.main(["restart", "somewhere"]), 0)
                    self.assertEqual(cp2kflow.main(["restart", "somewhere", "md"]), 0)
                    self.assertEqual(cp2kflow.main(["restart"]), 0)

            self.assertEqual(seen, [("md", "."), (None, "somewhere"), ("md", "somewhere"), (None, ".")])

    def test_missing_directory_fails_loudly(self):
        with workdir("dispatch-missing"), captured() as buf:
            self.assertEqual(cp2kflow.main(["restart", "no-such-dir"]), 1)

        self.assertIn("目录不存在", buf.getvalue())

    def test_bare_restart_auto_detects_inside_the_given_directory(self):
        with workdir("dispatch-dir-run") as root:
            os.makedirs("sub", exist_ok=True)
            write("sub/aimd-pos-1.xyz", xyz_frame(1) + xyz_frame(2) + xyz_frame(2))

            with captured():
                code = cp2kflow.main(["restart", "sub"])

            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists("sub/aimd-pos-1-restart.xyz"))
            self.assertFalse(os.path.exists("aimd-pos-1-restart.xyz"))
            self.assertEqual(os.path.abspath(os.getcwd()), os.path.abspath(root),
                             "跑完必须还原工作目录")

    def test_dir_plus_md_runs_the_explicit_override_in_that_directory(self):
        with workdir("dispatch-dir-md") as root:
            os.makedirs("sub", exist_ok=True)
            write("sub/aimd-1.ener", "# Step Nr. Time E\n1 -1.0\n2 -2.0\n2 -2.0\n")

            with captured():
                code = cp2kflow.main(["restart", "sub", "md"])

            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists("sub/aimd-1-restart.ener"))
            self.assertEqual(os.path.abspath(os.getcwd()), os.path.abspath(root))


if __name__ == "__main__":
    unittest.main()
