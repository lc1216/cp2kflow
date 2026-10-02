import os
import sys
import glob
import shutil
from common import (ase_read, ase_write, parse_last_frame, build_with_multiwfn, find_structure_file,
                    load_inherited_config, write_job_params)  #[cite: 7]

def run_geo_opt_workflow():
    print("\n==================================================")
    print("     工作流 4 (geo_opt): 基于 cell_opt 母版高精缝合    ")
    print("==================================================")
    pwd = os.getcwd()  #[cite: 7]
    
    optimized_atoms = parse_last_frame(".")  #[cite: 7]
    structure_source = "cell_opt 轨迹末帧"
    if optimized_atoms is None:
        fallback = find_structure_file(("CONTCAR", "POSCAR.relaxed", "POSCAR"))
        if fallback is None:
            print("[错误] 未检测到任何弛豫完结的结构文件(轨迹/CONTCAR/POSCAR.relaxed/POSCAR)！")  #[cite: 7]
            sys.exit(1)  #[cite: 7]
        optimized_atoms = ase_read(fallback)
        structure_source = fallback
        print(f"  ⚠️  [结构锁定]: 轨迹缺失，自动拉取 {fallback} 作为基底")
            
    # 🛡 数据安全：默认绝不覆盖用户的原始 POSCAR（它同时是 cell_opt 的输入底相）。
    #   需要旧行为时可加 --legacy-poscar 或设置 CP2KFLOW_LEGACY_POSCAR=1。
    legacy_poscar = ("--legacy-poscar" in sys.argv) or (os.environ.get("CP2KFLOW_LEGACY_POSCAR") == "1")
    if legacy_poscar:
        if os.path.exists("POSCAR") and not os.path.exists("POSCAR.orig"):
            shutil.copy2("POSCAR", "POSCAR.orig")
            print("  -> [安全备份] 原始输入结构已归档为 POSCAR.orig")
        print("  ⚠️  [兼容模式] --legacy-poscar：松弛后结构将覆盖 POSCAR（原始结构见 POSCAR.orig）")
        poscar_name = "POSCAR"
    else:
        poscar_name = "POSCAR.relaxed"
        if os.path.exists("POSCAR"):
            print("  -> [数据保护] 原始 POSCAR 保持不动，松弛结构单独写入 POSCAR.relaxed")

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
    
    tmp_multiwfn_inp = os.path.join(pwd, "tmp_multiwfn.inp")  #[cite: 7]
    commands = [poscar_abs_path, "cp2k", tmp_multiwfn_inp, "-1", "3", "0", "q"]  #[cite: 7]
    if not build_with_multiwfn(commands, tmp_multiwfn_inp):
        print("[错误] Multiwfn 未能就地生成几何映射元文件，已中止。")
        sys.exit(1)
        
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

    inherited_cs = load_inherited_config(orig_lines)
    write_job_params(os.path.join(pwd, "geo_opt.job.json"), {
        "workflow": "geo",
        "template": os.path.basename(cell_opt_template),
        "structure_source": structure_source,
        "n_atoms": len(optimized_atoms),
        "cell_angstrom": optimized_atoms.cell.array.tolist(),
        "relaxed_structure_file": poscar_name,
        "legacy_poscar_overwrite": legacy_poscar,
        # 本工作流不做独立裁决：电荷/自旋原样继承自 cell_opt.inp
        "inherited_charge_spin": {
            "charge": inherited_cs.charge,
            "multiplicity": inherited_cs.multiplicity,
            "uks": inherited_cs.uks,
        },
    })

    print("\n" + "="*50 + "\n🎉 固定单胞高精度控制流 geo_opt.inp 组装完毕！\n -> 精度与 FORMAT 无损放行，&CELL_OPT 已完美换装为 &GEO_OPT 门禁线。\n" + "="*50)  #[cite: 7]