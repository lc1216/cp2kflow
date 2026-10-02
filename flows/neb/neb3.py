import os
import sys
import glob
import re

from core import cp2kinp
from core import slurmgen
from ..common import ase_read, ase_write, parse_cell_from_inp

def run_neb3_workflow(frame_idx="-1", profile="cpu"):
    try: 
        idx_to_read = int(frame_idx)
    except ValueError: 
        idx_to_read = -1
        
    print("\n======================================================================================")
    print(f"   工作流 5 (neb3): 提取第 {idx_to_read if idx_to_read != -1 else '最后'} 帧能带结构并初始化接力重启路径...")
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

    # 🧩 结构化改写（Phase 5）：段级增删，取代逐行状态机
    try:
        doc = cp2kinp.parse(neb_lines)
    except cp2kinp.InpParseError as exc:
        print(f"[错误] 母版 {os.path.basename(inp_path)} 结构不合法: {exc}")
        sys.exit(1)

    motion = doc.find("MOTION")
    band = doc.find("MOTION/BAND")
    if motion is None or band is None:
        print(f"[错误] 母版 {os.path.basename(inp_path)} 缺少 &MOTION/&BAND 段，无法组装接力控制流。")
        sys.exit(1)

    # 1) &OPTIMIZE_BAND：按策略重建
    optimize = band.ensure("OPTIMIZE_BAND")
    optimize.replace_body([f"      OPT_TYPE {opt_type.upper()}\n",
                           "      OPTIMIZE_END_POINTS F\n"])
    if opt_type == 'md':
        md_block = optimize.append_section("MD", lines=["        TIMESTEP [fs] 0.5\n"])
        md_block.append_section("VEL_CONTROL", lines=["          ANNEALING 0.95\n"])
        optimize.append_section("DIIS", lines=[f"        MAX_STEPS {max_steps_val}\n"])
    else:
        optimize.append_section("DIIS", lines=[
            f"        MAX_STEPS {max_steps_val}\n",
            "        MAX_STEPSIZE 0.05\n",
            "        N_DIIS 3\n",
            "        NO_LS T\n",
            "        MAX_SD_STEPS 5\n",
        ])

    # 2) &PROGRAM_RUN_INFO：关掉初始构型信息刷屏
    doc.drop_sections("PROGRAM_RUN_INFO")
    band.append_section("PROGRAM_RUN_INFO", lines=["      INITIAL_CONFIGURATION_INFO F\n"])

    # 3) 镜像链：清掉旧链后按本次提取的镜像数重建
    doc.drop_sections("REPLICA", path="MOTION/BAND")
    band.append_section("REPLICA", lines=["      COORD_FILE_NAME xyz/reactant.xyz\n"])
    for r_idx in range(1, len(sorted_indices) - 1):
        band.append_section("REPLICA", lines=[
            f"      COORD_FILE_NAME xyz/replica_{r_idx:02d}.xyz\n"])
    band.append_section("REPLICA", lines=["      COORD_FILE_NAME xyz/product.xyz\n"])

    # 4) 收敛信息（开关是段行上的 lone keyword）
    doc.drop_sections("CONVERGENCE_INFO")
    cinfo = band.append_section("CONVERGENCE_INFO", args="ON")
    cinfo.append_section("EACH", lines=["        BAND 1\n"])

    # 5) &MOTION/&PRINT：重启存档控制
    doc.drop_sections("PRINT")
    printer = motion.append_section("PRINT")
    printer.append_section("RESTART", lines=[f"      BACKUP_COPIES {backup_copies}\n"]).append_section(
        "EACH", lines=["        BAND 1\n"])
    printer.append_section("RESTART_HISTORY", args="OFF")

    with open(os.path.join(new_path_dir, "neb.inp"), 'w', encoding='utf-8') as f: 
        f.writelines(doc.dump().splitlines(keepends=True))

    # 提交脚本：有母版就改写，没有就用内置 profile 现场生成
    slurmgen.ensure_script(new_path_dir, input_file="neb.inp", output_file="neb.out",
                           job_name="cp2k_neb3", profile=profile, source_dir=".")

    print("\n" + "="*50 + f"\n🎉 [NEB3 重启路径组装成功]\n -> 新工作区路径 : {os.path.abspath(new_path_dir)}\n" + "="*50)