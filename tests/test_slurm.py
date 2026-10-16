"""Slurm 提交脚本改写层回归（Phase 3 统一了此前 5 处各自的实现；现居 slurmgen.py）。"""

import os
import unittest

import slurmgen

from helpers import read, workdir, write

STANDARD = """#!/bin/bash
#SBATCH -J cp2k_md
#SBATCH -t 48:00:00
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=64
INPUT_FILE="aimd.inp"
OUTPUT_FILE="aimd.out"
srun cp2k.psmp -i $INPUT_FILE > $OUTPUT_FILE
"""

NO_QUOTES = """#!/bin/bash
#SBATCH -J cp2k_md
  INPUT_FILE=aimd.inp
\tOUTPUT_FILE=aimd.out
srun cp2k.psmp -i $INPUT_FILE > $OUTPUT_FILE
"""

LONG_OPTIONS = """#!/bin/bash
#SBATCH --job-name=old_job
#SBATCH --time=24:00:00
INPUT_FILE="aimd.inp"
OUTPUT_FILE="aimd.out"
"""

NO_VARS = """#!/bin/bash
#SBATCH -J cp2k_md
#SBATCH -t 12:00:00
srun cp2k.psmp -i $INPUT_FILE > $OUTPUT_FILE
"""


def _index(lines, predicate):
    for i, line in enumerate(lines):
        if predicate(line):
            return i
    raise AssertionError(f"未找到目标行: {lines}")


class RewriteSlurmScriptTests(unittest.TestCase):
    def test_standard_template_all_four_fields(self):
        out = slurmgen.rewrite_slurm_script(
            STANDARD.splitlines(keepends=True),
            input_file="neb.inp", output_file="neb.out",
            walltime="2:00:00", job_name="neb_job")

        text = "".join(out)
        self.assertIn('#SBATCH -J neb_job\n', text)
        self.assertIn('#SBATCH -t 2:00:00\n', text)
        self.assertIn('INPUT_FILE="neb.inp"\n', text)
        self.assertIn('OUTPUT_FILE="neb.out"\n', text)
        self.assertNotIn("aimd.inp", text)
        self.assertIn("srun cp2k.psmp -i $INPUT_FILE > $OUTPUT_FILE\n", text)
        self.assertIn("#SBATCH --nodes=1\n", text)

    def test_unquoted_and_indented_assignments_are_rewritten(self):
        out = slurmgen.rewrite_slurm_script(
            NO_QUOTES.splitlines(keepends=True),
            input_file="dos.inp", output_file="dos.out")

        text = "".join(out)
        self.assertIn('  INPUT_FILE="dos.inp"\n', text)      # 缩进保留
        self.assertIn('OUTPUT_FILE="dos.out"\n', text)       # 无引号也能改
        self.assertNotIn("aimd", text)

    def test_missing_variables_are_inserted_after_sbatch_block(self):
        out = slurmgen.rewrite_slurm_script(
            NO_VARS.splitlines(keepends=True),
            input_file="aimd.inp", output_file="aimd.out")

        last_sbatch = max(i for i, l in enumerate(out) if l.startswith("#SBATCH"))
        idx_in = _index(out, lambda l: l.startswith("INPUT_FILE"))
        idx_out = _index(out, lambda l: l.startswith("OUTPUT_FILE"))
        idx_run = _index(out, lambda l: "srun" in l)

        self.assertLess(last_sbatch, idx_in)
        self.assertLess(idx_in, idx_out)
        self.assertLess(idx_out, idx_run)
        self.assertIn('INPUT_FILE="aimd.inp"\n', "".join(out))

    def test_long_options_are_rewritten(self):
        out = slurmgen.rewrite_slurm_script(
            LONG_OPTIONS.splitlines(keepends=True),
            walltime="72:00:00", job_name="cp2k_dos")

        text = "".join(out)
        self.assertIn('#SBATCH -t 72:00:00\n', text)
        self.assertIn('#SBATCH -J cp2k_dos\n', text)
        self.assertNotIn("--job-name=old_job", text)
        self.assertNotIn("--time=24:00:00", text)

    def test_missing_time_and_job_are_inserted_after_sbatch_block(self):
        template = """#!/bin/bash
#SBATCH --nodes=1
INPUT_FILE="x.inp"
"""
        out = slurmgen.rewrite_slurm_script(template.splitlines(keepends=True),
                                         walltime="3:00:00", job_name="newjob")

        text = "".join(out)
        self.assertIn('#SBATCH -t 3:00:00\n', text)
        self.assertIn('#SBATCH -J newjob\n', text)
        idx_job = _index(out, lambda l: "newjob" in l)
        idx_sbatch = max(i for i, l in enumerate(out) if l.startswith("#SBATCH") and "newjob" not in l)
        idx_input = _index(out, lambda l: l.startswith("INPUT_FILE"))
        self.assertLess(idx_sbatch, idx_job)
        self.assertLess(idx_job, idx_input)

    def test_missing_variable_is_placed_next_to_existing_one(self):
        """模板已有 INPUT_FILE 时，补插的 OUTPUT_FILE 必须紧跟其后（保持 INPUT→OUTPUT 顺序）。"""
        template = """#!/bin/bash
#SBATCH -t 12:00:00
INPUT_FILE=old.inp
srun cp2k.psmp -i $INPUT_FILE
"""
        out = slurmgen.rewrite_slurm_script(template.splitlines(keepends=True),
                                         input_file="new.inp", output_file="new.out")

        idx_in = _index(out, lambda l: l.startswith("INPUT_FILE"))
        idx_out = _index(out, lambda l: l.startswith("OUTPUT_FILE"))
        self.assertEqual(idx_out, idx_in + 1)
        self.assertIn('INPUT_FILE="new.inp"\n', "".join(out))
        self.assertIn('OUTPUT_FILE="new.out"\n', "".join(out))

    def test_walltime_is_normalized_inside_rewrite(self):
        out = slurmgen.rewrite_slurm_script(["#!/bin/bash\n"], walltime="48")

        self.assertIn("#SBATCH -t 48:00:00\n", "".join(out))

    def test_unrelated_lines_are_untouched_and_order_preserved(self):
        original = STANDARD.splitlines(keepends=True)
        out = slurmgen.rewrite_slurm_script(original, output_file="neb.out")

        self.assertEqual(len(out), len(original))
        for src, dst in zip(original, out):
            if src.startswith("OUTPUT_FILE"):
                continue
            self.assertEqual(src, dst)

    def test_only_requested_fields_change(self):
        out = slurmgen.rewrite_slurm_script(STANDARD.splitlines(keepends=True),
                                         input_file="only.inp")
        text = "".join(out)

        self.assertIn('INPUT_FILE="only.inp"\n', text)
        self.assertIn('OUTPUT_FILE="aimd.out"\n', text)      # 未请求 → 不动
        self.assertIn('#SBATCH -t 48:00:00\n', text)


class WalltimeTests(unittest.TestCase):
    def test_read_walltime_short_and_long(self):
        short = ["#SBATCH -t 48:00:00\n", "#SBATCH --nodes=1\n"]
        long_opt = ["#SBATCH --time=2-00:00:00\n"]

        self.assertEqual(slurmgen.read_walltime(short), "48:00:00")
        self.assertEqual(slurmgen.read_walltime(long_opt), "2-00:00:00")
        self.assertEqual(slurmgen.read_walltime([], "1:00:00"), "1:00:00")

    def test_normalize_walltime(self):
        self.assertEqual(slurmgen.normalize_walltime("48", "120:00:00"), "48:00:00")
        self.assertEqual(slurmgen.normalize_walltime("", "120:00:00"), "120:00:00")
        self.assertEqual(slurmgen.normalize_walltime("2-00:00:00", "120:00:00"), "2-00:00:00")
        self.assertEqual(slurmgen.normalize_walltime(None, "120:00:00"), "120:00:00")


class WriteSlurmScriptTests(unittest.TestCase):
    def test_roundtrip_and_dry_run(self):
        with workdir("slurm-write"):
            write("src.sh", STANDARD)

            slurmgen.write_slurm_script("src.sh", "out.sh", input_file="aimd2.inp",
                                     output_file="aimd2.out", walltime="8:00:00")
            self.assertIn('INPUT_FILE="aimd2.inp"', read("out.sh"))
            self.assertEqual(read("src.sh"), STANDARD, "源脚本不得被改动")

            slurmgen.write_slurm_script("src.sh", "dry.sh", input_file="x.inp", dry_run=True)
            self.assertFalse(os.path.exists("dry.sh"))


if __name__ == "__main__":
    unittest.main()
