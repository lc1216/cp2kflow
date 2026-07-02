import os
import sys
import glob
import subprocess
import re
from common import ase_read, ase_write, parse_last_frame

def run_cell_opt_workflow():
    print("\n==================================================")
    print("     工作流: cell_opt 全胞优化生成与高精自旋配置      ")
    print("==================================================")
    pwd = os.getcwd()
    poscar_abs_path = os.path.join(pwd, "POSCAR")
    cell_opt_inp_abs_path = os.path.join(pwd, "cell_opt.inp")
    
    if not os.path.exists(poscar_abs_path):
        print(f"[错误] 无法建立全胞优化！当前目录下缺失必备结构 POSCAR 文件！")
        sys.exit(1)
        
    optimized_atoms_for_elements = ase_read(poscar_abs_path)
    all_symbols = optimized_atoms_for_elements.get_chemical_symbols()
    element_counts = {}
    for sym in all_symbols:
        sym_up = sym.upper()
        element_counts[sym_up] = element_counts.get(sym_up, 0) + 1
    detected_elements = list(element_counts.keys())
    
    transition_metals_master = {
        "SC": {"MAG": 1.0, "U": 2.5}, "TI": {"MAG": 1.0, "U": 3.0}, "V":  {"MAG": 2.0, "U": 3.5},
        "CR": {"MAG": 4.0, "U": 3.5}, "MN": {"MAG": 5.0, "U": 3.9}, "FE": {"MAG": 4.0, "U": 4.0},
        "CO": {"MAG": 3.0, "U": 4.5}, "NI": {"MAG": 2.0, "U": 6.0}, "CU": {"MAG": 1.0, "U": 4.0},
        "ZN": {"MAG": 0.0, "U": 0.0}, "Y":  {"MAG": 1.0, "U": 2.0}, "ZR": {"MAG": 2.0, "U": 2.5},
        "NB": {"MAG": 3.0, "U": 1.5}, "MO": {"MAG": 3.0, "U": 0.0}, "TC": {"MAG": 5.0, "U": 1.0},
        "RU": {"MAG": 4.0, "U": 2.0}, "RH": {"MAG": 3.0, "U": 2.5}, "PD": {"MAG": 0.0, "U": 0.0},
        "AG": {"MAG": 1.0, "U": 1.5}, "CD": {"MAG": 0.0, "U": 0.0}, "LU": {"MAG": 0.0, "U": 0.0},
        "HF": {"MAG": 2.0, "U": 2.0}, "TA": {"MAG": 3.0, "U": 2.0}, "W":  {"MAG": 4.0, "U": 0.0},
        "RE": {"MAG": 5.0, "U": 1.5}, "OS": {"MAG": 4.0, "U": 2.0}, "IR": {"MAG": 3.0, "U": 3.0},
        "PT": {"MAG": 0.0, "U": 0.0}, "AU": {"MAG": 1.0, "U": 1.0}, "HG": {"MAG": 0.0, "U": 0.0}
    }
    
    active_tm_configs = {}
    for elem in detected_elements:
        if elem in transition_metals_master:
            active_tm_configs[elem] = transition_metals_master[elem].copy()
            
    spin_choice = input("\n1. 是否考虑自旋极化 (UKS)? [y/n, 默认y]: ").strip().lower()
    consider_spin = False if spin_choice == 'n' else True
    
    if consider_spin and active_tm_configs:
        print("\n--------------------------------------------------------------")
        print(" 📊 检测到当前单胞包含以下过渡金属元素（已自动关联默认黄金值）:")
        print(" 元素   | 默认初始磁矩 (MAGNETIZATION) | 默认 Hubbard U (U_MINUS_J) [eV]")
        print(" -------+----------------------------+------------------------")
        for elem in active_tm_configs:
            print(f"  {elem:<5} | {active_tm_configs[elem]['MAG']:<26} | {active_tm_configs[elem]['U']:<22}")
        print("--------------------------------------------------------------")
        
        use_default = input("2. 是否直接沿用上述默认的 Hubbard U 与磁矩配置? [y/n, 默认y]: ").strip().lower()
        if use_default == 'n':
            print("\n[手动微调调校区] 请逐个配置数值（💡若直接按回车，将自动采用上述默认值）:")
            for elem in active_tm_configs:
                mag_in = input(f" -> 【{elem}】的初始磁矩 MAGNETIZATION (回车默认 {active_tm_configs[elem]['MAG']}): ").strip()
                u_in = input(f" -> 【{elem}】的 Hubbard U [eV] (回车默认 {active_tm_configs[elem]['U']}): ").strip()
                if mag_in:
                    try: active_tm_configs[elem]["MAG"] = float(mag_in)
                    except ValueError: pass
                if u_in:
                    try: active_tm_configs[elem]["U"] = float(u_in)
                    except ValueError: pass

        total_unpaired_electrons = 0
        print("\n[物理账本同步] 正在依据最终配置自适应核算整胞未成对电子配额:")
        for tm_elem, cfg in active_tm_configs.items():
            count = element_counts[tm_elem]
            unpaired_per_atom = cfg["MAG"]
            contrib = count * unpaired_per_atom
            total_unpaired_electrons += contrib
            print(f"  -> 元素 【{tm_elem:<2}】: {count:>3} 个原子 × 自定义磁矩 {unpaired_per_atom} = 贡献 {contrib:>4} 个自旋步")
            
        calculated_multiplicity = int(total_unpaired_electrons) + 1
        if calculated_multiplicity < 1: calculated_multiplicity = 1
        print(f" 🔥 [公式锁死成功] 依据量子化学自旋规则，自动锁死 MULTIPLICITY = {calculated_multiplicity}")
    else:
        calculated_multiplicity = 1

    # 精度门禁大闸交互控制面板
    print("\n--------------------------------------------------------------")
    print(" 🛠️  [高精精度大闸配置面板] 为 cell_opt 注入高阶控制流控制线:")
    print("--------------------------------------------------------------")
    max_iter_input = input("  -> 请输入变胞优化最大几何迭代步数 MAX_ITER     [直接回车默认 200]: ").strip() or "200"
    
    eps_scf_ev_raw = input("  -> 请输入电子自洽步收敛判定精度 EPS_SCF (单位: eV) [直接回车默认 1.0E-5]: ").strip() or "1.0E-5"
    try:
        eps_scf_ev = float(eps_scf_ev_raw)
    except ValueError:
        print("     ⚠️  输入格式有误，自动退化至系统推荐默认值: 1.0E-5 eV")
        eps_scf_ev = 1.0e-5
    
    eps_scf_hartree = eps_scf_ev / 27.2114
    eps_scf_input = f"{eps_scf_hartree:.2E}"
    print(f"     ➔ [单位转换对账]: {eps_scf_ev_raw} eV ──自动换装──> {eps_scf_input} Hartree")
    
    max_scf_input  = input("  -> 请输入电子自洽最大迭代步数 MAX_SCF         [直接回车默认 500]: ").strip() or "500"
    
    print("  -> 请选择电子步自洽求解算法控制策略:")
    print("     [1] 稳健高级 OT (轨道变换器-适用于绝缘体/宽带隙半导体/部分磁性绝热体系)")
    print("     [2] 显式对角化 + 费米金属 Smear 调校 (适用于纯金属/窄带隙导体/金属间化合物)")
    scf_algo_choice = input("     请输入选项序号 (1/2, 默认1): ").strip() or "1"
    
    t_smear_input = "580"
    if scf_algo_choice == "2":
        t_smear_input = input("     -> 请输入电子温度 ELECTRONIC_TEMPERATURE [K] [直接回车默认 580 (对应 0.05 eV)]: ").strip() or "580"
    
    print("\n  -> 请配置变胞几何优化的收敛标准矩阵（&CELL_OPT）:")
    print("     💡 可输入具体期望的残余力收敛卡点线（如 0.05 或 0.03，单位: eV/Å），系统自动换算 4 项精密门禁。")
    conv_input = input("  -> 请输入选择/数值 [直接回车默认 0.05]: ").strip().lower()

    if conv_input == 'n':
        max_force = input("     -> 请输入最大残余受力 MAX_FORCE    (建议 1.0E-3): ").strip() or "1.0E-3"
        rms_force = input("     -> 请输入均方根残余受力 RMS_FORCE  (建议 6.5E-4): ").strip() or "6.5E-4"
        max_dr    = input("     -> 请输入最大坐标位移 MAX_DR       (建议 4.4E-4): ").strip() or "4.4E-4"
        rms_dr    = input("     -> 请输入均方根坐标位移 RMS_DR     (建议 2.2E-4): ").strip() or "2.2E-4"
    else:
        target_ev = 0.05
        if conv_input:
            try: target_ev = float(conv_input)
            except ValueError: target_ev = 0.05
        
        if abs(target_ev - 0.05) < 1e-5:
            max_force, rms_force, max_dr, rms_dr = "1.0E-3", "6.5E-4", "4.4E-4", "2.2E-4"
        else:
            max_force_val = target_ev / 51.422067
            max_force, rms_force = f"{max_force_val:.2E}", f"{(max_force_val / 1.5):.2E}"
            max_dr, rms_dr = f"{(max_force_val / 2.25):.2E}", f"{(max_force_val / 4.5):.2E}"

    print("\n[📢 管道启动] 正在调用绝对路径加载 POSCAR 并推入 Multiwfn 控制管线...")
    commands = [poscar_abs_path, "cp2k", cell_opt_inp_abs_path, "-1", "4", "0", "q"]
    input_stream = "\n".join(commands) + "\n"
    try:
        subprocess.run(["bash", "-ic", "Multiwfn"], input=input_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"[错误] Multiwfn 自动后台交互管道爆裂: {str(e)}"); sys.exit(1)
        
    if not os.path.exists(cell_opt_inp_abs_path):
        print(f"[错误] Multiwfn 未能成功写出目标控制流 {cell_opt_inp_abs_path}"); sys.exit(1)
        
    with open(cell_opt_inp_abs_path, 'r', encoding='utf-8') as f: geo_lines = f.readlines()
    
    # =========================================================================
    # 🧠 [核心增补防线]：电子自洽自适应自旋对账与奇偶校验大闸
    # =========================================================================
    q_map = {}
    fallback_q = {
        "H": 1, "LI": 3, "BE": 2, "B": 3, "C": 4, "N": 5, "O": 6, "F": 7,
        "NA": 9, "MG": 2, "AL": 3, "SI": 4, "P": 5, "S": 6, "CL": 7,
        "K": 9, "CA": 10, "SC": 11, "TI": 12, "V": 13, "CR": 14, "MN": 15, "FE": 16,
        "CO": 17, "NI": 18, "CU": 11, "ZN": 12, "CS": 9, "MO": 14, "W": 14
    }
    
    tmp_kind = None
    for line in geo_lines:
        cl = line.strip().upper()
        if cl.startswith("&KIND"):
            parts = cl.split()
            if len(parts) > 1: tmp_kind = parts[1]
        elif cl.startswith("&END KIND"):
            tmp_kind = None
        elif tmp_kind and "POTENTIAL" in cl:
            match_q = re.search(r'-Q(\d+)', cl)
            if match_q:
                q_map[tmp_kind] = int(match_q.group(1))

    for elem in detected_elements:
        if elem not in q_map:
            q_map[elem] = fallback_q.get(elem, 0)

    total_valence_electrons = sum(q_map.get(elem, 0) * count for elem, count in element_counts.items())
    
    print("\n[📢 电子对账单] 正在核对全胞总价电子数的自旋奇偶契合度:")
    print(f"  -> 全胞总价电子数 (Total Valence Electrons) = {total_valence_electrons}")
    print(f"  -> 初始拟定自旋多重度 (Initial MULTIPLICITY) = {calculated_multiplicity}")
    
    # 物理防线判定：总价电子数与多重度之和必须为奇数（即同奇或同偶，以保持合法占有）
    if (total_valence_electrons + calculated_multiplicity) % 2 != 1:
        old_mult = calculated_multiplicity
        calculated_multiplicity += 1
        print(f"  ⚠️  [奇偶死锁触发] 检测到总价电子数与多重度奇偶性冲突（会导致 CP2K LSD Abort）！")
        print(f"     🚀 脚本已自动执行量子修正：MULTIPLICITY 强行由 {old_mult} 调整为 ──> {calculated_multiplicity}")
    else:
        print(f"  🎉 [校验通过] 总价电子数与多重度奇偶性完全匹配，物理置信度 100%。")

    final_geo_lines = []
    current_kind = None
    skip_scf_block = False
    skip_cell_opt_block = False
    idx = 0
    
    while idx < len(geo_lines):
        line = geo_lines[idx]
        cleaned = line.strip().upper()
        
        if cleaned.startswith("&FORCE_EVAL") and not cleaned.startswith("&END"):
            final_geo_lines.append(line)
            final_geo_lines.append("  STRESS_TENSOR ANALYTICAL\n")
            idx += 1; continue
            
        if cleaned.startswith('&STRESS_TENSOR'):
            while idx < len(geo_lines) and not geo_lines[idx].strip().upper().startswith('&END STRESS_TENSOR'): idx += 1
            idx += 1; continue
        if 'STRESS_TENSOR' in cleaned: idx += 1; continue
        
        if cleaned.startswith("&SCF") and not cleaned.startswith("&END"):
            skip_scf_block = True
            if scf_algo_choice == "2":  # 显式对角化 + 金属 Smear 防线
                final_geo_lines.append("    &SCF\n")
                final_geo_lines.append("      &OT OFF\n      &END OT\n")
                final_geo_lines.append("      SCF_GUESS ATOMIC\n")
                final_geo_lines.append(f"      EPS_SCF  {eps_scf_input}\n")
                final_geo_lines.append(f"      MAX_SCF  {max_scf_input}\n")
                final_geo_lines.append("      ADDED_MOS 200\n")
                final_geo_lines.append("      &SMEAR ON\n")
                final_geo_lines.append("        METHOD FERMI_DIRAC\n")
                final_geo_lines.append(f"        ELECTRONIC_TEMPERATURE [K] {t_smear_input}\n")
                final_geo_lines.append("      &END SMEAR\n")
                final_geo_lines.append("      &MIXING\n")
                final_geo_lines.append("        METHOD BROYDEN_MIXING\n")
                final_geo_lines.append("        ALPHA 0.03\n")
                final_geo_lines.append("        NBROYDEN 8\n")
                final_geo_lines.append("      &END MIXING\n")
                final_geo_lines.append("    &END SCF\n")
            else:  # 黄金稳健常规 OT DIIS 大循环
                final_geo_lines.append("    &SCF\n")
                final_geo_lines.append("      SCF_GUESS ATOMIC\n")
                final_geo_lines.append(f"      MAX_SCF {max_scf_input}\n")
                final_geo_lines.append(f"      EPS_SCF {eps_scf_input}\n")
                final_geo_lines.append("      &OT ON\n")
                final_geo_lines.append("        MINIMIZER DIIS\n")
                final_geo_lines.append("        PRECONDITIONER FULL_SINGLE_INVERSE\n")
                final_geo_lines.append("      &END OT\n")
                final_geo_lines.append("      &OUTER_SCF\n")
                final_geo_lines.append("        MAX_SCF 10\n")
                final_geo_lines.append(f"        EPS_SCF {eps_scf_input}\n")
                final_geo_lines.append("      &END OUTER_SCF\n")
                final_geo_lines.append("    &END SCF\n")
            idx += 1; continue
            
        if skip_scf_block:
            if cleaned.startswith("&END SCF"): skip_scf_block = False
            idx += 1; continue
            
        if cleaned.startswith("&CELL_OPT") and not cleaned.startswith("&END"):
            skip_cell_opt_block = True
            final_geo_lines.append("  &CELL_OPT\n")
            final_geo_lines.append(f"    MAX_ITER {max_iter_input}\n")
            final_geo_lines.append("    OPTIMIZER BFGS\n")
            final_geo_lines.append(f"    MAX_DR {max_dr}\n")
            final_geo_lines.append(f"    RMS_DR {rms_dr}\n")
            final_geo_lines.append(f"    MAX_FORCE {max_force}\n")
            final_geo_lines.append(f"    RMS_FORCE {rms_force}\n")
            final_geo_lines.append("  &END CELL_OPT\n")
            idx += 1; continue
            
        if skip_cell_opt_block:
            if cleaned.startswith("&END CELL_OPT"): skip_cell_opt_block = False
            idx += 1; continue

        if cleaned.startswith("&KIND"):
            parts = cleaned.split()
            if len(parts) > 1: current_kind = parts[1].upper()
            final_geo_lines.append(line)
            idx += 1; continue
        if current_kind and cleaned.startswith("&END KIND"):
            if consider_spin and current_kind in active_tm_configs:
                cfg = active_tm_configs[current_kind]
                if cfg["MAG"] > 0: final_geo_lines.append(f"      MAGNETIZATION {cfg['MAG']}\n")
                if cfg["U"] > 0:
                    final_geo_lines.append("      &DFT_PLUS_U\n        L 2\n")
                    final_geo_lines.append(f"        U_MINUS_J [eV] {cfg['U']}\n      &END DFT_PLUS_U\n")
            current_kind = None
            final_geo_lines.append(line)
            idx += 1; continue
            
        if cleaned.startswith("BASIS_SET_FILE_NAME"):
            final_geo_lines.append("    BASIS_SET_FILE_NAME  /home/user/conda3/cp2k-2025.1/data/BASIS_MOLOPT\n"); idx += 1; continue
        if cleaned.startswith("POTENTIAL_FILE_NAME"):
            final_geo_lines.append("    POTENTIAL_FILE_NAME  /home/user/conda3/cp2k-2025.1/data/POTENTIAL\n"); idx += 1; continue
        if cleaned.startswith("CUTOFF"):
            final_geo_lines.append("    CUTOFF  500\n"); idx += 1; continue
        if cleaned.startswith("REL_CUTOFF"):
            final_geo_lines.append("    REL_CUTOFF  60\n"); idx += 1; continue
        if cleaned.startswith("CHARGE"):
            final_geo_lines.append("    CHARGE        0\n"); idx += 1; continue
        if cleaned.startswith("MULTIPLICITY"):
            final_geo_lines.append(f"    MULTIPLICITY  {calculated_multiplicity}\n")
            final_geo_lines.append(f"    UKS {' .TRUE.' if consider_spin else ' .FALSE.'}\n")
            idx += 1; continue
        if cleaned.startswith("UKS"):
            idx += 1; continue
            
        final_geo_lines.append(line)
        idx += 1
        
    with open(cell_opt_inp_abs_path, 'w', encoding='utf-8') as f: f.writelines(final_geo_lines)
    print("\n" + "="*50 + f"\n🎉 全胞变胞晶格优化配置重组成功！\n -> 完全体高精脚本路径 : {cell_opt_inp_abs_path}\n" + "="*50)

def run_geo_opt_workflow():
    print("\n==================================================")
    print("     工作流 4 (geo_opt): POSCAR 生成与 1对1精准置换    ")
    print("==================================================")
    optimized_atoms = parse_last_frame(".")
    if optimized_atoms is None: sys.exit(1)
    poscar_name = "POSCAR"; ase_write(poscar_name, optimized_atoms, format="vasp", direct=True)
    
    pwd = os.getcwd(); poscar_abs_path = os.path.join(pwd, poscar_name); geo_opt_inp_abs_path = os.path.join(pwd, "geo_opt.inp")
    template_filename = [f for f in glob.glob("*.inp") if "geo_opt" not in f.lower() and "cell_opt" not in f.lower() and "neb" not in f.lower()][0]
    
    target_keywords = ["BASIS_SET_FILE_NAME", "POTENTIAL_FILE_NAME", "REL_CUTOFF", "CUTOFF", "UKS", "CHARGE", "MULTIPLICITY", "MAX_ITER", "MAX_DR", "RMS_DR", "MAX_FORCE", "RMS_FORCE"]
    template_keywords = {}; scf_block = []; in_scf = False
    
    with open(template_filename, 'r', encoding='utf-8') as f:
        for line in f:
            cleaned = line.strip().upper()
            for kw in target_keywords:
                if kw in cleaned: template_keywords[kw] = line; break
            if cleaned.startswith('&SCF') and not cleaned.startswith('&END'): in_scf = True; scf_block.append(line); continue
            if in_scf:
                scf_block.append(line)
                if cleaned.startswith('&END SCF'): in_scf = False

    print("\n[🤖 后台处理中] Multiwfn 正在静默对齐单胞控制流...")
    commands = [poscar_abs_path, "cp2k", geo_opt_inp_abs_path, "-1", "3", "0", "q"]
    input_stream = "\n".join(commands) + "\n"
    try: 
        subprocess.run(["bash", "-ic", "Multiwfn"], input=input_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception: sys.exit(1)
        
    with open(geo_opt_inp_abs_path, 'r', encoding='utf-8') as f: geo_lines = f.readlines()
    final_geo_lines = []; UKS_injected = False; idx = 0
    while idx < len(geo_lines):
        line = geo_lines[idx]; cleaned = line.strip().upper()
        if cleaned.startswith('&STRESS_TENSOR'):
            while idx < len(geo_lines) and not geo_lines[idx].strip().upper().startswith('&END STRESS_TENSOR'): idx += 1
            idx += 1; continue
        if 'STRESS_TENSOR' in cleaned: idx += 1; continue
        if cleaned.startswith('&SCF') and not cleaned.startswith('&END'):
            if scf_block: final_geo_lines.extend(scf_block)
            else: final_geo_lines.append(line)
            idx += 1
            while idx < len(geo_lines):
                if geo_lines[idx].strip().upper().startswith('&END SCF'): break
                idx += 1
            idx += 1; continue
        matched_kw = None
        for kw in target_keywords:
            if kw in cleaned: matched_kw = kw; break
        if matched_kw and matched_kw in template_keywords:
            final_geo_lines.append(template_keywords[matched_kw])
            if matched_kw == "UKS": UKS_injected = True
        else:
            final_geo_lines.append(line)
            if "MULTIPLICITY" in cleaned and not UKS_injected and "UKS" in template_keywords:
                final_geo_lines.append(template_keywords["UKS"]); UKS_injected = True
        idx += 1
    with open(geo_opt_inp_abs_path, 'w', encoding='utf-8') as f: f.writelines(final_geo_lines)
    print("🎉 固定单胞高精度输入控制流 geo_opt.inp 组装完毕！")