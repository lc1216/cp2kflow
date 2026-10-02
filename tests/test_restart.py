"""restart 模块回归：重启脚本变量改写 + 主日志选择。"""

import os
import unittest

from helpers import (
    SLURM_TEMPLATE,
    SLURM_TEMPLATE_NO_INPUT,
    SLURM_TEMPLATE_NO_OUTPUT,
    read,
    run_silently,
    workdir,
    write,
)

from flows import restart


class RestartScriptTests(unittest.TestCase):
    def _fixture(self, script=SLURM_TEMPLATE, restart_files=("aimd-1.restart",), logs=("aimd.out",)):
        write("cp2k_slurm.sh", script)
        for name in restart_files:
            write(name, "# restart payload\n")
        for name in logs:
            write(name, "# old main log\n")

    def test_generates_restart_script_with_input_and_output(self):
        with workdir("restart-basic"):
            self._fixture()
            run_silently(restart.run_restart_workflow)

            generated = read("cp2k_restart.sh")
            self.assertIn('INPUT_FILE="aimd-1.restart"', generated)
            self.assertIn('OUTPUT_FILE="aimd.out"', generated)
            self.assertTrue(os.path.exists("aimd.out.bak"), "旧主日志应被归档为 .bak")
            self.assertEqual(read("aimd.out.bak"), "# old main log\n")

    def test_input_file_inserted_when_template_lacks_it(self):
        with workdir("restart-insert"):
            self._fixture(script=SLURM_TEMPLATE_NO_INPUT)
            run_silently(restart.run_restart_workflow)

            self.assertIn('INPUT_FILE="aimd-1.restart"', read("cp2k_restart.sh"))

    def test_latest_restart_file_is_selected(self):
        """CP2K 语义：`-1.restart` 恒为最新写出，即使 `-2` 的修改时间更晚也优先它。

        （未带序号的断点才按修改时间取最新，见 test_restart_projects.py）
        """
        with workdir("restart-latest"):
            self._fixture(restart_files=("aimd-1.restart", "aimd-2.restart"))
            os.utime("aimd-1.restart", (1_600_000_000, 1_600_000_000))
            os.utime("aimd-2.restart", (1_700_000_000, 1_700_000_000))
            run_silently(restart.run_restart_workflow)

            self.assertIn('INPUT_FILE="aimd-1.restart"', read("cp2k_restart.sh"))

    def test_slurm_stdout_log_is_never_taken_as_main_log(self):
        with workdir("restart-slurm-log"):
            self._fixture(script=SLURM_TEMPLATE_NO_OUTPUT, logs=("aimd.out", "slurm-998877.out"))
            os.utime("slurm-998877.out", (1_700_000_000, 1_700_000_000))  # slurm 日志更新
            run_silently(restart.run_restart_workflow)

            generated = read("cp2k_restart.sh")
            self.assertNotIn("slurm-998877", generated)
            self.assertIn('OUTPUT_FILE="aimd.out"', generated)
            self.assertTrue(os.path.exists("aimd.out.bak"))
            self.assertTrue(os.path.exists("slurm-998877.out"), "Slurm 日志不应被归档或删除")

    def test_output_file_inserted_when_template_lacks_it(self):
        with workdir("restart-insert-output"):
            self._fixture(script=SLURM_TEMPLATE_NO_OUTPUT)
            run_silently(restart.run_restart_workflow)

            self.assertIn('OUTPUT_FILE="aimd.out"', read("cp2k_restart.sh"))


class OutStitchFilterTests(unittest.TestCase):
    def test_out_clean_workflow_ignores_slurm_logs(self):
        with workdir("restart-out-slurm"):
            write("slurm-12345.out", "MD| Step number    7\n")
            write("slurm-12345.out.bak", "MD| Step number    7\n")

            _, out = run_silently(restart.run_out_clean_workflow)

            self.assertFalse(os.path.exists("slurm-12345-restart.out"))
            self.assertIn("未发现", out)


if __name__ == "__main__":
    unittest.main()
