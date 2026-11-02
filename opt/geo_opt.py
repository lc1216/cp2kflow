import os
import sys
import glob
import subprocess
from common import ase_read, ase_write, parse_last_frame  #[cite: 7]
from basis_sets import describe_protocol_from_lines  #[cite: 7]

def run_geo_opt_workflow():
    print("\n==================================================")
    print("     工作流 4 (geo_opt): 基于 cell_opt 母版高精缝合    ")
    print("==================================================")
    pwd = os.getcwd()  #[cite: 7]
    
    optimized_atoms = parse_last_frame(".")  #[cite: 7]
    if optimized_atoms is None:  #[cite: 7]
        if os.path.exists("CONTCAR"):  #[cite: 7]
            optimized_atoms = ase_read("CONTCAR")  #[cite: 7]
            print("  ➔ [结构锁定]: 成功读取最新的松弛态全量结构 CONTCAR")  #[cite: 7]
        elif os.path.exists("POSCAR"):  #[cite: 7]
            optimized_atoms = ase_read("POSCAR")  #[cite: 7]
            print("  ⚠️  [结构锁定]: 缺失 CONTCAR，自动拉取 POSCAR 作为基底")  #[cite: 7]
        else:
            print("[错误] 未检测到任何弛豫完结的结构文件(轨迹/CONTCAR/POSCAR)！")  #[cite: 7]
            sys.exit(1)  #[cite: 7]
            
    poscar_name = "POSCAR"  #[cite: 7]
    ase_write(poscar_name, optimized_atoms, format="vasp", direct=True)  #[cite: 7]
    poscar_abs_path = os.path.join(pwd, poscar_name)  #[cite: 7]
    geo_opt_inp_abs_path = os.path.join(pwd, "geo_opt.inp")  #[cite: 7]
    
    cell_opt_template = os.path.join(pwd, "cell_opt.inp")  #[cite: 7]
    if not os.path.exists(cell_opt_template):  #[cite: 7]
        inps = glob.glob(os.path.join(pwd, "*cell_opt*.inp")) + glob.glob(os.path.join(pwd, "*.inp"))  #[cite: 7]
        inps = [f for f in inps if "geo_opt" not in f.lower() and "neb" not in f.lower() and "dos" not in f.lower()]  #[cite: 7]
        if inps:  #[cite: 7]
            cell_opt_template = inps[0]  #[cite: 7]
        else:
            print("[错误] 目录下未检测到任何可供继承的 cell_opt.inp 母版控制流！")  #[cite: 7]
            sys.exit(1)  #[cite: 7]
            
    print(f"  ➔ [母版挂载]: 成功锁定变胞控制流源头: {os.path.basename(cell_opt_template)}")  #[cite: 7]
    with open(cell_opt_template, 'r', encoding='utf-8') as f_hint:  #[cite: 7]
        print(f"  ➔ [协议继承]: {describe_protocol_from_lines(f_hint.readlines())}")  #[cite: 7]
    
    tmp_multiwfn_inp = os.path.join(pwd, "tmp_multiwfn.inp")  #[cite: 7]
    commands = [poscar_abs_path, "cp2k", tmp_multiwfn_inp, "-1", "3", "0", "q"]  #[cite: 7]
    input_stream = "\n".join(commands) + "\n"  #[cite: 7]
    try: 
        subprocess.run(["bash", "-ic", "Multiwfn"], input=input_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  #[cite: 7]
    except Exception as e:
        print(f"[错误] Multiwfn 点阵提取管线突发爆裂: {str(e)}")  #[cite: 7]
        sys.exit(1)  #[cite: 7]
        
    if not os.path.exists(tmp_multiwfn_inp):  #[cite: 7]
        print("[错误] Multiwfn 未能成功就地生成几何映射元文件")  #[cite: 7]
        sys.exit(1)  #[cite: 7]
        
    with open(tmp_multiwfn_inp, 'r', encoding='utf-8') as f:  #[cite: 7]
        m_lines = f.readlines()  #[cite: 7]
        
    cell_lines = []  #[cite: 7]
    coord_lines = []  #[cite: 7]
    in_cell = False  #[cite: 7]
    in_coord = False  #[cite: 7]
    
    for line in m_lines:  #[cite: 7]
        cl = line.strip().upper()  #[cite: 7]
        if cl.startswith("&CELL") and not cl.startswith("&END"):  #[cite: 7]
            in_cell = True  #[cite: 7]
            continue  #[cite: 7]
        if in_cell:  #[cite: 7]
            if cl.startswith("&END CELL"):  #[cite: 7]
                in_cell = False  #[cite: 7]
                continue  #[cite: 7]
            cell_lines.append(line.strip())  #[cite: 7]
            continue  #[cite: 7]
        if cl.startswith("&COORD") and not cl.startswith("&END"):  #[cite: 7]
            in_coord = True  #[cite: 7]
            continue  #[cite: 7]
        if in_coord:  #[cite: 7]
            if cl.startswith("&END COORD"):  #[cite: 7]
                in_coord = False  #[cite: 7]
                continue  #[cite: 7]
            coord_lines.append(line.strip())  #[cite: 7]
            continue  #[cite: 7]
            
    if os.path.exists(tmp_multiwfn_inp):  #[cite: 7]
        os.remove(tmp_multiwfn_inp)  #[cite: 7]
        
    with open(cell_opt_template, 'r', encoding='utf-8') as f:  #[cite: 7]
        orig_lines = f.readlines()  #[cite: 7]
        
    final_geo_lines = []  #[cite: 7]
    idx = 0  #[cite: 7]
    in_orig_cell_block = False  #[cite: 7]
    in_orig_coord_block = False  #[cite: 7]
    in_subsys = False  #[cite: 7]
    
    while idx < len(orig_lines):  #[cite: 7]
        line = orig_lines[idx]  #[cite: 7]
        clean_line = line.split('#')[0].split('!')[0].strip()  #[cite: 7]
        cl = clean_line.upper()  #[cite: 7]
        
        if cl.startswith("RUN_TYPE"):  #[cite: 7]
            indent = line[:line.find("RUN_TYPE")]  #[cite: 7]
            final_geo_lines.append(f"{indent}RUN_TYPE GEO_OPT\n")  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if cl.startswith("STRESS_TENSOR"):  #[cite: 7]
            idx += 1; continue  #[cite: 7]
        if cl.startswith("&STRESS_TENSOR"):  #[cite: 7]
            while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END STRESS_TENSOR"):  #[cite: 7]
                idx += 1  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if cl.startswith("&CELL_OPT"):  #[cite: 7]
            indent = line[:line.find("&CELL_OPT")]  #[cite: 7]
            final_geo_lines.append(f"{indent}&GEO_OPT\n")  #[cite: 7]
            idx += 1; continue  #[cite: 7]
        if cl.startswith("&END CELL_OPT"):  #[cite: 7]
            indent = line[:line.find("&END CELL_OPT")]  #[cite: 7]
            final_geo_lines.append(f"{indent}&END GEO_OPT\n")  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if cl.startswith("&SUBSYS"):  #[cite: 7]
            in_subsys = True  #[cite: 7]
            final_geo_lines.append(line)  #[cite: 7]
            
            final_geo_lines.append("    &CELL\n")  #[cite: 7]
            for c_l in cell_lines:  #[cite: 7]
                final_geo_lines.append(f"      {c_l}\n")  #[cite: 7]
            final_geo_lines.append("    &END CELL\n\n")  #[cite: 7]
            
            final_geo_lines.append("    &COORD\n")  #[cite: 7]
            for co_l in coord_lines:  #[cite: 7]
                final_geo_lines.append(f"      {co_l}\n")  #[cite: 7]
            final_geo_lines.append("    &END COORD\n\n")  #[cite: 7]
            
            idx += 1; continue  #[cite: 7]
            
        if cl.startswith("&END SUBSYS"):  #[cite: 7]
            in_subsys = False  #[cite: 7]
            final_geo_lines.append(line)  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if in_subsys:  #[cite: 7]
            if cl.startswith("&CELL"):  #[cite: 7]
                in_orig_cell_block = True  #[cite: 7]
                idx += 1; continue  #[cite: 7]
            if in_orig_cell_block:  #[cite: 7]
                if cl.startswith("&END CELL"):  #[cite: 7]
                    in_orig_cell_block = False  #[cite: 7]
                idx += 1; continue  #[cite: 7]
                
            if cl.startswith("&COORD"):  #[cite: 7]
                in_orig_coord_block = True  #[cite: 7]
                idx += 1; continue  #[cite: 7]
            if in_orig_coord_block:  #[cite: 7]
                if cl.startswith("&END COORD"):  #[cite: 7]
                    in_orig_coord_block = False  #[cite: 7]
                idx += 1; continue  #[cite: 7]
                
        final_geo_lines.append(line)  #[cite: 7]
        idx += 1  #[cite: 7]
        
    with open(geo_opt_inp_abs_path, 'w', encoding='utf-8') as f:  #[cite: 7]
        f.writelines(final_geo_lines)  #[cite: 7]

    # 4. 同步 Slurm 提交脚本的输入/输出文件名（否则仍会重复跑 cell_opt.inp）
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
        print("  ➔ [提交脚本同步]: cp2k_slurm.sh 的 INPUT_FILE / OUTPUT_FILE 已改写为 geo_opt.inp / geo_opt.out")
    else:
        print("  ⚠️  [提交脚本同步]: 未发现 cp2k_slurm.sh，可先运行 `python cp2kflow.py slurm` 自动生成")

    print("\n" + "="*50 + "\n🎉 固定单胞高精度控制流 geo_opt.inp 组装完毕！\n -> 精度与 FORMAT 无损放行，&CELL_OPT 已完美换装为 &GEO_OPT 门禁线。\n -> cp2k_slurm.sh 已自动指向 geo_opt.inp / geo_opt.out。\n" + "="*50)  #[cite: 7]