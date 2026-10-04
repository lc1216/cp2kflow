import os
import sys
import glob
import re
from common import ase_read, parse_last_frame

def run_geo_opt_workflow():
    print("\n==================================================")
    print("  工作流 4 (geo_opt): 固定单胞离子弛豫原生组装 (Fixed-Cell)  ")
    print("==================================================")
    pwd = os.getcwd()

    # 1. 优先读取变胞优化 (cell_opt) 收敛后的最新结构
    optimized_atoms = parse_last_frame(".")
    if optimized_atoms is None:
        if os.path.exists("CONTCAR"):
            optimized_atoms = ase_read("CONTCAR")
            print("  ➔ [结构锁定]: 成功读取最新的全量变胞结构 CONTCAR")
        elif os.path.exists("POSCAR"):
            optimized_atoms = ase_read("POSCAR")
            print("  ⚠️  [结构锁定]: 缺失松弛轨迹与 CONTCAR，自动读取 POSCAR 作为基底")
        else:
            print("[错误] 未检测到任何可供继承的结构文件 (轨迹/CONTCAR/POSCAR)！")
            sys.exit(1)
    else:
        print("  ➔ [结构锁定]: 成功从变胞优化轨迹 (*.cell / *-pos-1.xyz) 中抓取最终收敛帧！")

    # 2. 定位母版输入控制流模板 (cell_opt.inp)
    geo_opt_inp_path = os.path.join(pwd, "geo_opt.inp")
    cell_opt_template = os.path.join(pwd, "cell_opt.inp")
    if not os.path.exists(cell_opt_template):
        inps = glob.glob(os.path.join(pwd, "*cell_opt*.inp")) + glob.glob(os.path.join(pwd, "*.inp"))
        inps = [f for f in inps if "geo_opt" not in f.lower() and "neb" not in f.lower() and "dos" not in f.lower()]
        if inps:
            cell_opt_template = inps[0]
        else:
            print("[错误] 目录下未检测到任何可供继承的母版控制流 (如 cell_opt.inp)！")
            sys.exit(1)

    print(f"  ➔ [母版挂载]: 成功锁定高级电子步与色散校正参数源头: {os.path.basename(cell_opt_template)}")

    # 3. 提取最新的晶胞矩阵与原子坐标
    cell_matrix = optimized_atoms.get_cell()
    symbols = optimized_atoms.get_chemical_symbols()
    positions = optimized_atoms.get_positions()

    # 4. 基于母版进行流式无损组装
    with open(cell_opt_template, 'r', encoding='utf-8') as f:
        orig_lines = f.readlines()

    final_geo_lines = []
    idx = 0
    in_subsys = False
    in_orig_cell = False
    in_orig_coord = False
    skip_cell_opt = False

    while idx < len(orig_lines):
        line = orig_lines[idx]
        cleaned = line.split('#')[0].split('!')[0].strip().upper()

        # 4.1 运行模式转换为纯几何优化 GEO_OPT
        if cleaned.startswith("RUN_TYPE"):
            indent = line[:line.find("RUN_TYPE")]
            final_geo_lines.append(f"{indent}RUN_TYPE GEO_OPT\n")
            idx += 1; continue

        # 4.2 固定单胞不需要计算应力张量，彻底清理以节省算力
        if cleaned.startswith("STRESS_TENSOR"):
            idx += 1; continue
        if cleaned.startswith("&STRESS_TENSOR"):
            while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END STRESS_TENSOR"):
                idx += 1
            idx += 1; continue

        # 4.3 将变胞 &CELL_OPT 换装为固定单胞纯离子优化的 &GEO_OPT 控制门禁
        if cleaned.startswith("&CELL_OPT") and not cleaned.startswith("&END"):
            skip_cell_opt = True
            final_geo_lines.append("  &GEO_OPT\n")
            final_geo_lines.append("    OPTIMIZER BFGS\n")
            final_geo_lines.append("    MAX_ITER 500\n")
            final_geo_lines.append("    MAX_DR 3.0E-3\n")
            final_geo_lines.append("    RMS_DR 1.5E-3\n")
            final_geo_lines.append("    MAX_FORCE 1.0E-4\n")
            final_geo_lines.append("    RMS_FORCE 3.0E-4\n")
            final_geo_lines.append("    &BFGS\n")
            final_geo_lines.append("      TRUST_RADIUS 0.1\n")
            final_geo_lines.append("    &END BFGS\n")
            final_geo_lines.append("  &END GEO_OPT\n")
            idx += 1; continue

        if skip_cell_opt:
            if cleaned.startswith("&END CELL_OPT"):
                skip_cell_opt = False
            idx += 1; continue

        # 4.4 注入最新且固定的 &CELL 和 &COORD
        if cleaned.startswith("&SUBSYS"):
            in_subsys = True
            final_geo_lines.append(line)

            # 写入固定点阵
            final_geo_lines.append("    &CELL\n")
            final_geo_lines.append(f"      A     {cell_matrix[0][0]:>14.8f}    {cell_matrix[0][1]:>14.8f}    {cell_matrix[0][2]:>14.8f}\n")
            final_geo_lines.append(f"      B     {cell_matrix[1][0]:>14.8f}    {cell_matrix[1][1]:>14.8f}    {cell_matrix[1][2]:>14.8f}\n")
            final_geo_lines.append(f"      C     {cell_matrix[2][0]:>14.8f}    {cell_matrix[2][1]:>14.8f}    {cell_matrix[2][2]:>14.8f}\n")
            final_geo_lines.append("      PERIODIC XYZ\n")
            final_geo_lines.append("    &END CELL\n\n")

            # 写入最新原子位置
            final_geo_lines.append("    &COORD\n")
            for sym, pos in zip(symbols, positions):
                final_geo_lines.append(f"      {sym:<4}  {pos[0]:>15.8f}  {pos[1]:>15.8f}  {pos[2]:>15.8f}\n")
            final_geo_lines.append("    &END COORD\n\n")
            idx += 1; continue

        if cleaned.startswith("&END SUBSYS"):
            in_subsys = False
            final_geo_lines.append(line)
            idx += 1; continue

        # 过滤原先母版中的旧 CELL 和旧 COORD
        if in_subsys:
            if cleaned.startswith("&CELL"):
                in_orig_cell = True
                idx += 1; continue
            if in_orig_cell:
                if cleaned.startswith("&END CELL"):
                    in_orig_cell = False
                idx += 1; continue

            if cleaned.startswith("&COORD"):
                in_orig_coord = True
                idx += 1; continue
            if in_orig_coord:
                if cleaned.startswith("&END COORD"):
                    in_orig_coord = False
                idx += 1; continue

        # 其余部分（包括 &DFT 中的 &VDW_POTENTIAL 色散校正、&KIND 中的 U 值与基组）全部原汁原味放行
        final_geo_lines.append(line)
        idx += 1

    # 5. 写出目标控制流 geo_opt.inp
    with open(geo_opt_inp_path, 'w', encoding='utf-8') as f:
        f.writelines(final_geo_lines)

    # 6. 同步更新 Slurm 脚本映射
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
            sl_lines = f_sh.readlines()
        new_sl_lines = [
            ('INPUT_FILE="geo_opt.inp"\n' if l.strip().startswith("INPUT_FILE=")
             else ('OUTPUT_FILE="geo_opt.out"\n' if l.strip().startswith("OUTPUT_FILE=")
                   else l))
            for l in sl_lines
        ]
        with open("cp2k_slurm.sh", 'w', encoding='utf-8') as f_sh:
            f_sh.writelines(new_sl_lines)

    print("\n" + "=" * 60)
    print("🎉 固定单胞高精度离子弛豫控制流 geo_opt.inp 组装完毕！")
    print("  -> 继承特性 : 自动完整继承了 cell_opt 的色散校正、Hubbard U 及高精基组。")
    print("  -> 固胞表现 : 晶格点阵已精准锁死，应力张量已剔除，专心进行离子受力优化。")
    print("  -> 任务就绪 : cp2k_slurm.sh 已自动重定向至 geo_opt.inp。")
    print("=" * 60 + "\n")