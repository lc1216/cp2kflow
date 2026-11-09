import os
import re
import sys

from common import ase_read, stage_relative_data_files
from neb.utils import read_walltime_from_script, submit_slurm_job, write_job_state


def run_neb_endpoint_workflow(base_dir="neb"):
    """NEB 第 1 阶段：基于 geo_opt.inp + CONTCAR 构建 IS/FS 缺陷端点并提交优化。"""
    print("\n" + "=" * 70)
    print("    🧭 NEB-endpoint 端点建模: 由优化后结构衍生 IS / FS 并提交几何优化")
    print(f"    工作区根目录: [{base_dir}]")
    print("=" * 70)

    # -------------------------------------------------------------
    # [1/3] 校验前置基底与母版模板
    # -------------------------------------------------------------
    geo_template = "geo_opt.inp"
    contcar_path = "CONTCAR"
    if not os.path.exists(geo_template):
        print(f"[错误] 无法定位到母版模板 {geo_template} 文件！请先运行 `python cp2kflow.py geo`。")
        sys.exit(1)
    if not os.path.exists(contcar_path):
        print(f"[错误] 无法在当前目录下找到前置结构文件 {contcar_path}！")
        sys.exit(1)

    optimized_atoms = ase_read(contcar_path, format="vasp")
    with open(geo_template, 'r', encoding='utf-8') as f:
        geo_inp_lines = f.readlines()

    # 提取价电子基组映射（BASIS_SET ... -qN）
    q_map = {}
    current_kind = None
    for line in geo_inp_lines:
        cl = line.strip().upper()
        if cl.startswith("&KIND"):
            parts = cl.split()
            if len(parts) > 1:
                current_kind = parts[1]
        elif cl.startswith("&END KIND"):
            current_kind = None
        elif current_kind and "BASIS_SET" in cl and "-Q" in cl:
            try:
                q_map[current_kind] = int(''.join(filter(str.isdigit, cl.split("-Q")[-1].split()[0])))
            except Exception:
                pass

    elements_map = {}
    for global_idx, atom in enumerate(optimized_atoms):
        sym = atom.symbol
        elements_map.setdefault(sym, []).append(global_idx)

    print("\n📊 当前结构元素分布清单:")
    for elem, entries in elements_map.items():
        print(f"  -> 元素 【{elem}】: 共包含 {len(entries)} 个原子 (单原子价电子 q = {q_map.get(elem.upper(), '未知')})")

    # -------------------------------------------------------------
    # [2/3] 端点参数收集
    # -------------------------------------------------------------
    print("\n[🎯 端点配置]")
    while True:
        target_elem = input("  -> 请输入要迁移的原子种类 (如 Na): ").strip()
        if target_elem in elements_map:
            break
        print(f"     [错误] 元素 {target_elem} 不在当前体系中，请重新输入！")

    elem_entries = elements_map[target_elem]
    total_count = len(elem_entries)
    print(f"     锁定元素 【{target_elem}】 (局部编号范围: 1 - {total_count})")
    while True:
        try:
            idx_start = int(input(f"  -> 请输入【IS 起点原子】的局部序号 (1-{total_count}): "))
            idx_target = int(input(f"  -> 请输入【FS 终点空位】的局部序号 (1-{total_count}): "))
            if idx_start != idx_target and 1 <= idx_start <= total_count and 1 <= idx_target <= total_count:
                break
            print("     [错误] 起点与终点序号不能相同，且须在有效范围内！")
        except ValueError:
            pass

    spin_choice = input("  -> 是否考虑自旋极化 (UKS)? [y/n, 默认y]: ").strip().lower()
    consider_spin = False if spin_choice == 'n' else True

    default_walltime = read_walltime_from_script()
    walltime_input = input(f"  -> 端点优化 Slurm 时限 [默认 {default_walltime}]: ").strip()
    chosen_walltime = walltime_input
    if not chosen_walltime:
        chosen_walltime = default_walltime
    elif chosen_walltime.isdigit():
        chosen_walltime = f"{chosen_walltime}:00:00"

    # -------------------------------------------------------------
    # [3/3] 构建 IS/FS、写输入与提交脚本、提交作业
    # -------------------------------------------------------------
    global_start_idx = elem_entries[idx_start - 1]
    global_target_idx = elem_entries[idx_target - 1]

    is_atoms = optimized_atoms.copy()
    target_pos = is_atoms[global_target_idx].position.copy()
    del is_atoms[global_target_idx]

    fs_atoms = is_atoms.copy()
    moving_idx_in_is = global_start_idx - 1 if global_start_idx > global_target_idx else global_start_idx
    fs_atoms[moving_idx_in_is].position = target_pos

    total_valence = sum(q_map.get(atom.symbol.upper(), 0) for atom in is_atoms)
    new_charge, new_mult, new_uks = (
        0, (1 if total_valence % 2 == 0 else 2), True
    ) if consider_spin else ((0 if total_valence % 2 == 0 else 1), 1, False)

    is_dir = os.path.join(base_dir, 'IS')
    fs_dir = os.path.join(base_dir, 'FS')
    os.makedirs(is_dir, exist_ok=True)
    os.makedirs(fs_dir, exist_ok=True)

    for d, cur_atoms in [(is_dir, is_atoms), (fs_dir, fs_atoms)]:
        new_inp_lines = []
        skip_coord = False
        for line in geo_inp_lines:
            cl = line.strip().upper()
            if cl.startswith("&COORD"):
                skip_coord = True
                new_inp_lines.append("    &COORD\n")
                for at in cur_atoms:
                    new_inp_lines.append(
                        f"      {at.symbol:<8} {at.position[0]:>14.8f} {at.position[1]:>14.8f} {at.position[2]:>14.8f}\n")
                new_inp_lines.append("    &END COORD\n")
                continue
            if skip_coord:
                if cl.startswith("&END COORD"):
                    skip_coord = False
                continue
            if cl.startswith("CHARGE"):
                new_inp_lines.append(f"    CHARGE {new_charge}\n")
                continue
            if cl.startswith("MULTIPLICITY"):
                new_inp_lines.append(f"    MULTIPLICITY {new_mult}\n")
                continue
            if cl.startswith("UKS"):
                new_inp_lines.append(f"    UKS {' .TRUE.' if new_uks else ' .FALSE.'}\n")
                continue
            new_inp_lines.append(line)

        with open(os.path.join(d, "geo_opt.inp"), 'w', encoding='utf-8') as f:
            f.writelines(new_inp_lines)
        stage_relative_data_files(os.getcwd(), d, os.path.join(d, "geo_opt.inp"))

        if os.path.exists("cp2k_slurm.sh"):
            with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
                sl_lines = f_sh.readlines()
            new_sl_lines = []
            t_set = False
            for l in sl_lines:
                if re.match(r'^\s*#SBATCH\s+(-t|--time=)', l):
                    new_sl_lines.append(f"#SBATCH -t {chosen_walltime}\n")
                    t_set = True
                elif l.strip().startswith("INPUT_FILE="):
                    new_sl_lines.append('INPUT_FILE="geo_opt.inp"\n')
                elif l.strip().startswith("OUTPUT_FILE="):
                    new_sl_lines.append('OUTPUT_FILE="geo_opt.out"\n')
                else:
                    new_sl_lines.append(l)
            if not t_set:
                new_sl_lines.insert(1, f"#SBATCH -t {chosen_walltime}\n")
            with open(os.path.join(d, "cp2k_slurm.sh"), 'w', encoding='utf-8') as f_sh:
                f_sh.writelines(new_sl_lines)

    print("\n🚀 [Stage 1/2] 正在提交 IS 与 FS 端点优化...")
    job_is = submit_slurm_job(is_dir)
    job_fs = submit_slurm_job(fs_dir)

    state_path = write_job_state(
        base_dir,
        workspace=os.path.abspath(base_dir),
        is_job=job_is,
        fs_job=job_fs,
        walltime=chosen_walltime,
        charge=new_charge,
        multiplicity=new_mult,
        uks=new_uks,
    )
    print(f"  -> 阶段交接信息已写入: {state_path}")

    print("\n" + "=" * 70)
    print("🎉 [NEB-endpoint 端点建模完成]")
    print(f"  -> IS 目录: {os.path.abspath(is_dir)}")
    print(f"  -> FS 目录: {os.path.abspath(fs_dir)}")
    if job_is or job_fs:
        print("  -> 端点优化已提交；等待结束后执行下一阶段：")
    else:
        print("  -> 未成功提交（或缺少 cp2k_slurm.sh），请手动提交 IS/FS 后执行下一阶段：")
    print(f"     python cp2kflow.py neb_interpolation {base_dir}")
    print("  -> 或直接用一键模式（neb_endpoint + neb_interpolation）：python cp2kflow.py neb")
    print("=" * 70 + "\n")
