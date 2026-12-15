#!/usr/bin/env python3
"""AIMD 续算：从 aimd-1.restart 继续，只跑剩余步数。

用法：
    python cp2kflow.py aimd_restart [源目录]

行为：
- 优先读任务 manifest.json 的 total_steps，其次读 aimd-1.restart / aimd.inp；
- restart 文件里的 STEPS 按“从断点起还要跑的步数”解释；
- 读 aimd-1.ener / aimd.out 最后一步，得到已完成步数；
- 新建 <目录>_restart（已存在则加 _2），复制 restart/wfn/基组/提交脚本；
- 把 restart 输入里的 STEPS 写成“剩余步数”（CP2K 的 STEPS 是从 STEP_START_VAL 起再跑的步数，不是总步数）；
- 自动 sbatch 提交。
"""

import os
import re
import shutil
import subprocess
import sys

from manifest import read_manifest, write_manifest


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


def _rewrite_restart(path, steps_to_run, wfn_name):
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
                out.append(f"    STEPS {steps_to_run}")
            in_md = False
            out.append(line)
            continue

        if in_md and upper.startswith("STEPS"):
            indent = line[:len(line) - len(line.lstrip())]
            out.append(f"{indent}STEPS {steps_to_run}")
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


def _rewrite_slurm(path, output_name):
    lines = _read_text(path).splitlines()
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith("INPUT_FILE="):
            out.append('INPUT_FILE="aimd-1.restart"')
        elif s.startswith("OUTPUT_FILE="):
            out.append(f'OUTPUT_FILE="{output_name}"')
        elif s.startswith("#SBATCH -J"):
            out.append("#SBATCH -J aimd_restart")
        else:
            out.append(line)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def _resolve_total_steps(manifest_total, inp_steps, checkpoint, restart_steps):
    """优先 manifest，其次 aimd.inp；再按 restart 的增量语义还原总步数。"""
    if manifest_total and int(manifest_total) > 0:
        return int(manifest_total)
    if inp_steps:
        return int(inp_steps)
    if checkpoint is not None and restart_steps:
        return int(checkpoint) + int(restart_steps)
    return int(restart_steps or 0)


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

    # CP2K restart 里的 STEPS 表示“从 STEP_START_VAL 起还要跑的步数”，
    # 不是总步数。原始 aimd.inp 存在时以它的 STEPS 为准；否则用
    # checkpoint + restart_steps 还原目标总步数。
    manifest = read_manifest(src)
    try:
        manifest_total = int(manifest.get("total_steps", 0))
    except (TypeError, ValueError):
        manifest_total = 0

    total = _resolve_total_steps(manifest_total, inp_steps, checkpoint, restart_steps)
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

    # 基组/赝势如果是相对路径，复制后同目录可用
    _rewrite_restart(os.path.join(target, "aimd-1.restart"), remaining, "aimd-RESTART.wfn" if wfn else "")
    write_manifest(
        target,
        workflow="aimd_restart",
        input="aimd-1.restart",
        total_steps=int(total),
        checkpoint_start=int(completed),
        status="created",
    )
    slurm = os.path.join(target, "cp2k_slurm.sh")
    if os.path.exists(slurm):
        _rewrite_slurm(slurm, "aimd_restart.out")

    print(f"\n  新目录      : {target}")
    start = completed + 1
    print(f"  restart STEPS 已设为剩余 {remaining} 步，CP2K 将从第 {start} 步开始，跑到第 {total} 步")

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
