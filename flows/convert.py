import os
import sys
import glob
import re
import numpy as np

from core.fsutil import backup_file, select_file

def parse_pdb_to_frames_matrix(pdb_path):
    """🧠 高精单 pass 状态机流式文本解析器：彻底免疫 CP2K 各种多帧间距变异与多行前瞻错位"""
    with open(pdb_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
        
    frames = []
    
    def create_empty_frame():
        return {
            'step': None,
            'time': 0.0,
            'energy': 0.0,
            'vec_A': [0.0, 0.0, 0.0],
            'vec_B': [0.0, 0.0, 0.0],
            'vec_C': [0.0, 0.0, 0.0],
            'has_remark_vectors': False,
            'a': 0.0, 'b': 0.0, 'c': 0.0,
            'alpha': 90.0, 'beta': 90.0, 'gamma': 90.0,
            'atoms': []
        }
        
    current_frame = create_empty_frame()
    
    for line in lines:
        u_line = line.strip().upper()
        if not u_line:
            continue
            
        # 拦截帧结束符，就地结算存盘
        if u_line.startswith("END") or u_line.startswith("ENDMDL"):
            if current_frame['atoms']:
                frames.append(current_frame)
                current_frame = create_empty_frame()
            continue
            
        # 拦截新帧标志物（防线：若当前已有原子坐标，先结算上一帧再启动新帧）
        if u_line.startswith("TITLE") and len(current_frame['atoms']) > 0:
            frames.append(current_frame)
            current_frame = create_empty_frame()
            
        if u_line.startswith("TITLE"):
            s_match = re.search(r'STEP\s+(\d+)', line, re.I)
            t_match = re.search(r'TIME\s*=\s*([\d\.-]+)', line, re.I)
            e_match = re.search(r'E\s*=\s*([\d\.-]+)', line, re.I)
            if s_match: current_frame['step'] = int(s_match.group(1))
            if t_match: current_frame['time'] = float(t_match.group(1))
            if e_match: current_frame['energy'] = float(e_match.group(1))
            
        elif u_line.startswith("REMARK"):
            # 🎯 精准锁定并征用 CP2K 专属的 REMARK 物理账本线 (Step 与 E)
            s_match = re.search(r'Step\s+(\d+)', line, re.I)
            e_match = re.search(r'E\s*=\s*([\d\.-]+)', line, re.I)
            t_match = re.search(r'Time\s*=\s*([\d\.-]+)', line, re.I)
            if s_match: current_frame['step'] = int(s_match.group(1))
            if e_match: current_frame['energy'] = float(e_match.group(1))
            if t_match: current_frame['time'] = float(t_match.group(1))
            
            # 向后兼容非正交显式备注矢量
            if "A =" in line or "A=" in u_line:
                floats = re.findall(r'[-+]?\d*\.\d+|\d+', line)
                if len(floats) >= 3:
                    current_frame['vec_A'] = [float(x) for x in floats[-3:]]
                    current_frame['has_remark_vectors'] = True
            elif "B =" in line or "B=" in u_line:
                floats = re.findall(r'[-+]?\d*\.\d+|\d+', line)
                if len(floats) >= 3:
                    current_frame['vec_B'] = [float(x) for x in floats[-3:]]
            elif "C =" in line or "C=" in u_line:
                floats = re.findall(r'[-+]?\d*\.\d+|\d+', line)
                if len(floats) >= 3:
                    current_frame['vec_C'] = [float(x) for x in floats[-3:]]
                    
        elif u_line.startswith("CRYST1"):
            parts = line.split()
            if len(parts) >= 7:
                try:
                    current_frame['a'] = float(parts[1])
                    current_frame['b'] = float(parts[2])
                    current_frame['c'] = float(parts[3])
                    current_frame['alpha'] = float(parts[4])
                    current_frame['beta'] = float(parts[5])
                    current_frame['gamma'] = float(parts[6])
                except ValueError:
                    pass
                    
        elif u_line.startswith("ATOM") or u_line.startswith("HETATM"):
            el = line[76:78].strip()
            if not el:
                el = ''.join([c for c in line[12:16] if c.isalpha()]).strip()
            try:
                x_c = float(line[30:38])
                y_c = float(line[38:46])
                z_c = float(line[46:54])
                current_frame['atoms'].append((el, x_c, y_c, z_c))
            except ValueError:
                pass
                
    if current_frame['atoms']:
        frames.append(current_frame)
        
    return frames

def _pick_pdb(cwd):
    """挑选要处理的 PDB 轨迹：优先 *-pos-1.pdb；候选多于一个时让用户选择。"""
    candidates = list(dict.fromkeys(
        glob.glob(os.path.join(cwd, "*-pos-1.pdb")) + glob.glob(os.path.join(cwd, "*.pdb"))
    ))
    candidates = [os.path.basename(f) for f in candidates]
    if not candidates:
        print("[错误] 当前工作目录下未检测到任何有效后缀的 .pdb 轨迹物理文件！")
        sys.exit(1)
    chosen = select_file(candidates, prompt="检测到多个 PDB 轨迹文件，请选择要处理的文件")
    return os.path.join(cwd, chosen)


def run_pdb_to_cell_xyz_workflow():
    """💡 功能一：PDB 轨迹全量级联解耦为高精度标准 .cell 与 .xyz 轨迹"""
    print("\n==================================================")
    print("  ♻️  工作流: PDB 轨迹级联流解耦为 CELL & XYZ 模块  ")
    print("==================================================")
    
    cwd = os.getcwd()
    pdb_path = _pick_pdb(cwd)
    print(f"  ➔ [目标锁定]: 正在深度解析 PDB 轨迹文件: {os.path.basename(pdb_path)}")
    
    base_name = os.path.splitext(os.path.basename(pdb_path))[0]
    # 🛡 输出文件一律带 -from-pdb 后缀：同名 <base>.xyz 往往正是 CP2K 原生轨迹，
    #    直接写同名文件会把原始数据覆盖掉。
    cell_out_path = os.path.join(cwd, f"{base_name}-from-pdb.cell")
    xyz_out_path = os.path.join(cwd, f"{base_name}-from-pdb.xyz")
    for target in (cell_out_path, xyz_out_path):
        archived = backup_file(target)
        if archived:
            print(f"  -> [安全归档] 已存在的 {os.path.basename(target)} "
                  f"归档为 {os.path.basename(archived)}")
    
    frames = parse_pdb_to_frames_matrix(pdb_path)
    if not frames:
        print("[错误] 未能在 PDB 文件中提取到任何有效几何帧坐标数据！")
        sys.exit(1)
        
    with open(cell_out_path, 'w', encoding='utf-8') as f_cell, open(xyz_out_path, 'w', encoding='utf-8') as f_xyz:
        f_cell.write("#   Step   Time [fs]       Ax [Angstrom]       Ay [Angstrom]       Az [Angstrom]       Bx [Angstrom]       By [Angstrom]       Bz [Angstrom]       Cx [Angstrom]       Cy [Angstrom]       Cz [Angstrom]       Volume [Angstrom^3]\n")
        
        for idx, frame in enumerate(frames):
            step_val = frame['step'] if frame['step'] is not None else (idx + 1)
            time_val = frame['time']
            energy_val = frame['energy']
            atoms_list = frame['atoms']
            num_atoms = len(atoms_list)
            
            # 三角函数非正交晶格张量转换
            if not frame['has_remark_vectors'] and frame['a'] > 0:
                alpha_rad = np.radians(frame['alpha'])
                beta_rad = np.radians(frame['beta'])
                gamma_rad = np.radians(frame['gamma'])
                
                vec_A = [frame['a'], 0.0, 0.0]
                vec_B = [frame['b'] * np.cos(gamma_rad), frame['b'] * np.sin(gamma_rad), 0.0]
                cx = frame['c'] * np.cos(beta_rad)
                cy = frame['c'] * (np.cos(alpha_rad) - np.cos(beta_rad) * np.cos(gamma_rad)) / np.sin(gamma_rad)
                cz = np.sqrt(max(0.0, frame['c']**2 - cx**2 - cy**2))
                vec_C = [cx, cy, cz]
            else:
                vec_A = frame['vec_A']
                vec_B = frame['vec_B']
                vec_C = frame['vec_C']
                
            # 三矢标量三重积计算真实体积
            cross_prod = [
                vec_B[1]*vec_C[2] - vec_B[2]*vec_C[1],
                vec_B[2]*vec_C[0] - vec_B[0]*vec_C[2],
                vec_B[0]*vec_C[1] - vec_B[1]*vec_C[0]
            ]
            volume = abs(vec_A[0]*cross_prod[0] + vec_A[1]*cross_prod[1] + vec_A[2]*cross_prod[2])
            if volume == 0.0 and frame['a'] > 0:
                volume = frame['a'] * frame['b'] * frame['c']
                
            # 严格对齐间距写入 .cell
            f_cell.write(f"{step_val:>8d} {time_val:>12.3f} "
                         f"{vec_A[0]:>20.10f} {vec_A[1]:>20.10f} {vec_A[2]:>20.10f} "
                         f"{vec_B[0]:>20.10f} {vec_B[1]:>20.10f} {vec_B[2]:>20.10f} "
                         f"{vec_C[0]:>20.10f} {vec_C[1]:>20.10f} {vec_C[2]:>20.10f} "
                         f"{volume:>25.10f}\n")
                         
            # 严格对齐间距写入 .xyz
            f_xyz.write(f"{num_atoms:>8d}\n")
            f_xyz.write(f" i = {step_val:>8d}, E = {energy_val:>20.10f}\n")
            for el, x, y, z in atoms_list:
                f_xyz.write(f" {el:<2s}        {x:>14.10f}        {y:>14.10f}        {z:>14.10f}\n")
                
    print(f"\n🎉 PDB 级联转换成功！成功解耦导出 {len(frames)} 帧时空轨迹数据矩阵。")
    print(f"   -> 晶胞轨迹 : {os.path.basename(cell_out_path)}")
    print(f"   -> 位置轨迹 : {os.path.basename(xyz_out_path)}")

def run_pdb_to_contcar_workflow():
    """💡 功能二：将 PDB 轨迹文件的最后一帧（最优松弛态）逆向提取并导出为标准的 VASP CONTCAR"""
    print("\n==================================================")
    print("  ♻️  工作流: PDB 最后一帧逆向提取为 VASP CONTCAR   ")
    print("==================================================")
    
    cwd = os.getcwd()
    pdb_path = _pick_pdb(cwd)
    print(f"  ➔ [目标锁定]: 正在提取 PDB 最后一帧结构: {os.path.basename(pdb_path)}")
    
    frames = parse_pdb_to_frames_matrix(pdb_path)
    if not frames:
        print("[错误] 未能在 PDB 文件中找到任何有效几何数据结构！")
        sys.exit(1)
        
    last_frame = frames[-1]
    
    # 构建晶格矢量
    if not last_frame['has_remark_vectors'] and last_frame['a'] > 0:
        alpha_rad = np.radians(last_frame['alpha'])
        beta_rad = np.radians(last_frame['beta'])
        gamma_rad = np.radians(last_frame['gamma'])
        
        vec_A = [last_frame['a'], 0.0, 0.0]
        vec_B = [last_frame['b'] * np.cos(gamma_rad), last_frame['b'] * np.sin(gamma_rad), 0.0]
        cx = last_frame['c'] * np.cos(beta_rad)
        cy = last_frame['c'] * (np.cos(alpha_rad) - np.cos(beta_rad) * np.cos(gamma_rad)) / np.sin(gamma_rad)
        cz = np.sqrt(max(0.0, last_frame['c']**2 - cx**2 - cy**2))
        vec_C = [cx, cy, cz]
    else:
        vec_A = last_frame['vec_A']
        vec_B = last_frame['vec_B']
        vec_C = last_frame['vec_C']
        
    # 依据 VASP 标准按元素类别对原子序列进行分组聚集
    element_order = []
    element_groups = {}
    
    for el, x, y, z in last_frame['atoms']:
        if el not in element_groups:
            element_order.append(el)
            element_groups[el] = []
        element_groups[el].append((x, y, z))
        
    contcar_path = os.path.join(cwd, "CONTCAR")
    if os.path.exists(contcar_path):
        # 🛡 绝不覆盖既有 CONTCAR
        contcar_path = os.path.join(cwd, "CONTCAR.from-pdb")
        archived = backup_file(contcar_path)
        if archived:
            print(f"  -> [安全归档] 已存在的 CONTCAR.from-pdb 归档为 {os.path.basename(archived)}")
        print("  -> [数据保护] 当前目录已有 CONTCAR，本次结果导出为 CONTCAR.from-pdb（原文件保持不变）")
    with open(contcar_path, 'w', encoding='utf-8') as f_out:
        f_out.write(f"CONTCAR generated from last frame of PDB (Step {last_frame['step']})\n")
        f_out.write("1.0\n")
        f_out.write(f"   {vec_A[0]:>14.9f}  {vec_A[1]:>14.9f}  {vec_A[2]:>14.9f}\n")
        f_out.write(f"   {vec_B[0]:>14.9f}  {vec_B[1]:>14.9f}  {vec_B[2]:>14.9f}\n")
        f_out.write(f"   {vec_C[0]:>14.9f}  {vec_C[1]:>14.9f}  {vec_C[2]:>14.9f}\n")
        f_out.write("   " + "   ".join(element_order) + "\n")
        f_out.write("   " + "   ".join(str(len(element_groups[el])) for el in element_order) + "\n")
        f_out.write("Cartesian\n")
        for el in element_order:
            for x, y, z in element_groups[el]:
                f_out.write(f"   {x:>14.9f}  {y:>14.9f}  {z:>14.9f}\n")
                
    print(f"🎉 最后一帧几何松弛态逆向抽离成功！已安全导出为标准 VASP CONTCAR 文件。")
    print(f"   -> 输出文件 : {os.path.basename(contcar_path)}")