import os
import sys
import time
import glob
import re
import subprocess
import numpy as np
from common import (ase_read, ase_write, find_mic, NEB, parse_cell_from_inp,
                    parse_last_frame_with_explicit_cell, load_inherited_config,
                    compute_charge_multiplicity, print_charge_spin_report, write_job_params)

def submit_slurm_job(work_dir, script_name="cp2k_slurm.sh"):
    """提交 Slurm 任务并返回作业号 Job ID"""
    sh_path = os.path.join(work_dir, script_name)
    if not os.path.exists(sh_path):
        print(f"❌ [{work_dir}] 未找到提交脚本 {script_name}")
        return None
    res = subprocess.run(["sbatch", script_name], cwd=work_dir, capture_output=True, text=True)
    if res.returncode == 0:
        m = re.search(r'Submitted batch job (\d+)', res.stdout)
        job_id = m.group(1) if m else "UNKNOWN"
        print(f"  -> 成功提交任务 [{work_dir}] | Job ID: {job_id}")
        return job_id
    else:
        print(f"❌ 任务提交失败 [{work_dir}]: {res.stderr.strip()}")
        return None

def is_job_running(job_id):
    """查询 Slurm 队列确认作业是否处于排队或运行状态"""
    if not job_id or job_id == "UNKNOWN":
        return False
    res = subprocess.run(["squeue", "-j", str(job_id)], capture_output=True, text=True)
    return str(job_id) in res.stdout

def check_opt_convergence(work_dir, out_file="geo_opt.out"):
    """精准核查几何优化是否达成收敛标准"""
    out_path = os.path.join(work_dir, out_file)
    if not os.path.exists(out_path):
        return False
    with open(out_path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    return "GEOMETRY OPTIMIZATION COMPLETED" in content

def load_structure_from_dir(folder, explicit_cell):
    """优先抓取 CONTCAR；若无，则解析轨迹中的最后一帧收敛坐标"""
    contcar_file = os.path.join(folder, "CONTCAR")
    if os.path.exists(contcar_file):
        try:
            atoms = ase_read(contcar_file, format="vasp")
            print(f"  [成功] 从 '{folder}' 目录找到并解析 CONTCAR 结构。")
            return atoms
        except Exception:
            pass
    return parse_last_frame_with_explicit_cell(folder, explicit_cell)

def run_neb_workflow(base_dir="neb", spin=None, charge=None, mult=None):
    print("\n" + "=" * 70)
    print(f"    🌟 NEB 一体化全自动工作流: 端点建档优化 ➔ 守护监听 ➔ 路径自动插值提交")
    print(f"    工作区根目录: [{base_dir}]")
    print("=" * 70)

    # -------------------------------------------------------------
    # [1/4] 校验前置优化基底与输入文件
    # -------------------------------------------------------------
    geo_template = "geo_opt.inp"
    contcar_path = "CONTCAR"
    if not os.path.exists(geo_template):
        print(f"[错误] 无法定位到母版模板 {geo_template} 文件！")
        sys.exit(1)
    if not os.path.exists(contcar_path):
        print(f"[错误] 无法在当前目录下找到前置结构文件 {contcar_path}！")
        sys.exit(1)

    optimized_atoms = ase_read(contcar_path, format="vasp")
    with open(geo_template, 'r', encoding='utf-8') as f:
        geo_inp_lines = f.readlines()

    # 物理账本：电荷/自旋/价电子数统一由 common 的裁决函数负责
    cfg = load_inherited_config(geo_inp_lines)

    elements_map = {}
    for global_idx, atom in enumerate(optimized_atoms):
        sym = atom.symbol
        if sym not in elements_map: elements_map[sym] = []
        elements_map[sym].append(global_idx)

    print("\n📊 当前结构元素分布清单:")
    for elem, entries in elements_map.items():
        info = cfg.kinds.get(elem.upper())
        q_text = info.q if info and info.q is not None else "未知"
        print(f"  -> 元素 【{elem}】: 共包含 {len(entries)} 个原子 (单原子价电子 q = {q_text})")

    # -------------------------------------------------------------
    # [2/4] 一次性收集全部参数（端点参数 + NEB 路径参数）
    # -------------------------------------------------------------
    print("\n[🎯 第一部分: IS/FS 缺陷端点建模配置]")
    while True:
        target_elem = input("  -> 请输入要迁移的原子种类 (如 Na): ").strip()
        matched = next((e for e in elements_map if e.upper() == target_elem.upper()), None)
        if matched:
            target_elem = matched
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
        except ValueError: pass

    if spin is None:
        default_spin = "y" if cfg.uks else "n"
        spin_choice = input(f"  -> 是否考虑自旋极化 (UKS)? [y/n, 默认{default_spin}]: ").strip().lower()
        consider_spin = cfg.uks if not spin_choice else (spin_choice != 'n')
    else:
        consider_spin = bool(spin)
        print(f"  -> 是否考虑自旋极化 (UKS)? 由命令行开关锁定为 "
              f"{'开启 (--spin)' if consider_spin else '关闭 (--no-spin)'}")

    print("\n[🎯 第二部分: NEB 橡皮筋路径优化参数配置]")
    n_replicas = int(input("  -> 请输入 NEB 路径总图像数 NUMBER_OF_REPLICA [默认 9]: ").strip() or "9")
    nsteps_it = int(input("  -> 请输入 IT 模式热身步数 NSTEPS_IT [默认 3]: ").strip() or "3")
    k_spring = float(input("  -> 请输入弹簧常数 K_SPRING [默认 0.05]: ").strip() or "0.05")
    interp_method = 'idpp' if input("  -> 空间插值算法: [1] IDPP (推荐)  [2] Linear [默认1]: ").strip() != '2' else 'linear'
    opt_type = 'diis' if input("  -> 优化算法策略: [1] MD 阻尼退火  [2] DIIS 极限门禁 [默认1]: ").strip() == '2' else 'md'
    max_steps_val = 300
    if opt_type == 'diis':
        max_steps_val = int(input("  -> 请输入最大优化步数 [默认 300]: ").strip() or "300")

    # 收敛力学控制标准
    conv_input = input("  -> 请输入受力阈值 (单位: eV/Å) [直接回车默认 0.05]: ").strip().lower()
    target_ev = float(conv_input) if conv_input and conv_input != 'n' else 0.05
    max_force_val = target_ev / 51.422067
    max_force = f"{max_force_val:.2E}"
    rms_force = f"{(max_force_val / 1.5):.2E}"
    max_dr    = f"{(max_force_val / 2.25):.2E}"
    rms_dr    = f"{(max_force_val / 4.5):.2E}"

    # Slurm 运行时间设置
    default_walltime = "120:00:00"
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
            for line in f_sh:
                m = re.match(r'^\s*#SBATCH\s+(-t|--time=)\s*(\S+)', line)
                if m:
                    default_walltime = m.group(2)
                    break
    walltime_input = input(f"  -> 请输入 Slurm 计算时限限制 [默认 {default_walltime}]: ").strip()
    chosen_walltime = f"{walltime_input}:00:00" if walltime_input.isdigit() else (walltime_input or default_walltime)

    # -------------------------------------------------------------
    # [3/4] 自动构建 IS/FS 优化目录并提交计算
    # -------------------------------------------------------------
    global_start_idx = elem_entries[idx_start - 1]
    global_target_idx = elem_entries[idx_target - 1]

    is_atoms = optimized_atoms.copy()
    target_pos = is_atoms[global_target_idx].position.copy()
    del is_atoms[global_target_idx]

    fs_atoms = is_atoms.copy()
    moving_idx_in_is = global_start_idx - 1 if global_start_idx > global_target_idx else global_start_idx
    fs_atoms[moving_idx_in_is].position = target_pos

    # ⚛️ 统一裁决：IS 与 FS 组分相同，共用同一份账本，且删原子后按剩余磁矩重算
    endpoint_decision = compute_charge_multiplicity(
        is_atoms, cfg.kinds,
        parent_charge=cfg.charge, parent_mult=cfg.multiplicity, parent_uks=consider_spin,
        charge_override=charge, mult_override=mult, spin_override=spin,
        label="NEB 端点 (IS/FS)",
    )
    print_charge_spin_report(endpoint_decision, title="电子/自旋对账单（NEB 端点）")
    new_charge = endpoint_decision.charge
    new_mult = endpoint_decision.multiplicity
    new_uks = endpoint_decision.uks

    is_dir = os.path.join(base_dir, 'IS')
    fs_dir = os.path.join(base_dir, 'FS')
    os.makedirs(is_dir, exist_ok=True)
    os.makedirs(fs_dir, exist_ok=True)

    # 写入端点 geo_opt.inp
    for d, cur_atoms in [(is_dir, is_atoms), (fs_dir, fs_atoms)]:
        new_inp_lines = []
        skip_coord = False
        for line in geo_inp_lines:
            cl = line.strip().upper()
            if cl.startswith("&COORD"):
                skip_coord = True
                new_inp_lines.append("    &COORD\n")
                for at in cur_atoms:
                    new_inp_lines.append(f"      {at.symbol:<8} {at.position[0]:>14.8f} {at.position[1]:>14.8f} {at.position[2]:>14.8f}\n")
                new_inp_lines.append("    &END COORD\n")
                continue
            if skip_coord:
                if cl.startswith("&END COORD"): skip_coord = False
                continue
            if cl.startswith("CHARGE"):
                new_inp_lines.append(f"    CHARGE {new_charge}\n"); continue
            if cl.startswith("MULTIPLICITY"):
                new_inp_lines.append(f"    MULTIPLICITY {new_mult}\n"); continue
            if cl.startswith("UKS"):
                new_inp_lines.append(f"    UKS {' .TRUE.' if new_uks else ' .FALSE.'}\n"); continue
            new_inp_lines.append(line)
            
        with open(os.path.join(d, "geo_opt.inp"), 'w', encoding='utf-8') as f:
            f.writelines(new_inp_lines)

        write_job_params(os.path.join(d, "endpoint.job.json"), {
            "workflow": "neb_endpoint",
            "role": "IS" if d == is_dir else "FS",
            "source_template": os.path.abspath(geo_template),
            "moving_element": target_elem,
            "n_atoms": len(cur_atoms),
            "charge_spin": endpoint_decision.as_dict(),
        })

        # 写入 Slurm 脚本并覆盖运行时间
        if os.path.exists("cp2k_slurm.sh"):
            with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh: sl_lines = f_sh.readlines()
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
            if not t_set: new_sl_lines.insert(1, f"#SBATCH -t {chosen_walltime}\n")
            with open(os.path.join(d, "cp2k_slurm.sh"), 'w', encoding='utf-8') as f_sh:
                f_sh.writelines(new_sl_lines)

    print("\n🚀 [Stage 1/3] 正在全自动提交 IS 与 FS 结构优化...")
    job_is = submit_slurm_job(is_dir)
    job_fs = submit_slurm_job(fs_dir)

    # -------------------------------------------------------------
    # [4/4] 自动守护监听进程 ➔ 收敛后全自动插值建档并提交 NEB
    # -------------------------------------------------------------
    print("\n🔍 [Stage 2/3] 进入守护监听状态，正在动态轮询端点收敛（每 30 秒探测一次）...")
    while True:
        is_active = is_job_running(job_is)
        fs_active = is_job_running(job_fs)
        
        if not is_active and not fs_active:
            print("\n  💡 IS 与 FS 计算均已退出队列，正在校验收敛完整性...")
            is_done = check_opt_convergence(is_dir)
            fs_done = check_opt_convergence(fs_dir)
            
            if is_done and fs_done:
                print("  🎉 [成功]: IS 与 FS 端点几何优化均已收敛达标！")
                break
            else:
                print(f"  ❌ 端点优化未完全收敛或异常退出！(IS 收敛: {is_done}, FS 收敛: {fs_done})")
                print("  ⚠️ 中断自动化流，请进入对应子目录排查日志。")
                sys.exit(1)
        else:
            status_str = f"IS [Job {job_is}]: {'RUNNING' if is_active else 'COMPLETED'} | FS [Job {job_fs}]: {'RUNNING' if fs_active else 'COMPLETED'}"
            print(f"  -> [{time.strftime('%Y-%m-%d %H:%M:%S')}] 监控中: {status_str}", end="\r")
            time.sleep(30)

    print("\n\n🚀 [Stage 3/3] 端点就绪！立即自动启动跨周期插值与 NEB 任务组装...")
    path_dir = os.path.join(base_dir, 'path')
    xyz_dir = os.path.join(path_dir, 'xyz')
    os.makedirs(xyz_dir, exist_ok=True)

    is_inp_path = os.path.join(is_dir, "geo_opt.inp")
    is_cell = parse_cell_from_inp(is_inp_path)
    fs_cell = parse_cell_from_inp(os.path.join(fs_dir, "geo_opt.inp"))
    is_opt_atoms = load_structure_from_dir(is_dir, is_cell)
    fs_opt_atoms = load_structure_from_dir(fs_dir, fs_cell)
    if is_opt_atoms is None or fs_opt_atoms is None:
        print(f"[错误] 端点结构读取失败（IS={'OK' if is_opt_atoms is not None else '缺失'}, "
              f"FS={'OK' if fs_opt_atoms is not None else '缺失'}）。")
        print(f"       请确认 {is_dir} / {fs_dir} 内存在 CONTCAR 或 *-pos-1.xyz 收敛轨迹。")
        sys.exit(1)

    cell, pbc = is_opt_atoms.get_cell(), is_opt_atoms.get_pbc()
    diff_mic, _ = find_mic(fs_opt_atoms.get_positions() - is_opt_atoms.get_positions(), cell, pbc)
    fs_opt_atoms.set_positions(is_opt_atoms.get_positions() + diff_mic)

    # 路径插值
    images = [is_opt_atoms] + [is_opt_atoms.copy() for _ in range(n_replicas - 2)] + [fs_opt_atoms]
    neb_obj = NEB(images, method='improvedtangent')
    try:
        neb_obj.interpolate(method=interp_method, mic=False)
    except Exception:
        neb_obj.interpolate(method='linear', mic=False)

    # 识别迁移离子并输出轨迹叠加 POSCAR_overlay
    all_pos = np.array([img.get_positions() for img in images])
    dist = np.array([np.linalg.norm(find_mic(all_pos[-1][i] - all_pos[0][i], cell, True)[0]) for i in range(len(images[0]))])
    adaptive_threshold = max(1.8, np.max(dist) * 0.65)
    migrating_idx, framework_idx = np.where(dist >= adaptive_threshold)[0], np.where(dist < adaptive_threshold)[0]

    from ase import Atoms
    overlay_structure = Atoms(symbols=[is_opt_atoms[i].symbol for i in framework_idx], positions=np.mean(all_pos[:, framework_idx, :], axis=0), cell=cell, pbc=pbc)
    for i in range(len(images)): 
        overlay_structure += Atoms(symbols=[is_opt_atoms[k].symbol for k in migrating_idx], positions=all_pos[i, migrating_idx, :])
    ase_write(os.path.join(xyz_dir, "POSCAR_overlay"), overlay_structure, format="vasp", direct=True)

    for idx, img in enumerate(images):
        fname = "reactant.xyz" if idx == 0 else ("product.xyz" if idx == len(images)-1 else f"replica_{idx:02d}.xyz")
        ase_write(os.path.join(xyz_dir, fname), img, format="xyz")

    # Multiwfn 模版缝合生成 neb.inp
    ase_write(os.path.join(path_dir, "POSCAR"), is_opt_atoms, format="vasp", direct=True)
    abs_poscar = os.path.abspath(os.path.join(path_dir, "POSCAR"))
    abs_neb_inp = os.path.abspath(os.path.join(path_dir, "neb.inp"))
    cmd_stream = f"{abs_poscar}\ncp2k\n{abs_neb_inp}\n-1\n8\n0\nq\n"
    subprocess.run(["bash", "-ic", "Multiwfn"], input=cmd_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=path_dir)

    # 读取并精细缝合 neb.inp
    total_cores = 64
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as sf: sl_content = sf.read()
        m_cores = re.search(r'--ntasks-per-node=(\d+)', sl_content)
        if m_cores: total_cores = int(m_cores.group(1))
    nproc_rep = max(1, int(total_cores // n_replicas))

    if os.path.exists(abs_neb_inp):
        with open(abs_neb_inp, 'r', encoding='utf-8') as f: neb_lines = f.readlines()
        final_neb_lines = []
        idx = 0
        in_optimize_band = in_coord = in_replica = False
        while idx < len(neb_lines):
            line = neb_lines[idx]; cleaned = line.strip().upper()
            if cleaned.startswith("&PRINT"):
                while idx < len(neb_lines) and not neb_lines[idx].strip().upper().startswith("&END PRINT"): idx += 1
                idx += 1; continue
            if cleaned.startswith("NPROC_REP"): final_neb_lines.append(f"    NPROC_REP {nproc_rep}\n"); idx += 1; continue
            if cleaned.startswith("NUMBER_OF_REPLICA"):
                final_neb_lines.append(f"    NUMBER_OF_REPLICA {n_replicas}\n")
                if not any(l.strip().upper().startswith("K_SPRING") for l in neb_lines): final_neb_lines.append(f"    K_SPRING {k_spring}\n")
                idx += 1; continue
            if cleaned.startswith("K_SPRING"): final_neb_lines.append(f"    K_SPRING {k_spring}\n"); idx += 1; continue
            if cleaned.startswith("NSTEPS_IT"): final_neb_lines.append(f"      NSTEPS_IT  {nsteps_it}\n"); idx += 1; continue
            if cleaned.startswith("&OPTIMIZE_BAND"):
                in_optimize_band = True
                if opt_type == 'md': final_neb_lines.extend(["    &OPTIMIZE_BAND\n", "      OPT_TYPE MD\n", "      OPTIMIZE_END_POINTS F\n", "      &MD\n", "        TIMESTEP [fs] 0.5\n", "        &VEL_CONTROL\n", "          ANNEALING 0.95\n", "        &END VEL_CONTROL\n", "      &END MD\n", "      &DIIS\n", f"        MAX_STEPS {max_steps_val}\n", "      &END DIIS\n", "    &END OPTIMIZE_BAND\n"])
                else: final_neb_lines.extend(["    &OPTIMIZE_BAND\n", "      OPT_TYPE DIIS\n", "      OPTIMIZE_END_POINTS F\n", "      &DIIS\n", f"        MAX_STEPS {max_steps_val}\n", "        MAX_STEPSIZE 0.05\n", "        N_DIIS 3\n", "        NO_LS T\n", "        MAX_SD_STEPS 5\n", "      &END DIIS\n", "    &END OPTIMIZE_BAND\n"])
                idx += 1; continue
            if in_optimize_band:
                if cleaned.startswith("&END OPTIMIZE_BAND"): in_optimize_band = False
                idx += 1; continue
            if cleaned.startswith("&COORD"): in_coord = True; final_neb_lines.append("    &TOPOLOGY\n      COORD_FILE_NAME xyz/reactant.xyz\n      COORDINATE XYZ\n    &END TOPOLOGY\n"); idx += 1; continue
            if in_coord:
                if cleaned.startswith("&END COORD"): in_coord = False
                idx += 1; continue
            if cleaned.startswith("&REPLICA"): in_replica = True; idx += 1; continue
            if in_replica:
                if cleaned == "&END" or cleaned.startswith("&END REPLICA"): in_replica = False
                idx += 1; continue
            if cleaned.startswith("&END BAND"):
                final_neb_lines.extend([
                    "    &CONVERGENCE_CONTROL\n",
                    f"      MAX_DR       {max_dr}\n",
                    f"      RMS_DR       {rms_dr}\n",
                    f"      MAX_FORCE    {max_force}\n",
                    f"      RMS_FORCE    {rms_force}\n",
                    "    &END CONVERGENCE_CONTROL\n\n",
                    "    &CONVERGENCE_INFO ON\n      &EACH\n        BAND 1\n      &END EACH\n    &END CONVERGENCE_INFO\n\n",
                    "    &REPLICA\n      COORD_FILE_NAME xyz/reactant.xyz\n    &END REPLICA\n"
                ])
                for r_idx in range(1, n_replicas - 1): final_neb_lines.append(f"    &REPLICA\n      COORD_FILE_NAME xyz/replica_{r_idx:02d}.xyz\n    &END REPLICA\n")
                final_neb_lines.extend([
                    "    &REPLICA\n      COORD_FILE_NAME xyz/product.xyz\n    &END REPLICA\n",
                    line,
                    "  &PRINT\n    &RESTART_HISTORY OFF\n    &END RESTART_HISTORY\n    &RESTART\n      BACKUP_COPIES 1\n      &EACH\n        BAND 1\n      &END EACH\n    &END RESTART\n  &END PRINT\n"
                ])
                idx += 1; continue
            final_neb_lines.append(line); idx += 1
        with open(abs_neb_inp, 'w', encoding='utf-8') as f: f.writelines(final_neb_lines)

    # 写入 path 的 Slurm 并自动提交
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh: sl_lines = f_sh.readlines()
        new_sl_lines = []
        t_set = False
        for l in sl_lines:
            if re.match(r'^\s*#SBATCH\s+(-t|--time=)', l):
                new_sl_lines.append(f"#SBATCH -t {chosen_walltime}\n")
                t_set = True
            elif l.strip().startswith("INPUT_FILE="):
                new_sl_lines.append('INPUT_FILE="neb.inp"\n')
            elif l.strip().startswith("OUTPUT_FILE="):
                new_sl_lines.append('OUTPUT_FILE="neb.out"\n')
            else:
                new_sl_lines.append(l)
        if not t_set: new_sl_lines.insert(1, f"#SBATCH -t {chosen_walltime}\n")
        with open(os.path.join(path_dir, "cp2k_slurm.sh"), 'w', encoding='utf-8') as f_sh:
            f_sh.writelines(new_sl_lines)

    print("\n🚀 正在提交最终 NEB 橡皮筋优化作业...")
    job_neb = submit_slurm_job(path_dir)
    print("\n" + "=" * 70)
    print(f"🎉 【NEB 全自动流水线部署成功】")
    print(f"  -> NEB 任务工作区 : {os.path.abspath(path_dir)}")
    print(f"  -> 当前 NEB Job ID : {job_neb}")
    print("=" * 70 + "\n")