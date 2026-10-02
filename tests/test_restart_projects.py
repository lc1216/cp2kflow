"""restart 多 PROJECT 断点分组的回归。"""

import os
import unittest

from helpers import patched_inputs, read, run_silently, workdir, write

from flows import restart

SCRIPT = ("#!/bin/bash\n#SBATCH -J cp2k\n#SBATCH -t 1:00:00\n"
          "INPUT_FILE=\"aimd.inp\"\nOUTPUT_FILE=\"aimd.out\"\n")


class DiscoverGroupsTests(unittest.TestCase):
    def test_groups_by_project_prefix(self):
        with workdir("restart-groups"):
            for name in ("aimd-1.restart", "aimd-2.restart", "cell_opt-1.restart",
                         "lonely.restart", "aimd-1.restart.bak-1"):
                write(name, "# restart\n")

            groups = restart.discover_restart_files()

            self.assertEqual(sorted(groups), ["aimd", "cell_opt", "lonely"])
            self.assertEqual(len(groups["aimd"]), 2)
            self.assertNotIn("aimd-1.restart.bak-1", groups["aimd"])

    def test_prefers_number_one_even_if_older(self):
        with workdir("restart-number"):
            write("aimd-1.restart", "# current\n")
            write("aimd-2.restart", "# rotated\n")
            os.utime("aimd-1.restart", (1_600_000_000, 1_600_000_000))
            os.utime("aimd-2.restart", (1_700_000_000, 1_700_000_000))

            chosen = restart.pick_latest_restart(["aimd-1.restart", "aimd-2.restart"])

            self.assertEqual(chosen, "aimd-1.restart")      # -1 恒为 CP2K 最新写出

    def test_falls_back_to_mtime_without_number(self):
        with workdir("restart-mtime"):
            write("plain-a.restart", "# a\n")
            write("plain-b.restart", "# b\n")
            os.utime("plain-a.restart", (1_600_000_000, 1_600_000_000))
            os.utime("plain-b.restart", (1_700_000_000, 1_700_000_000))

            self.assertEqual(restart.pick_latest_restart(["plain-a.restart", "plain-b.restart"]),
                             "plain-b.restart")

    def test_auxiliary_notes_mention_wfn_and_ext_restart(self):
        with workdir("restart-notes"):
            write("aimd-RESTART.wfn", "binary\n")
            write("aimd.inp", "&GLOBAL\n&END GLOBAL\n&EXT_RESTART\n  RESTART_FILE_NAME x\n&END EXT_RESTART\n")

            notes = restart.describe_auxiliary_restarts()

            self.assertTrue(any("RESTART.wfn" in n for n in notes))
            self.assertTrue(any("EXT_RESTART" in n for n in notes))


class WorkflowGroupSelectionTests(unittest.TestCase):
    def _fixture(self):
        write("cp2k_slurm.sh", SCRIPT)
        write("aimd-1.restart", "# aimd\n")
        write("cell_opt-1.restart", "# cell\n")
        os.utime("aimd-1.restart", (1_700_000_000, 1_700_000_000))
        os.utime("cell_opt-1.restart", (1_600_000_000, 1_600_000_000))
        write("aimd.out", "# log\n")

    def test_single_project_is_silent(self):
        with workdir("restart-single"):
            write("cp2k_slurm.sh", SCRIPT)
            write("aimd-1.restart", "# aimd\n")
            write("aimd.out", "# log\n")

            _, output = run_silently(restart.run_restart_workflow)

            self.assertIn('INPUT_FILE="aimd-1.restart"', read("cp2k_restart.sh"))
            self.assertNotIn("请选择要接力的 PROJECT", output)

    def test_multiple_projects_ask_and_honour_choice(self):
        with workdir("restart-multi"):
            self._fixture()
            # 候选按修改时间倒序：aimd 在前、cell_opt 在后 → 选 2 即 cell_opt
            with patched_inputs(["2"]):
                _, output = run_silently(restart.run_restart_workflow)

            self.assertIn("检测到多个 PROJECT", output)
            self.assertIn('INPUT_FILE="cell_opt-1.restart"', read("cp2k_restart.sh"))

    def test_multiple_projects_default_picks_newest(self):
        with workdir("restart-multi-default"):
            self._fixture()
            with patched_inputs([""]):          # 直接回车 = 默认第一项（最新的 aimd）
                run_silently(restart.run_restart_workflow)

            self.assertIn('INPUT_FILE="aimd-1.restart"', read("cp2k_restart.sh"))


if __name__ == "__main__":
    unittest.main()
