#!/usr/bin/env python3
"""AIMD 续算：从 aimd-1.restart 继续，只跑剩余步数。

用法：
    python cp2kflow.py aimd_restart [源目录]

行为：
- 读 aimd-1.restart / aimd.inp 里的 &MD STEPS，得到预设总步数；
- 读 aimd-1.ener / aimd.out 最后一步，得到已完成步数；
- 新建 <目录>_restart（已存在则加 _2），复制 restart/wfn/基组/提交脚本；
- 把 restart 输入里的 STEPS 固定为“原总步数”，CP2K 只补跑剩余部分；
- 自动 sbatch 提交。
"""

import os
import re
import shutil
import subprocess
import sys


def _read_text(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def _parse_md_steps(path):
    """从 &MD 段里取 STEPS。返回 int 或 None。"""
    if not path or not os.path.exists(path):
        return None
    in_md = False
    for line in _read_text(path).splitlines():
        s = line.split("#")[0].strip()
        if s.upper() == "&MD":
            in_md = True
            continue
        if in_md and s.upper().startswith("&END MD"):
            break
        if in_md and s.upper().startswith("STEPS"):
            m = re.search(r"STEPS\s+(\d+)", s, re.IGNORECASE)
            if m:
                return int(m.group(1))
    return None


def _checkpoint_from_restart(path):
    """读 aimd-1.restart 里的 STEP_START_VAL（CP2K 真正续算的起始步）。"""
    if not path or not os.path.exists(path):
        return None
    for line in _read_text(path).splitlines():
        s = line.split("#")[0].strip()
        m = re.match(r"STEP_START_VAL\s+(\d+)", s, re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None


def _completed_from_ener(path):
    if not os.path.exists(path):
        return None
    last = None
    for line in _read_text(path).splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        if parts[0].isdigit():
            last = int(parts[0])
    return last


def _completed_from_out(path):
    if not os.path.exists(path):
        return None
    last = None
    for line in _read_text(path).splitlines():
        m = re.search(r"MD\|\s*Step number\s+(\d+)", line)
        if m:
            last = int(m.group(1))
    return last


def _find_restart(src):
    for name in ("aimd-1.restart", "aimd-1.restart.bak-1"):
        p = os.path.join(src, name)
        if os.path.exists(p):
            return p
    return None


def _find_wfn(src):
    for name in ("aimd-RESTART.wfn", "aimd-RESTART.wfn.bak-1"):
        p = os.path.join(src, name)
        if os.path.exists(p):
            return p
    return None


def _unique_dir(base):
    if not os.path.exists(base):
        return base
    i = 2
    while os.path.exists(f"{base}_{i}"):
        i += 1
    return f"{base}_{i}"


def _rewrite_restart(path, total_steps, wfn_name):
    lines = _read_text(path).splitlines()
    out = []
    in_md = False
    saw_steps = False
    saw_restart = False
    for line in lines:
        s = line.split("#")[0].strip()
        upper = s.upper()

        if upper == "&MD":
            in_md = True
            out.append(line)
            continue
        if in_md and upper.startswith("&END MD"):
            if not saw_steps:
                out.append(f"    STEPS {total_steps}")
            in_md = False
            out.append(line)
            continue

        if in_md and upper.startswith("STEPS"):
            indent = line[:len(line) - len(line.lstrip())]
            out.append(f"{indent}STEPS {total_steps}")
            saw_steps = True
            continue

        if upper.startswith("RESTART_FILE_NAME"):
            out.append("  RESTART_FILE_NAME aimd-1.restart")
            saw_restart = True
            continue
        if upper.startswith("WFN_RESTART_FILE_NAME"):
            if wfn_name:
                out.append(f"  WFN_RESTART_FILE_NAME {wfn_name}")
            continue

        out.append(line)

    _ = saw_restart
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def _build_restart_input(src_dir, target_dir, total_steps, wfn_name):
    """用原始 aimd.inp 重建续算输入，保留 &PRINT 轨迹/晶胞输出，并加 &EXT_RESTART。"""
    src_inp = os.path.join(src_dir, "aimd.inp")
    if os.path.exists(src_inp):
        base_text = _read_text(src_inp)
    else:
        base_text = _read_text(os.path.join(target_dir, "aimd-1.restart"))
        print("  ⚠️  未找到 aimd.inp，改用 aimd-1.restart 作为模板；打印段可能缺失。")

    lines = base_text.splitlines()
    out = []
    in_md = False
    in_ext = False
    in_dft = False
    saw_steps = False
    saw_wfn = False

    for line in lines:
        s = line.split("#")[0].strip()
        upper = s.upper()

        if upper == "&EXT_RESTART":
            in_ext = True
            continue
        if in_ext:
            if upper.startswith("&END EXT_RESTART"):
                in_ext = False
            continue

        if upper == "&MD":
            in_md = True
            out.append(line)
            continue
        if in_md and upper.startswith("&END MD"):
            if not saw_steps:
                out.append(f"    STEPS {total_steps}")
            in_md = False
            out.append(line)
            continue
        if in_md and upper.startswith("STEPS"):
            indent = line[:len(line) - len(line.lstrip())]
            out.append(f"{indent}STEPS {total_steps}")
            saw_steps = True
            continue

        if upper == "&DFT":
            in_dft = True
            out.append(line)
            if wfn_name and not saw_wfn:
                out.append(f"    WFN_RESTART_FILE_NAME {wfn_name}")
                saw_wfn = True
            continue
        if in_dft and upper.startswith("&END DFT"):
            in_dft = False
            out.append(line)
            continue
        if in_dft and upper.startswith("WFN_RESTART_FILE_NAME"):
            if wfn_name:
                out.append(f"    WFN_RESTART_FILE_NAME {wfn_name}")
                saw_wfn = True
            continue

        out.append(line)

    if wfn_name and not saw_wfn:
        # 没有 &DFT 时，至少写一个顶层 WFN 行不可靠，跳过
        pass

    out.extend([
        "",
        "&EXT_RESTART",
        "  RESTART_FILE_NAME aimd-1.restart",
        "  RESTART_DEFAULT .TRUE.",
        "  RESTART_COUNTERS .TRUE.",
        "&END EXT_RESTART",
        "",
    ])

    path = os.path.join(target_dir, "aimd_restart.inp")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    return path


def _rewrite_slurm(path, input_name, output_name):
    lines = _read_text(path).splitlines()
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith("INPUT_FILE="):
            out.append(f'INPUT_FILE="{input_name}"')
        elif s.startswith("OUTPUT_FILE="):
            out.append(f'OUTPUT_FILE="{output_name}"')
        elif s.startswith("#SBATCH -J"):
            out.append("#SBATCH -J aimd_restart")
        else:
            out.append(line)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def run_aimd_restart_workflow(src_dir="."):
    src = os.path.abspath(src_dir)
    if not os.path.isdir(src):
        print(f"[错误] 目录不存在: {src}")
        sys.exit(1)

    restart = _find_restart(src)
    if restart is None:
        print("[错误] 没找到 aimd-1.restart 或 aimd-1.restart.bak-1")
        print("       请在包含 AIMD 中断文件的目录运行，例如 aimd_900/")
        sys.exit(1)

    restart_steps = _parse_md_steps(restart)
    inp_steps = _parse_md_steps(os.path.join(src, "aimd.inp"))
    completed_output = _completed_from_ener(os.path.join(src, "aimd-1.ener"))
    if completed_output is None:
        completed_output = _completed_from_out(os.path.join(src, "aimd.out"))
    if completed_output is None:
        completed_output = 0

    checkpoint = _checkpoint_from_restart(restart)
    completed = checkpoint if checkpoint is not None else completed_output

    total = max([x for x in (restart_steps, inp_steps) if x], default=0)
    if total <= completed and restart_steps:
        total = completed + restart_steps
    if total <= 0:
        print("[错误] 无法从 aimd-1.restart / aimd.inp 解析 STEPS")
        sys.exit(1)

    remaining = max(0, total - completed)
    print("\n" + "=" * 60)
    print("AIMD 续算检查")
    print("=" * 60)
    print(f"  源目录      : {src}")
    print(f"  restart 文件: {os.path.basename(restart)}")
    if checkpoint is not None:
        print(f"  断点步数    : {checkpoint}  （来自 aimd-1.restart 的 STEP_START_VAL）")
        print(f"  输出最后步  : {completed_output}  （来自 .ener / .out，仅作参考）")
        if completed_output > checkpoint:
            print(f"  ⚠️  输出比断点多 {completed_output - checkpoint} 步；restart 只能从 {checkpoint + 1} 开始，")
            print("     断点之后、下一次 restart 之前的步数无法从 restart 恢复。")
    else:
        print(f"  已完成步数  : {completed_output}  （restart 无 STEP_START_VAL，按输出最后一步）")
    print(f"  预设总步数  : {total}")
    print(f"  剩余步数    : {remaining}")
    if remaining <= 0:
        print("  已完成全部步数，不需要续算。")
        return

    base = os.path.basename(src.rstrip(os.sep)) or "aimd"
    target = _unique_dir(os.path.join(os.path.dirname(src), f"{base}_restart"))
    os.makedirs(target)

    shutil.copy2(restart, os.path.join(target, "aimd-1.restart"))
    wfn = _find_wfn(src)
    if wfn:
        shutil.copy2(wfn, os.path.join(target, "aimd-RESTART.wfn"))

    for name in ("newbasis", "newpotentials", "cp2k_slurm.sh"):
        p = os.path.join(src, name)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(target, name))

    # 用原始 aimd.inp 重建续算输入，保留 &PRINT（轨迹/晶胞），加 &EXT_RESTART
    _build_restart_input(src, target, total, "aimd-RESTART.wfn" if wfn else "")
    slurm = os.path.join(target, "cp2k_slurm.sh")
    if os.path.exists(slurm):
        _rewrite_slurm(slurm, "aimd_restart.inp", "aimd_restart.out")

    print(f"\n  新目录      : {target}")
    start = completed + 1
    print(f"  restart STEPS 已固定为 {total}，CP2K 将从第 {start} 步开始，补跑 {remaining} 步")

    if not os.path.exists(slurm):
        print("\n[提示] 目标目录没有 cp2k_slurm.sh，请手动提交：")
        print(f"  cd {target}")
        print("  sbatch cp2k_slurm.sh")
        return

    res = subprocess.run(["sbatch", "cp2k_slurm.sh"], cwd=target,
                         capture_output=True, text=True)
    if res.returncode == 0:
        print(f"\n[提交成功] {res.stdout.strip()}")
    else:
        print(f"\n[提交失败] {res.stderr.strip()}")


if __name__ == "__main__":
    run_aimd_restart_workflow(sys.argv[1] if len(sys.argv) > 1 else ".")
