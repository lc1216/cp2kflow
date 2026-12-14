#!/usr/bin/env python3
"""把当前目录选中的文件打包到 pack/ 目录。

用法：
    python cp2kflow.py pack
"""

import os
import re
import sys
import tarfile
from datetime import datetime


def _human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024.0


def _parse_selection(text, count):
    if not text.strip():
        return list(range(1, count + 1))

    picked = set()
    for token in re.split(r"[\s,]+", text.strip()):
        if not token:
            continue
        if "-" in token:
            a, b = token.split("-", 1)
            try:
                start, end = int(a), int(b)
            except ValueError:
                raise ValueError(f"无效范围: {token}")
            if start > end:
                start, end = end, start
            for i in range(start, end + 1):
                if 1 <= i <= count:
                    picked.add(i)
        else:
            try:
                i = int(token)
            except ValueError:
                raise ValueError(f"无效编号: {token}")
            if 1 <= i <= count:
                picked.add(i)
    return sorted(picked)


def _progress(done, total, width=36):
    ratio = 1.0 if total <= 0 else min(1.0, done / total)
    filled = int(width * ratio)
    bar = "#" * filled + "-" * (width - filled)
    print(f"\r  [{bar}] {ratio * 100:6.2f}%", end="", flush=True)


class _ProgressReader:
    def __init__(self, fh, total, on_read):
        self.fh = fh
        self.total = total
        self.done = 0
        self.on_read = on_read
        self.on_read(0)

    def read(self, n=-1):
        data = self.fh.read(n)
        self.done += len(data)
        self.on_read(self.done)
        return data


def _make_archive(target_dir, selected):
    total = sum(os.path.getsize(p) for _, p in selected)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive = os.path.join(target_dir, f"pack_{stamp}.tar.gz")
    i = 2
    while os.path.exists(archive):
        archive = os.path.join(target_dir, f"pack_{stamp}_{i}.tar.gz")
        i += 1

    done = 0
    _progress(0, total)
    with tarfile.open(archive, "w:gz") as tar:
        for name, path in selected:
            info = tar.gettarinfo(path, arcname=name)
            size = os.path.getsize(path)
            with open(path, "rb") as fh:
                reader = _ProgressReader(
                    fh, size, lambda n, base=done: _progress(base + n, total)
                )
                tar.addfile(info, reader)
            done += size
            _progress(done, total)
    print()
    return archive


def run_pack_workflow():
    cwd = os.getcwd()
    files = [
        (e.name, e.path)
        for e in os.scandir(cwd)
        if e.is_file()
    ]
    files.sort(key=lambda x: x[0].lower())

    if not files:
        print("[错误] 当前目录没有可打包的文件。")
        return

    print("\n" + "=" * 64)
    print("文件打包")
    print("=" * 64)
    print(f"目录: {cwd}\n")
    print(f"{'编号':<5}{'大小':>12}  文件")
    print("-" * 64)
    for i, (name, path) in enumerate(files, 1):
        print(f"{i:<5}{_human_size(os.path.getsize(path)):>12}  {name}")

    print("\n选择方式：1 3 5 / 1,3,5 / 1-3；直接回车 = 全部")
    raw = input("请输入要打包的文件编号: ").strip()

    try:
        indexes = _parse_selection(raw, len(files))
    except ValueError as exc:
        print(f"[错误] {exc}")
        return
    if not indexes:
        print("[错误] 没有选择任何文件。")
        return

    selected = [files[i - 1] for i in indexes]

    print("\n将打包以下文件：")
    for name, _ in selected:
        print(f"  - {name}")

    try:
        answer = input("\n确认打包？[Y/n]: ").strip().lower()
    except EOFError:
        answer = "n"
    if answer in ("n", "no"):
        print("已取消。")
        return

    pack_dir = os.path.join(cwd, "pack")
    os.makedirs(pack_dir, exist_ok=True)

    archive = _make_archive(pack_dir, selected)
    size = os.path.getsize(archive)
    print(f"\n✅ 打包完成: {archive}")
    print(f"   文件数: {len(selected)}")
    print(f"   大小  : {_human_size(size)}")


if __name__ == "__main__":
    run_pack_workflow()
