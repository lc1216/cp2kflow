"""🖥 Slurm 提交脚本的统一改写层（纯标准库）。

此前同一件事在 5 处各写了一遍，行为还互不一致：
  - restart.py  : 漏 append，INPUT_FILE 整行被吃掉
  - esc.py      : 正则强制要求引号，`INPUT_FILE=aimd.inp` 静默不替换
  - neb.py / aimd_single.py / aimd_grad.py / aimd2.py: 缺 -t 时插到第 1 行后面

本模块只做一件事，但把它做对：按变量名改写，模板缺行就在 #SBATCH 段之后补插，
未命中的行原样保留（便于 diff 审阅）。

用法::

    slurm.write_slurm_script("cp2k_slurm.sh", "sub/cp2k_slurm.sh",
                             input_file="aimd.inp", output_file="aimd.out",
                             walltime="48:00:00", job_name="cp2k_md")
"""

import os
import re

from config import default_walltime

DEFAULT_SCRIPT = "cp2k_slurm.sh"

_TIME_RE = re.compile(r'^\s*#SBATCH\s+(?:-t|--time=)\s*(\S+)')
_JOB_RE = re.compile(r'^\s*#SBATCH\s+(?:-J|--job-name=)\s*(\S+)')
_SBATCH_RE = re.compile(r'^\s*#SBATCH\b')


def read_walltime(lines, default=None):
    """从脚本行里读出 #SBATCH -t/--time= 的值。"""
    for line in lines:
        m = _TIME_RE.match(line)
        if m:
            return m.group(1)
    return default if default is not None else default_walltime()


def normalize_walltime(raw, default=None):
    """'48' → '48:00:00'；空串 → 默认值；其它原样返回（如 '2-00:00:00'）。"""
    default = default or default_walltime()
    raw = (raw or "").strip()
    if not raw:
        return default
    if raw.isdigit():
        return f"{raw}:00:00"
    return raw


def _indent_of(line):
    return " " * (len(line) - len(line.lstrip()))


def rewrite_slurm_script(lines, input_file=None, output_file=None, walltime=None,
                         job_name=None):
    """改写提交脚本行，返回新行列表。

    - INPUT_FILE / OUTPUT_FILE：命中 `VAR=` 则整行替换（保留缩进），否则补插。
    - walltime / job_name：命中 `#SBATCH -t|--time=` / `#SBATCH -J|--job-name=` 则替换，否则补插。
    - walltime 会先经 normalize_walltime（"48" → "48:00:00"），避免写出 Slurm 解释成 48 分钟的值。
    - 补插位置：
        · #SBATCH 指令 → 追加在 #SBATCH 段末尾（Slurm 要求指令在首个命令之前）
        · 变量声明     → 紧贴模板中已有的 INPUT_FILE/OUTPUT_FILE（保持两者相邻且 INPUT 在前）；
                         模板里一个都没有时才跟在 #SBATCH 段之后
    """
    if walltime is not None:
        walltime = normalize_walltime(walltime)

    new_lines = []
    seen = {"input": False, "output": False, "time": False, "job": False}

    for line in lines:
        if input_file is not None and re.match(r'^\s*INPUT_FILE\s*=', line):
            new_lines.append(f'{_indent_of(line)}INPUT_FILE="{input_file}"\n')
            seen["input"] = True
            continue
        if output_file is not None and re.match(r'^\s*OUTPUT_FILE\s*=', line):
            new_lines.append(f'{_indent_of(line)}OUTPUT_FILE="{output_file}"\n')
            seen["output"] = True
            continue
        if walltime is not None and _TIME_RE.match(line):
            new_lines.append(f'#SBATCH -t {walltime}\n')
            seen["time"] = True
            continue
        if job_name is not None and _JOB_RE.match(line):
            new_lines.append(f'#SBATCH -J {job_name}\n')
            seen["job"] = True
            continue
        new_lines.append(line)

    def _after_sbatch(rows):
        pos = 0
        for i, row in enumerate(rows):
            if row.startswith("#!") or _SBATCH_RE.match(row):
                pos = i + 1
        return pos

    batch_inject = []
    if walltime is not None and not seen["time"]:
        batch_inject.append(f'#SBATCH -t {walltime}\n')
    if job_name is not None and not seen["job"]:
        batch_inject.append(f'#SBATCH -J {job_name}\n')
    if batch_inject:
        pos = _after_sbatch(new_lines)
        new_lines[pos:pos] = batch_inject

    var_inject = []
    if input_file is not None and not seen["input"]:
        var_inject.append(f'INPUT_FILE="{input_file}"\n')
    if output_file is not None and not seen["output"]:
        var_inject.append(f'OUTPUT_FILE="{output_file}"\n')
    if var_inject:
        var_index = [i for i, row in enumerate(new_lines)
                     if re.match(r'^\s*(INPUT_FILE|OUTPUT_FILE)\s*=', row)]
        if var_index:
            # 只缺一个时：缺 INPUT 就插到已有 OUTPUT 之前，缺 OUTPUT 就插到已有 INPUT 之后
            pos = var_index[0] if not seen["input"] else var_index[-1] + 1
        else:
            pos = _after_sbatch(new_lines)
        new_lines[pos:pos] = var_inject

    return new_lines


def write_slurm_script(src_path, dst_path, *, input_file=None, output_file=None,
                       walltime=None, job_name=None, dry_run=False):
    """读 src_path → 改写 → 写 dst_path；返回 (dst_path, lines)。"""
    with open(src_path, "r", encoding="utf-8", errors="ignore") as fh:
        lines = fh.readlines()
    new_lines = rewrite_slurm_script(lines, input_file=input_file, output_file=output_file,
                                    walltime=walltime, job_name=job_name)
    if not dry_run:
        with open(dst_path, "w", encoding="utf-8") as fh:
            fh.writelines(new_lines)
    return dst_path, new_lines
