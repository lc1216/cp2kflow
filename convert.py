import os
import sys
import glob
from common import ase_write
from ase import Atoms

def run_pdb_to_contcar_workflow():
    print("\n======================================================================================\n ♻️  CP2K PDB 轨迹逆向衍生大闸 (convert pdb): 正在扫描目标 PDB 变胞资产...\n======================================================================================")
    
    # 严格特征过滤：筛选当前目录下文件名包含 "pos" 且以 ".pdb" 结尾的轨迹文件
    pdb_files = [f for f in glob.glob("*.pdb") if "pos" in f.lower()]
    if not pdb_files:
        print("❌ [错误] 当前工作区内未发现任何符合条件（文件名含 'pos' 且后缀为 .pdb）的结构轨迹文件！")
        print("======================================================================================\n")
        return

    # 锁定最新修改的有效目标文件（如 cell_opt-pos-1.pdb）
    target_pdb = sorted(pdb_files, key=os.path.getmtime, reverse=True)[0]
    print(f" -> 🎯 已成功捕获目标变胞位置轨迹文件: {target_pdb}")
    
    with open(target_pdb, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
        
    frames = []
    current_frame_atoms = []
    current_cell = None
    
    # 流式状态机解析器：横向剥离多帧 CRYST1 点阵参数与 ATOM 坐标映射
    for line in lines:
        line_strip = line.strip()
        if not line_strip: continue
        tokens = line_strip.split()
        
        if tokens[0] == 'CRYST1':
            try:
                a = float(tokens[1])
                b = float(tokens[2])
                c = float(tokens[3])
                alpha = float(tokens[4])
                beta = float(tokens[5])
                gamma = float(tokens[6])
                current_cell = [a, b, c, alpha, beta, gamma]
            except (ValueError, IndexError): pass
        elif tokens[0] == 'ATOM':
            try:
                sym = tokens[2]
                x = float(tokens[3])
                y = float(tokens[4])
                z = float(tokens[5])
                current_frame_atoms.append((sym, [x, y, z]))
            except (ValueError, IndexError): pass
        elif tokens[0] == 'END':
            if current_frame_atoms and current_cell:
                frames.append((current_cell, current_frame_atoms))
            current_frame_atoms = []
            
    if current_frame_atoms and current_cell:
        frames.append((current_cell, current_frame_atoms))
        
    if not frames:
        print(f"❌ [错误] 文件 {target_pdb} 解析失败，内部未包含合规的 CRYST1 或 ATOM 数据流！")
        print("======================================================================================\n")
        return
        
    # 强行拦截提取最后一帧
    last_cell, last_atoms = frames[-1]
    total_frames = len(frames)
    print(f" -> 📈 成功透视该轨迹全量时空断层，共计检索到 {total_frames} 帧几何松弛步。")
    print(f" -> ⚖️  末帧点阵矢轨对账: a={last_cell[0]} Å, b={last_cell[1]} Å, c={last_cell[2]} Å")
    
    symbols = [atom[0] for atom in last_atoms]
    positions = [atom[1] for atom in last_atoms]
    
    # 装配并调用高精无损写出大闸
    atoms_obj = Atoms(symbols=symbols, positions=positions, cell=last_cell, pbc=True)
    output_contcar = "CONTCAR"
    
    ase_write(output_contcar, atoms_obj, format="vasp", direct=True)
    
    print(f" 🎉 [格式转换成功] 已将最优末帧（Step {total_frames}）完美逆向导出至标准 VASP 资产 : {output_contcar}")
    print("======================================================================================\n")