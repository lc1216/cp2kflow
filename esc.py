import os
import sys
import shutil
import subprocess
import re
import glob
from basis_sets import DATA_DIR
from common import stage_relative_data_files

def run_pdos_workflow():
    print("\n==================================================")
    print("  🚀 工作流: 基于优化超胞的纯 Gamma 点 GW-DOS 架构  ")
    print("==================================================")
    
    cwd = os.getcwd()
    source_structure = None
    if os.path.exists(os.path.join(cwd, "CONTCAR")):
        source_structure = os.path.join(cwd, "CONTCAR")
        print("  ➔ [母版对账]: 成功锁定弛豫松弛态全量结构文件 CONTCAR")
    elif os.path.exists(os.path.join(cwd, "POSCAR")):
        source_structure = os.path.join(cwd, "POSCAR")
        print("  ⚠️  [母版对账]: 缺失 CONTCAR，自动退化拉取初始结构 POSCAR")
    else:
        print("[错误] 当前工作流启动失败！目录下未检测到必备的 CONTCAR 或 POSCAR 结构底相！")
        sys.exit(1)
        
    dos_dir = os.path.join(cwd, "dos")
    if not os.path.exists(dos_dir):
        os.makedirs(dos_dir)
        print(f"  ➔ [空间拓荒]: 成功创建独立的电子结构工作夹: {dos_dir}")
        
    target_poscar = os.path.join(dos_dir, "POSCAR")
    shutil.copy(source_structure, target_poscar)
    
    slurm_src = os.path.join(cwd, "cp2k_slurm.sh")
    if os.path.exists(slurm_src):
        slurm_dst = os.path.join(dos_dir, "cp2k_slurm.sh")
        shutil.copy(slurm_src, slurm_dst)
        print("  ➔ [脚本同步]: 成功复制 cp2k_slurm.sh 至 dos 文件夹")
        
        with open(slurm_dst, 'r', encoding='utf-8') as sf:
            s_content = sf.read()
            
        # 🌟 核心优化点：联动修改有效声明行，并追加对 SBATCH 作业名称的强行覆盖
        s_content = re.sub(r'^\s*INPUT_FILE\s*=\s*["\'].*?["\']', 'INPUT_FILE="dos.inp"', s_content, flags=re.M)
        s_content = re.sub(r'^\s*OUTPUT_FILE\s*=\s*["\'].*?["\']', 'OUTPUT_FILE="dos.out"', s_content, flags=re.M)
        s_content = re.sub(r'^\s*#SBATCH\s+(-J|--job-name=)\s*\S+', '#SBATCH -J cp2k_dos', s_content, flags=re.M)
        
        with open(slurm_dst, 'w', encoding='utf-8') as sf:
            sf.write(s_content)
        print("  🎉 [脚本对账成功]: 已将 cp2k_slurm.sh 的有效变量修正为 dos.inp / dos.out，作业名已重塑为 cp2k_dos")
    else:
        print("  ⚠️  [脚本同步提示]: 未在当前目录下发现 cp2k_slurm.sh，跳过同步修改流程")

    # 1. 初始化高精度自适应继承账本
    basis_set_files = []
    potential_file = os.path.join(DATA_DIR, "POTENTIAL_UZH")
    charge_val = "0"
    mult_val = "1"
    uks_val = " .FALSE."
    cutoff_val = "500"
    rel_cutoff_val = "60"
    eps_scf_val = "1.0E-6"
    eps_default_val = "1.0E-11"
    kind_blocks = {}

    # 2. 挂载母版，精准提取纯净的物理特征数值（自动剥离尾部注释）
    parent_inp = None
    for f in glob.glob(os.path.join(cwd, "*.inp")):
        if "cell_opt" in f.lower() or "geo_opt" in f.lower():
            parent_inp = f
            break
    if not parent_inp:
        inps = [f for f in glob.glob(os.path.join(cwd, "*.inp")) if "dos.inp" not in f]
        if inps: parent_inp = inps[0]

    if parent_inp:
        print(f"  ➔ [参数继承]: 成功挂载上一级主控制流母版 {os.path.basename(parent_inp)}")
        with open(parent_inp, 'r', encoding='utf-8') as f:
            lines = f.readlines()
            
        in_kind = False
        cur_kind_name = None
        
        for line in lines:
            clean_line = line.split('#')[0].split('!')[0].strip()
            cl = clean_line.upper()
            
            if cl.startswith("BASIS_SET_FILE_NAME"):
                basis_set_files.append(clean_line.split(None, 1)[1].strip())
            elif cl.startswith("POTENTIAL_FILE_NAME"):
                potential_file = clean_line.split(None, 1)[1].strip()
            elif cl.startswith("CHARGE"):
                charge_val = cl.split()[-1]
            elif cl.startswith("MULTIPLICITY"):
                mult_val = cl.split()[-1]
            elif cl.startswith("UKS"):
                uks_val = clean_line.split(None, 1)[1].strip()
            elif cl.startswith("CUTOFF"):
                cutoff_val = cl.split()[-1]
            elif cl.startswith("REL_CUTOFF"):
                rel_cutoff_val = cl.split()[-1]
            elif cl.startswith("EPS_SCF"):
                eps_scf_val = cl.split()[-1]
            elif cl.startswith("EPS_DEFAULT"):
                eps_default_val = cl.split()[-1]
                
            if cl.startswith("&KIND"):
                in_kind = True
                parts = cl.split()
                cur_kind_name = parts[1] if len(parts) > 1 else "UNKNOWN"
                kind_blocks[cur_kind_name] = []
                continue
            if in_kind:
                if cl.startswith("&END KIND"):
                    in_kind = False
                    cur_kind_name = None
                    continue
                if cur_kind_name:
                    kind_blocks[cur_kind_name].append(clean_line)
        print("  🎉 [参数对账成功]: 母版物理参量及 KIND 磁性矩阵已成功解耦。")
    else:
        print("  ⚠️  [参数对账警报]: 未发现变胞母版，将启用系统标准安全默认值。")

    # 3. 强行切入 dos 目录激活 Multiwfn 自动建模
    os.chdir(dos_dir)
    commands = ["POSCAR", "cp2k", "dos.inp", "0", "q"]
    input_stream = "\n".join(commands) + "\n"
    
    try:
        subprocess.run(["bash", "-ic", "Multiwfn"], input=input_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"[错误] Multiwfn 倒格子建档管线突发爆裂: {str(e)}")
        os.chdir(cwd)
        sys.exit(1)
        
    if not os.path.exists("dos.inp"):
        print("[错误] Multiwfn 未能成功就地写出目标控制流元文件 dos.inp")
        os.chdir(cwd)
        sys.exit(1)
        
    # 4. 仅从 Multiwfn 导出的文件中提取纯几何结构数据
    with open("dos.inp", 'r', encoding='utf-8') as f:
        m_lines = f.readlines()
        
    cell_lines = []
    coord_lines = []
    in_cell = False
    in_coord = False
    
    for line in m_lines:
        cl = line.strip().upper()
        if cl.startswith("&CELL") and not cl.startswith("&END"):
            in_cell = True
            continue
        if in_cell:
            if cl.startswith("&END CELL"):
                in_cell = False
                continue
            cell_lines.append(line.strip())
            continue
            
        if cl.startswith("&COORD") and not cl.startswith("&END"):
            in_coord = True
            continue
        if in_coord:
            if cl.startswith("&END COORD"):
                in_coord = False
                continue
            coord_lines.append(line.strip())
            continue

    # 5. 黄金顺序模板重组
    final_lines = []
    final_lines.append("&GLOBAL\n")
    final_lines.append("  PROJECT dos\n")
    final_lines.append("  RUN_TYPE ENERGY\n")
    final_lines.append("  PRINT_LEVEL LOW\n")
    final_lines.append("&END GLOBAL\n\n")
    
    final_lines.append("&FORCE_EVAL\n")
    final_lines.append("  METHOD Quickstep\n\n")
    
    # &SUBSYS 拓扑结构置于上方
    final_lines.append("  &SUBSYS\n")
    final_lines.append("    &CELL\n")
    for line in cell_lines:
        final_lines.append(f"      {line}\n")
    final_lines.append("    &END CELL\n\n")
    
    final_lines.append("    &COORD\n")
    for line in coord_lines:
        final_lines.append(f"      {line}\n")
    final_lines.append("    &END COORD\n\n")
    
    # 完美注入格式化后的 KIND 磁性账本
    for k_name, k_paras in kind_blocks.items():
        final_lines.append(f"    &KIND {k_name}\n")
        for para in k_paras:
            final_lines.append(f"      {para}\n")
        final_lines.append("    &END KIND\n\n")
        
    final_lines.append("  &END SUBSYS\n\n")
    
    # &DFT 电子步控制块沉底
    final_lines.append("  &DFT\n")
    if not basis_set_files:
        basis_set_files = [os.path.join(DATA_DIR, "BASIS_MOLOPT_UZH")]
    for bf_path in basis_set_files:
        final_lines.append(f"    BASIS_SET_FILE_NAME  {bf_path}\n")
    final_lines.append(f"    POTENTIAL_FILE_NAME  {potential_file}\n")
    final_lines.append(f"    CHARGE        {charge_val}\n")
    final_lines.append(f"    MULTIPLICITY  {mult_val}\n")
    final_lines.append(f"    UKS           {uks_val}\n\n")
    
    final_lines.append("    &QS\n")
    final_lines.append(f"      EPS_DEFAULT  {eps_default_val}\n")
    final_lines.append("    &END QS\n\n")
    
    final_lines.append("    &MGRID\n")
    final_lines.append(f"      CUTOFF  {cutoff_val}\n")
    final_lines.append(f"      REL_CUTOFF  {rel_cutoff_val}\n")
    final_lines.append("    &END MGRID\n\n")
    
    final_lines.append("    &SCF\n")
    final_lines.append("      MAX_SCF 500\n")
    final_lines.append(f"      EPS_SCF {eps_scf_val}\n")
    final_lines.append("      &OT ON\n")
    final_lines.append("        MINIMIZER DIIS\n")
    final_lines.append("        PRECONDITIONER FULL_SINGLE_INVERSE\n")
    final_lines.append("      &END OT\n")
    final_lines.append("    &END SCF\n\n")
    
    final_lines.append("    &XC\n")
    final_lines.append("      &XC_FUNCTIONAL PBE\n")
    final_lines.append("      &END XC_FUNCTIONAL\n")
    final_lines.append("      &WF_CORRELATION\n")
    final_lines.append("        &RI_RPA\n")
    final_lines.append("          QUADRATURE_POINTS 30\n")
    final_lines.append("          &GW\n")
    final_lines.append("            SELF_CONSISTENCY EVGW0\n")
    final_lines.append("          &END GW\n")
    final_lines.append("        &END RI_RPA\n")
    final_lines.append("      &END WF_CORRELATION\n")
    final_lines.append("    &END XC\n\n")
    
    final_lines.append("    &PRINT\n")
    final_lines.append("      &PDOS\n")
    final_lines.append("        APPEND F\n")
    final_lines.append("        COMPONENTS T\n")
    final_lines.append("        NLUMO 100\n")
    final_lines.append("      &END PDOS\n")
    final_lines.append("    &END PRINT\n")
    final_lines.append("  &END DFT\n")
    
    final_lines.append("&END FORCE_EVAL\n")
    
    with open("dos.inp", 'w', encoding='utf-8') as f:
        f.writelines(final_lines)
    stage_relative_data_files(cwd, dos_dir, os.path.join(dos_dir, "dos.inp"))
        
    os.chdir(cwd)
    print("\n" + "="*50 + "\n🎉 超胞纯 Gamma 点规范化继承版 GW-DOS 规整完毕！\n -> 完美缩位控制流及 Slurm 脚本已安全落盘 : dos/\n" + "="*50)