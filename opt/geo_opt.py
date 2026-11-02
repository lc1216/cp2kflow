import os
import sys
import glob
import subprocess
from common import ase_read, ase_write, parse_last_frame
from basis_sets import describe_protocol_from_lines

def run_geo_opt_workflow():
    print("\n==================================================")
    print("     工作流 4 (geo_opt): 基于 cell_opt 母版高精缝合    ")
    print("==================================================")
    pwd = os.getcwd()
    
    optimized_atoms = parse_last_frame(".")
    if optimized_atoms is None:
        if os.path.exists("CONTCAR"):
            optimized_atoms = ase_read("CONTCAR")
            print("  ➔ [结构锁定]: 成功读取最新的松弛态全量结构 CONTCAR")
        elif os.path.exists("POSCAR"):
            optimized_atoms = ase_read("POSCAR")
            print("  ⚠️  [结构锁定]: 缺失 CONTCAR，自动拉取 POSCAR 作为基底")
        else:
            print("[错误] 未检测到任何弛豫完结的结构文件(轨迹/CONTCAR/POSCAR)！")
            sys.exit(1)
            
    poscar_name = "POSCAR"
    ase_write(poscar_name, optimized_atoms, format="vasp", direct=True)
    poscar_abs_path = os.path.join(pwd, poscar_name)
    geo_opt_inp_abs_path = os.path.join(pwd, "geo_opt.inp")
    
    cell_opt_template = os.path.join(pwd, "cell_opt.inp")
    if not os.path.exists(cell_opt_template):
        inps = glob.glob(os.path.join(pwd, "*cell_opt*.inp")) + glob.glob(os.path.join(pwd, "*.inp"))
        inps = [f for f in inps if "geo_opt" not in f.lower() and "neb" not in f.lower() and "dos" not in f.lower()]
        if inps:
            cell_opt_template = inps[0]
        else:
            print("[错误] 目录下未检测到任何可供继承的 cell_opt.inp 母版控制流！")
            sys.exit(1)
            
    print(f"  ➔ [母版挂载]: 成功锁定变胞控制流源头: {os.path.basename(cell_opt_template)}")
    with open(cell_opt_template, 'r', encoding='utf-8') as f_hint:
        print(f"  ➔ [协议继承]: {describe_protocol_from_lines(f_hint.readlines())}")
    
    tmp_multiwfn_inp = os.path.join(pwd, "tmp_multiwfn.inp")
    commands = [poscar_abs_path, "cp2k", tmp_multiwfn_inp, "-1", "3", "0", "q"]
    input_stream = "\n".join(commands) + "\n"
    try: 
        subprocess.run(["bash", "-ic", "Multiwfn"], input=input_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"[错误] Multiwfn 点阵提取管线突发爆裂: {str(e)}")
        sys.exit(1)
        
    if not os.path.exists(tmp_multiwfn_inp):
        print("[错误] Multiwfn 未能成功就地生成几何映射元文件")
        sys.exit(1)
        
    with open(tmp_multiwfn_inp, 'r', encoding='utf-8') as f:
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
            
    if os.path.exists(tmp_multiwfn_inp):
        os.remove(tmp_multiwfn_inp)
        
    with open(cell_opt_template, 'r', encoding='utf-8') as f:
        orig_lines = f.readlines()
        
    final_geo_lines = []
    idx = 0
    in_orig_cell_block = False
    in_orig_coord_block = False
    in_subsys = False
    
    while idx < len(orig_lines):
        line = orig_lines[idx]
        clean_line = line.split('#')[0].split('!')[0].strip()
        cl = clean_line.upper()
        
        if cl.startswith("RUN_TYPE"):
            indent = line[:line.find("RUN_TYPE")]
            final_geo_lines.append(f"{indent}RUN_TYPE GEO_OPT\n")
            idx += 1; continue
            
        if cl.startswith("STRESS_TENSOR"):
            idx += 1; continue
        if cl.startswith("&STRESS_TENSOR"):
            while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END STRESS_TENSOR"):
                idx += 1
            idx += 1; continue
            
        if cl.startswith("&CELL_OPT"):
            indent = line[:line.find("&CELL_OPT")]
            final_geo_lines.append(f"{indent}&GEO_OPT\n")
            idx += 1; continue
        if cl.startswith("&END CELL_OPT"):
            indent = line[:line.find("&END CELL_OPT")]
            final_geo_lines.append(f"{indent}&END GEO_OPT\n")
            idx += 1; continue
            
        if cl.startswith("&SUBSYS"):
            in_subsys = True
            final_geo_lines.append(line)
            
            final_geo_lines.append("    &CELL\n")
            for c_l in cell_lines:
                final_geo_lines.append(f"      {c_l}\n")
            final_geo_lines.append("    &END CELL\n\n")
            
            final_geo_lines.append("    &COORD\n")
            for co_l in coord_lines:
                final_geo_lines.append(f"      {co_l}\n")
            final_geo_lines.append("    &END COORD\n\n")
            
            idx += 1; continue
            
        if cl.startswith("&END SUBSYS"):
            in_subsys = False
            final_geo_lines.append(line)
            idx += 1; continue
            
        if in_subsys:
            if cl.startswith("&CELL"):
                in_orig_cell_block = True
                idx += 1; continue
            if in_orig_cell_block:
                if cl.startswith("&END CELL"):
                    in_orig_cell_block = False
                idx += 1; continue
                
            if cl.startswith("&COORD"):
                in_orig_coord_block = True
                idx += 1; continue
            if in_orig_coord_block:
                if cl.startswith("&END COORD"):
                    in_orig_coord_block = False
                idx += 1; continue
                
        final_geo_lines.append(line)
        idx += 1
        
    with open(geo_opt_inp_abs_path, 'w', encoding='utf-8') as f:
        f.writelines(final_geo_lines)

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

    print("\n" + "="*50 + "\n🎉 固定单胞高精度控制流 geo_opt.inp 组装完毕！\n -> 精度与 FORMAT 无损放行，&CELL_OPT 已完美换装为 &GEO_OPT 门禁线。\n -> cp2k_slurm.sh 已自动指向 geo_opt.inp / geo_opt.out。\n" + "="*50)
