import os
import sys
import shutil
import re
import random
import numpy as np
from common import ase_read, ase_write, parse_last_frame, parse_cell_from_inp

def rebuild_inp_for_aimd(orig_lines, current_atoms, steps, timestep, temp, ensemble, scf_choice, 
                            final_charge, final_mult, inherited_uks, print_forces,
                            print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val,
                            baro_press="1.0", baro_timecon="100.0"):
    """🧠 高精动力学状态机流式文本编译器：深度支持 NVT / NVE / NPT 全系综与手动 I/O 控制线"""
    final_lines = []
    idx = 0
    in_global = False
    in_subsys = False
    skip_coord = False
    in_qs = False
    in_scf = False
    in_outer_scf = False
    in_motion = False
    
    while idx < len(orig_lines):
        line = orig_lines[idx]
        cleaned = line.strip()
        s = cleaned.upper()
        
        if not cleaned or cleaned.startswith('#') or cleaned.startswith('!'):
            final_lines.append(line)
            idx += 1; continue
            
        # 1. 拦截 GLOBAL 区块：重写计算 RUN_TYPE 与项目标签
        if s.startswith("&GLOBAL"):
            in_global = True
            final_lines.append(line)
            idx += 1; continue
        if in_global:
            if s.startswith("RUN_TYPE"):
                final_lines.append("  RUN_TYPE MD\n")
                idx += 1; continue
            if s.startswith("PROJECT"):
                final_lines.append("  PROJECT aimd\n")
                idx += 1; continue
            if s.startswith("&END GLOBAL"):
                in_global = False
                final_lines.append(line)
                idx += 1; continue
            final_lines.append(line)
            idx += 1; continue

        # 2. 拦截 SUBSYS 区块：动态注入缺陷裁剪后最纯净的原子坐标
        if s.startswith("&SUBSYS"):
            in_subsys = True
            final_lines.append(line)
            idx += 1; continue
        if in_subsys:
            if s.startswith("&COORD"):
                skip_coord = True
                final_lines.append("    &COORD\n")
                for atom in current_atoms:
                    final_lines.append(f"      {atom.symbol:<10}    {atom.position[0]:>14.8f}    {atom.position[1]:>14.8f}    {atom.position[2]:>14.8f}\n")
                final_lines.append("    &END COORD\n")
                idx += 1; continue
            if skip_coord:
                if s.startswith("&END COORD"):
                    skip_coord = False
                idx += 1; continue
            if s.startswith("&END SUBSYS"):
                in_subsys = False
                final_lines.append(line)
                idx += 1; continue
            final_lines.append(line)
            idx += 1; continue

        # 3. 拦截 QS 区块：强力内嵌 ASPC 波函数历史记忆外推机制
        if s.startswith("&QS"):
            final_lines.append(line)
            idx += 1
            while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END QS"):
                ql = orig_lines[idx]
                if not (ql.strip().upper().startswith("EXTRAPOLATION")):
                    final_lines.append(ql)
                idx += 1
            final_lines.append("      EXTRAPOLATION ASPC\n")
            final_lines.append("      EXTRAPOLATION_ORDER 3\n")
            final_lines.append(orig_lines[idx])
            idx += 1; continue

        # 4. 拦截 DFT 区块头：强力注入最新的自适应属性
        if s.startswith("&DFT") and not s.startswith("&END"):
            final_lines.append(line)
            final_lines.append(f"    CHARGE          {final_charge}\n")
            final_lines.append(f"    MULTIPLICITY    {final_mult}\n")
            final_lines.append(f"    UKS             {' .TRUE.' if inherited_uks else ' .FALSE.'}\n")
            idx += 1; continue

        if s.startswith("CHARGE") or s.startswith("MULTIPLICITY") or s.startswith("UKS"):
            idx += 1; continue

        # 5. 核心拦截控制：重塑整个 &SCF 控制区块以对齐用户自定义的 EPS_SCF 与选择性通道
        if s.startswith("&SCF") and not s.startswith("&END"):
            if scf_choice == "diis_diag":
                final_lines.append("    &SCF\n")
                final_lines.append("      &OT OFF\n      &END OT\n")
                final_lines.append("      SCF_GUESS ATOMIC\n")
                final_lines.append(f"      EPS_SCF {eps_scf_val}\n")
                final_lines.append("      MAX_SCF 400\n")
                final_lines.append("      ADDED_MOS 200\n")
                final_lines.append("      &SMEAR ON\n")
                final_lines.append("        METHOD FERMI_DIRAC\n")
                final_lines.append("        ELECTRONIC_TEMPERATURE [K] 800\n")
                final_lines.append("      &END SMEAR\n")
                final_lines.append("      &MIXING\n")
                final_lines.append("        METHOD BROYDEN_MIXING\n")
                final_lines.append("        ALPHA 0.03\n")
                final_lines.append("        NBROYDEN 8\n")
                final_lines.append("      &END MIXING\n")
                final_lines.append("    &END SCF\n")
                while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END SCF"): idx += 1
                idx += 1; continue
            elif scf_choice == "ot_diis":
                final_lines.append("    &SCF\n")
                final_lines.append("      SCF_GUESS ATOMIC\n")
                final_lines.append("      MAX_SCF 400\n")
                final_lines.append(f"      EPS_SCF {eps_scf_val}\n")
                final_lines.append("      &OT ON\n")
                final_lines.append("        MINIMIZER DIIS\n")
                final_lines.append("        PRECONDITIONER FULL_SINGLE_INVERSE\n")
                final_lines.append("      &END OT\n")
                final_lines.append("      &OUTER_SCF\n")
                final_lines.append("        MAX_SCF 10\n")
                final_lines.append(f"        EPS_SCF {eps_scf_val}\n")
                final_lines.append("      &END OUTER_SCF\n")
                final_lines.append("    &END SCF\n")
                while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END SCF"): idx += 1
                idx += 1; continue
            else:
                in_scf = True
                final_lines.append(line)
                idx += 1; continue
        
        if in_scf:
            if s.startswith("EPS_SCF"):
                final_lines.append(f"      EPS_SCF {eps_scf_val}\n")
                idx += 1; continue
            if s.startswith("&OUTER_SCF"):
                in_outer_scf = True
                final_lines.append(line)
                idx += 1; continue
            if in_outer_scf:
                if s.startswith("MAX_SCF"):
                    final_lines.append("        MAX_SCF 10\n")
                    idx += 1; continue
                if s.startswith("EPS_SCF"):
                    final_lines.append(f"        EPS_SCF {eps_scf_val}\n")
                    idx += 1; continue
                if s.startswith("&END OUTER_SCF"):
                    in_outer_scf = False
                    final_lines.append(line)
                    idx += 1; continue
            if s.startswith("&END SCF"):
                in_scf = False
                final_lines.append(line)
                idx += 1; continue
            if s.startswith("&PRINT"):
                while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END PRINT"): idx += 1
                idx += 1; continue
            final_lines.append(line)
            idx += 1; continue

        # 6. 拦截 MOTION 区块：一刀切换装为高度参数化的 AIMD 拓扑结构
        if s.startswith("&MOTION"):
            final_lines.append(line)
            final_lines.append("  &MD\n")
            md_ensemble = "NPT_I" if ensemble == "NPT" else ensemble
            final_lines.append(f"    ENSEMBLE {md_ensemble}\n")
            final_lines.append(f"    STEPS {steps}\n")
            final_lines.append(f"    TIMESTEP {timestep}\n")
            final_lines.append(f"    TEMPERATURE {temp}\n")
            
            if ensemble == "NPT":
                final_lines.append("    &BAROSTAT\n")
                final_lines.append(f"      PRESSURE [bar] {baro_press}\n")
                final_lines.append(f"      TIMECON {baro_timecon}\n")
                final_lines.append("    &END BAROSTAT\n")
            
            if ensemble in ["NVT", "NPT"]:
                final_lines.append("    &THERMOSTAT\n")
                final_lines.append("      REGION GLOBAL\n")
                final_lines.append("      TYPE CSVR\n")
                final_lines.append("      &CSVR\n")
                final_lines.append(f"        TIMECON {csvr_timecon}\n")
                final_lines.append("      &END CSVR\n")
                final_lines.append("    &END THERMOSTAT\n")
            final_lines.append("  &END MD\n")
            
            final_lines.append("  &PRINT\n")
            final_lines.append("    &TRAJECTORY\n")
            final_lines.append(f"      &EACH\n        MD {print_freq}\n      &END EACH\n")
            final_lines.append("      FORMAT xyz\n")
            final_lines.append("    &END TRAJECTORY\n")
            
            if print_forces:
                final_lines.append("    &FORCES\n")
                final_lines.append(f"      &EACH\n        MD {print_freq}\n      &END EACH\n")
                final_lines.append("      FORMAT xyz\n")
                final_lines.append("    &END FORCES\n")
                
            final_lines.append("    &CELL\n")
            final_lines.append(f"      &EACH\n        MD {print_freq}\n      &END EACH\n")
            final_lines.append("    &END CELL\n")
            final_lines.append("    &RESTART\n")
            final_lines.append(f"      BACKUP_COPIES {backup_copies}\n")
            final_lines.append("      &EACH\n")
            final_lines.append(f"        MD {restart_freq}\n")
            final_lines.append("      &END EACH\n")
            final_lines.append("    &END RESTART\n")
            final_lines.append("    &RESTART_HISTORY OFF\n    &END RESTART_HISTORY\n")
            final_lines.append("  &END PRINT\n")
            
            while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END MOTION"): idx += 1
            final_lines.append("&END MOTION\n")
            idx += 1; continue

        final_lines.append(line)
        idx += 1
        
    return final_lines

def run_aimd1_workflow(target_dir="md"):
    """🚀 AIMD1：单点深度定制缺陷模拟"""
    print("\n==================================================")
    print(f"    工作流 7-1 (aimd1): 单点特异性高级 AIMD 反应区构建 -> [主目录: {target_dir}]    ")
    print("==================================================")
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template): sys.exit(1)
        
    optimized_atoms = parse_last_frame(".")
    if optimized_atoms is None: optimized_atoms = ase_read("POSCAR") if os.path.exists("POSCAR") else sys.exit(1)
    with open(geo_template, 'r', encoding='utf-8') as f: geo_inp_lines = f.readlines()
        
    inherited_uks = False; inherited_charge = 0; inherited_multiplicity = 1; ot_is_on = False
    for line in geo_inp_lines:
        clean_line = line.split('#')[0].split('!')[0].strip()
        cl = clean_line.upper()
        if cl.startswith("UKS") and ("TRUE" in cl or ".T." in cl): inherited_uks = True
        elif cl.startswith("CHARGE") and not cl.startswith("&CHARGE"):
            try: inherited_charge = int(cl.split()[-1])
            except ValueError: pass
        elif cl.startswith("MULTIPLICITY"):
            try: inherited_multiplicity = int(cl.split()[-1])
            except ValueError: pass
        elif cl.startswith("&OT") and "OFF" not in cl: ot_is_on = True

    all_symbols = optimized_atoms.get_chemical_symbols()
    element_counts = {sym.upper(): all_symbols.count(sym) for sym in set(all_symbols)}
    
    print(" 📊 当前平衡态晶胞化学元素总清单:")
    for elem, count in element_counts.items(): print(f"  -> 元素 【{elem:<2}】: 共包含 {count:>3} 个原子")
    
    del_choice = input("是否执行原子剔除操作以构建离子脱嵌态/缺陷状态? [y/n, 默认n]: ").strip().lower()
    deleted_indices = []
    q_map = {}; current_kind = None
    for line in geo_inp_lines:
        cl = line.strip().upper()
        if cl.startswith("&KIND"): current_kind = cl.split()[1]
        elif cl.startswith("&END KIND"): current_kind = None
        elif current_kind and "BASIS_SET" in cl and "-Q" in cl:
            q_map[current_kind] = int(''.join(filter(str.isdigit, cl.split("-Q")[-1].split()[0])))

    if del_choice == 'y':
        target_elem = input(" -> 请输入要迁移的原子种类标签 (如 Na): ").strip()
        matched_elem = next((e for e in element_counts if e.upper() == target_elem.upper()), None)
        if not matched_elem: sys.exit(1)
            
        total_count = element_counts[matched_elem]
        num_to_delete = int(input(f" -> 请输入期望剔除的原子个数 (1 - {total_count}): ").strip())
        method_choice = input("    [1] 随机剔除  [2] 指定剔除\n -> 请输入选项 (1/2): ").strip()
        elem_indices = [i for i, sym in enumerate(all_symbols) if sym.upper() == matched_elem.upper()]
        
        if method_choice == '1':
            seed_input = input("  -> 请输入伪随机种子 RANDOM_SEED (整数) [直接回车默认完全随机]: ").strip()
            if seed_input:
                try:
                    random.seed(int(seed_input))
                    print(f"    🔒 已成功死锁当前环境伪随机发生器种子 = {seed_input}")
                except ValueError: pass
            deleted_indices = random.sample(elem_indices, num_to_delete)
            print(f" 🎉 随机选中全局原子序号: {', '.join(map(str, sorted([idx + 1 for idx in deleted_indices])))}")
        elif method_choice == '2':
            idx_str = input(" -> 请输入指定原子编号 (如 1,2,7): ").strip()
            deleted_indices = [int(x)-1 for x in idx_str.split(",") if x.strip()]
            
        keep_indices = [i for i in range(len(all_symbols)) if i not in deleted_indices]
        optimized_atoms = optimized_atoms[keep_indices]
        total_valence = sum(q_map.get(atom.symbol.upper(), 0) for atom in optimized_atoms)
        final_charge, final_mult = (0, (1 if total_valence % 2 == 0 else 2)) if inherited_uks else ((0 if total_valence % 2 == 0 else 1), 1)
    else:
        final_charge, final_mult = inherited_charge, inherited_multiplicity

    scf_choice = "keep"
    if ot_is_on:
        print("\n [1] 保持稳健 OT CG大循环  [2] 换装高速 OT DIIS  [3] 关闭OT强退回传统对角化Broyden混合")
        scf_input = input(" -> 请选择自洽流重组策略 [默认1]: ").strip()
        if scf_input == '2': scf_choice = "ot_diis"
        elif scf_input == '3': scf_choice = "diis_diag"

    steps = int(input("  -> STEPS         [默认 10000]: ").strip() or "10000")
    timestep = float(input("  -> TIMESTEP (fs) [默认 1.0]: ").strip() or "1.0")
    temp = float(input("  -> TEMPERATURE(K)[默认 300]: ").strip() or "300")
    ensemble = input("  -> ENSEMBLE      [默认 NVT]: ").strip().upper() or "NVT"
    
    print_freq = input("  -> 轨迹/力学输出频率 [默认 10]: ").strip() or "10"
    restart_freq = input("  -> 断点重启生成频率 [默认 1000]: ").strip() or "1000"
    backup_copies = input("  -> 重启滚存帧保留数  [默认 2]: ").strip() or "2"
    csvr_timecon = input("  -> 控温常数 TIMECON [默认 50.0]: ").strip() or "50.0" if ensemble in ["NVT", "NPT"] else "50.0"
    baro_press = input("  -> 压力 PRESSURE [默认 1.0 bar]: ").strip() or "1.0" if ensemble == "NPT" else "1.0"
    baro_timecon = input("  -> 控压常数 TIMECON [默认 100.0]: ").strip() or "100.0" if ensemble == "NPT" else "100.0"
    eps_scf_val = input("  -> 电子步自洽门禁精度 [默认 1.0E-6]: ").strip() or "1.0E-6"
    print_forces = True if input("  -> 是否输出受力轨迹文件 (Forces Trajectory)? [y/n]: ").strip().lower() == 'y' else False
        
    aimd_inp_content = rebuild_inp_for_aimd(geo_inp_lines, optimized_atoms, steps, timestep, temp, ensemble, scf_choice, 
                                            final_charge, final_mult, inherited_uks, print_forces,
                                            print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val, baro_press, baro_timecon)
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "aimd.inp"), 'w', encoding='utf-8') as f: f.writelines(aimd_inp_content)
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f: lines = f.readlines()
        with open(os.path.join(target_dir, "cp2k_slurm.sh"), 'w', encoding='utf-8') as f: f.writelines([('INPUT_FILE="aimd.inp"\n' if l.strip().startswith("INPUT_FILE=") else ('OUTPUT_FILE="aimd.out"\n' if l.strip().startswith("OUTPUT_FILE=") else l)) for l in lines])

def run_aimd2_workflow(target_dir="md"):
    """🚀 AIMD2：浓度格栅式批量增量增量嵌套式剪裁建档大闭环（完美继承）"""
    print("\n==================================================")
    print(f"    工作流 7-2 (aimd2): 浓度矩阵格栅增量增量式批量 AIMD 建档开荒 -> [主目录: {target_dir}]    ")
    print("==================================================")
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template): sys.exit(1)
        
    base_atoms = parse_last_frame(".")
    if base_atoms is None: base_atoms = ase_read("POSCAR") if os.path.exists("POSCAR") else sys.exit(1)
    with open(geo_template, 'r', encoding='utf-8') as f: geo_inp_lines = f.readlines()
        
    inherited_uks = False; inherited_charge = 0; inherited_multiplicity = 1; ot_is_on = False
    for line in geo_inp_lines:
        clean_line = line.split('#')[0].split('!')[0].strip()
        cl = clean_line.upper()
        if cl.startswith("UKS") and ("TRUE" in cl or ".T." in cl): inherited_uks = True
        elif cl.startswith("CHARGE") and not cl.startswith("&CHARGE"):
            try: inherited_charge = int(cl.split()[-1])
            except ValueError: pass
        elif cl.startswith("MULTIPLICITY"):
            try: inherited_multiplicity = int(cl.split()[-1])
            except ValueError: pass
        elif cl.startswith("&OT") and "OFF" not in cl: ot_is_on = True

    all_symbols = base_atoms.get_chemical_symbols()
    element_counts = {sym.upper(): all_symbols.count(sym) for sym in set(all_symbols)}
    
    print(" 📊 当前平衡态晶胞化学元素总清单:")
    for elem, count in element_counts.items(): print(f"  -> 元素 【{elem:<2}】: 共包含 {count:>3} 个原子")
    
    target_elem = input(" -> 请选择期望进行格栅剥离的原子种类标签 (如 Na): ").strip()
    matched_elem = next((e for e in element_counts if e.upper() == target_elem.upper()), None)
    if not matched_elem: sys.exit(1)
        
    total_count = element_counts[matched_elem]
    valid_ns = [n for n in range(1, total_count + 1) if total_count % n == 0]
    
    print(f" 💡 系统诊断检测：目标原子总数为 {total_count}。")
    print(f"    为了确保浓度setup区间划分(m)为纯整数，可选的间隔步长指数 n 集合为: {valid_ns}")
    while True:
        try:
            n_step = int(input(" -> 请输入格栅切片间隔步长 n: ").strip())
            if n_step in valid_ns: break
            print("     [错误] 输入步长无法整除原子总数，请重新选择！")
        except ValueError: pass
        
    # 🌟【时空主权对齐】：完美并轨满足用户要求，随机种子紧咬在步长 n 的正下方，严禁换行
    seed_input = input(" -> 请输入批量伪随机种子 RANDOM_SEED (整数) [直接回车默认完全随机]: ").strip()
    if seed_input:
        try:
            random.seed(int(seed_input))
            seed_msg = f"设定格栅级联随机种子: {seed_input}\n"
            print(f"    🔒 已成功死锁当前批量环境的伪随机种子大闸 = {seed_input}")
        except ValueError:
            seed_msg = "设定格栅级联随机种子: 未指定 (完全随机机制)\n"
    else:
        seed_msg = "设定格栅级联随机种子: 未指定 (完全随机机制)\n"

    m_folders = (total_count // n_step) + 1
    print(f" 🔥 [格栅公式锁死]: 共计衍生 {m_folders} 个浓度 subfolders (从删除 0 直到删除 {total_count})。")

    q_map = {}; current_kind = None
    for line in geo_inp_lines:
        cl = line.strip().upper()
        if cl.startswith("&KIND"): current_kind = cl.split()[1]
        elif cl.startswith("&END KIND"): current_kind = None
        elif current_kind and "BASIS_SET" in cl and "-Q" in cl:
            q_map[current_kind] = int(''.join(filter(str.isdigit, cl.split("-Q")[-1].split()[0])))

    scf_choice = "keep"
    if ot_is_on:
        print("\n [1] 保持母版高级 OT CG 配置  [2] 换装高速 OT DIIS  [3] 关闭OT回退对角化路线")
        scf_input = input(" -> 请选择批量自洽流策略 [默认1]: ").strip()
        if scf_input == '2': scf_choice = "ot_diis"
        elif scf_input == '3': scf_choice = "diis_diag"

    print("\n--------------------------------------------------\n[2/3] 🎯 请配置时间演化 AIMD 控制流参数:")
    steps = int(input("  -> STEPS         [默认 10000]: ").strip() or "10000")
    timestep = float(input("  -> TIMESTEP (fs) [默认 1.0]: ").strip() or "1.0")
    temp = float(input("  -> TEMPERATURE(K)[默认 300]: ").strip() or "300")
    ensemble = input("  -> ENSEMBLE      [默认 NVT]: ").strip().upper() or "NVT"
    
    print("\n--------------------------------------------------\n[🔧 存储落盘与自洽精细化微调配置大闸]")
    print_freq = input("  -> 轨迹/力学输出频率 [默认 10]: ").strip() or "10"
    restart_freq = input("  -> 断点重启生成频率 [默认 1000]: ").strip() or "1000"
    backup_copies = input("  -> 重启滚存帧保留数  [默认 2]: ").strip() or "2"
    csvr_timecon = input("  -> 控温常数 TIMECON [默认 50.0]: ").strip() or "50.0" if ensemble in ["NVT", "NPT"] else "50.0"
    baro_press = input("  -> 压力 PRESSURE [默认 1.0 bar]: ").strip() or "1.0" if ensemble == "NPT" else "1.0"
    baro_timecon = input("  -> 控压常数 TIMECON [默认 100.0]: ").strip() or "100.0" if ensemble == "NPT" else "100.0"
    eps_scf_val = input("  -> 电子步自洽门禁精度 [默认 1.0E-6]: ").strip() or "1.0E-6"
    print_forces = True if input("  -> 是否输出受力轨迹文件 (Forces Trajectory)? [y/n]: ").strip().lower() == 'y' else False

    os.makedirs(target_dir, exist_ok=True)
    txt_log_lines = [f"浓度阵列级联剔除主元素: {matched_elem}\n", f"该系宗本极原子基数: {total_count}\n", f"设定阶梯步长 (n): {n_step}\n", seed_msg, "========================================================\n"]
    
    elem_indices = [i for i, sym in enumerate(all_symbols) if sym.upper() == matched_elem.upper()]
    accumulated_deleted_indices = []

    for k in range(m_folders):
        num_to_delete = k * n_step
        folder_name = f"{num_to_delete:02d}"
        sub_dir = os.path.join(target_dir, folder_name)
        os.makedirs(sub_dir, exist_ok=True)
        
        current_step_needed = num_to_delete - len(accumulated_deleted_indices)
        if current_step_needed > 0:
            remaining_pool = [idx for idx in elem_indices if idx not in accumulated_deleted_indices]
            new_deletions = random.sample(remaining_pool, current_step_needed)
            accumulated_deleted_indices.extend(new_deletions)
            
        if len(accumulated_deleted_indices) > 0:
            ids_str = ", ".join(map(str, sorted([idx + 1 for idx in accumulated_deleted_indices])))
        else:
            ids_str = "无 (完美无缺陷全充态晶格)"
            
        keep_indices = [i for i in range(len(all_symbols)) if i not in accumulated_deleted_indices]
        folder_atoms = base_atoms[keep_indices]
        total_valence = sum(q_map.get(atom.symbol.upper(), 0) for atom in folder_atoms)
        
        if inherited_uks:
            folder_charge = 0
            folder_mult = 1 if total_valence % 2 == 0 else 2
        else:
            folder_charge, folder_mult = (0, 1) if total_valence % 2 == 0 else (1, 1)
                
        txt_log_lines.append(f"目录文件夹 [{folder_name}]: 剔除数目 = {len(accumulated_deleted_indices)} 个。累计被选定原子全局序号: {ids_str} | 自适应调整: CHARGE = {folder_charge}, MULTIPLICITY = {folder_mult}\n")
        print(f" -> 正在级联编译架设工作区目录 [{folder_name}]: 累计剔除 {len(accumulated_deleted_indices)} 个原子 | 联动对账: CHARGE = {folder_charge}, MULTIPLICITY = {folder_mult}")
        
        aimd_inp_content = rebuild_inp_for_aimd(geo_inp_lines, folder_atoms, steps, timestep, temp, ensemble, scf_choice, 
                                                folder_charge, folder_mult, inherited_uks, print_forces,
                                                print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val, baro_press, baro_timecon)
        
        with open(os.path.join(sub_dir, "aimd.inp"), 'w', encoding='utf-8') as f_out: f_out.writelines(aimd_inp_content)
        if os.path.exists("cp2k_slurm.sh"):
            with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh: slurm_lines = f_sh.readlines()
            with open(os.path.join(sub_dir, "cp2k_slurm.sh"), 'w', encoding='utf-8') as f_sh:
                f_sh.writelines([('INPUT_FILE="aimd.inp"\n' if l.strip().startswith("INPUT_FILE=") else ('OUTPUT_FILE="aimd.out"\n' if l.strip().startswith("OUTPUT_FILE=") else l)) for l in slurm_lines])

    with open(os.path.join(target_dir, "deleted_atoms.txt"), 'w', encoding='utf-8') as f_log: f_log.writelines(txt_log_lines)
    print("\n" + "="*70 + f"\n🎉 【AIMD2 浓度级联控制集群并轨成功】\n -> 增量批量工作区已锁定主轴路径 : {os.path.abspath(target_dir)}\n -> 完美级联删除对账单明细已安全导出归档 : {os.path.abspath(os.path.join(target_dir, 'deleted_atoms.txt'))}\n" + "="*70 + "\n")