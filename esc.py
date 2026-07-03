import os
import sys
import shutil
import subprocess
import re
import glob

def run_pdos_workflow():
    print("\n==================================================")
    print("  🚀 工作流: 基于优化超胞的纯 Gamma 点 GW-PDOS 架构  ")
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
        
    pdos_dir = os.path.join(cwd, "pdos")
    if not os.path.exists(pdos_dir):
        os.makedirs(pdos_dir)
        print(f"  ➔ [空间拓荒]: 成功创建独立的电子结构工作夹: {pdos_dir}")
        
    target_poscar = os.path.join(pdos_dir, "POSCAR")
    shutil.copy(source_structure, target_poscar)
    
    mult_val = "1"
    uks_val = " .FALSE."
    parent_inps = glob.glob(os.path.join(cwd, "*.inp"))
    for inp in parent_inps:
        if "cell_opt" in inp.lower() or "geo_opt" in inp.lower():
            with open(inp, 'r', encoding='utf-8') as f:
                content = f.read()
                m_match = re.search(r'MULTIPLICITY\s+(\d+)', content, re.IGNORECASE)
                u_match = re.search(r'UKS\s+(\.\w+\.)', content, re.IGNORECASE)
                if m_match: mult_val = m_match.group(1)
                if u_match: uks_val = u_match.group(1).upper()
            break
    print(f"  ➔ [量子账本对齐]: 成功从优化母版同步自旋设置: MULTIPLICITY={mult_val}, UKS={uks_val}")

    os.chdir(pdos_dir)
    commands = ["POSCAR", "cp2k", "pdos.inp", "0", "q"]
    input_stream = "\n".join(commands) + "\n"
    
    try:
        subprocess.run(["Multiwfn"], input=input_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"[错误] Multiwfn 倒格子建档管线突发爆裂: {str(e)}")
        os.chdir(cwd)
        sys.exit(1)
        
    if not os.path.exists("pdos.inp"):
        print("[错误] Multiwfn 未能成功就地写出目标控制流元文件 pdos.inp")
        os.chdir(cwd)
        sys.exit(1)
        
    with open("pdos.inp", 'r', encoding='utf-8') as f:
        lines = f.readlines()
        
    final_lines = []
    idx = 0
    skip_keywords = ["&SCF", "&XC", "&K_POINTS", "&KPOINTS", "&PRINT", "MULTIPLICITY", "UKS"]
    current_kind = None
    current_q_suffix = ""
    
    while idx < len(lines):
        line = lines[idx]
        cleaned = line.strip().upper()
        
        if any(cleaned.startswith(kw) and not cleaned.startswith("&END") for kw in skip_keywords if kw.startswith("&")):
            matched_kw = [kw for kw in skip_keywords if cleaned.startswith(kw)][0]
            end_tag = f"&END {matched_kw.replace('&', '')}"
            idx += 1
            while idx < len(lines):
                cur_cl = lines[idx].strip().upper()
                if cur_cl.startswith(end_tag) or (matched_kw in ["&KPOINTS", "&K_POINTS"] and cur_cl.startswith("&END KPOINTS")):
                    idx += 1
                    break
                idx += 1
            continue
            
        if any(cleaned.startswith(kw) for kw in ["MULTIPLICITY", "UKS"]):
            idx += 1; continue
            
        if cleaned.startswith("BASIS_SET_FILE_NAME"):
            final_lines.append("    BASIS_SET_FILE_NAME  /home/user/conda3/cp2k-2025.1/data/BASIS_MOLOPT_UZH\n")
            idx += 1; continue
        if cleaned.startswith("POTENTIAL_FILE_NAME"):
            final_lines.append("    POTENTIAL_FILE_NAME  /home/user/conda3/cp2k-2025.1/data/POTENTIAL_UZH\n")
            idx += 1; continue
            
        if cleaned.startswith("&KIND"):
            parts = cleaned.split()
            if len(parts) > 1: current_kind = parts[1].upper()
            current_q_suffix = ""
            
        if current_kind and cleaned.startswith("BASIS_SET"):
            match_q = re.search(r'-(q\d+)', cleaned, flags=re.IGNORECASE)
            if match_q: current_q_suffix = match_q.group(1).lower()
            line = re.sub(r'MOLOPT-(?:SR-GTH|GTH|PBE-GTH)-(q\d+)', r'MOLOPT-PBE-GTH-\1', line, flags=re.IGNORECASE)
            
        if current_kind and cleaned.startswith("POTENTIAL"):
            if current_q_suffix and "GTH-PBE" in cleaned and current_q_suffix not in cleaned:
                line = re.sub(r'(GTH-PBE)', f'\\1-{current_q_suffix}', line, flags=re.IGNORECASE)
                
        if cleaned.startswith("&END KIND"):
            current_kind = None
            current_q_suffix = ""
            
        if cleaned.startswith("&END DFT"):
            final_lines.append(f"    MULTIPLICITY  {mult_val}\n")
            final_lines.append(f"    UKS  {uks_val}\n")
            final_lines.append("    &SCF\n")
            final_lines.append("      MAX_SCF 500\n")
            final_lines.append("      EPS_SCF 1.0E-6\n")
            final_lines.append("      &OT ON\n")
            final_lines.append("        MINIMIZER DIIS\n")
            final_lines.append("        PRECONDITIONER FULL_SINGLE_INVERSE\n")
            final_lines.append("      &END OT\n")
            final_lines.append("    &END SCF\n")
            final_lines.append("    &XC\n")
            final_lines.append("      &XC_FUNCTIONAL PBE\n")
            final_lines.append("      &END XC_FUNCTIONAL\n")
            final_lines.append("      &WF_CORRELATION\n")
            final_lines.append("        &RI_RPA\n")
            final_lines.append("          QUADRATURE_POINTS 30\n")
            final_lines.append("          &GW\n")
            final_lines.append("            SELF_CONSISTENCY EV_GW0\n")
            final_lines.append("          &END GW\n")
            final_lines.append("        &END RI_RPA\n")
            final_lines.append("      &END WF_CORRELATION\n")
            final_lines.append("    &END XC\n")
            final_lines.append("    &PRINT\n")
            final_lines.append("      &PDOS\n")
            final_lines.append("        APPEND F\n")
            final_lines.append("        COMPONENTS T\n")
            final_lines.append("        NLUMO 100\n")
            final_lines.append("      &END PDOS\n")
            final_lines.append("    &END PRINT\n")
            
        final_lines.append(line)
        idx += 1
        
    with open("pdos.inp", 'w', encoding='utf-8') as f:
        f.writelines(final_lines)
        
    os.chdir(cwd)
    print("\n" + "="*50 + "\n🎉 超胞纯 Gamma 点高级 GW-PDOS 专属控制流重组完毕！\n -> 目标脚本就地安全落盘 : pdos/pdos.inp\n" + "="*50)