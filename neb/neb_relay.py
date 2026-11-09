import os
import sys
import glob
import re
import shutil
from common import ase_read, ase_write, parse_cell_from_inp, stage_relative_data_files

def run_neb_relay_workflow(frame_idx="-1"):
    try: 
        idx_to_read = int(frame_idx)
    except ValueError: 
        idx_to_read = -1
        
    print("\n======================================================================================")
    print(f"   NEB-relay 接力重启: 提取第 {idx_to_read if idx_to_read != -1 else '最后'} 帧能带结构并初始化接力重启路径...")
    print("======================================================================================")
    
    xyz_candidates = list(dict.fromkeys(glob.glob("*-pos-Replica_nr_*-1.xyz") + glob.glob("*-pos-Replica_nr_*.xyz")))
    if not xyz_candidates:
        print("[错误] 未找到任何包含 'Replica_nr' 的位置轨迹文件！")
        sys.exit(1)
        
    file_map = {int(re.search(r'Replica_nr_(\d+)', f).group(1)): f for f in xyz_candidates if re.search(r'Replica_nr_(\d+)', f)}
    sorted_indices = sorted(file_map.keys())
    
    new_path_dir = f"path_step_{idx_to_read}" if idx_to_read != -1 else "path_step_last"
    os.makedirs(os.path.join(new_path_dir, "xyz"), exist_ok=True)
    
    inp_path = "neb.inp" if os.path.exists("neb.inp") else (glob.glob("*.inp")[0] if glob.glob("*.inp") else None)
    if not inp_path:
        print("[错误] 未找到母版 neb.inp 控制流文件！")
        sys.exit(1)
        
    cell_vectors = parse_cell_from_inp(inp_path)
    if cell_vectors is None:
        print("[错误] 无法从输入文件提取晶胞矢量！")
        sys.exit(1)

    for idx_enum, idx in enumerate(sorted_indices):
        try:
            atoms = ase_read(file_map[idx], index=idx_to_read)
            atoms.set_cell(cell_vectors)
            atoms.set_pbc(True)
            fname = "reactant.xyz" if idx_enum == 0 else ("product.xyz" if idx_enum == len(sorted_indices)-1 else f"replica_{idx_enum:02d}.xyz")
            ase_write(os.path.join(new_path_dir, "xyz", fname), atoms, format="xyz")
            if idx_enum == 0:
                ase_write(os.path.join(new_path_dir, "POSCAR"), atoms, format="vasp", direct=True)
        except Exception as e:
            print(f"[错误] 读取/导出镜像 {file_map[idx]} 异常: {e}")
            sys.exit(1)
            
    opt_choice = input("  -> 请选择重启 NEB 橡皮筋路径优化算法控制策略: [1] MD 阻尼退火  [2] DIIS 极限门禁\n     请输入选项序号 (1/2, 默认1): ").strip()
    opt_type = 'diis' if opt_choice == '2' else 'md'
    max_steps_val = int(input("  -> 请输入最大优化步数 [直接回车默认 300]: ").strip() or 300)
    backup_copies = int(input("  -> 请输入最多保留的历史 RESTART 备份份数 BACKUP_COPIES [直接回车默认 1]: ").strip() or "1")

    with open(inp_path, 'r', encoding='utf-8') as f: 
        neb_lines = f.readlines()
        
    final_neb_lines = []
    in_optimize_band = False
    in_replica = False
    idx = 0
    
    while idx < len(neb_lines):
        line = neb_lines[idx]
        cleaned = line.strip().upper()
        
        # 清除既往多余的 RESTART PRINT / CONVERGENCE_INFO / REPLICA 定义
        if cleaned.startswith("&CONVERGENCE_INFO"):
            while idx < len(neb_lines) and not neb_lines[idx].strip().upper().startswith("&END CONVERGENCE_INFO"): 
                idx += 1
            idx += 1; continue
            
        if cleaned.startswith("&REPLICA"):
            in_replica = True
            idx += 1; continue
        if in_replica:
            if cleaned.startswith("&END") or cleaned.startswith("&END REPLICA"):
                in_replica = False
            idx += 1; continue

        if cleaned.startswith("&OPTIMIZE_BAND"):
            in_optimize_band = True
            if opt_type == 'md':
                final_neb_lines.extend([
                    "    &OPTIMIZE_BAND\n",
                    "      OPT_TYPE MD\n",
                    "      OPTIMIZE_END_POINTS F\n",
                    "      &MD\n",
                    "        TIMESTEP [fs] 0.5\n",
                    "        &VEL_CONTROL\n",
                    "          ANNEALING 0.95\n",
                    "        &END VEL_CONTROL\n",
                    "      &END MD\n",
                    "      &DIIS\n",
                    f"        MAX_STEPS {max_steps_val}\n",
                    "      &END DIIS\n",
                    "    &END OPTIMIZE_BAND\n"
                ])
            else:
                final_neb_lines.extend([
                    "    &OPTIMIZE_BAND\n",
                    "      OPT_TYPE DIIS\n",
                    "      OPTIMIZE_END_POINTS F\n",
                    "      &DIIS\n",
                    f"        MAX_STEPS {max_steps_val}\n",
                    "        MAX_STEPSIZE 0.05\n",
                    "        N_DIIS 3\n",
                    "        NO_LS T\n",
                    "        MAX_SD_STEPS 5\n",
                    "      &END DIIS\n",
                    "    &END OPTIMIZE_BAND\n"
                ])
            idx += 1; continue
            
        if in_optimize_band:
            if cleaned.startswith("&END OPTIMIZE_BAND"): 
                in_optimize_band = False
            idx += 1; continue
            
        if cleaned.startswith("&PROGRAM_RUN_INFO"):
            final_neb_lines.extend([
                "    &PROGRAM_RUN_INFO\n",
                "      INITIAL_CONFIGURATION_INFO F\n",
                "    &END PROGRAM_RUN_INFO\n"
            ])
            while idx < len(neb_lines) and not neb_lines[idx].strip().upper().startswith("&END PROGRAM_RUN_INFO"): 
                idx += 1
            idx += 1; continue
            
        if cleaned.startswith("&END BAND"):
            # 注入标准化 REPLICA 链
            final_neb_lines.append("    &REPLICA\n      COORD_FILE_NAME xyz/reactant.xyz\n    &END REPLICA\n")
            for r_idx in range(1, len(sorted_indices) - 1):
                final_neb_lines.append(f"    &REPLICA\n      COORD_FILE_NAME xyz/replica_{r_idx:02d}.xyz\n    &END REPLICA\n")
            final_neb_lines.append("    &REPLICA\n      COORD_FILE_NAME xyz/product.xyz\n    &END REPLICA\n")
            
            final_neb_lines.extend([
                "    &CONVERGENCE_INFO ON\n",
                "      &EACH\n",
                "        BAND 1\n",
                "      &END EACH\n",
                "    &END CONVERGENCE_INFO\n",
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
            
        final_neb_lines.append(line)
        idx += 1
        
    with open(os.path.join(new_path_dir, "neb.inp"), 'w', encoding='utf-8') as f: 
        f.writelines(final_neb_lines)
    stage_relative_data_files(os.getcwd(), new_path_dir, os.path.join(new_path_dir, "neb.inp"))
        
    if os.path.exists("cp2k_slurm.sh"): 
        shutil.copy("cp2k_slurm.sh", os.path.join(new_path_dir, "cp2k_slurm.sh"))
        
    print("\n" + "="*50 + f"\n🎉 [NEB-relay 重启路径组装成功]\n -> 新工作区路径 : {os.path.abspath(new_path_dir)}\n" + "="*50)