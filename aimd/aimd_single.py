import os
import sys
import random
import re
import subprocess
from common import (ase_read, ase_write, parse_last_frame, find_structure_file,
                    load_inherited_config, compute_charge_multiplicity, print_charge_spin_report,
                    write_job_params)
from aimd.utils import rebuild_inp_for_aimd

def run_aimd_single_workflow(target_dir="md", spin=None, charge=None, mult=None):
    print("\n==================================================")
    print(f"    工作流 (aimd_single): 单点特异性高级 AIMD 反应区构建 -> [主目录: {target_dir}]    ")
    print("==================================================")
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template): sys.exit(1)
        
    optimized_atoms = parse_last_frame(".")
    if optimized_atoms is None:
        fallback = find_structure_file(("POSCAR.relaxed", "POSCAR"))
        if fallback is None:
            print("[错误] 未检测到任何可用结构文件（轨迹 / POSCAR.relaxed / POSCAR）！")
            sys.exit(1)
        optimized_atoms = ase_read(fallback)
        print(f"  -> [结构兜底] 轨迹缺失，改用 {fallback}")
    with open(geo_template, 'r', encoding='utf-8') as f: geo_inp_lines = f.readlines()
        
    cfg = load_inherited_config(geo_inp_lines)
    ot_is_on = any(
        l.split('#')[0].split('!')[0].strip().upper().startswith("&OT") and "OFF" not in l.upper()
        for l in geo_inp_lines
    )

    all_symbols = optimized_atoms.get_chemical_symbols()
    element_counts = {sym.upper(): all_symbols.count(sym) for sym in set(all_symbols)}
    
    print(" 📊 当前平衡态晶胞化学元素总清单:")
    for elem, count in element_counts.items(): print(f"  -> 元素 【{elem:<2}】: 共包含 {count:>3} 个原子")
    
    del_choice = input("是否执行原子剔除操作以构建离子脱嵌态/缺陷状态? [y/n, 默认n]: ").strip().lower()
    deleted_indices = []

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
            idx_str = input(f" -> 请输入指定【{matched_elem}】的局部相对编号 (1 - {total_count}, 如 1,2,7): ").strip()
            local_indices = [int(x) - 1 for x in idx_str.split(",") if x.strip()]
            deleted_indices = [elem_indices[li] for li in local_indices if 0 <= li < len(elem_indices)]
            print(f" 🎉 精准锁定并映射全局原子序号: {', '.join(map(str, sorted([idx + 1 for idx in deleted_indices])))}")
            
        keep_indices = [i for i in range(len(all_symbols)) if i not in deleted_indices]
        optimized_atoms = optimized_atoms[keep_indices]

    # ⚛️ 统一裁决：删原子后按剩余过渡金属磁矩重算，而不是只看奇偶
    decision = compute_charge_multiplicity(
        optimized_atoms, cfg.kinds,
        parent_charge=cfg.charge, parent_mult=cfg.multiplicity, parent_uks=cfg.uks,
        charge_override=charge, mult_override=mult, spin_override=spin,
        label="aimd_single " + ("缺陷态" if deleted_indices else "完整态"),
    )
    print_charge_spin_report(decision, title="电子/自旋对账单（aimd_single）")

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

    aimd_inp_content = rebuild_inp_for_aimd(geo_inp_lines, optimized_atoms, steps, timestep, temp, ensemble, scf_choice, 
                                            decision.charge, decision.multiplicity, decision.uks, print_forces,
                                            print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val, baro_press, baro_timecon,
                                            source=os.path.abspath(geo_template))
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "aimd.inp"), 'w', encoding='utf-8') as f: f.writelines(aimd_inp_content)
    write_job_params(os.path.join(target_dir, "aimd.job.json"), {
        "workflow": "aimd_single",
        "source_template": os.path.abspath(geo_template),
        "deleted_atoms": sorted(i + 1 for i in deleted_indices),
        "n_atoms": len(optimized_atoms),
        "md": {"steps": steps, "timestep_fs": timestep, "temperature_K": temp, "ensemble": ensemble,
               "scf_choice": scf_choice, "print_forces": print_forces},
        "charge_spin": decision.as_dict(),
    })
    
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f: lines = f.readlines()
        new_lines = []
        time_modified = False
        for l in lines:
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
            
        slurm_target = os.path.join(target_dir, "cp2k_slurm.sh")
        with open(slurm_target, 'w', encoding='utf-8') as f: f.writelines(new_lines)

    print(f"\n✅ AIMD1 工作区建档完毕: {os.path.abspath(target_dir)}")

    # 无需询问，直接自动递交
    slurm_file = os.path.join(target_dir, "cp2k_slurm.sh")
    if os.path.exists(slurm_file):
        res = subprocess.run(["sbatch", "cp2k_slurm.sh"], cwd=target_dir, capture_output=True, text=True)
        if res.returncode == 0:
            print(f"🚀 [自动提交成功] -> {res.stdout.strip()}")
        else:
            print(f"❌ [自动提交失败] -> {res.stderr.strip()}")
    else:
        print("⚠️ 未检测到 cp2k_slurm.sh 脚本，已跳过作业提交。")