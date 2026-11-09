#!/usr/bin/env python3
"""修正 CP2K 输入：文件行、&DFT 顺序、&KIND 赝势名。

用法：
    python fix_inp.py cell_opt.inp
    python fix_inp.py cell_opt.inp --move-dft
    python fix_inp.py cell_opt.inp --basis newbasis --potential newpotentials

默认：
- 删除原有 BASIS_SET_FILE_NAME / POTENTIAL_FILE_NAME，在 &DFT 后重新写两行；
- 若 &KIND 里 POTENTIAL 没有 -q（如 GTH-PBE），但 BASIS_SET 有 -q9，
  且 newpotentials 里存在 GTH-PBE-q9，则改成完整名；
- 不移动 &DFT/&SUBSYS；需要时加 --move-dft。
"""

import argparse
import re
import shutil
from pathlib import Path

ENTRY_RE = re.compile(r"^\s*([A-Za-z]{1,2})\s+(\S+)")


def parse_entries(path):
    """返回 {元素: set(条目名/别名)}。"""
    entries = {}
    p = Path(path)
    if not p.exists():
        return entries
    text = p.read_text(encoding="utf-8", errors="ignore").lstrip("\ufeff")
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = ENTRY_RE.match(line)
        if not m:
            continue
        elem = m.group(1).upper()
        parts = s.split()
        if len(parts) < 2:
            continue
        names = {x for x in parts[1:] if not x[0].isdigit()}
        entries.setdefault(elem, set()).update(names)
    return entries


def find_block(lines, start_token, end_token):
    start = end = None
    for i, line in enumerate(lines):
        s = line.strip()
        if s == start_token and start is None:
            start = i
        elif s == end_token and start is not None and end is None:
            end = i
            break
    return start, end


def move_dft_before_subsys(lines):
    dft_start, dft_end = find_block(lines, "&DFT", "&END DFT")
    subsys_start = next((i for i, l in enumerate(lines) if l.strip() == "&SUBSYS"), None)
    if None in (dft_start, dft_end, subsys_start) or dft_start < subsys_start:
        return lines, False
    dft_block = lines[dft_start:dft_end + 1]
    rest = lines[:dft_start] + lines[dft_end + 1:]
    new_subsys = next((i for i, l in enumerate(rest) if l.strip() == "&SUBSYS"), None)
    if new_subsys is None:
        return lines, False
    return rest[:new_subsys] + dft_block + [""] + rest[new_subsys:], True


def fix_file_lines(lines, basis, potential):
    dft_start, dft_end = find_block(lines, "&DFT", "&END DFT")
    if dft_start is None or dft_end is None:
        raise SystemExit("找不到 &DFT ... &END DFT")
    # 删除 &DFT 内旧的文件行
    inner = [
        l for l in lines[dft_start + 1:dft_end]
        if not l.strip().startswith("BASIS_SET_FILE_NAME")
        and not l.strip().startswith("POTENTIAL_FILE_NAME")
    ]
    header = lines[dft_start]
    indent = header[:len(header) - len(header.lstrip())] + "  "
    new_inner = [
        f"{indent}BASIS_SET_FILE_NAME  {basis}",
        f"{indent}POTENTIAL_FILE_NAME  {potential}",
    ] + inner
    return lines[:dft_start] + [header] + new_inner + lines[dft_end:]


def normalize_potentials(lines, potential_entries, basis_entries):
    out = []
    changed = []
    current = None
    for line in lines:
        s = line.strip()
        if s.startswith("&KIND"):
            parts = s.split()
            current = parts[1].upper() if len(parts) > 1 else None
            out.append(line)
            continue
        if s.startswith("&END KIND"):
            current = None
            out.append(line)
            continue

        if current:
            m = re.match(r"^(\s*)BASIS_SET\s+(\S+)", line)
            if m:
                basis_name = m.group(2)
                # 记录，等 POTENTIAL 行再判断
                out.append(line)
                continue

            m = re.match(r"^(\s*)POTENTIAL\s+(\S+)", line)
            if m:
                indent, pot = m.group(1), m.group(2)
                q = None
                # 从同 KIND 的 BASIS_SET 行取 -qN
                for prev in reversed(out):
                    bm = re.match(r"^\s*BASIS_SET\s+(\S+)", prev)
                    if bm:
                        qm = re.search(r"-q(\d+)$", bm.group(1), re.IGNORECASE)
                        if qm:
                            q = qm.group(1)
                        break
                if q and not re.search(r"-q\d+$", pot, re.IGNORECASE):
                    candidate = f"{pot}-q{q}"
                    if candidate in potential_entries.get(current, set()):
                        line = f"{indent}POTENTIAL {candidate}\n"
                        changed.append((current, pot, candidate))
                out.append(line)
                continue

        out.append(line)
    return out, changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("--basis", default=None)
    ap.add_argument("--potential", default=None)
    ap.add_argument("--move-dft", action="store_true")
    ap.add_argument("--no-backup", action="store_true")
    args = ap.parse_args()

    path = Path(args.inp).resolve()
    here = path.parent
    basis = Path(args.basis).resolve() if args.basis else here / "newbasis"
    potential = Path(args.potential).resolve() if args.potential else here / "newpotentials"

    lines = path.read_text(encoding="utf-8").splitlines()

    if args.move_dft:
        lines, moved = move_dft_before_subsys(lines)
    else:
        moved = False

    lines = fix_file_lines(lines, basis, potential)

    pot_entries = parse_entries(potential)
    basis_entries = parse_entries(basis)
    lines, changed = normalize_potentials(lines, pot_entries, basis_entries)

    if not args.no_backup:
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))

    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    print(f"已写入: {path}")
    print(f"  BASIS_SET_FILE_NAME = {basis}")
    print(f"  POTENTIAL_FILE_NAME = {potential}")
    print(f"  &DFT 前移: {moved}")
    if changed:
        for elem, old, new in changed:
            print(f"  {elem}: POTENTIAL {old} -> {new}")
    else:
        print("  未改动 &KIND 赝势名")

    # 简单自检
    text = path.read_text(encoding="utf-8")
    for key in ("BASIS_SET_FILE_NAME", "POTENTIAL_FILE_NAME"):
        print(f"  {key}: {text.count(key)} 处")


if __name__ == "__main__":
    main()
