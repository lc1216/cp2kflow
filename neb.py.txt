import os
import sys
import glob
import shutil
import re
import numpy as np
import subprocess
from common import ase_read, ase_write, find_mic, NEB, parse_cell_from_inp, parse_last_frame_with_explicit_cell, parse_last_frame

def run_neb1_workflow(base_dir="neb"):
    print("\n==================================================")
    print(f"  工作流 2 (neb1): 基于 geo_opt.inp 智能衍生缺陷端点 -> [目标主目录: {base_dir}]  ")
    print("==================================================")
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template):
        print(f"[错误] 无法定位到母版模板 {geo_template} 文件！请先跑完 Bulk 固定晶胞几何优化。")
        sys.exit(1)
        
    optimized_atoms = parse_last_frame(".")
    if optimized_atoms is None: sys.exit(1)
    with open(geo_template, 'r', encoding='utf-8') as f: geo_inp_lines = f.readlines()

    spin_choice = input("\n是否考虑自旋极化 (UKS)? [y/n, 默认y]: ").strip().lower()
    consider_spin = False if spin_choice == 'n' else True

    print("\n[📢 额外控制参数配置] 请配置 IS/FS 端点结构优化控制参数:")
    trust_radius_input = input("  -> 请输入步长限制 TRUST_RADIUS (单位: Angstrom) [直接回车默认 0.05]: ").strip() or "0.05"
    eps_scf_input      = input("  -> 请输入电子自洽精度 EPS_SCF                     [直接回车默认 1.0E-6]: ").strip() or "1.0E-6"
    
    print("\n  -> 请配置端点结构优化的几何受力与位移收敛标准矩阵（&GEO_OPT）:")
    print("     💡 可输入具体期望的力学阈值数值（如 0.05 或 0.02，单位: eV/Å），系统将自动联动换算 4 项控制线。")
    conv_input = input("  -> 请输入选择/数值 [直接回车默认 0.05]: ").strip().lower()

    if conv_input == 'n':
        max_force = input("     -> 请输入最大残余受力 MAX_FORCE    (建议 1.0E-3): ").strip() or "1.0E-3"
        rms_force = input("     -> 请输入均方根残余受力 RMS_FORCE  (建议 6.5E-4): ").strip() or "6.5E-4"
        max_dr = input("     -> 请输入最大坐标位移 MAX_DR       (建议 4.4E-4): ").strip() or "4.4E-4"
        rms_dr = input("     -> 请输入均方根坐标位移 RMS_DR     (建议 2.2E-4): ").strip() or "2.2E-4"
    else:
        target_ev = 0.05
        if conv_input:
            try: target_ev = float(conv_input)
            except ValueError: target_ev = 0.05
        
        if abs(target_ev - 0.05) < 1e-5:
            max_force, rms_force, max_dr, rms_dr = "1.0E-3", "6.5E-4", "4.4E-4", "2.2E-4"
        else:
            max_force_val = target_ev / 51.422067
            max_force, rms_force = f"{max_force_val:.2E}", f"{(max_force_val / 1.5):.2E}"
            max_dr, rms_dr = f"{(max_force_val / 2.25):.2E}", f"{(max_force_val / 4.5):.2E}"
            
    ot_is_on = False
    for line in geo_inp_lines:
        cl = line.split('#')[0].split('!')[0].strip().upper()
        if cl.startswith("&OT") and "OFF" not in cl: ot_is_on = True; break
            
    close_ot_choice, t_smear = 'n', "800"
    if ot_is_on:
        print("\n[📊 OT状态检测] 检测到母版 geo_opt.inp 中的 &OT 处于开启状态（模式二）。")
        user_close_ot = input("是否关闭 OT 并强行换装为【模式一】（显式对角化+金属/开壳层防线）? [y/n, 默认y]: ").strip().lower()
        if user_close_ot != 'n':
            close_ot_choice = 'y'
            t_smear = input("  -> 请输入电子温度 ELECTRONIC_TEMPERATURE [K] [直接回车默认 800]: ").strip() or "800"

    q_map = {}; current_kind = None
    for line in geo_inp_lines:
        cl = line.strip().upper()
        if cl.startswith("&KIND"): current_kind = cl.split()[1]
        elif cl.startswith("&END KIND"): current_kind = None
        elif current_kind and "BASIS_SET" in cl and "-Q" in cl:
            try: q_map[current_kind] = int(''.join(filter(str.isdigit, cl.split("-Q")[-1].split()[0])))
            except Exception: pass

    elements_map = {}
    for global_idx, atom in enumerate(optimized_atoms):
        sym = atom.symbol
        if sym not in elements_map: elements_map[sym] = []
        elements_map[sym].append(global_idx)

    print("--------------------------------------------------")
    for elem, entries in elements_map.items():
        print(f"  ->  元素 【{elem}】: 共包含 {len(entries)} 个原子 (单原子价电子 q = {q_map.get(elem.upper(), '未知')})")
    print("--------------------------------------------------")
    while True:
        target_elem = input("1. 请输入要迁移的原子种类 (如 Na): ").strip()
        if target_elem in elements_map: break
        
    elem_entries = elements_map[target_elem]; total_count = len(elem_entries)
    print(f"\n已锁定元素 【{target_elem}】 (局部序号范围: 1 - {total_count})")

    while True:
        try:
            idx_start = int(input(f"2. 请输入【IS 起点原子】的局部序号 (1-{total_count}): "))
            idx_target = int(input(f"3. 请输入【FS 终点空位】的局部序号 (1-{total_count}): "))
            if idx_start != idx_target and 1 <= idx_start <= total_count and 1 <= idx_target <= total_count: break
        except ValueError: pass

    global_start_idx = elem_entries[idx_start - 1]; global_target_idx = elem_entries[idx_target - 1]
    is_atoms = optimized_atoms.copy(); target_pos = is_atoms[global_target_idx].position.copy(); del is_atoms[global_target_idx]
    fs_atoms = is_atoms.copy(); moving_idx_in_is = global_start_idx - 1 if global_start_idx > global_target_idx else global_start_idx
    fs_atoms[moving_idx_in_is].position = target_pos

    total_valence = sum(q_map.get(atom.symbol.upper(), 0) for atom in is_atoms)
    if consider_spin:
        new_charge, new_mult, new_uks = 0, (1 if total_valence % 2 == 0 else 2), True
        final_mult = new_mult
        print(f"\n[电子对账单] 🚀 CHARGE = {new_charge}, MULTIPLICITY = {final_mult}")
    else:
        new_charge, new_mult, new_uks = (0 if total_valence % 2 == 0 else 1), 1, False
        final_mult = new_mult

    def rebuild_inp_for_neb(orig_lines, current_cell, current_atoms, final_mult, final_charge, final_uks,
                            t_rad, e_scf, f_max, f_rms, dr_max, dr_rms):
        final_lines = []; in_subsys = skip_cell = skip_coord = in_geo_opt = in_bfgs = in_scf = skip_mode = False
        for line in orig_lines:
            cleaned = line.strip(); s = cleaned.upper()
            if skip_mode:
                if s.startswith('&END DFT'): skip_mode = False
                else: continue
            if not cleaned or cleaned.startswith('#') or cleaned.startswith('!'):
                if not (in_scf and close_ot_choice == 'y'): final_lines.append(line)
                continue
            if s.startswith("&SCF") and not s.startswith("&END"):
                in_scf = True
                if close_ot_choice == 'y':
                    final_lines.append("    &SCF\n")
                    final_lines.append("      &OT OFF\n      &END OT\n")
                    final_lines.append("      SCF_GUESS ATOMIC\n")
                    final_lines.append(f"      EPS_SCF  {e_scf}\n")
                    final_lines.append("      MAX_SCF 400\n")
                    final_lines.append("      ADDED_MOS 200\n")
                    final_lines.append("      &SMEAR ON\n")
                    final_lines.append("        METHOD FERMI_DIRAC\n")
                    final_lines.append(f"        ELECTRONIC_TEMPERATURE [K] {t_smear}\n")
                    final_lines.append("      &END SMEAR\n")
                    final_lines.append("      &MIXING\n")
                    final_lines.append("        METHOD BROYDEN_MIXING\n")
                    final_lines.append("        ALPHA 0.03\n")
                    final_lines.append("        NBROYDEN 8\n")
                    final_lines.append("      &END MIXING\n")
                    final_lines.append("    &END SCF\n")
                    skip_mode = True; continue
            if s.startswith('EPS_SCF'): final_lines.append(f"      EPS_SCF  {e_scf}\n"); continue
            if s.startswith('MULTIPLICITY'):
                final_lines.extend([f"    MULTIPLICITY    {final_mult}\n", f"    CHARGE          {final_charge}\n", f"    UKS             {' .TRUE.' if final_uks else ' .FALSE.'}\n"])
                continue
            if s.startswith('CHARGE') or s.startswith('UKS'): continue
            if s.startswith('&SUBSYS'): in_subsys = True
            elif s.startswith('&END SUBSYS'): in_subsys = False
            if in_subsys and s.startswith('&CELL') and not s.startswith('&CELL_OPT'):
                skip_cell = True; final_lines.append("    &CELL\n")
                for i, char in enumerate(['A','B','C']): final_lines.append(f"      {char}     {current_cell[i][0]:>14.8f}    {current_cell[i][1]:>14.8f}    {current_cell[i][2]:>14.8f}\n")
                final_lines.append("      PERIODIC XYZ\n    &END CELL\n"); continue
            if skip_cell:
                if s.startswith('&END CELL'): skip_cell = False
                continue
            if in_subsys and s.startswith('&COORD'):
                skip_coord = True; final_lines.append("    &COORD\n")
                for atom in current_atoms: final_lines.append(f"      {atom.symbol:<10}    {atom.position[0]:>14.8f}    {atom.position[1]:>14.8f}    {atom.position[2]:>14.8f}\n")
                final_lines.append("    &END COORD\n"); continue
            if skip_coord:
                if s.startswith('&END COORD'): skip_coord = False
                continue
            if s.startswith('&GEO_OPT'): in_geo_opt = True; final_lines.append(line); continue
            if in_geo_opt:
                if s.startswith('&BFGS'): in_bfgs = True; final_lines.append(line); continue
                if in_bfgs:
                    if s.startswith('TRUST_RADIUS'): continue 
                    if s.startswith('&END BFGS') or s.startswith('&END'):
                        in_bfgs = False; final_lines.extend([f"        TRUST_RADIUS {t_rad}\n", line]); continue
                else:
                    if s.startswith('MAX_DR') or s.startswith('RMS_DR') or s.startswith('MAX_FORCE') or s.startswith('RMS_FORCE'): continue 
                    if s.startswith('&END GEO_OPT') or s.startswith('&END'):
                        in_geo_opt = False; final_lines.extend([f"      MAX_DR       {dr_max}\n", f"      RMS_DR       {dr_rms}\n", f"      MAX_FORCE    {f_max}\n", f"      RMS_FORCE    {f_rms}\n", line]); continue
            final_lines.append(line)
        return final_lines

    os.makedirs(os.path.join(base_dir, 'IS'), exist_ok=True); os.makedirs(os.path.join(base_dir, 'FS'), exist_ok=True)
    with open(os.path.join(base_dir, 'IS', 'geo_opt.inp'), 'w', encoding='utf-8') as f: 
        f.writelines(rebuild_inp_for_neb(geo_inp_lines, optimized_atoms.get_cell(), is_atoms, final_mult, new_charge, new_uks, trust_radius_input, eps_scf_input, max_force, rms_force, max_dr, rms_dr))
    with open(os.path.join(base_dir, 'FS', 'geo_opt.inp'), 'w', encoding='utf-8') as f: 
        f.writelines(rebuild_inp_for_neb(geo_inp_lines, optimized_atoms.get_cell(), fs_atoms, final_mult, new_charge, new_uks, trust_radius_input, eps_scf_input, max_force, rms_force, max_dr, rms_dr))
    
    slurm_filename = "cp2k_slurm.sh"
    if os.path.exists(slurm_filename):
        with open(slurm_filename, 'r', encoding='utf-8') as f: slurm_lines = f.readlines()
        new_slurm_lines = [('INPUT_FILE="geo_opt.inp"\n' if l.strip().startswith("INPUT_FILE=") else ('OUTPUT_FILE="geo_opt.out"\n' if l.strip().startswith("OUTPUT_FILE=") else l)) for l in slurm_lines]
        for d in ['IS', 'FS']:
            with open(os.path.join(base_dir, d, slurm_filename), 'w', encoding='utf-8') as f: f.writelines(new_slurm_lines)
    print("\n" + "="*50 + f"\n🎉 [NEB1 缺陷端点衍生完毕]\n -> 初态和末态输入文件已成功渲染落盘。\n" + "="*50)

def run_neb2_workflow(base_dir="neb"):
    if base_dir == "neb" and not os.path.exists(os.path.join(base_dir, 'IS')) and os.path.exists('IS'): base_dir = "."
    print("\n==================================================")
    print(f"      工作流 3 (neb2): Multiwfn 自动生成 NEB 路径 -> [目标主目录: {base_dir if base_dir != '.' else os.path.basename(os.getcwd())}]   ")
    print("==================================================")
    is_dir, fs_dir, path_dir = os.path.join(base_dir, 'IS'), os.path.join(base_dir, 'FS'), os.path.join(base_dir, 'path')
    xyz_dir = os.path.join(path_dir, 'xyz')
    if not os.path.exists(is_dir) or not os.path.exists(fs_dir): sys.exit(1)

    is_inp_path = glob.glob(os.path.join(is_dir, "*.inp"))[0]
    is_cell, fs_cell = parse_cell_from_inp(is_inp_path), parse_cell_from_inp(glob.glob(os.path.join(fs_dir, "*.inp"))[0])
    if is_cell is None or fs_cell is None: sys.exit(1)

    basis_line = potential_line = cutoff_line = rel_cutoff_line = UKS_line = charge_line = multiplicity_line = None
    scf_block = []; in_scf = False; scf_nesting = 0
    with open(is_inp_path, 'r', encoding='utf-8') as f_in:
        for line_in in f_in:
            cl_in = line_in.strip().upper()
            if cl_in.startswith("BASIS_SET_FILE_NAME"): basis_line = line_in
            elif cl_in.startswith("POTENTIAL_FILE_NAME"): potential_line = line_in
            elif cl_in.startswith("CUTOFF"): cutoff_line = line_in
            elif cl_in.startswith("REL_CUTOFF"): rel_cutoff_line = line_in
            elif cl_in.startswith("UKS"): UKS_line = line_in
            elif cl_in.startswith("CHARGE"): charge_line = line_in
            elif cl_in.startswith("MULTIPLICITY"): multiplicity_line = line_in
            if cl_in.startswith("&SCF") and not cl_in.startswith("&END"): in_scf = True; scf_nesting = 1; scf_block.append(line_in); continue
            if in_scf:
                scf_block.append(line_in)
                if cl_in.startswith("&") and not cl_in.startswith("&END"): scf_nesting += 1
                elif cl_in.startswith("&END"):
                    scf_nesting -= 1
                    if scf_nesting == 0: in_scf = False

    print("\n[1/5] 🛠️ 请配置你的目标 NEB 计算参数限制:")
    n_replicas = int(input("  -> 请输入 NEB 路径总图像数 NUMBER_OF_REPLICA (推荐 9 或 10): ").strip() or "9")
    nsteps_it = int(input("  -> 请输入 IT 模式热身弛豫步数 NSTEPS_IT (推荐 3 或 5): ").strip() or "3")
    k_spring = float(input("  -> 请输入弹簧常数 K_SPRING ( Hartree/Bohr^2 ) [直接回车默认 0.05]: ").strip() or "0.05")

    print("  -> 请选择 Python 空间路径插值算法: [1] IDPP (强力推荐)  [2] Linear")
    interp_method = 'idpp' if input("     请输入选项序号 (1/2): ").strip() == '1' else 'linear'

    print("  -> 请选择 NEB 橡皮筋路径优化算法控制策略: [1] MD 阻尼退火  [2] DIIS 极限门禁")
    opt_type = 'diis' if input("     请输入选项序号 (1/2, 默认1): ").strip() == '2' else 'md'
    max_steps_val = 300
    if opt_type == 'diis':
        max_steps_val = int(input("  -> 请输入最大优化步数 [直接回车默认 300]: ").strip() or "300")

    print("\n[2/5] 🎯 请配置橡皮筋能带优化的收敛标准矩阵（CONVERGENCE_INFO）:")
    conv_input = input("  -> 请输入选择/数值 [直接回车默认 0.05]: ").strip().lower()
    if conv_input == 'n':
        max_force = input("     -> 请输入最大残余受力 MAX_FORCE    (建议 1.0E-3): ") or "1.0E-3"
        rms_force = input("     -> 请输入均方根残余受力 RMS_FORCE  (建议 6.5E-4): ") or "6.5E-4"
        max_dr = input("     -> 请输入最大坐标位移 MAX_DR       (建议 4.4E-4): ") or "4.4E-4"
        rms_dr = input("     -> 请输入均方根坐标位移 RMS_DR     (建议 2.2E-4): ") or "2.2E-4"
    else:
        target_ev = float(conv_input) if conv_input else 0.05
        max_force_val = target_ev / 51.422067
        max_force, rms_force, max_dr, rms_dr = f"{max_force_val:.2E}", f"{(max_force_val/1.5):.2E}", f"{(max_force_val/2.25):.2E}", f"{(max_force_val/4.5):.2E}"

    os.makedirs(path_dir, exist_ok=True)

    is_slurm_path, total_cores = os.path.join(is_dir, "cp2k_slurm.sh"), 64
    if os.path.exists(is_slurm_path):
        with open(is_slurm_path, 'r', encoding='utf-8') as sf: slurm_content = sf.read()
        match_cores = re.search(r'--ntasks-per-node=(\d+)', slurm_content)
        if match_cores: total_cores = int(match_cores.group(1))
        nproc_rep = max(1, int(total_cores // n_replicas))
        new_slurm_lines = [('INPUT_FILE="neb.inp"\n' if l.strip().startswith("INPUT_FILE=") else ('OUTPUT_FILE="neb.out"\n' if l.strip().startswith("OUTPUT_FILE=") else l)) for l in slurm_content.splitlines()]
        with open(os.path.join(path_dir, "cp2k_slurm.sh"), 'w', encoding='utf-8') as sf: sf.write("\n".join(new_slurm_lines) + "\n")
    else: nproc_rep = 1

    is_atoms, fs_atoms = parse_last_frame_with_explicit_cell(is_dir, is_cell), parse_last_frame_with_explicit_cell(fs_dir, fs_cell)
    if is_atoms is None or fs_atoms is None: sys.exit(1)
    cell, pbc = is_atoms.get_cell(), is_atoms.get_pbc()
    diff_mic, _ = find_mic(fs_atoms.get_positions() - is_atoms.get_positions(), cell, pbc)
    fs_atoms.set_positions(is_atoms.get_positions() + diff_mic)

    print(f"\n[3/5] 🏃 正在基于 【{interp_method.upper()}】 算法跨周期切割插值路径...")
    images = [is_atoms] + [is_atoms.copy() for _ in range(n_replicas - 2)] + [fs_atoms]
    neb = NEB(images, method='improvedtangent')
    try: neb.interpolate(method=interp_method, mic=False)
    except Exception:
        images = [is_atoms] + [is_atoms.copy() for _ in range(n_replicas - 2)] + [fs_atoms]
        neb = NEB(images, method='improvedtangent'); neb.interpolate(method='linear', mic=False)

    os.makedirs(xyz_dir, exist_ok=True); all_pos = np.array([img.get_positions() for img in images])
    dist = np.array([np.linalg.norm(find_mic(all_pos[-1][i] - all_pos[0][i], cell, True)[0]) for i in range(len(images[0]))])
    adaptive_threshold = max(1.8, np.max(dist) * 0.65)
    migrating_idx, framework_idx = np.where(dist >= adaptive_threshold)[0], np.where(dist < adaptive_threshold)[0]

    from ase import Atoms
    overlay_structure = Atoms(symbols=[is_atoms[i].symbol for i in framework_idx], positions=np.mean(all_pos[:, framework_idx, :], axis=0), cell=cell, pbc=pbc)
    for i in range(len(images)): overlay_structure += Atoms(symbols=[is_atoms[k].symbol for k in migrating_idx], positions=all_pos[i, migrating_idx, :])
    ase_write(os.path.join(xyz_dir, "POSCAR_overlay"), overlay_structure, format="vasp", direct=True)

    for idx, img in enumerate(images):
        ase_write(os.path.join(xyz_dir, "reactant.xyz" if idx == 0 else ("product.xyz" if idx == len(images)-1 else f"replica_{idx:02d}.xyz")), img, format="xyz")

    ase_write(os.path.join(path_dir, "POSCAR"), is_atoms, format="vasp", direct=True)
    abs_path_poscar, abs_path_neb_inp = os.path.abspath(os.path.join(path_dir, "POSCAR")), os.path.abspath(os.path.join(path_dir, "neb.inp"))

    print(f"\n[4/5] 🤖 Multiwfn 正在执行高速静默转换控制流...")
    commands = [abs_path_poscar, "cp2k", abs_path_neb_inp, "-1", "8", "0", "q"]
    input_stream = "\n".join(commands) + "\n"
    try:
        subprocess.run(["bash", "-ic", "Multiwfn"], input=input_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=path_dir)
    except Exception as e:
        print(f"[错误] Multiwfn 转换流发生异常故障: {e}")
        sys.exit(1)

    if os.path.exists(abs_path_neb_inp):
        with open(abs_path_neb_inp, 'r', encoding='utf-8') as f: neb_lines = f.readlines()
        final_neb_lines = []; in_coord = in_replica = in_neb_scf = in_conv_control = in_optimize_band = False; neb_scf_nesting = idx = 0
        while idx < len(neb_lines):
            line = neb_lines[idx]; cleaned = line.strip().upper()
            if cleaned.startswith("&PRINT") and not in_neb_scf:
                while idx < len(neb_lines) and not neb_lines[idx].strip().upper().startswith("&END PRINT"): idx += 1
                idx += 1; continue
            if cleaned.startswith("&CONVERGENCE_CONTROL") or cleaned.startswith("&CONVERGENCE_INFO"): in_conv_control = True; idx += 1; continue
            if in_conv_control:
                if cleaned.startswith("&END CONVERGENCE_CONTROL") or cleaned.startswith("&END CONVERGENCE_INFO"): in_conv_control = False
                idx += 1; continue
            if in_neb_scf:
                if cleaned.startswith("&") and not cleaned.startswith("&END"): neb_scf_nesting += 1
                elif cleaned.startswith("&END"):
                    neb_scf_nesting -= 1
                    if neb_scf_nesting == 0: in_neb_scf = False
                idx += 1; continue
            if cleaned.startswith("&SCF") and not cleaned.startswith("&END"):
                in_neb_scf = True; neb_scf_nesting = 1
                if scf_block: final_neb_lines.extend(scf_block)
                else: final_neb_lines.append(line)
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
            if cleaned.startswith("BASIS_SET_FILE_NAME") and basis_line: final_neb_lines.append(basis_line); idx += 1; continue
            if cleaned.startswith("POTENTIAL_FILE_NAME") and potential_line: final_neb_lines.append(potential_line); idx += 1; continue
            if cleaned.startswith("CUTOFF") and cutoff_line: final_neb_lines.append(cutoff_line); idx += 1; continue
            if cleaned.startswith("REL_CUTOFF") and rel_cutoff_line: final_neb_lines.append(rel_cutoff_line); idx += 1; continue
            if cleaned.startswith("CHARGE"): final_neb_lines.append(charge_line if charge_line else line); idx += 1; continue
            if cleaned.startswith("UKS"): final_neb_lines.append(UKS_line if UKS_line else line); idx += 1; continue
            if cleaned.startswith("MULTIPLICITY"):
                final_neb_lines.append(multiplicity_line if multiplicity_line else line)
                if UKS_line and not any(l.strip().upper().startswith("UKS") for l in neb_lines): final_neb_lines.append(UKS_line)
                if charge_line and not any(l.strip().upper().startswith("CHARGE") for l in neb_lines): final_neb_lines.append(charge_line)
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
                # 🌟 Align to CP2K official standard naming matrix: CONVERGENCE_INFO
                final_neb_lines.extend(["    &CONVERGENCE_INFO\n", f"      MAX_DR       {max_dr}\n", f"      RMS_DR       {rms_dr}\n", f"      MAX_FORCE    {max_force}\n", f"      RMS_FORCE    {rms_force}\n", "    &END CONVERGENCE_INFO\n\n", "    &REPLICA\n      COORD_FILE_NAME xyz/reactant.xyz\n    &END REPLICA\n"])
                for r_idx in range(1, n_replicas - 1): final_neb_lines.append(f"    &REPLICA\n      COORD_FILE_NAME xyz/replica_{r_idx:02d}.xyz\n    &END REPLICA\n")
                final_neb_lines.extend(["    &REPLICA\n      COORD_FILE_NAME xyz/product.xyz\n    &END REPLICA\n", line, "  &PRINT\n    &RESTART\n      BACKUP_COPIES 0\n    &END RESTART\n  &END PRINT\n"])
                idx += 1; continue
            final_neb_lines.append(line); idx += 1
        with open(abs_path_neb_inp, 'w', encoding='utf-8') as f: f.writelines(final_neb_lines)
    print("\n" + "="*50 + f"\n🎉 [NEB2 完全体] 路径文件构建成功！\n -> 控制流路径 : {abs_path_neb_inp}\n" + "="*50)

def run_neb3_workflow(frame_idx="-1"):
    try: idx_to_read = int(frame_idx)
    except ValueError: idx_to_read = -1
    print("\n======================================================================================")
    print(f"   工作流 5 (neb3): 提取第 {idx_to_read if idx_to_read != -1 else '最后'} 帧能带结构并初始化接力重启路径...")
    print("======================================================================================")
    xyz_candidates = list(dict.fromkeys(glob.glob("*-pos-Replica_nr_*-1.xyz") + glob.glob("*-pos-Replica_nr_*.xyz")))
    if not xyz_candidates: sys.exit(1)
    file_map = {int(re.search(r'Replica_nr_(\d+)', f).group(1)): f for f in xyz_candidates if re.search(r'Replica_nr_(\d+)', f)}
    sorted_indices = sorted(file_map.keys())
    
    new_path_dir = f"path_step_{idx_to_read}" if idx_to_read != -1 else "path_step_last"
    os.makedirs(os.path.join(new_path_dir, "xyz"), exist_ok=True)
    inp_path = "neb.inp" if os.path.exists("neb.inp") else glob.glob("*.inp")[0]
    cell_vectors = parse_cell_from_inp(inp_path)
    if cell_vectors is None: sys.exit(1)

    for idx_enum, idx in enumerate(sorted_indices):
        try:
            atoms = ase_read(file_map[idx], index=idx_to_read)
            atoms.set_cell(cell_vectors); atoms.set_pbc(True)
            ase_write(os.path.join(new_path_dir, "xyz", "reactant.xyz" if idx_enum == 0 else ("product.xyz" if idx_enum == len(sorted_indices)-1 else f"replica_{idx_enum:02d}.xyz")), atoms, format="xyz")
        except Exception: sys.exit(1)
            
    opt_type = 'md' if input("  -> 请选择重启 NEB 橡皮筋路径优化算法控制策略: [1] MD 阻尼退火  [2] DIIS 极限门禁\n     请输入选项序号 (1/2, 默认1): ").strip() != '2' else 'diis'
    max_steps_val = int(input("  -> 请输入最大优化步数 [直接回车默认 300]: ").strip() or 300)

    with open(inp_path, 'r', encoding='utf-8') as f: neb_lines = f.readlines()
    final_neb_lines = []; in_optimize_band = False; idx = 0
    while idx < len(neb_lines):
        line = neb_lines[idx]; cleaned = line.strip().upper()
        if cleaned.startswith("&PRINT"):
            while idx < len(neb_lines) and not neb_lines[idx].strip().upper().startswith("&END PRINT"): idx += 1
            idx += 1; continue
        if cleaned.startswith("&OPTIMIZE_BAND"):
            in_optimize_band = True
            if opt_type == 'md': final_neb_lines.extend(["    &OPTIMIZE_BAND\n", "      OPT_TYPE MD\n", "      OPTIMIZE_END_POINTS F\n", "      &MD\n", "        TIMESTEP [fs] 0.5\n", "        &VEL_CONTROL\n", "          ANNEALING 0.95\n", "        &END VEL_CONTROL\n", "      &END MD\n", "      &DIIS\n", f"        MAX_STEPS {max_steps_val}\n", "      &END DIIS\n", "    &END OPTIMIZE_BAND\n"])
            else: final_neb_lines.extend(["    &OPTIMIZE_BAND\n", "      OPT_TYPE DIIS\n", "      OPTIMIZE_END_POINTS F\n", "      &DIIS\n", f"        MAX_STEPS {max_steps_val}\n", "        MAX_STEPSIZE 0.05\n", "        N_DIIS 3\n", "        NO_LS T\n", "        MAX_SD_STEPS 5\n", "      &END DIIS\n", "    &END OPTIMIZE_BAND\n"])
            idx += 1; continue
        if in_optimize_band:
            if cleaned.startswith("&END OPTIMIZE_BAND"): in_optimize_band = False
            idx += 1; continue
        if cleaned.startswith("&PROGRAM_RUN_INFO"):
            # 🎯 核心修补：强行显式闭合 &END PROGRAM_RUN_INFO，切断向下游泄漏的风险
            final_neb_lines.extend(["    &PROGRAM_RUN_INFO\n", "      INITIAL_CONFIGURATION_INFO F\n", "    &END PROGRAM_RUN_INFO\n"])
            while idx < len(neb_lines) and not neb_lines[idx].strip().upper().startswith("&END PROGRAM_RUN_INFO"): idx += 1
            idx += 1; continue
        if cleaned.startswith("&END BAND"):
            final_neb_lines.extend([line, "  &PRINT\n    &RESTART\n      BACKUP_COPIES 0\n    &END RESTART\n  &END PRINT\n"])
            idx += 1; continue
        final_neb_lines.append(line); idx += 1
        
    with open(os.path.join(new_path_dir, "neb.inp"), 'w', encoding='utf-8') as f: f.writelines(final_neb_lines)
    if os.path.exists("cp2k_slurm.sh"): shutil.copy("cp2k_slurm.sh", os.path.join(new_path_dir, "cp2k_slurm.sh"))
    print("\n" + "="*50 + f"\n🎉 [NEB3 重启路径组装成功]\n -> 新工作区路径 : {os.path.abspath(new_path_dir)}\n" + "="*50)