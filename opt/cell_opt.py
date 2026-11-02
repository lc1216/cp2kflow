import os
import sys
import re
import subprocess
from common import ase_read, ase_write  #
from basis_sets import (ACTINIDES, LANTHANIDES, LANTHANIDE_MAGNETIZATION, q_of,
                        resolve_protocol)  #

def run_cell_opt_workflow():
    print("\n==================================================")
    print("     工作流: cell_opt 全胞优化生成与高精自旋配置      ")
    print("==================================================")
    pwd = os.getcwd()  #[cite: 7]
    poscar_abs_path = os.path.join(pwd, "POSCAR")  #[cite: 7]
    cell_opt_inp_abs_path = os.path.join(pwd, "cell_opt.inp")  #[cite: 7]
    
    if not os.path.exists(poscar_abs_path):  #[cite: 7]
        print(f"[错误] 无法建立全胞优化！当前目录下缺失必备结构 POSCAR 文件！")  #[cite: 7]
        sys.exit(1)  #[cite: 7]
        
    optimized_atoms_for_elements = ase_read(poscar_abs_path)  #[cite: 7]
    all_symbols = optimized_atoms_for_elements.get_chemical_symbols()  #[cite: 7]
    element_counts = {}  #[cite: 7]
    for sym in all_symbols:  #[cite: 7]
        sym_up = sym.upper()  #[cite: 7]
        element_counts[sym_up] = element_counts.get(sym_up, 0) + 1  #[cite: 7]
    detected_elements = list(element_counts.keys())  #[cite: 7]
    
    print("\n--------------------------------------------------------------")
    print(" 📄 伪势与基组协议集配置面板 (UZH / GTH):")
    print("     [1] UZH 协议集 (BASIS_MOLOPT_UZH + POTENTIAL_UZH)")
    print("     [2] GTH 常规集 (BASIS_MOLOPT + POTENTIAL；镧系按自旋自动选 LnPP1/LnPP2) [默认]")
    print("--------------------------------------------------------------")
    protocol_choice = input("1. 请选择协议集类型序号 [1/2, 默认2]: ").strip() or "2"  #[cite: 7]
    use_uzh = (protocol_choice != "2")  #[cite: 7]
    if use_uzh:
        print("     ➔ [协议集锁定]: UZH 协议（基组/赝势均来自 UZH 库）。")
    else:
        print("     ➔ [协议集锁定]: GTH 常规集；镧系元素将按是否自旋自动切换 LnPP1/LnPP2。")
        
    transition_metals_master = {  #[cite: 7]
        "SC": {"MAG": 1.0, "U": 1.5}, "TI": {"MAG": 1.0, "U": 2.0}, "V":  {"MAG": 2.0, "U": 2.0},  #[cite: 7]
        "CR": {"MAG": 4.0, "U": 2.5}, "MN": {"MAG": 5.0, "U": 3.0}, "FE": {"MAG": 4.0, "U": 3.0},  #[cite: 7]
        "CO": {"MAG": 3.0, "U": 3.3}, "NI": {"MAG": 2.0, "U": 3.5}, "CU": {"MAG": 1.0, "U": 3.0},  #[cite: 7]
        "ZN": {"MAG": 0.0, "U": 0.0}, "Y":  {"MAG": 1.0, "U": 1.5}, "ZR": {"MAG": 2.0, "U": 2.0},  #[cite: 7]
        "NB": {"MAG": 3.0, "U": 1.5}, "MO": {"MAG": 3.0, "U": 0.0}, "TC": {"MAG": 5.0, "U": 1.0},  #[cite: 7]
        "RU": {"MAG": 4.0, "U": 1.5}, "RH": {"MAG": 3.0, "U": 2.0}, "PD": {"MAG": 0.0, "U": 0.0},  #[cite: 7]
        "AG": {"MAG": 1.0, "U": 1.0}, "CD": {"MAG": 0.0, "U": 0.0}, "LU": {"MAG": 0.0, "U": 0.0},  #[cite: 7]
        "HF": {"MAG": 2.0, "U": 1.5}, "TA": {"MAG": 3.0, "U": 1.5}, "W":  {"MAG": 4.0, "U": 0.0},  #[cite: 7]
        "RE": {"MAG": 5.0, "U": 1.0}, "OS": {"MAG": 4.0, "U": 1.5}, "IR": {"MAG": 3.0, "U": 2.0},  #[cite: 7]
        "PT": {"MAG": 0.0, "U": 0.0}, "AU": {"MAG": 1.0, "U": 1.0}, "HG": {"MAG": 0.0, "U": 0.0}  #[cite: 7]
    }
    
    active_tm_configs = {}  #[cite: 7]
    for elem in detected_elements:  #[cite: 7]
        if elem in transition_metals_master:  #[cite: 7]
            active_tm_configs[elem] = transition_metals_master[elem].copy()  #[cite: 7]
            
    spin_choice = input("\n2. 是否考虑自旋极化 (UKS)? [y/n, 默认y]: ").strip().lower()  #[cite: 7]
    consider_spin = False if spin_choice == 'n' else True  #[cite: 7]

    # 按「协议 + 元素 + 自旋」解析基组/赝势文件与镧系/锕系条目
    ln_elements = sorted(e for e in detected_elements if e in LANTHANIDES)  #[cite: 7]
    ac_elements = sorted(e for e in detected_elements if e in ACTINIDES)  #[cite: 7]
    try:
        protocol = resolve_protocol(
            ln_elements,
            use_uzh=use_uzh,
            consider_spin=consider_spin,
            work_dir=pwd,
            ac_elements=ac_elements,
        )
    except Exception as exc:
        print(f"\n[错误] 基组/赝势解析失败: {exc}")
        print("       请检查 CP2K 数据目录（默认 /home/user/conda3/cp2k-2025.1/data）或用 CP2K_DATA_DIR 指定。")
        sys.exit(1)
    print("\n" + protocol.summary())

    if ln_elements:
        print(f"  -> 检测到镧系元素: {', '.join(ln_elements)} "
              f"({'4f 在价层' if (not use_uzh and consider_spin) else '4f 在芯里' if not use_uzh else 'UZH 协议'})")

    active_ac_mag = {}  #[cite: 7]
    if ac_elements:
        print(f"  -> 检测到锕系元素: {', '.join(ac_elements)}（已加入 BASIS_MOLOPT_AcPP1 + AcPP1_POTENTIALS）")
        if consider_spin:
            print("     锕系磁矩不会自动猜测；如已知初始 MAGNETIZATION 可在此填写（0 = 不写）:")
            for ac_elem in ac_elements:  #[cite: 7]
                raw_mag = input(f"     -> 【{ac_elem}】初始磁矩 [默认 0]: ").strip()  #[cite: 7]
                try:
                    active_ac_mag[ac_elem] = float(raw_mag) if raw_mag else 0.0  #[cite: 7]
                except ValueError:
                    active_ac_mag[ac_elem] = 0.0  #[cite: 7]
    
    if consider_spin and (active_tm_configs or ln_elements or ac_elements):  #[cite: 7]
        if active_tm_configs:
            print("\n--------------------------------------------------------------")
            print(" 📊 检测到当前单胞包含以下过渡金属元素（已自动关联默认黄金值）:")
            print(" 元素   | 默认初始磁矩 (MAGNETIZATION) | 默认 Hubbard U (U_MINUS_J) [eV]")
            print(" -------+----------------------------+------------------------")
            for elem in active_tm_configs:  #[cite: 7]
                print(f"  {elem:<5} | {active_tm_configs[elem]['MAG']:<26} | {active_tm_configs[elem]['U']:<22}")  #[cite: 7]
            print("--------------------------------------------------------------")

            use_default = input("3. 是否直接沿用上述默认的 Hubbard U 与磁矩配置? [y/n, 默认y]: ").strip().lower()  #[cite: 7]
            if use_default == 'n':  #[cite: 7]
                print("\n[手动微调调校区] 请逐个配置数值（💡若直接按回车，将自动采用上述默认值）:")
                for elem in active_tm_configs:  #[cite: 7]
                    mag_in = input(f" -> 【{elem}】的初始磁矩 MAGNETIZATION (回车默认 {active_tm_configs[elem]['MAG']}): ").strip()  #[cite: 7]
                    u_in = input(f" -> 【{elem}】的 Hubbard U [eV] (回车默认 {active_tm_configs[elem]['U']}): ").strip()  #[cite: 7]
                    if mag_in:  #[cite: 7]
                        try: active_tm_configs[elem]["MAG"] = float(mag_in)  #[cite: 7]
                        except ValueError: pass  #[cite: 7]
                    if u_in:  #[cite: 7]
                        try: active_tm_configs[elem]["U"] = float(u_in)  #[cite: 7]
                        except ValueError: pass  #[cite: 7]

        total_unpaired_electrons = 0  #[cite: 7]
        print("\n[物理账本同步] 正在依据最终配置自适应核算整胞未成对电子配额:")
        for tm_elem, cfg in active_tm_configs.items():  #[cite: 7]
            count = element_counts[tm_elem]  #[cite: 7]
            unpaired_per_atom = cfg["MAG"]  #[cite: 7]
            contrib = count * unpaired_per_atom  #[cite: 7]
            total_unpaired_electrons += contrib  #[cite: 7]
            print(f"  -> 元素 【{tm_elem:<2}】: {count:>3} 个原子 × 自定义磁矩 {unpaired_per_atom} = 贡献 {contrib:>4} 个自旋步")  #[cite: 7]

        for ln_elem in ln_elements:  #[cite: 7]
            count = element_counts[ln_elem]  #[cite: 7]
            unpaired_per_atom = LANTHANIDE_MAGNETIZATION.get(ln_elem, 0.0)  #[cite: 7]
            contrib = count * unpaired_per_atom  #[cite: 7]
            total_unpaired_electrons += contrib  #[cite: 7]
            print(f"  -> 镧系 【{ln_elem:<2}】: {count:>3} 个原子 × Hund 磁矩 {unpaired_per_atom} = 贡献 {contrib:>4} 个自旋步")  #[cite: 7]

        for ac_elem in ac_elements:  #[cite: 7]
            count = element_counts[ac_elem]  #[cite: 7]
            unpaired_per_atom = active_ac_mag.get(ac_elem, 0.0)  #[cite: 7]
            contrib = count * unpaired_per_atom  #[cite: 7]
            total_unpaired_electrons += contrib  #[cite: 7]
            print(f"  -> 锕系 【{ac_elem:<2}】: {count:>3} 个原子 × 指定磁矩 {unpaired_per_atom} = 贡献 {contrib:>4} 个自旋步")  #[cite: 7]

        calculated_multiplicity = int(total_unpaired_electrons) + 1  #[cite: 7]
        if calculated_multiplicity < 1: calculated_multiplicity = 1  #[cite: 7]
        print(f" 🔥 [公式锁死成功] 依据量子化学自旋规则，自动锁死 MULTIPLICITY = {calculated_multiplicity}")  #[cite: 7]
    else:
        calculated_multiplicity = 1  #[cite: 7]

    print("\n--------------------------------------------------------------")
    print(" ⚛️  色散校正 (Van der Waals / Dispersion Correction) 配置面板:")
    print("     [1] DFT-D3 (零阻尼 DFTD3 - 经典稳健，默认推荐)")
    print("     [2] DFT-D3(BJ) (Becke-Johnson 阻尼 - 改善短程接触表现)")
    print("     [3] DFT-D4 (电荷相关色散校正)")
    print("     [4] 不开启色散校正 (NONE)")
    print("--------------------------------------------------------------")
    disp_choice = input("4. 请选择色散校正类型序号 [1/2/3/4, 默认1]: ").strip() or "1"  #[cite: 7]

    print("\n--------------------------------------------------------------")
    print(" 🛠️  [高精精度大闸配置面板] 为 cell_opt 注入高阶控制流控制线:")
    print("--------------------------------------------------------------")
    max_iter_input = input("  -> 请输入变胞优化最大几何迭代步数 MAX_ITER     [直接回车默认 200]: ").strip() or "200"  #[cite: 7]
    trust_radius_input = input("  -> 请输入离子步最大步长限制 TRUST_RADIUS (单位: Angstrom) [直接回车默认 0.1]: ").strip() or "0.1"  #[cite: 7]
    
    eps_scf_ev_raw = input("  -> 请输入电子自洽步收敛判定精度 EPS_SCF (单位: eV) [直接回车默认 1.0E-5]: ").strip() or "1.0E-5"  #[cite: 7]
    try:
        eps_scf_ev = float(eps_scf_ev_raw)  #[cite: 7]
    except ValueError:
        print("     ⚠️  输入格式有误，自动退化至系统推荐默认值: 1.0E-5 eV")  #[cite: 7]
        eps_scf_ev = 1.0e-5  #[cite: 7]
    
    eps_scf_hartree = eps_scf_ev / 27.2114  #[cite: 7]
    eps_scf_input = f"{eps_scf_hartree:.2E}"  #[cite: 7]
    print(f"     ➔ [单位转换对账]: {eps_scf_ev_raw} eV ──自动换装──> {eps_scf_input} Hartree")  #[cite: 7]
    
    max_scf_input  = input("  -> 请输入电子自洽最大迭代步数 MAX_SCF         [直接回车默认 500]: ").strip() or "500"  #[cite: 7]
    
    print("\n  -> 请选择电子步自洽求解算法控制策略:")
    print("     [1] 稳健高级 OT (轨道变换器-适用于绝缘体/宽带隙半导体/部分磁性绝热体系)")
    print("     [2] 显式对角化 + 费米金属 Smear 调校 (适用于纯金属/窄带隙导体/金属间化合物)")
    scf_algo_choice = input("     请输入选项序号 (1/2, 默认1): ").strip() or "1"  #[cite: 7]
    
    ot_minimizer = "DIIS"  #[cite: 7]
    t_smear_input = "580"  #[cite: 7]
    
    if scf_algo_choice == "1":  #[cite: 7]
        print("     -> 请为高级 OT 轨道变换器配置加速求解器:")
        print("        [1] DIIS (传统外推加速-收敛极快，但极端几何形变步下易突发 Singular Matrix 风险)")
        print("        [2] CG   (共轭梯度法-数学上绝对免疫奇异矩阵死锁，适用于困难杂化步)")
        ot_opt_choice = input("        请输入子选项序号 (1/2, 默认1): ").strip() or "1"  #[cite: 7]
        if ot_opt_choice == "2":   #[cite: 7]
            ot_minimizer = "CG"  #[cite: 7]
        print(f"     ➔ [模式锁死]: 已配置高级 OT 计算 network，MINIMIZER 设为 {ot_minimizer} (锁死纯 Gamma 采样)。")  #[cite: 7]
    elif scf_algo_choice == "2":  #[cite: 7]
        t_smear_input = input("     -> 请输入电子温度 ELECTRONIC_TEMPERATURE [K] [直接回车默认 580 (对应 0.05 eV)]: ").strip() or "580"  #[cite: 7]
        print(f"     ➔ [模式锁死]: 已配置显式对角化引擎 (锁死纯 Gamma 采样)。")  #[cite: 7]
    
    print("\n  -> 请配置变胞几何优化的收敛标准矩阵（&CELL_OPT）:")
    print("     💡 可输入具体期望的残余力收敛卡点线（如 0.05 或 0.03，单位: eV/Å），系统自动换算 4 项精密门禁。")
    conv_input = input("  -> 请输入选择/数值 [直接回车默认 0.05]: ").strip().lower()  #[cite: 7]

    if conv_input == 'n':  #[cite: 7]
        max_force = input("     -> 请输入最大残余受力 MAX_FORCE    (建议 1.0E-3): ").strip() or "1.0E-3"  #[cite: 7]
        rms_force = input("     -> 请输入均方根残余受力 RMS_FORCE  (建议 6.5E-4): ").strip() or "6.5E-4"  #[cite: 7]
        max_dr    = input("     -> 请输入最大坐标位移 MAX_DR       (建议 4.4E-4): ").strip() or "4.4E-4"  #[cite: 7]
        rms_dr    = input("     -> 请输入均方根坐标位移 RMS_DR     (建议 2.2E-4): ").strip() or "2.2E-4"  #[cite: 7]
    else:
        target_ev = 0.05  #[cite: 7]
        if conv_input:  #[cite: 7]
            try: target_ev = float(conv_input)  #[cite: 7]
            except ValueError: target_ev = 0.05  #[cite: 7]
        
        if abs(target_ev - 0.05) < 1e-5:  #[cite: 7]
            max_force, rms_force, max_dr, rms_dr = "1.0E-3", "6.5E-4", "4.4E-4", "2.2E-4"  #[cite: 7]
        else:
            max_force_val = target_ev / 51.422067  #[cite: 7]
            max_force, rms_force, max_dr, rms_dr = f"{max_force_val:.2E}", f"{(max_force_val / 1.5):.2E}", f"{(max_force_val / 2.25):.2E}", f"{(max_force_val / 4.5):.2E}"  #[cite: 7]

    print("\n[📢 管道启动] 正在调用绝对路径加载 POSCAR 并推入 Multiwfn 控制管线...")
    commands = [poscar_abs_path, "cp2k", cell_opt_inp_abs_path, "-1", "4", "0", "q"]  #[cite: 7]
    input_stream = "\n".join(commands) + "\n"  #[cite: 7]
    try:
        subprocess.run(["bash", "-ic", "Multiwfn"], input=input_stream, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  #[cite: 7]
    except Exception as e:
        print(f"[错误] Multiwfn 自动后台交互管道爆裂: {str(e)}"); sys.exit(1)  #[cite: 7]
        
    if not os.path.exists(cell_opt_inp_abs_path):  #[cite: 7]
        print(f"[错误] Multiwfn 未能成功写出目标控制流 {cell_opt_inp_abs_path}"); sys.exit(1)  #[cite: 7]
        
    with open(cell_opt_inp_abs_path, 'r', encoding='utf-8') as f: geo_lines = f.readlines()  #[cite: 7]
    
    q_map = {}  #[cite: 7]
    fallback_q = {  #[cite: 7]
        "H": 1, "LI": 3, "BE": 2, "B": 3, "C": 4, "N": 5, "O": 6, "F": 7,  #[cite: 7]
        "NA": 9, "MG": 2, "AL": 3, "SI": 4, "P": 5, "S": 6, "CL": 7,  #[cite: 7]
        "K": 9, "CA": 10, "SC": 11, "TI": 12, "V": 13, "CR": 14, "MN": 15, "FE": 16,  #[cite: 7]
        "CO": 17, "NI": 18, "CU": 11, "ZN": 12, "CS": 9, "MO": 14, "W": 14  #[cite: 7]
    }
    
    tmp_kind = None  #[cite: 7]
    for line in geo_lines:  #[cite: 7]
        cl = line.strip().upper()  #[cite: 7]
        if cl.startswith("&KIND"):  #[cite: 7]
            parts = cl.split()  #[cite: 7]
            if len(parts) > 1: tmp_kind = parts[1]  #[cite: 7]
        elif cl.startswith("&END KIND"):  #[cite: 7]
            tmp_kind = None  #[cite: 7]
        elif tmp_kind and "POTENTIAL" in cl:  #[cite: 7]
            match_q = re.search(r'-Q(\d+)', cl)  #[cite: 7]
            if match_q: q_map[tmp_kind] = int(match_q.group(1))  #[cite: 7]

    for elem in detected_elements:  #[cite: 7]
        if elem not in q_map: q_map[elem] = fallback_q.get(elem, 0)  #[cite: 7]

    # 镧系的 q 以实际选中的赝势为准（LnPP1 的 q 随元素变化，LnPP2 统一 q11）
    for elem in ln_elements:  #[cite: 7]
        q_ln = q_of(protocol.lanthanide_potential.get(elem, ""))  #[cite: 7]
        if q_ln is not None:  #[cite: 7]
            q_map[elem] = q_ln  #[cite: 7]
    for elem in ac_elements:  #[cite: 7]
        q_ac = q_of(protocol.actinide_potential.get(elem, ""))  #[cite: 7]
        if q_ac is not None:  #[cite: 7]
            q_map[elem] = q_ac  #[cite: 7]

    total_valence_electrons = sum(q_map.get(elem, 0) * count for elem, count in element_counts.items())  #[cite: 7]
    
    print("\n[📢 电子对账单] 正在核对全胞总价电子数的自旋奇偶契合度:")
    print(f"  -> 全胞总价电子数 (Total Valence Electrons) = {total_valence_electrons}")
    print(f"  -> 初始拟定自旋多重度 (Initial MULTIPLICITY) = {calculated_multiplicity}")
    
    if (total_valence_electrons + calculated_multiplicity) % 2 != 1:  #[cite: 7]
        old_mult = calculated_multiplicity  #[cite: 7]
        calculated_multiplicity += 1  #[cite: 7]
        print(f"  ⚠️  [奇偶死锁触发] 检测到总价电子数与多重度奇偶性冲突（会导致 CP2K LSD Abort）！")  #[cite: 7]
        print(f"     🚀 脚本已自动执行量子修正：MULTIPLICITY 强行由 {old_mult} 调整为 ──> {calculated_multiplicity}")  #[cite: 7]
    else:
        print(f"  🎉 [校验通过] 总价电子数与多重度奇偶性完全匹配，物理置信度 100%。")  #[cite: 7]

    ln_ac_basis = {**protocol.lanthanide_basis, **protocol.actinide_basis}  #[cite: 7]
    ln_ac_potential = {**protocol.lanthanide_potential, **protocol.actinide_potential}  #[cite: 7]
    final_geo_lines = []  #[cite: 7]
    current_kind = None  #[cite: 7]
    current_q_suffix = ""  #[cite: 7]
    skip_scf_block = False  #[cite: 7]
    skip_cell_opt_block = False  #[cite: 7]
    skip_kpoints_block = False  #[cite: 7]
    skip_vdw_block = False  #[cite: 7]
    basis_files_written = False  #[cite: 7]
    potential_written = False  #[cite: 7]
    idx = 0  #[cite: 7]
    
    while idx < len(geo_lines):  #[cite: 7]
        line = geo_lines[idx]  #[cite: 7]
        cleaned = line.strip().upper()  #[cite: 7]
        
        if cleaned.startswith("&FORCE_EVAL") and not cleaned.startswith("&END"):  #[cite: 7]
            final_geo_lines.append(line)  #[cite: 7]
            final_geo_lines.append("  STRESS_TENSOR ANALYTICAL\n")  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if cleaned.startswith('&STRESS_TENSOR'):  #[cite: 7]
            while idx < len(geo_lines) and not geo_lines[idx].strip().upper().startswith('&END STRESS_TENSOR'): idx += 1  #[cite: 7]
            idx += 1; continue  #[cite: 7]
        if 'STRESS_TENSOR' in cleaned: idx += 1; continue  #[cite: 7]
        
        if cleaned.startswith("&KPOINTS") and not cleaned.startswith("&END"):  #[cite: 7]
            skip_kpoints_block = True  #[cite: 7]
            idx += 1; continue  #[cite: 7]
        if skip_kpoints_block:  #[cite: 7]
            if cleaned.startswith("&END KPOINTS"): skip_kpoints_block = False  #[cite: 7]
            idx += 1; continue  #[cite: 7]

        # 处理并重写色散校正 &VDW_POTENTIAL（先整块丢弃母版里的旧定义）
        if cleaned.startswith("&VDW_POTENTIAL") and not cleaned.startswith("&END"):  #[cite: 7]
            skip_vdw_block = True  #[cite: 7]
            idx += 1; continue  #[cite: 7]
        if skip_vdw_block:  #[cite: 7]
            if cleaned.startswith("&END VDW_POTENTIAL"): skip_vdw_block = False  #[cite: 7]
            idx += 1; continue  #[cite: 7]

        # 在 &END XC 之前按所选类型注入色散校正（4 = 不开启则什么都不写）
        end_xc_tokens = cleaned.split()  #[cite: 7]
        if len(end_xc_tokens) >= 2 and end_xc_tokens[0] == "&END" and end_xc_tokens[1] == "XC":  #[cite: 7]
            if disp_choice == "1":  #[cite: 7]
                final_geo_lines.append("      &VDW_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("        POTENTIAL_TYPE PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("        &PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("          PARAMETER_FILE_NAME dftd3.dat\n")  #[cite: 7]
                final_geo_lines.append("          TYPE DFTD3\n")  #[cite: 7]
                final_geo_lines.append("          REFERENCE_FUNCTIONAL PBE\n")  #[cite: 7]
                final_geo_lines.append("        &END PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("      &END VDW_POTENTIAL\n")  #[cite: 7]
            elif disp_choice == "2":  #[cite: 7]
                final_geo_lines.append("      &VDW_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("        POTENTIAL_TYPE PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("        &PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("          PARAMETER_FILE_NAME dftd3.dat\n")  #[cite: 7]
                final_geo_lines.append("          TYPE DFTD3(BJ)\n")  #[cite: 7]
                final_geo_lines.append("          REFERENCE_FUNCTIONAL PBE\n")  #[cite: 7]
                final_geo_lines.append("        &END PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("      &END VDW_POTENTIAL\n")  #[cite: 7]
            elif disp_choice == "3":  #[cite: 7]
                final_geo_lines.append("      &VDW_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("        POTENTIAL_TYPE PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("        &PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("          TYPE DFTD4\n")  #[cite: 7]
                final_geo_lines.append("          REFERENCE_FUNCTIONAL PBE\n")  #[cite: 7]
                final_geo_lines.append("        &END PAIR_POTENTIAL\n")  #[cite: 7]
                final_geo_lines.append("      &END VDW_POTENTIAL\n")  #[cite: 7]
            final_geo_lines.append(line)  #[cite: 7]
            idx += 1; continue  #[cite: 7]
        
        if cleaned.startswith("&SCF") and not cleaned.startswith("&END"):  #[cite: 7]
            skip_scf_block = True  #[cite: 7]
            if scf_algo_choice == "2":  #[cite: 7]
                final_geo_lines.append("    &SCF\n")  #[cite: 7]
                final_geo_lines.append("      &OT OFF\n      &END OT\n")  #[cite: 7]
                final_geo_lines.append("      SCF_GUESS ATOMIC\n")  #[cite: 7]
                final_geo_lines.append(f"      EPS_SCF  {eps_scf_input}\n")  #[cite: 7]
                final_geo_lines.append(f"      MAX_SCF  {max_scf_input}\n")  #[cite: 7]
                final_geo_lines.append("      ADDED_MOS -1\n")  #[cite: 7]
                final_geo_lines.append("      &SMEAR ON\n")  #[cite: 7]
                final_geo_lines.append("        METHOD FERMI_DIRAC\n")  #[cite: 7]
                final_geo_lines.append(f"        ELECTRONIC_TEMPERATURE [K] {t_smear_input}\n")  #[cite: 7]
                final_geo_lines.append("      &END SMEAR\n")  #[cite: 7]
                final_geo_lines.append("      &MIXING\n")  #[cite: 7]
                final_geo_lines.append("        METHOD BROYDEN_MIXING\n")  #[cite: 7]
                final_geo_lines.append("        ALPHA 0.03\n")  #[cite: 7]
                final_geo_lines.append("        NBROYDEN 8\n")  #[cite: 7]
                final_geo_lines.append("      &END MIXING\n")  #[cite: 7]
                final_geo_lines.append("    &END SCF\n")  #[cite: 7]
            else:
                final_geo_lines.append("    &SCF\n")  #[cite: 7]
                final_geo_lines.append("      SCF_GUESS ATOMIC\n")  #[cite: 7]
                final_geo_lines.append(f"      MAX_SCF {max_scf_input}\n")  #[cite: 7]
                final_geo_lines.append(f"      EPS_SCF {eps_scf_input}\n")  #[cite: 7]
                final_geo_lines.append("      &OT ON\n")  #[cite: 7]
                final_geo_lines.append(f"        MINIMIZER {ot_minimizer}\n")   #[cite: 7]
                if ot_minimizer == "CG":  #[cite: 7]
                    final_geo_lines.append("        LINE_SEARCH  2PNT\n")  #[cite: 7]
                final_geo_lines.append("        PRECONDITIONER FULL_SINGLE_INVERSE\n")  #[cite: 7]
                final_geo_lines.append("      &END OT\n")  #[cite: 7]
                final_geo_lines.append("      &OUTER_SCF\n")  #[cite: 7]
                final_geo_lines.append("        MAX_SCF 10\n")  #[cite: 7]
                final_geo_lines.append(f"        EPS_SCF {eps_scf_input}\n")  #[cite: 7]
                final_geo_lines.append("      &END OUTER_SCF\n")  #[cite: 7]
                final_geo_lines.append("    &END SCF\n")  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if skip_scf_block:  #[cite: 7]
            if cleaned.startswith("&END SCF"): skip_scf_block = False  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if cleaned.startswith("&CELL_OPT") and not cleaned.startswith("&END"):  #[cite: 7]
            skip_cell_opt_block = True  #[cite: 7]
            final_geo_lines.append("  &CELL_OPT\n")  #[cite: 7]
            final_geo_lines.append(f"    MAX_ITER {max_iter_input}\n")  #[cite: 7]
            final_geo_lines.append("    OPTIMIZER BFGS\n")  #[cite: 7]
            final_geo_lines.append(f"    MAX_DR {max_dr}\n")  #[cite: 7]
            final_geo_lines.append(f"    RMS_DR {rms_dr}\n")  #[cite: 7]
            final_geo_lines.append(f"    MAX_FORCE {max_force}\n")  #[cite: 7]
            final_geo_lines.append(f"    RMS_FORCE {rms_force}\n")  #[cite: 7]
            final_geo_lines.append("    &BFGS\n")  #[cite: 7]
            final_geo_lines.append(f"      TRUST_RADIUS {trust_radius_input}\n")  #[cite: 7]
            final_geo_lines.append("    &END BFGS\n")  #[cite: 7]
            final_geo_lines.append("  &END CELL_OPT\n")  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if skip_cell_opt_block:  #[cite: 7]
            if cleaned.startswith("&END CELL_OPT"): skip_cell_opt_block = False  #[cite: 7]
            idx += 1; continue  #[cite: 7]

        if cleaned.startswith("&KIND"):  #[cite: 7]
            parts = cleaned.split()  #[cite: 7]
            if len(parts) > 1: current_kind = parts[1].upper()  #[cite: 7]
            current_q_suffix = ""  #[cite: 7]
            final_geo_lines.append(line)  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if current_kind and cleaned.startswith("BASIS_SET"):  #[cite: 7]
            match_q = re.search(r'-(q\d+)', cleaned, flags=re.IGNORECASE)  #[cite: 7]
            if match_q:  #[cite: 7]
                current_q_suffix = match_q.group(1).lower()  #[cite: 7]
            if current_kind in ln_ac_basis:  #[cite: 7]
                indent = line[:line.find("BASIS_SET")]  #[cite: 7]
                line = f"{indent}BASIS_SET {ln_ac_basis[current_kind]}\n"  #[cite: 7]
            elif use_uzh:  #[cite: 7]
                line = re.sub(r'MOLOPT-(?:SR-GTH|GTH|PBE-GTH)-(q\d+)', r'MOLOPT-PBE-GTH-\1', line, flags=re.IGNORECASE)  #[cite: 7]
                
        if current_kind and cleaned.startswith("POTENTIAL"):  #[cite: 7]
            if current_kind in ln_ac_potential:  #[cite: 7]
                indent = line[:line.find("POTENTIAL")]  #[cite: 7]
                line = f"{indent}POTENTIAL {ln_ac_potential[current_kind]}\n"  #[cite: 7]
            elif use_uzh and current_q_suffix:  #[cite: 7]
                if "GTH-PBE" in cleaned and current_q_suffix not in cleaned:  #[cite: 7]
                    line = re.sub(r'(GTH-PBE)', f'\\1-{current_q_suffix}', line, flags=re.IGNORECASE)  #[cite: 7]
                
        if current_kind and cleaned.startswith("&END KIND"):  #[cite: 7]
            if consider_spin and current_kind in active_tm_configs:  #[cite: 7]
                cfg = active_tm_configs[current_kind]  #[cite: 7]
                if cfg["MAG"] > 0: final_geo_lines.append(f"      MAGNETIZATION {cfg['MAG']}\n")  #[cite: 7]
                if cfg["U"] > 0:  #[cite: 7]
                    final_geo_lines.append("      &DFT_PLUS_U\n        L 2\n")  #[cite: 7]
                    final_geo_lines.append(f"        U_MINUS_J [eV] {cfg['U']}\n      &END DFT_PLUS_U\n")  #[cite: 7]
            if consider_spin and current_kind in protocol.lanthanide_basis:  #[cite: 7]
                mag_ln = LANTHANIDE_MAGNETIZATION.get(current_kind, 0.0)  #[cite: 7]
                if mag_ln > 0: final_geo_lines.append(f"      MAGNETIZATION {mag_ln}\n")  #[cite: 7]
            if consider_spin and current_kind in active_ac_mag:  #[cite: 7]
                if active_ac_mag[current_kind] > 0:  #[cite: 7]
                    final_geo_lines.append(f"      MAGNETIZATION {active_ac_mag[current_kind]}\n")  #[cite: 7]
            current_kind = None  #[cite: 7]
            current_q_suffix = ""  #[cite: 7]
            final_geo_lines.append(line)  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if cleaned.startswith("BASIS_SET_FILE_NAME"):  #[cite: 7]
            if not basis_files_written:  #[cite: 7]
                for bf_path in protocol.basis_files:  #[cite: 7]
                    final_geo_lines.append(f"    BASIS_SET_FILE_NAME  {bf_path}\n")  #[cite: 7]
                basis_files_written = True  #[cite: 7]
            idx += 1; continue  #[cite: 7]
        if cleaned.startswith("POTENTIAL_FILE_NAME"):  #[cite: 7]
            if not potential_written:  #[cite: 7]
                final_geo_lines.append(f"    POTENTIAL_FILE_NAME  {protocol.potential_file}\n")  #[cite: 7]
                potential_written = True  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if cleaned.startswith("CUTOFF"):  #[cite: 7]
            final_geo_lines.append("    cutoff  500\n"); idx += 1; continue  #[cite: 7]
        if cleaned.startswith("REL_CUTOFF"):  #[cite: 7]
            final_geo_lines.append("    REL_CUTOFF  60\n"); idx += 1; continue  #[cite: 7]
        if cleaned.startswith("CHARGE"):  #[cite: 7]
            final_geo_lines.append("    CHARGE        0\n"); idx += 1; continue  #[cite: 7]
            
        if cleaned.startswith("MULTIPLICITY"):  #[cite: 7]
            final_geo_lines.append(f"    MULTIPLICITY  {calculated_multiplicity}\n")  #[cite: 7]
            final_geo_lines.append(f"    UKS {' .TRUE.' if consider_spin else ' .FALSE.'}\n")  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        if cleaned.startswith("UKS"):  #[cite: 7]
            idx += 1; continue  #[cite: 7]

        end_dft_tokens = cleaned.split()  #[cite: 7]
        if len(end_dft_tokens) >= 2 and end_dft_tokens[0] == "&END" and end_dft_tokens[1] == "DFT":  #[cite: 7]
            if not basis_files_written:  #[cite: 7]
                for bf_path in protocol.basis_files:  #[cite: 7]
                    final_geo_lines.append(f"    BASIS_SET_FILE_NAME  {bf_path}\n")  #[cite: 7]
                basis_files_written = True  #[cite: 7]
            if not potential_written:  #[cite: 7]
                final_geo_lines.append(f"    POTENTIAL_FILE_NAME  {protocol.potential_file}\n")  #[cite: 7]
                potential_written = True  #[cite: 7]
            final_geo_lines.append(line)  #[cite: 7]
            idx += 1; continue  #[cite: 7]
            
        final_geo_lines.append(line)  #[cite: 7]
        idx += 1  #[cite: 7]
        
    with open(cell_opt_inp_abs_path, 'w', encoding='utf-8') as f: f.writelines(final_geo_lines)  #[cite: 7]
    print("\n" + "="*50 + f"\n🎉 全胞变胞晶格优化配置重组成功！\n -> 完全体高精脚本路径 : {cell_opt_inp_abs_path}\n" + "="*50)  #[cite: 7]