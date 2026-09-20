import os
import sys
import random
import re
from common import ase_read, parse_last_frame
from aimd.utils import rebuild_inp_for_aimd

def run_aimd_grad_workflow(target_dir="gradient_md"):
    print("\n" + "=" * 68)
    print(f"    工作流 (aimd_grad): 梯度累计扣取原子 AIMD 全自动建档 -> [{target_dir}]")
    print("=" * 68)
    
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template):
        print("❌ 未找到 geo_opt.inp 模板文件，请确保处于结构优化后的工作目录！")
        sys.exit(1)
        
    base_atoms = parse_last_frame(".")
    if base_atoms is None:
        base_atoms = ase_read("POSCAR") if os.path.exists("POSCAR") else sys.exit(1)
    with open(geo_template, 'r', encoding='utf-8') as f:
        geo_inp_lines = f.readlines()
        
    # 解析继承的母版体系关键参数
    inherited_uks = False
    inherited_charge = 0
    inherited_multiplicity = 1
    ot_is_on = False
    for line in geo_inp_lines:
        clean_line = line.split('#')[0].split('!')[0].strip()
        cl = clean_line.upper()
        if cl.startswith("UKS") and ("TRUE" in cl or ".T." in cl):
            inherited_uks = True
        elif cl.startswith("CHARGE") and not cl.startswith("&CHARGE"):
            try: inherited_charge = int(cl.split()[-1])
            except ValueError: pass
        elif cl.startswith("MULTIPLICITY"):
            try: inherited_multiplicity = int(cl.split()[-1])
            except ValueError: pass
        elif cl.startswith("&OT") and "OFF" not in cl:
            ot_is_on = True

    all_symbols = base_atoms.get_chemical_symbols()
    element_counts = {sym.upper(): all_symbols.count(sym) for sym in set(all_symbols)}
    
    print("\n📊 当前基底体系化学元素统计清单:")
    for elem, count in element_counts.items():
        print(f"  -> 元素 【{elem:<2}】: 包含 {count:>3} 个原子")
    
    # 1. 目标原子及梯度数量设定
    target_elem = input("\n[1/5] 🎯 请输入期望梯度扣取的原子种类 (如 Li/Na): ").strip()
    matched_elem = next((e for e in element_counts if e.upper() == target_elem.upper()), None)
    if not matched_elem:
        print(f"❌ 体系中未找到指定元素: {target_elem}")
        sys.exit(1)
        
    total_count = element_counts[matched_elem]
    while True:
        try:
            step_del = int(input(f" -> 请输入每次扣取的原子梯度数量 (如 1 为每次扣 1 个, 2 为每次扣 2 个, 最大 {total_count}): ").strip() or "1")
            if 1 <= step_del <= total_count:
                break
            print(f"     [错误] 扣取梯度数量必须在 1 到 {total_count} 之间！")
        except ValueError:
            pass

    max_del_input = input(f" -> 请输入最大扣除原子上限 [默认扣完 {total_count} 个]: ").strip()
    max_del = int(max_del_input) if max_del_input else total_count
    max_del = min(max_del, total_count)

    # 2. 伪随机种子设定（保证同结构同种子顺序严格一致）
    seed_input = input(" -> 请输入随机种子 RANDOM_SEED (整数) [默认 42]: ").strip()
    seed_val = int(seed_input) if seed_input else 42
    random.seed(seed_val)
    print(f"    🔒 随机种子已锁定: SEED = {seed_val}")

    # 读取价电子基组映射 (用以自适应配平电荷与多重度)
    q_map = {}
    current_kind = None
    for line in geo_inp_lines:
        cl = line.strip().upper()
        if cl.startswith("&KIND"):
            current_kind = cl.split()[1]
        elif cl.startswith("&END KIND"):
            current_kind = None
        elif current_kind and "BASIS_SET" in cl and "-Q" in cl:
            q_map[current_kind] = int(''.join(filter(str.isdigit, cl.split("-Q")[-1].split()[0])))

    # 3. 自洽场求解算法选择
    scf_choice = "keep"
    if ot_is_on:
        print("\n[2/5] ⚡ 电子步 SCF 求解策略:")
        print("  [1] 保持母版 OT-CG (推荐，最为稳健)")
        print("  [2] 换装高速 OT-DIIS (绝缘体/宽带隙加速推荐)")
        print("  [3] 关闭 OT，退回传统对角化+Broyden混合 (金属/导体体系适用)")
        scf_input = input(" -> 请选择自洽流策略 [默认 1]: ").strip()
        if scf_input == '2': scf_choice = "ot_diis"
        elif scf_input == '3': scf_choice = "diis_diag"

    # 4. 动力学控制参数配置（支持总时长与步数换算、系综与控温选择）
    print("\n[3/5] ⏱️ 动力学时长、系综与热力学参数控制:")
    timestep = float(input("  -> 积分时间步长 TIMESTEP (fs) [默认 1.0]: ").strip() or "1.0")
    
    time_or_steps = input("  -> 是否通过总时长 (ps) 设定模拟长度? [y/n, 默认 n 直接指定步数]: ").strip().lower()
    if time_or_steps == 'y':
        total_time_ps = float(input("     -> 模拟总时长 (ps) [默认 10.0]: ").strip() or "10.0")
        steps = int((total_time_ps * 1000.0) / timestep)
        print(f"     => 自动换算总步数 STEPS = {steps}")
    else:
        steps = int(input("  -> 动力学总步数 STEPS [默认 10000]: ").strip() or "10000")
        
    temp = float(input("  -> 模拟温度 TEMPERATURE (K) [默认 300.0]: ").strip() or "300.0")
    ensemble = input("  -> 系综选择 (NVT / NPT / NVE) [默认 NVT]: ").strip().upper() or "NVT"
    
    csvr_timecon = "50.0"
    if ensemble in ["NVT", "NPT"]:
        csvr_timecon = input("  -> CSVR控温阻尼时间常数 TIMECON (fs) [默认 50.0]: ").strip() or "50.0"
    
    baro_press = "1.0"
    baro_timecon = "100.0"
    if ensemble == "NPT":
        baro_press = input("  -> NPT 控压 PRESSURE (bar) [默认 1.0]: ").strip() or "1.0"
        baro_timecon = input("  -> NPT 控压时间常数 TIMECON (fs) [默认 100.0]: ").strip() or "100.0"

    # 5. 收敛标准（eV 单位换算）与轨迹输出落盘
    print("\n[4/5] 🔬 收敛精度门禁与输出配置:")
    print("  -> SCF 收敛判定标准 (单位: eV)")
    print("     [默认推荐]: 常规 AIMD 平衡精度推荐 1.0E-5 eV (约 3.67E-7 Hartree)")
    eps_scf_ev_str = input("  -> 请输入 EPS_SCF 能量收敛门禁 (eV) [默认 1.0E-5]: ").strip() or "1.0E-5"
    try:
        eps_scf_ev = float(eps_scf_ev_str)
        # 1 Hartree ≈ 27.211386 eV，CP2K 原生参数使用 Hartree
        eps_scf_hartree = eps_scf_ev / 27.211386
        eps_scf_val = f"{eps_scf_hartree:.3E}"
        print(f"     => 自动换算至 CP2K 原生单位: {eps_scf_val} Hartree")
    except ValueError:
        eps_scf_val = "3.67E-7"

    print_freq = input("  -> 轨迹/晶胞落盘频率 (MD 步数) [默认 10]: ").strip() or "10"
    restart_freq = input("  -> 断点 RESTART 存档周期 [默认 1000]: ").strip() or "1000"
    backup_copies = input("  -> RESTART 备份份数 [默认 2]: ").strip() or "2"
    print_forces = True if input("  -> 是否输出受力轨迹 (*-frc-1.xyz)? [y/n, 默认 n]: ").strip().lower() == 'y' else False

    # 6. 【新增】所有 AIMD 参数输入完后，询问并配置 Slurm 计算时间
    print("\n[5/5] ⏳ HPC Slurm 调度计算时间控制:")
    default_walltime = "120:00:00"
    # 自动探测母版中的已有时间设置
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
            for line in f_sh:
                m = re.match(r'^\s*#SBATCH\s+(-t|--time=)\s*(\S+)', line)
                if m:
                    default_walltime = m.group(2)
                    break

    walltime_input = input(f"  -> 请输入 Slurm 作业最大运行时间限制 [默认 {default_walltime}]: ").strip()
    if not walltime_input:
        chosen_walltime = default_walltime
    else:
        # 支持纯数字（如输入 24 自动转为 24:00:00）
        if walltime_input.isdigit():
            chosen_walltime = f"{walltime_input}:00:00"
        else:
            chosen_walltime = walltime_input
    print(f"     => Slurm 计算墙钟时间已设定为: {chosen_walltime}")

    # 生成扣除序列（全生命周期保证同种子同顺序）
    elem_indices = [i for i, sym in enumerate(all_symbols) if sym.upper() == matched_elem.upper()]
    # 打乱原子池，作为统一抽取的顺序链
    shuffled_del_pool = random.sample(elem_indices, len(elem_indices))

    os.makedirs(target_dir, exist_ok=True)
    summary_log = [
        f"梯度扣取主元素: {matched_elem}\n",
        f"基底该元素总原子数: {total_count}\n",
        f"梯度每次扣除步长: {step_del}\n",
        f"伪随机种子 RANDOM_SEED: {seed_val}\n",
        f"SCF 收敛标准: {eps_scf_ev_str} eV ({eps_scf_val} Hartree)\n",
        f"Slurm 计算时限: {chosen_walltime}\n",
        "=" * 60 + "\n"
    ]

    # 构建梯度列表：0, step_del, 2*step_del, ...
    gradient_stages = list(range(0, max_del + 1, step_del))
    if gradient_stages[-1] != max_del and max_del == total_count:
        gradient_stages.append(max_del)

    print(f"\n🚀 开始级联部署梯度子任务 (共 {len(gradient_stages)} 个梯度文件夹)...")

    for grad_idx, num_del in enumerate(gradient_stages):
        folder_name = f"grad_{grad_idx:02d}_del{num_del:02d}"
        sub_dir = os.path.join(target_dir, folder_name)
        os.makedirs(sub_dir, exist_ok=True)

        # 核心：累计扣取（从同一随机序列切片取出前 num_del 个）
        accumulated_del_indices = shuffled_del_pool[:num_del]
        keep_indices = [i for i in range(len(all_symbols)) if i not in accumulated_del_indices]
        folder_atoms = base_atoms[keep_indices]

        # 价电子与自旋自适应调整
        total_valence = sum(q_map.get(atom.symbol.upper(), 0) for atom in folder_atoms)
        if inherited_uks:
            folder_charge = 0
            folder_mult = 1 if total_valence % 2 == 0 else 2
        else:
            folder_charge, folder_mult = (0, 1) if total_valence % 2 == 0 else (1, 1)

        del_id_str = ", ".join(map(str, sorted([i + 1 for i in accumulated_del_indices]))) if accumulated_del_indices else "无 (初始完整态)"
        summary_log.append(f"[{folder_name}] 累计扣除: {num_del} 个 | 剔除原子全局序号: {del_id_str} | CHARGE={folder_charge}, MULT={folder_mult}\n")
        print(f" -> 编译梯度子目录: {folder_name} (累计扣除 {num_del:2d} 个原子) | CHARGE: {folder_charge}, MULT: {folder_mult}")

        # 生成输入文件
        aimd_inp = rebuild_inp_for_aimd(
            orig_lines=geo_inp_lines,
            current_atoms=folder_atoms,
            steps=steps,
            timestep=timestep,
            temp=temp,
            ensemble=ensemble,
            scf_choice=scf_choice,
            final_charge=folder_charge,
            final_mult=folder_mult,
            inherited_uks=inherited_uks,
            print_forces=print_forces,
            print_freq=print_freq,
            restart_freq=restart_freq,
            backup_copies=backup_copies,
            csvr_timecon=csvr_timecon,
            eps_scf_val=eps_scf_val,
            baro_press=baro_press,
            baro_timecon=baro_timecon
        )

        with open(os.path.join(sub_dir, "aimd.inp"), 'w', encoding='utf-8') as f:
            f.writelines(aimd_inp)

        # 衍生 Slurm 脚本：重定向 aimd.inp / aimd.out，并覆写计算时间
        if os.path.exists("cp2k_slurm.sh"):
            with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
                slurm_lines = f_sh.readlines()
            
            new_slurm_lines = []
            time_modified = False
            for line in slurm_lines:
                # 1. 替换 -t 或 --time
                if re.match(r'^\s*#SBATCH\s+(-t|--time=)', line):
                    new_slurm_lines.append(f"#SBATCH -t {chosen_walltime}\n")
                    time_modified = True
                # 2. 替换输入文件
                elif line.strip().startswith("INPUT_FILE="):
                    new_slurm_lines.append('INPUT_FILE="aimd.inp"\n')
                # 3. 替换输出文件
                elif line.strip().startswith("OUTPUT_FILE="):
                    new_slurm_lines.append('OUTPUT_FILE="aimd.out"\n')
                else:
                    new_slurm_lines.append(line)
            
            # 若原始脚本中无时间行，在 #!/bin/bash 后自动补齐
            if not time_modified:
                new_slurm_lines.insert(1, f"#SBATCH -t {chosen_walltime}\n")

            with open(os.path.join(sub_dir, "cp2k_slurm.sh"), 'w', encoding='utf-8') as f_sh:
                f_sh.writelines(new_slurm_lines)

    # 导出扣取明细对账单
    with open(os.path.join(target_dir, "gradient_records.txt"), 'w', encoding='utf-8') as f_rec:
        f_rec.writelines(summary_log)

    print("\n" + "=" * 68)
    print("🎉 【aimd_grad 梯度扣取 AIMD 任务部署完成】")
    print(f"📁 梯度总目录路径 : {os.path.abspath(target_dir)}")
    print(f"📄 原子扣除审计对账单 : {os.path.abspath(os.path.join(target_dir, 'gradient_records.txt'))}")
    print(f"⏰ Slurm 最大运行时间 : {chosen_walltime}")
    print("📌 各子文件夹内计算时将生成: aimd-pos-1.xyz, aimd-1.cell 以及输出日志 aimd.out")
    print("=" * 68 + "\n")