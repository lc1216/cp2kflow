import os
import sys
import random
import re
import subprocess
from common import ase_read, ase_write, parse_last_frame, ev_to_hartree, stage_relative_data_files, parse_eps_scf
from manifest import write_manifest
from aimd.utils import rebuild_inp_for_aimd, replace_cell_block

def run_aimd_single_workflow(target_dir=None, force=False, auto_submit=True):
    print("\n==================================================")
    print(f"    工作流 (aimd_single): 单点特异性高级 AIMD 反应区构建 -> [主目录: {target_dir if target_dir else '自动 (aimd_<温度>)'}]    ")
    print("==================================================")

    # 母版输入：优先 geo_opt.inp，缺失时回退 cell_opt.inp（二者电子步/基组结构一致）
    geo_template = None
    for candidate in ("geo_opt.inp", "cell_opt.inp"):
        if os.path.exists(candidate):
            geo_template = candidate
            break
    if geo_template is None:
        print("[错误] 未找到 AIMD 母版输入（geo_opt.inp 或 cell_opt.inp）！")
        print("       请先运行 `python cp2kflow.py geo` 生成 geo_opt.inp，或确认当前目录已完成结构优化。")
        sys.exit(1)
    if geo_template != "geo_opt.inp":
        print(f"  ⚠️  [母版回退]: 未找到 geo_opt.inp，临时改用 {geo_template} 作为电子步/基组模板（建议先跑 geo 做固定单胞弛豫）。")

    # 结构来源：交互选择 CONTCAR / POSCAR / 轨迹末帧
    structure_options = []
    if os.path.isfile("CONTCAR"):
        structure_options.append(("CONTCAR", "CONTCAR 文件"))
    if os.path.isfile("POSCAR"):
        structure_options.append(("POSCAR", "POSCAR 文件"))
    trajectory_atoms = parse_last_frame(".")
    if trajectory_atoms is not None:
        structure_options.append(("TRAJECTORY", "轨迹最后一帧"))

    if not structure_options:
        print("[错误] 未找到任何可用结构文件（CONTCAR、POSCAR 或 *.cell + *.xyz 轨迹）！")
        sys.exit(1)

    print("\n[结构来源选择]")
    for i, (key, label) in enumerate(structure_options, 1):
        print(f"  [{i}] {label}")

    default_idx = "1"
    if not os.path.isfile("CONTCAR") and os.path.isfile("POSCAR"):
        default_idx = str(next(i for i, x in enumerate(structure_options, 1) if x[0] == "POSCAR"))

    choice = input(f"  -> 请选择结构来源 [默认 {default_idx}]: ").strip() or default_idx
    try:
        selected_key, selected_label = structure_options[int(choice) - 1]
    except (ValueError, IndexError):
        print(f"[错误] 无效选择: {choice}")
        sys.exit(1)

    if selected_key == "TRAJECTORY":
        optimized_atoms = trajectory_atoms
    else:
        optimized_atoms = ase_read(selected_key)
    print(f"  ➔ [结构来源]: {selected_label}")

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
            idx_str = input(f" -> 请输入指定【{matched_elem}】的局部相对编号 (1 - {total_count}, 如 1,2,7): ").strip()
            local_indices = [int(x) - 1 for x in idx_str.split(",") if x.strip()]
            deleted_indices = [elem_indices[li] for li in local_indices if 0 <= li < len(elem_indices)]
            print(f" 🎉 精准锁定并映射全局原子序号: {', '.join(map(str, sorted([idx + 1 for idx in deleted_indices])))}")
            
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

    # 未显式给文件夹名时，目录名自动取 aimd_<温度>（如 aimd_300、aimd_350）
    if target_dir is None:
        target_dir = f"aimd_{temp:g}"
        print(f"  ➔ [目录命名]: 未指定文件夹，自动使用 aimd_<温度> -> {target_dir}")
    
    print_freq = input("  -> 轨迹/力学输出频率 [默认 10]: ").strip() or "10"
    restart_freq = input("  -> 断点重启生成频率 [默认 1000]: ").strip() or "1000"
    backup_copies = input("  -> 重启滚存帧保留数  [默认 2]: ").strip() or "2"
    csvr_timecon = input("  -> 控温常数 TIMECON [默认 50.0]: ").strip() or "50.0"
    baro_press = input("  -> 压力 PRESSURE [默认 1.0 bar]: ").strip() or "1.0"
    baro_timecon = input("  -> 控压常数 TIMECON [默认 100.0]: ").strip() or "100.0"
    print("\n  [收敛门禁] 按你的习惯用 eV 输入，写入 .inp 时自动换算成 Ha：")
    print("     - EPS_SCF：电子步总能量收敛，同时写入 &SCF 与 &OUTER_SCF 两层")
    print("     - EPS_DEFAULT（积分精度）与 CUTOFF / REL_CUTOFF（截断能）不是能量收敛量，继续继承母版")
    eps_scf_raw = input("  -> 请输入 EPS_SCF [默认 1.0E-5 eV；也可写 1.0E-6Ha]: ").strip() or "1.0E-5"
    try:
        eps_scf_hartree, eps_scf_unit = parse_eps_scf(eps_scf_raw)
        eps_scf_val = f"{eps_scf_hartree:.3E}"
        if eps_scf_unit == "Ha":
            print(f"     ➔ [单位对账]: {eps_scf_raw} 已是 Hartree，不转换 -> {eps_scf_val} Ha")
        else:
            print(f"     ➔ [单位换算]: {eps_scf_raw} ──> {eps_scf_val} Ha（内外层 SCF 同时生效）")
    except ValueError:
        eps_scf_hartree, eps_scf_unit = parse_eps_scf("1.0E-5")
        eps_scf_val = f"{eps_scf_hartree:.3E}"
        print(f"     ⚠️  输入格式有误，自动退化至默认值 1.0E-5 eV (={eps_scf_val} Ha)")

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
                                            final_charge, final_mult, inherited_uks, print_forces,
                                            print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val, baro_press, baro_timecon)
    # 用所选结构（CONTCAR/POSCAR/轨迹）的晶胞替换母版 &CELL
    aimd_inp_content = replace_cell_block(aimd_inp_content, optimized_atoms.cell)
    if os.path.exists(target_dir):
        if not force:
            print(f"[错误] 目标目录已存在: {target_dir}")
            print("       为避免覆盖已有 AIMD 数据，请使用新的目录名，或显式加 --force。")
            sys.exit(1)
        print(f"  ⚠️  [强制覆盖]: {target_dir} 中的 aimd.inp 将被覆盖。")
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "aimd.inp"), 'w', encoding='utf-8') as f: f.writelines(aimd_inp_content)
    write_manifest(
        target_dir,
        workflow="aimd_single",
        input="aimd.inp",
        total_steps=int(steps),
        timestep_fs=float(timestep),
        temperature_K=float(temp),
        ensemble=ensemble,
        status="created",
    )
    stage_relative_data_files(os.getcwd(), target_dir, os.path.join(target_dir, "aimd.inp"))
    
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

    # 提交开关由 CLI 的 --no-submit 控制
    slurm_file = os.path.join(target_dir, "cp2k_slurm.sh")
    if auto_submit and os.path.exists(slurm_file):
        res = subprocess.run(["sbatch", "cp2k_slurm.sh"], cwd=target_dir, capture_output=True, text=True)
        if res.returncode == 0:
            print(f"🚀 [自动提交成功] -> {res.stdout.strip()}")
        else:
            print(f"❌ [自动提交失败] -> {res.stderr.strip()}")
    elif not auto_submit and os.path.exists(slurm_file):
        print("已跳过自动提交（--no-submit）。请检查后手动执行：")
        print(f"  cd {os.path.abspath(target_dir)} && sbatch cp2k_slurm.sh")
    else:
        print("⚠️ 未检测到 cp2k_slurm.sh 脚本，已跳过作业提交。")
        print("   可先运行 `python cp2kflow.py slurm` 生成提交脚本，再进入该目录执行 `sbatch cp2k_slurm.sh`。")
