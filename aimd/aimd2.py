import os
import sys
import random
import re
import subprocess
from common import ase_read, parse_last_frame, find_structure_file
from aimd.utils import rebuild_inp_for_aimd

def run_aimd2_workflow(target_dir="md"):
    print("\n==================================================")
    print(f"    工作流 7-2 (aimd2): 浓度矩阵格栅增量增量式批量 AIMD 建档开荒 -> [主目录: {target_dir}]    ")
    print("==================================================")
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template): sys.exit(1)
        
    base_atoms = parse_last_frame(".")
    if base_atoms is None:
        fallback = find_structure_file(("POSCAR.relaxed", "POSCAR"))
        if fallback is None:
            print("❌ 未检测到任何可用结构文件（轨迹 / POSCAR.relaxed / POSCAR）！")
            sys.exit(1)
        base_atoms = ase_read(fallback)
        print(f"  -> [结构兜底] 轨迹缺失，改用 {fallback}")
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
    csvr_timecon = input("  -> 控温常数 TIMECON [默认 50.0]: ").strip() or "50.0"
    baro_press = input("  -> 压力 PRESSURE [默认 1.0 bar]: ").strip() or "1.0"
    baro_timecon = input("  -> 控压常数 TIMECON [默认 100.0]: ").strip() or "100.0"
    eps_scf_val = input("  -> 电子步自洽门禁精度 [默认 1.0E-6]: ").strip() or "1.0E-6"
    print_forces = True if input("  -> 是否输出受力轨迹文件 (Forces Trajectory)? [y/n]: ").strip().lower() == 'y' else False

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
    if not walltime_input:
        chosen_walltime = default_walltime
    elif walltime_input.isdigit():
        chosen_walltime = f"{walltime_input}:00:00"
    else:
        chosen_walltime = walltime_input

    os.makedirs(target_dir, exist_ok=True)
    txt_log_lines = [f"浓度阵列级联剔除主元素: {matched_elem}\n", f"该系宗本极原子基数: {total_count}\n", f"设定阶梯步长 (n): {n_step}\n", seed_msg, f"设定 Slurm 墙钟时间: {chosen_walltime}\n", "========================================================\n"]
    
    elem_indices = [i for i, sym in enumerate(all_symbols) if sym.upper() == matched_elem.upper()]
    accumulated_deleted_indices = []
    generated_sub_dirs = []

    for k in range(m_folders):
        num_to_delete = k * n_step
        folder_name = f"{num_to_delete:02d}"
        sub_dir = os.path.join(target_dir, folder_name)
        os.makedirs(sub_dir, exist_ok=True)
        generated_sub_dirs.append(sub_dir)
        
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
                                                print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val, baro_press, baro_timecon,
                                                source=os.path.abspath(geo_template))
        
        with open(os.path.join(sub_dir, "aimd.inp"), 'w', encoding='utf-8') as f_out: f_out.writelines(aimd_inp_content)
        if os.path.exists("cp2k_slurm.sh"):
            with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh: slurm_lines = f_sh.readlines()
            new_lines = []
            time_modified = False
            for l in slurm_lines:
                if re.match(r'^\s*#SBATCH\s+(-t|--time=)', l):
                    new_lines.append(f"#SBATCH -t {chosen_walltime}\n")
                    time_modified = True
                elif l.strip().startswith("INPUT_FILE="):
                    new_lines.append('INPUT_FILE="aimd.inp"\n')
                elif l.strip().startswith("OUTPUT_FILE="):
                    new_lines.append('OUTPUT_FILE="aimd.out"\n')
                else:
                    new_lines.append(l)
            if not time_modified:
                new_lines.insert(1, f"#SBATCH -t {chosen_walltime}\n")
            with open(os.path.join(sub_dir, "cp2k_slurm.sh"), 'w', encoding='utf-8') as f_sh:
                f_sh.writelines(new_lines)

    with open(os.path.join(target_dir, "deleted_atoms.txt"), 'w', encoding='utf-8') as f_log: f_log.writelines(txt_log_lines)
    print("\n" + "="*70 + f"\n🎉 【AIMD2 浓度级联控制集群并轨成功】\n -> 增量批量工作区已锁定主轴路径 : {os.path.abspath(target_dir)}\n -> 完美级联删除对账单明细已安全导出归档 : {os.path.abspath(os.path.join(target_dir, 'deleted_atoms.txt'))}\n" + "="*70)

    # 无需询问，直接遍历全部子目录批量提交
    print(f"\n🚀 开始全自动批量提交 {len(generated_sub_dirs)} 个任务队列:")
    for s_dir in generated_sub_dirs:
        sh_path = os.path.join(s_dir, "cp2k_slurm.sh")
        folder_tag = os.path.basename(s_dir)
        if os.path.exists(sh_path):
            res = subprocess.run(["sbatch", "cp2k_slurm.sh"], cwd=s_dir, capture_output=True, text=True)
            if res.returncode == 0:
                print(f"  -> [{folder_tag}]: 提交成功 ({res.stdout.strip()})")
            else:
                print(f"  -> [{folder_tag}]: 提交失败 ({res.stderr.strip()})")
        else:
            print(f"  -> [{folder_tag}]: 未找到 cp2k_slurm.sh，已跳过")
    print("\n🎉 批量提交调度完成！可通过 `squeue -u $USER` 查看任务。")