#!/usr/bin/env python3
"""合并 AIMD 主算与续算目录的 ener / cell / xyz / out。

用法：
    python cp2kflow.py aimd_merge [主目录] [续算目录] [输出目录]

默认：
    python cp2kflow.py aimd_merge aimd_900 aimd_900_restart
    -> 新建 aimd_900_merged/

规则：
- 以续算目录 aimd-1.restart 的 STEP_START_VAL + 1 作为续算起点；
- 主目录只保留 step <= 起点-1 的数据；
- 续算目录只保留 step >= 起点的数据；
- 源目录完全只读，不删除、不修改。
"""

import os
import re
import sys
import tarfile


def _read_lines(path):
    with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
        return f.readlines()


def _write_lines(path, lines):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(lines)


def _checkpoint_start(restart_dir):
    """CP2K 最新 restart 状态对应的下一步（STEP_START_VAL + 1）。"""
    restart = os.path.join(restart_dir, "aimd-1.restart")
    if os.path.exists(restart):
        for line in _read_lines(restart):
            m = re.match(r"\s*STEP_START_VAL\s+(\d+)", line, re.IGNORECASE)
            if m:
                return int(m.group(1)) + 1
    return None


def _first_table_step(path):
    if not os.path.exists(path):
        return None
    for line in _read_lines(path):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        if parts[0].isdigit():
            return int(parts[0])
    return None


def _first_xyz_step(path):
    if not os.path.exists(path):
        return None
    lines = _read_lines(path)
    i = 0
    while i + 1 < len(lines):
        if lines[i].strip().isdigit():
            step = _step_from_xyz_comment(lines[i + 1])
            if step is not None:
                return step
        i += 1
    return None


def _restart_start(restart_dir):
    """返回续算数据真正开始的第一步。

    注意：后续若在原目录再次 restart，STEP_START_VAL 会变成最新断点（如 11000），
    但 aimd-1.ener 里仍保留从 6001 开始的完整数据；合并必须按数据起点 6001 接，
    不能按最新断点 11001 接，否则 6001-11000 会被丢掉。
    """
    for name, fn in (
        ("aimd-1.ener", _first_table_step),
        ("aimd-1.cell", _first_table_step),
        ("aimd-pos-1.xyz", _first_xyz_step),
    ):
        step = fn(os.path.join(restart_dir, name))
        if step is not None:
            return step
    return _checkpoint_start(restart_dir) or 1


def _table_lines(path, cutoff, keep_ge=False):
    """读取 ener/cell 表：返回 (header_lines, data_lines)。"""
    header, data = [], []
    for line in _read_lines(path):
        s = line.strip()
        if not s or s.startswith("#"):
            header.append(line)
            continue
        parts = s.split()
        if not parts[0].isdigit():
            header.append(line)
            continue
        step = int(parts[0])
        ok = step >= cutoff if keep_ge else step <= cutoff
        if ok:
            data.append(line if line.endswith("\n") else line + "\n")
    return header, data


def _merge_table(old_path, new_path, out_path, cutoff):
    old_header, old_data = _table_lines(old_path, cutoff)
    _, new_data = _table_lines(new_path, cutoff, keep_ge=True)
    header = old_header or _table_lines(new_path, cutoff)[0]
    _write_lines(out_path, header + old_data + new_data)
    return len(old_data), len(new_data)


def _step_from_xyz_comment(comment):
    for pat in (r"Step\s+(\d+)", r"step\s*=\s*(\d+)", r"i\s*=\s*(\d+)"):
        m = re.search(pat, comment, re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None


def _read_xyz_frames(path):
    lines = _read_lines(path)
    frames = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if not s.isdigit():
            raise ValueError(f"{path}: 第 {i+1} 行不是原子数: {s!r}")
        n = int(s)
        if i + 1 + n >= len(lines) + 1:
            break
        comment = lines[i + 1]
        body = lines[i + 2:i + 2 + n]
        if len(body) < n:
            break
        frames.append((_step_from_xyz_comment(comment), lines[i:i + 2 + n]))
        i += 2 + n
    return frames


def _merge_xyz(old_path, new_path, out_path, cutoff):
    old_frames = _read_xyz_frames(old_path)
    new_frames = _read_xyz_frames(new_path)

    old_keep = []
    for idx, (step, frame) in enumerate(old_frames):
        if step is None:
            step = idx + 1
        if step <= cutoff:
            old_keep.append(frame)

    new_keep = []
    for idx, (step, frame) in enumerate(new_frames):
        if step is None:
            step = cutoff + 1 + idx
        if step >= cutoff + 1:
            new_keep.append(frame)

    out = []
    for frame in old_keep + new_keep:
        out.extend(frame)
    _write_lines(out_path, out)
    return len(old_keep), len(new_keep)


def _md_step(line):
    m = re.search(r"MD\|\s*Step number\s+(\d+)", line)
    return int(m.group(1)) if m else None


def _merge_out(old_path, new_path, out_path, cutoff):
    old = _read_lines(old_path)
    new = _read_lines(new_path)

    old_cut = len(old)
    seen_le = False
    for i, line in enumerate(old):
        step = _md_step(line)
        if step is not None and step <= cutoff:
            seen_le = True
        elif step is not None and step > cutoff and seen_le:
            old_cut = i
            break

    new_start = 0
    for i, line in enumerate(new):
        step = _md_step(line)
        if step is not None and step >= cutoff + 1:
            new_start = i
            break

    marker = f"# ===== merged: continuation from step {cutoff + 1} =====\n"
    _write_lines(out_path, old[:old_cut] + [marker] + new[new_start:])


def _find_restart_file(restart_dir, name):
    """续算目录里 out 可能叫 aimd_restart.out。"""
    candidates = [name]
    if name == "aimd.out":
        candidates = ["aimd_restart.out", "aimd.out"]
    for cand in candidates:
        p = os.path.join(restart_dir, cand)
        if os.path.exists(p):
            return p
    return None


def _make_archive(target_dir, names):
    """把四个合并文件打包为 <merged目录名>.tar.gz，放在 merged 目录内。"""
    archive = os.path.join(
        target_dir,
        os.path.basename(target_dir.rstrip(os.sep)) + ".tar.gz",
    )
    with tarfile.open(archive, "w:gz") as tar:
        for name in names:
            path = os.path.join(target_dir, name)
            if os.path.exists(path):
                tar.add(path, arcname=name)
    return archive


def run_aimd_merge_workflow(old_dir=None, restart_dir=None, target_dir=None):
    old_dir = os.path.abspath(old_dir or "aimd_900")
    restart_dir = os.path.abspath(restart_dir or (old_dir.rstrip(os.sep) + "_restart"))

    if not os.path.isdir(old_dir):
        print(f"[错误] 主目录不存在: {old_dir}")
        sys.exit(1)
    if not os.path.isdir(restart_dir):
        print(f"[错误] 续算目录不存在: {restart_dir}")
        sys.exit(1)
    if target_dir is None:
        target_dir = old_dir.rstrip(os.sep) + "_merged"
    target_dir = os.path.abspath(target_dir)
    if os.path.exists(target_dir) and not os.path.isdir(target_dir):
        print(f"[错误] 输出路径已存在且不是目录: {target_dir}")
        sys.exit(1)
    target_exists = os.path.isdir(target_dir)

    start = _restart_start(restart_dir)
    checkpoint = _checkpoint_start(restart_dir)
    cutoff = start - 1
    print("\n" + "=" * 60)
    print("AIMD 续算合并")
    print("=" * 60)
    print(f"  主目录    : {old_dir}")
    print(f"  续算目录  : {restart_dir}")
    print(f"  输出目录  : {target_dir}")
    print(f"  续算起点  : {start}")
    if checkpoint is not None and checkpoint != start:
        print(f"  restart 最新断点: {checkpoint}；但 .ener 从 {start} 起有完整数据，按 {start} 合并")
    print(f"  主目录保留: step <= {cutoff}")
    print(f"  续算保留  : step >= {start}")

    os.makedirs(target_dir, exist_ok=True)
    if target_exists:
        print("  [更新模式] 输出目录已存在，将覆盖四个数据文件与打包文件")
    pairs = [
        ("aimd-1.ener", "aimd-1.ener", _merge_table),
        ("aimd-1.cell", "aimd-1.cell", _merge_table),
        ("aimd-pos-1.xyz", "aimd-pos-1.xyz", _merge_xyz),
        ("aimd.out", "aimd.out", _merge_out),
    ]

    for old_name, out_name, func in pairs:
        old_path = os.path.join(old_dir, old_name)
        new_path = _find_restart_file(restart_dir, old_name)
        if not os.path.exists(old_path) or not new_path:
            print(f"  ⚠️  跳过 {old_name}: 源文件不齐")
            continue
        out_path = os.path.join(target_dir, out_name)
        if func is _merge_xyz:
            a, b = func(old_path, new_path, out_path, cutoff)
            print(f"  {out_name}: 主目录 {a} 帧 + 续算 {b} 帧")
        elif func is _merge_out:
            func(old_path, new_path, out_path, cutoff)
            print(f"  {out_name}: 已按续算起点拼接")
        else:
            a, b = func(old_path, new_path, out_path, cutoff)
            print(f"  {out_name}: 主目录 {a} 行 + 续算 {b} 行")

    out_names = ["aimd-1.ener", "aimd-1.cell", "aimd-pos-1.xyz", "aimd.out"]
    archive = _make_archive(target_dir, out_names)
    print(f"\n✅ 合并完成: {target_dir}")
    print(f"   打包文件: {archive}（含 {', '.join(out_names)}）")
    print("   源目录 aimd_900 / aimd_900_restart 未做任何修改。")


if __name__ == "__main__":
    run_aimd_merge_workflow(*(sys.argv[1:4]))
