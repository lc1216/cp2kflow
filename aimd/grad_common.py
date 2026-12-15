import os
import random
import re
import sys

from common import ase_read, parse_last_frame

CELL_TEMPLATE = "cell_opt.inp"


def load_cell_template():
    if not os.path.exists(CELL_TEMPLATE):
        print(f"[错误] 未找到 {CELL_TEMPLATE}，请先在结构优化后的目录运行。")
        sys.exit(1)
    with open(CELL_TEMPLATE, "r", encoding="utf-8") as f:
        return f.readlines()


def load_base_atoms():
    if os.path.exists("CONTCAR"):
        print("  [结构] 使用 CONTCAR")
        return ase_read("CONTCAR")
    atoms = parse_last_frame(".")
    if atoms is not None:
        print("  [结构] 使用轨迹最后一帧")
        return atoms
    if os.path.exists("POSCAR"):
        print("  [结构] 使用 POSCAR")
        return ase_read("POSCAR")
    print("[错误] 未找到 CONTCAR / POSCAR / 轨迹文件。")
    sys.exit(1)


def parse_q_map(lines):
    q_map = {}
    current_kind = None
    for line in lines:
        cl = line.strip().upper()
        if cl.startswith("&KIND"):
            current_kind = cl.split()[1]
        elif cl.startswith("&END KIND"):
            current_kind = None
        elif current_kind and "BASIS_SET" in cl and "-Q" in cl:
            try:
                q_map[current_kind] = int("".join(filter(str.isdigit, cl.split("-Q")[-1].split()[0])))
            except ValueError:
                pass
    return q_map


def parse_dft_props(lines):
    uks = False
    ot_on = False
    for line in lines:
        cl = line.split("#")[0].split("!")[0].strip().upper()
        if cl.startswith("UKS") and ("TRUE" in cl or ".T." in cl):
            uks = True
        elif cl.startswith("&OT") and "OFF" not in cl:
            ot_on = True
    return uks, ot_on


def parse_initial_multiplicity(lines):
    for line in lines:
        cl = line.split("#")[0].split("!")[0].strip().upper()
        if cl.startswith("MULTIPLICITY"):
            parts = cl.split()
            if len(parts) >= 2:
                try:
                    return max(1, int(parts[1]))
                except ValueError:
                    pass
    return 1


def balance_charge(atoms, q_map, inherited_uks, initial_mult=None):
    total_valence = sum(q_map.get(a.symbol.upper(), 0) for a in atoms)
    if inherited_uks:
        charge = 0
        mult = 1 if total_valence % 2 == 0 else 2
        # 保留母版自旋态（例如高自旋 Fe），仅在奇偶不匹配时回退到 1/2。
        if initial_mult and initial_mult >= 1:
            parity_ok = (initial_mult % 2 == 0) == (total_valence % 2 == 1)
            if parity_ok:
                mult = initial_mult
    else:
        charge, mult = (0, 1) if total_valence % 2 == 0 else (1, 1)
    return charge, mult, total_valence


def prompt_removal_plan(atoms):
    symbols = atoms.get_chemical_symbols()
    counts = {s.upper(): symbols.count(s) for s in set(symbols)}
    print("\n当前基底体系化学元素统计:")
    for elem, count in counts.items():
        print(f"  -> {elem:<2}: {count:>3} 个")

    target = input("\n[1/4] 请输入要扣除的元素 (如 Li/Na): ").strip()
    matched = next((e for e in counts if e.upper() == target.upper()), None)
    if not matched:
        print(f"[错误] 体系中没有元素: {target}")
        sys.exit(1)

    total = counts[matched]
    while True:
        try:
            step = int(input(f" -> 每次扣除数量 (1..{total}) [默认 1]: ").strip() or "1")
            if 1 <= step <= total:
                break
        except ValueError:
            pass
        print(f"     请输入 1 到 {total} 之间的整数")

    mode = "0"
    if step > 1:
        print("\n扣除模式:")
        print(f"  [0] 从 {total} 开始: {total}, {total - step}, ...")
        print(f"  [1] 首次扣 1 个: {total - 1}, {total - 1 - step}, ...")
        while True:
            mode = input(" -> 选择模式 (0/1) [默认 0]: ").strip() or "0"
            if mode in ("0", "1"):
                break

    raw = input(f"\n - 最大累计扣除数 [默认 {total}]: ").strip()
    max_del = min(int(raw) if raw else total, total)

    raw = input(" - 随机种子 RANDOM_SEED [默认 42]: ").strip()
    seed = int(raw) if raw else 42
    random.seed(seed)

    stages = []
    if step == 1 or mode == "0":
        cur = 0
        while cur <= max_del:
            stages.append(cur)
            cur += step
    else:
        cur = 1
        while cur <= max_del:
            stages.append(cur)
            cur += step

    elem_indices = [i for i, s in enumerate(symbols) if s.upper() == matched.upper()]
    pool = random.sample(elem_indices, len(elem_indices))
    return matched, total, step, mode, seed, stages, pool


def stage_name(idx, num_del, total):
    return f"grad_{idx:02d}_del{num_del:02d}_left{total - num_del:02d}"


def default_walltime():
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", "r", encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^\s*#SBATCH\s+(-t|--time=)\s*(\S+)", line)
                if m:
                    return m.group(2)
    return "120:00:00"


def ask_walltime():
    default = default_walltime()
    raw = input(f" -> Slurm 最大运行时间 [默认 {default}]: ").strip()
    if not raw:
        return default
    return f"{raw}:00:00" if raw.isdigit() else raw


def rewrite_slurm(path, input_file, output_file, job_name, walltime):
    if not os.path.exists(path):
        return False
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    out = []
    saw_time = False
    for line in lines:
        if re.match(r"^\s*#SBATCH\s+(-t|--time=)", line):
            out.append(f"#SBATCH -t {walltime}\n")
            saw_time = True
        elif line.strip().startswith("INPUT_FILE="):
            out.append(f'INPUT_FILE="{input_file}"\n')
        elif line.strip().startswith("OUTPUT_FILE="):
            out.append(f'OUTPUT_FILE="{output_file}"\n')
        elif line.strip().startswith("#SBATCH -J"):
            out.append(f"#SBATCH -J {job_name}\n")
        else:
            out.append(line)
    if not saw_time:
        out.insert(1, f"#SBATCH -t {walltime}\n")
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(out)
    return True


def batch_submit(dirs):
    import subprocess
    for d in dirs:
        result = subprocess.run(["sbatch", "cp2k_slurm.sh"], cwd=d, capture_output=True, text=True)
        if result.returncode == 0:
            print(f"  [提交] {os.path.basename(d)}: {result.stdout.strip()}")
        else:
            print(f"  [失败] {os.path.basename(d)}: {result.stderr.strip()}")


def ask_submit(count, stage):
    ans = input(f"\n是否批量提交这 {count} 个 {stage} 作业? [y/N]: ").strip().lower()
    return ans == "y"
