import os
import sys
import glob
import re
import numpy as np
import subprocess
from common import ase_read, ase_write, find_mic, NEB, parse_cell_from_inp, parse_last_frame_with_explicit_cell

def load_structure_from_dir(folder, explicit_cell):
    """
    优先读取文件夹下的 CONTCAR 文件；若不存在，则回退解析 .xyz/.out 结构轨迹。
    """
    contcar_file = os.path.join(folder, "CONTCAR")
    if os.path.exists(contcar_file):
        try:
            atoms = ase_read(contcar_file, format="vasp")
            print(f"  [成功] 从 '{folder}' 目录找到并解析 CONTCAR 结构。")
            return atoms
        except Exception as e:
            print(f"  [警告] 读取 {contcar_file} 失败 ({e})，尝试寻找轨迹文件...")
    
    return parse_last_frame_with_explicit_cell(folder, explicit_cell)

def run_neb2_workflow(base_dir="neb"):
    if base_dir == "neb" and not os.path.exists(os.path.join(base_dir, 'IS')) and os.path.exists('IS'): 
        base_dir = "."
    print("\n==================================================")
    print(f"      工作流 3 (neb2): Multiwfn 自动生成 NEB 路径 -> [目标主目录: {base_dir if base_dir != '.' else os.path.basename(os.getcwd())}]   ")
    print("==================================================")
    is_dir, fs_dir, path_dir = os.path.join(base_dir, 'IS'), os.path.join(base_dir, 'FS'), os.path.join(base_dir, 'path')
    xyz_dir = os.path.join(path_dir, 'xyz')
    if not os.path.exists(is_dir) or not os.path.exists(fs_dir): 
        print(f"[错误] 未能找到 IS 或 FS 目录，请检查路径！")
        sys.exit(1)

    is_inp_path = glob.glob(os.path.join(is_dir, "*.inp"))[0]
    is_cell, fs_cell = parse_cell_from_inp(is_inp_path), parse_cell_from_inp(glob.glob(os.path.join(fs_dir, "*.inp"))[0])
    if is_cell is None or fs_cell is None: 
        sys.exit(1)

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
            if cl_in.startswith("&SCF") and not cl_in.startswith("&END"): 
                in_scf = True; scf_nesting = 1; scf_block.append(line_in); continue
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

    backup_copies = int(input("  -> 请输入最多保留的历史 RESTART 备份份数 BACKUP_COPIES [直接回车默认 1]: ").strip() or "1")

    print("\n[2/5] 🎯 请配置橡皮筋能带优化的收敛标准矩阵（CONVERGENCE_CONTROL）:")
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
    print(f"📊 [BAND 橡皮筋优化四项收敛矩阵已锁定]")
    print(f"  ├─ MAX_FORCE : {max_force:<10} (最大残余受力, Hartree/Bohr)")
    print(f"  ├─ RMS_FORCE : {rms_force:<10} (均方根残余受力, Hartree/Bohr)")
    print(f"  ├─ MAX_DR    : {max_dr:<10} (最大坐标位移, Bohr)")
    print(f"  └─ RMS_DR    : {rms_dr:<10} (均方根坐标位移, Bohr)")
    print("--------------------------------------------------")

    os.makedirs(path_dir, exist_ok=True)

    is_slurm_path, total_cores = os.path.join(is_dir, "cp2k_slurm.sh"), 64
    if os.path.exists(is_slurm_path):
        with open(is_slurm_path, 'r', encoding='utf-8') as sf: slurm_content = sf.read()
        match_cores = re.search(r'--ntasks-per-node=(\d+)', slurm_content)
        if match_cores: total_cores = int(match_cores.group(1))
        nproc_rep = max(1, int(total_cores // n_replicas))
        new_slurm_lines = [('INPUT_FILE="neb.inp"\n' if l.strip().startswith("INPUT_FILE=") else ('OUTPUT_FILE="neb.out"\n' if l.strip().startswith("OUTPUT_FILE=") else l)) for l in slurm_content.splitlines()]
        with open(os.path.join(path_dir, "cp2k_slurm.sh"), 'w', encoding='utf-8') as sf: sf.write("\n".join(new_slurm_lines) + "\n")
    else: 
        nproc_rep = 1

    print("\n🔍 正在抓取 IS 和 FS 初末态端点结构...")
    is_atoms = load_structure_from_dir(is_dir, is_cell)
    fs_atoms = load_structure_from_dir(fs_dir, fs_cell)
    
    if is_atoms is None or fs_atoms is None:
        print("[错误] 无法定位并读取 IS 或 FS 的端点结构文件！")
        sys.exit(1)

    cell, pbc = is_atoms.get_cell(), is_atoms.get_pbc()
    diff_mic, _ = find_mic(fs_atoms.get_positions() - is_atoms.get_positions(), cell, pbc)
    fs_atoms.set_positions(is_atoms.get_positions() + diff_mic)

    print(f"\n[3/5] 🏃 正在基于 【{interp_method.upper()}】 算法跨周期切割插值路径...")
    images = [is_atoms] + [is_atoms.copy() for _ in range(n_replicas - 2)] + [fs_atoms]
    neb = NEB(images, method='improvedtangent')
    try: 
        neb.interpolate(method=interp_method, mic=False)
    except Exception:
        images = [is_atoms] + [is_atoms.copy() for _ in range(n_replicas - 2)] + [fs_atoms]
        neb = NEB(images, method='improvedtangent')
        neb.interpolate(method='linear', mic=False)

    os.makedirs(xyz_dir, exist_ok=True)
    all_pos = np.array([img.get_positions() for img in images])
    dist = np.array([np.linalg.norm(find_mic(all_pos[-1][i] - all_pos[0][i], cell, True)[0]) for i in range(len(images[0]))])
    adaptive_threshold = max(1.8, np.max(dist) * 0.65)
    migrating_idx, framework_idx = np.where(dist >= adaptive_threshold)[0], np.where(dist < adaptive_threshold)[0]

    from ase import Atoms
    overlay_structure = Atoms(symbols=[is_atoms[i].symbol for i in framework_idx], positions=np.mean(all_pos[:, framework_idx, :], axis=0), cell=cell, pbc=pbc)
    for i in range(len(images)): 
        overlay_structure += Atoms(symbols=[is_atoms[k].symbol for k in migrating_idx], positions=all_pos[i, migrating_idx, :])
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
                final_neb_lines.extend([
                    "    &CONVERGENCE_CONTROL\n",
                    f"      MAX_DR       {max_dr}\n",
                    f"      RMS_DR       {rms_dr}\n",
                    f"      MAX_FORCE    {max_force}\n",
                    f"      RMS_FORCE    {rms_force}\n",
                    "    &END CONVERGENCE_CONTROL\n\n",
                    "    &CONVERGENCE_INFO ON\n",
                    "      &EACH\n",
                    "        BAND 1\n",
                    "      &END EACH\n",
                    "    &END CONVERGENCE_INFO\n\n",
                    "    &REPLICA\n      COORD_FILE_NAME xyz/reactant.xyz\n    &END REPLICA\n"
                ])
                for r_idx in range(1, n_replicas - 1): final_neb_lines.append(f"    &REPLICA\n      COORD_FILE_NAME xyz/replica_{r_idx:02d}.xyz\n    &END REPLICA\n")
                final_neb_lines.extend([
                    "    &REPLICA\n      COORD_FILE_NAME xyz/product.xyz\n    &END REPLICA\n",
                    line,
                    "  &PRINT\n",
                    "    &RESTART_HISTORY OFF\n",
                    "    &END RESTART_HISTORY\n",
                    "    &RESTART\n",
                    f"      BACKUP_COPIES {backup_copies}\n",
                    "      &EACH\n",
                    "        BAND 1\n",
                    "      &END EACH\n",
                    "    &END RESTART\n",
                    "  &END PRINT\n"
                ])
                idx += 1; continue
            final_neb_lines.append(line); idx += 1
        with open(abs_path_neb_inp, 'w', encoding='utf-8') as f: f.writelines(final_neb_lines)
    print("\n" + "="*50 + f"\n🎉 [NEB2 完全体] 路径文件构建成功！\n -> 控制流路径 : {abs_path_neb_inp}\n" + "="*50)