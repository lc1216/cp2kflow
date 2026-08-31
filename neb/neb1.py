import os
import sys
import re
from common import ase_read

def run_neb1_workflow(base_dir="neb"):
    print("\n==================================================")
    print(f"  工作流 2 (neb1): 基于 geo_opt.inp 与 CONTCAR 智能衍生缺陷端点 -> [目标主目录: {base_dir}]  ")
    print("==================================================")
    
    # 1. 检查母版模板 geo_opt.inp
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template):
        print(f"[错误] 无法定位到母版模板 {geo_template} 文件！请先跑完 Bulk 固定晶胞几何优化。")
        sys.exit(1)

    # 2. 强制校验并读取 CONTCAR 文件
    contcar_path = "CONTCAR"
    if not os.path.exists(contcar_path):
        print(f"[错误] 无法在当前目录下找到前置结构文件 {contcar_path}！")
        print("请确保当前目录下存在标准的 VASP 格式 CONTCAR 文件。")
        sys.exit(1)

    try:
        optimized_atoms = ase_read(contcar_path, format="vasp")
        print(f"[成功] 已成功从 {contcar_path} 加载前置结构 (共包含 {len(optimized_atoms)} 个原子)。")
    except Exception as e:
        print(f"[错误] 读取 {contcar_path} 失败，详细原因: {e}")
        sys.exit(1)

    with open(geo_template, 'r', encoding='utf-8') as f: 
        geo_inp_lines = f.readlines()

    spin_choice = input("\n是否考虑自旋极化 (UKS)? [y/n, 默认y]: ").strip().lower()
    consider_spin = False if spin_choice == 'n' else True

    print("\n[📢 额外控制参数配置] 请配置 IS/FS 端点结构优化控制参数:")
    trust_radius_input = input("  -> 请输入步长限制 TRUST_RADIUS (单位: Angstrom) [直接回车默认 0.05]: ").strip() or "0.05"
    
    # --- EPS_SCF eV -> Hartree 自动换算 ---
    eps_scf_raw = input("  -> 请输入电子自洽精度 EPS_SCF (单位: eV) [直接回车默认 1.0E-6]: ").strip() or "1.0E-6"
    try:
        eps_scf_ev = float(eps_scf_raw)
    except ValueError:
        eps_scf_ev = 1.0E-6
    # 1 Hartree = 27.2113863793 eV
    eps_scf_ha_val = eps_scf_ev / 27.2113863793
    eps_scf_input = f"{eps_scf_ha_val:.2E}"
    print(f"     💡 已自动将 EPS_SCF 从 {eps_scf_ev:.2E} eV 转换为 CP2K 单位: {eps_scf_input} Ha")

    print("\n  -> 请配置端点结构优化的几何受力与位移收敛标准矩阵（&GEO_OPT）:")
    print("     💡 可输入具体期望的力学阈值数值（如 0.05 或 0.02，单位: eV/Å），系统将自动联动换算 4 项控制线。")
    conv_input = input("  -> 请输入选择/数值 [直接回车默认 0.05]: ").strip().lower()

    # --- 4 项控制线联动计算与实时打印 ---
    if conv_input == 'n':
        max_force = input("     -> 请输入最大残余受力 MAX_FORCE    (建议 1.0E-3): ").strip() or "1.0E-3"
        rms_force = input("     -> 请输入均方根残余受力 RMS_FORCE  (建议 6.5E-4): ").strip() or "6.5E-4"
        max_dr = input("     -> 请输入最大坐标位移 MAX_DR       (建议 4.4E-4): ").strip() or "4.4E-4"
        rms_dr = input("     -> 请输入均方根坐标位移 RMS_DR     (建议 2.2E-4): ").strip() or "2.2E-4"
    else:
        target_ev = 0.05
        if conv_input:
            try: 
                target_ev = float(conv_input)
            except ValueError: 
                target_ev = 0.05
        
        # 换算 CP2K (Hartree/Bohr) 标准：1 Hartree/Bohr ≈ 51.422067 eV/Å
        max_force_val = target_ev / 51.422067
        max_force = f"{max_force_val:.2E}"
        rms_force = f"{(max_force_val / 1.5):.2E}"
        max_dr    = f"{(max_force_val / 2.25):.2E}"
        rms_dr    = f"{(max_force_val / 4.5):.2E}"

    print("\n--------------------------------------------------")
    print(f"📊 [GEO_OPT 几何优化四项收敛矩阵已锁定]")
    print(f"  ├─ MAX_FORCE : {max_force:<10} (最大残余受力, Hartree/Bohr)")
    print(f"  ├─ RMS_FORCE : {rms_force:<10} (均方根残余受力, Hartree/Bohr)")
    print(f"  ├─ MAX_DR    : {max_dr:<10} (最大坐标位移, Bohr)")
    print(f"  └─ RMS_DR    : {rms_dr:<10} (均方根坐标位移, Bohr)")
    print("--------------------------------------------------")
            
    ot_is_on = False
    for line in geo_inp_lines:
        cl = line.split('#')[0].split('!')[0].strip().upper()
        if cl.startswith("&OT") and "OFF" not in cl: 
            ot_is_on = True
            break
            
    close_ot_choice, t_smear = 'n', "800"
    if ot_is_on:
        print("\n[📊 OT状态检测] 检测到母版 geo_opt.inp 中的 &OT 处于开启状态。")
        user_close_ot = input("是否关闭 OT 并换装为显式对角化+金属Smear防线? [y/n, 默认n]: ").strip().lower()
        if user_close_ot == 'y':
            close_ot_choice = 'y'
            t_smear = input("  -> 请输入电子温度 ELECTRONIC_TEMPERATURE [K] [直接回车默认 800]: ").strip() or "800"

    q_map = {}; current_kind = None
    for line in geo_inp_lines:
        cl = line.strip().upper()
        if cl.startswith("&KIND"): 
            parts = cl.split()
            if len(parts) > 1: current_kind = parts[1]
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
    is_atoms = optimized_atoms.copy()
    target_pos = is_atoms[global_target_idx].position.copy()
    del is_atoms[global_target_idx]
    
    fs_atoms = is_atoms.copy()
    moving_idx_in_is = global_start_idx - 1 if global_start_idx > global_target_idx else global_start_idx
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
        final_lines = []
        in_subsys = skip_cell = skip_coord = in_geo_opt = in_bfgs = False
        idx = 0
        while idx < len(orig_lines):
            line = orig_lines[idx]
            cleaned = line.strip()
            s = cleaned.upper()

            if not cleaned or cleaned.startswith('#') or cleaned.startswith('!'):
                final_lines.append(line)
                idx += 1
                continue

            if s.startswith("&SCF") and not s.startswith("&END"):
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
                    while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END SCF"):
                        idx += 1
                    idx += 1
                    continue
                else:
                    final_lines.append(line)
                    idx += 1
                    continue

            if s.startswith('EPS_SCF'):
                final_lines.append(f"      EPS_SCF  {e_scf}\n")
                idx += 1
                continue

            if s.startswith('MULTIPLICITY'):
                final_lines.extend([
                    f"    MULTIPLICITY    {final_mult}\n",
                    f"    CHARGE          {final_charge}\n",
                    f"    UKS             {' .TRUE.' if final_uks else ' .FALSE.'}\n"
                ])
                idx += 1
                continue

            if s.startswith('CHARGE') or s.startswith('UKS'):
                idx += 1
                continue

            if s.startswith('&SUBSYS'):
                in_subsys = True
                final_lines.append(line)
                idx += 1
                continue
            elif s.startswith('&END SUBSYS'):
                in_subsys = False
                final_lines.append(line)
                idx += 1
                continue

            if in_subsys and s.startswith('&CELL') and not s.startswith('&CELL_OPT'):
                skip_cell = True
                final_lines.append("    &CELL\n")
                for i, char in enumerate(['A', 'B', 'C']):
                    final_lines.append(f"      {char}     {current_cell[i][0]:>14.8f}    {current_cell[i][1]:>14.8f}    {current_cell[i][2]:>14.8f}\n")
                final_lines.append("      PERIODIC XYZ\n    &END CELL\n")
                idx += 1
                continue

            if skip_cell:
                if s.startswith('&END CELL'):
                    skip_cell = False
                idx += 1
                continue

            if in_subsys and s.startswith('&COORD'):
                skip_coord = True
                final_lines.append("    &COORD\n")
                for atom in current_atoms:
                    final_lines.append(f"      {atom.symbol:<10}    {atom.position[0]:>14.8f}    {atom.position[1]:>14.8f}    {atom.position[2]:>14.8f}\n")
                final_lines.append("    &END COORD\n")
                idx += 1
                continue

            if skip_coord:
                if s.startswith('&END COORD'):
                    skip_coord = False
                idx += 1
                continue

            if s.startswith('&GEO_OPT'):
                in_geo_opt = True
                final_lines.append(line)
                idx += 1
                continue

            if in_geo_opt:
                if s.startswith('&BFGS'):
                    in_bfgs = True
                    final_lines.append(line)
                    idx += 1
                    continue
                if in_bfgs:
                    if s.startswith('TRUST_RADIUS'):
                        idx += 1
                        continue
                    if s.startswith('&END BFGS') or s.startswith('&END'):
                        in_bfgs = False
                        final_lines.extend([f"        TRUST_RADIUS {t_rad}\n", line])
                        idx += 1
                        continue
                else:
                    if s.startswith('MAX_DR') or s.startswith('RMS_DR') or s.startswith('MAX_FORCE') or s.startswith('RMS_FORCE'):
                        idx += 1
                        continue
                    if s.startswith('&END GEO_OPT') or s.startswith('&END'):
                        in_geo_opt = False
                        final_lines.extend([
                            f"      MAX_DR       {dr_max}\n",
                            f"      RMS_DR       {dr_rms}\n",
                            f"      MAX_FORCE    {f_max}\n",
                            f"      RMS_FORCE    {f_rms}\n",
                            line
                        ])
                        idx += 1
                        continue

            final_lines.append(line)
            idx += 1
        return final_lines

    os.makedirs(os.path.join(base_dir, 'IS'), exist_ok=True)
    os.makedirs(os.path.join(base_dir, 'FS'), exist_ok=True)

    with open(os.path.join(base_dir, 'IS', 'geo_opt.inp'), 'w', encoding='utf-8') as f: 
        f.writelines(rebuild_inp_for_neb(geo_inp_lines, optimized_atoms.get_cell(), is_atoms, final_mult, new_charge, new_uks, trust_radius_input, eps_scf_input, max_force, rms_force, max_dr, rms_dr))
    with open(os.path.join(base_dir, 'FS', 'geo_opt.inp'), 'w', encoding='utf-8') as f: 
        f.writelines(rebuild_inp_for_neb(geo_inp_lines, optimized_atoms.get_cell(), fs_atoms, final_mult, new_charge, new_uks, trust_radius_input, eps_scf_input, max_force, rms_force, max_dr, rms_dr))
    
    slurm_filename = "cp2k_slurm.sh"
    if os.path.exists(slurm_filename):
        with open(slurm_filename, 'r', encoding='utf-8') as f: 
            slurm_lines = f.readlines()
        new_slurm_lines = [('INPUT_FILE="geo_opt.inp"\n' if l.strip().startswith("INPUT_FILE=") else ('OUTPUT_FILE="geo_opt.out"\n' if l.strip().startswith("OUTPUT_FILE=") else l)) for l in slurm_lines]
        for d in ['IS', 'FS']:
            with open(os.path.join(base_dir, d, slurm_filename), 'w', encoding='utf-8') as f: 
                f.writelines(new_slurm_lines)
                
    print("\n" + "="*50 + f"\n🎉 [NEB1 缺陷端点衍生完毕]\n -> 初态和末态输入文件已成功读取 CONTCAR 并渲染落盘。\n" + "="*50)