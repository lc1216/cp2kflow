import os
import sys
import re

from core import config
from core import cp2kinp
from ..common import (ase_read, ase_write, build_with_multiwfn, KindInfo, parse_kind_blocks,
                      compute_charge_multiplicity, ask_charge_multiplicity,
                      print_charge_spin_report, write_job_params)

def run_cell_opt_workflow(spin=None, charge=None, mult=None):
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
    print("     [1] 全新高精 UZH 协议集 (BASIS_MOLOPT_UZH & POTENTIAL_UZH - 推荐)")
    print("     [2] 传统经典 GTH 常规集 (BASIS_MOLOPT & POTENTIAL)")
    print("--------------------------------------------------------------")
    protocol_choice = input("1. 请选择协议集类型序号 [1/2, 默认1]: ").strip() or "1"  #[cite: 7]
    
    protocol_kind = "gth" if protocol_choice == "2" else "uzh"
    try:
        basis_file_path, potential_file_path = config.resolve_basis_files(protocol_kind)
    except config.ConfigError as exc:
        print(f"\n[错误] {exc}")
        sys.exit(1)
    print(f"     ➔ [数据目录]: 自动定位到 {os.path.dirname(basis_file_path)}")
    if protocol_kind == "gth":
        print("     ➔ [协议集锁定]: 传统经典 GTH 常规基组与势函数库。")
    else:
        print("     ➔ [协议集锁定]: 强力注入苏黎世大学 UZH 闭环高精矫正协议集库！")
        
    transition_metals_master = config.transition_metal_table()
    
    active_tm_configs = {}  #[cite: 7]
    for elem in detected_elements:  #[cite: 7]
        if elem in transition_metals_master:  #[cite: 7]
            active_tm_configs[elem] = transition_metals_master[elem].copy()  #[cite: 7]
            
    spin_choice = ""
    if spin is None:
        spin_choice = input("\n2. 是否考虑自旋极化 (UKS)? [y/n, 默认y]: ").strip().lower()
        consider_spin = False if spin_choice == 'n' else True
    else:
        consider_spin = bool(spin)
        print(f"\n2. 是否考虑自旋极化 (UKS)? 已按点名值锁定为 "
              f"{'开启' if consider_spin else '关闭'}")

    # 净电荷 / 自旋多重度：紧跟自旋提问（本命令没有"母版电荷"可继承——母版由 Multiwfn
    # 现场生成、CHARGE 恒为 0，故继承值显示为 0）；回车 = 不点名，行为与改动前一致。
    charge, mult = ask_charge_multiplicity(charge, mult, parent_charge=0)

    if consider_spin and active_tm_configs:  #[cite: 7]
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
    commands = [poscar_abs_path, "cp2k", cell_opt_inp_abs_path, "-1", "4", "0", "q"]
    if not build_with_multiwfn(commands, cell_opt_inp_abs_path):
        print("[错误] Multiwfn 未能成功写出目标控制流，已中止（避免误用陈旧文件）。")
        sys.exit(1)

    with open(cell_opt_inp_abs_path, 'r', encoding='utf-8') as f: geo_lines = f.readlines()  #[cite: 7]
    
    # ⚛️ 电荷/自旋统一裁决（不再自己数电子、不再有兜底价电子表）
    kinds = parse_kind_blocks(geo_lines)
    for elem in detected_elements:
        info = kinds.setdefault(elem, KindInfo(element=elem))
        cfg = active_tm_configs.get(elem)
        if cfg is not None:
            info.magnetization = cfg["MAG"] if cfg["MAG"] > 0 else None
            info.hubbard_u = cfg["U"] if cfg["U"] > 0 else None

    decision = compute_charge_multiplicity(
        optimized_atoms_for_elements, kinds,
        parent_charge=0, parent_mult=1, parent_uks=consider_spin,
        charge_override=charge, mult_override=mult, spin_override=spin,
        label="cell_opt 全胞优化",
    )
    print_charge_spin_report(decision, title="电子/自旋对账单（cell_opt）")
    consider_spin = decision.uks

    # =====================================================================
    # 🧩 结构化改写（Phase 5）：不再逐行做正则手术
    # =====================================================================
    try:
        doc = cp2kinp.parse(geo_lines)
    except cp2kinp.InpParseError as exc:
        print(f"[错误] Multiwfn 产出的模板结构不合法: {exc}")
        sys.exit(1)

    # 1) 任务锁定：无论模板写的是什么，本命令产出的必须是变胞优化
    glob = doc.ensure("GLOBAL")
    old_run_type = (glob.get("RUN_TYPE") or "UNKNOWN").upper()
    glob.set("RUN_TYPE", "CELL_OPT")
    if old_run_type != "CELL_OPT":
        print(f"  -> [任务锁定] 模板 RUN_TYPE {old_run_type} 已被强制改写为 CELL_OPT")

    # 2) 解析-力：变胞优化必须打开解析应力张量（并清掉模板里的旧应力配置）
    force_eval = doc.ensure("FORCE_EVAL")
    doc.drop_sections("STRESS_TENSOR")
    force_eval.drop("STRESS_TENSOR")
    force_eval.set("STRESS_TENSOR", "ANALYTICAL")

    # 3) 纯 Gamma 点：删掉任何位置的 &KPOINTS
    dropped_kpoints = doc.drop_sections("KPOINTS")
    if dropped_kpoints:
        print(f"  -> [采样锁定] 已移除 {dropped_kpoints} 个 &KPOINTS 段（超胞纯 Gamma 点策略）")

    # 4) &SCF：按策略整体重建
    dft = doc.require("FORCE_EVAL/DFT")
    scf = dft.ensure("SCF")
    if scf_algo_choice == "2":
        scf.replace_body([
            "      &OT OFF\n      &END OT\n",
            "      SCF_GUESS ATOMIC\n",
            f"      EPS_SCF  {eps_scf_input}\n",
            f"      MAX_SCF  {max_scf_input}\n",
            "      ADDED_MOS -1\n",
            "      &SMEAR ON\n",
            "        METHOD FERMI_DIRAC\n",
            f"        ELECTRONIC_TEMPERATURE [K] {t_smear_input}\n",
            "      &END SMEAR\n",
            "      &MIXING\n",
            "        METHOD BROYDEN_MIXING\n",
            "        ALPHA 0.03\n",
            "        NBROYDEN 8\n",
            "      &END MIXING\n",
        ])
    else:
        scf.replace_body([
            "      SCF_GUESS ATOMIC\n",
            f"      MAX_SCF {max_scf_input}\n",
            f"      EPS_SCF {eps_scf_input}\n",
            "      &OT ON\n",
            f"        MINIMIZER {ot_minimizer}\n",
            "        PRECONDITIONER FULL_SINGLE_INVERSE\n",
            "      &END OT\n",
        ])
        ot = scf.first("OT")
        if ot is not None and ot_minimizer == "CG":
            ot.set("LINE_SEARCH", "2PNT")
        outer = scf.ensure("OUTER_SCF")
        outer.set("MAX_SCF", 10)
        outer.set("EPS_SCF", eps_scf_input)

    # 5) &CELL_OPT：几何优化门禁矩阵
    motion = doc.ensure("MOTION")
    cell_opt_seen = motion.first("CELL_OPT") is not None
    cell_opt = motion.ensure("CELL_OPT")
    cell_opt.replace_body([
        f"    MAX_ITER {max_iter_input}\n",
        "    OPTIMIZER BFGS\n",
        f"    MAX_DR {max_dr}\n",
        f"    RMS_DR {rms_dr}\n",
        f"    MAX_FORCE {max_force}\n",
        f"    RMS_FORCE {rms_force}\n",
    ])
    cell_opt.append_section("BFGS", lines=[f"      TRUST_RADIUS {trust_radius_input}\n"])

    # 6) &KIND：协议集改名 + 过渡金属磁矩与 Hubbard U
    #    先统一清掉模板里的旧 &DFT_PLUS_U（避免重复注入导致 CP2K 报重复段），
    #    再逐元素重新注入；只在确实要注入时清理，保持"不改母版"的语义。
    if consider_spin and any(tm["U"] > 0 for tm in active_tm_configs.values()):
        doc.drop_sections("DFT_PLUS_U")
    for kind in list(doc.iter_sections("KIND")):
        element = kind.arg.upper()
        basis = kind.get("BASIS_SET")
        q_suffix = ""
        if basis:
            match_q = re.search(r'-(q\d+)', basis, flags=re.IGNORECASE)
            if match_q:
                q_suffix = match_q.group(1).upper()
            if protocol_kind != "gth":
                kind.set("BASIS_SET", re.sub(r'MOLOPT-(?:SR-GTH|GTH|PBE-GTH)-(q\d+)',
                                             r'MOLOPT-PBE-GTH-\1', basis, flags=re.IGNORECASE))
        potential = kind.get("POTENTIAL")
        if potential and protocol_kind != "gth" and q_suffix and "GTH-PBE" in potential.upper():
            if q_suffix not in potential.upper():
                kind.set("POTENTIAL", re.sub(r'(GTH-PBE)', rf'\1-{q_suffix.lower()}',
                                             potential, flags=re.IGNORECASE))
        tm = active_tm_configs.get(element)
        if consider_spin and tm is not None:
            if tm["MAG"] > 0:
                kind.set("MAGNETIZATION", tm["MAG"])
            if tm["U"] > 0:
                dft_u = kind.ensure("DFT_PLUS_U")
                dft_u.replace_body([f"        U_MINUS_J [eV] {tm['U']}\n"])
                dft_u.set("L", 2)

    # 7) 电子结构参数：数据目录 / 截断能 / 电荷自旋
    dft.set("BASIS_SET_FILE_NAME", basis_file_path)
    dft.set("POTENTIAL_FILE_NAME", potential_file_path)
    mgrid = doc.find_deep("MGRID")
    if mgrid is not None:
        mgrid.set("CUTOFF", 500)
        mgrid.set("REL_CUTOFF", 60)
    dft.set("CHARGE", decision.charge)
    dft.set("MULTIPLICITY", decision.multiplicity)
    dft.set("UKS", " .TRUE." if decision.uks else " .FALSE.")

    if doc.find("GLOBAL/RUN_TYPE") is None:
        print("  ⚠️  [提示] 模板中未发现 RUN_TYPE 行，已按 CP2K 默认值处理。")
    if not cell_opt_seen:
        print("  ⚠️  [提示] 模板中未发现 &CELL_OPT 段，将采用 CP2K 默认变胞优化设置。")

    final_geo_lines = doc.dump().splitlines(keepends=True)  #[cite: 7]

    with open(cell_opt_inp_abs_path, 'w', encoding='utf-8') as f: f.writelines(final_geo_lines)  #[cite: 7]
    write_job_params(os.path.join(pwd, "cell_opt.job.json"), {
        "workflow": "cell",
        "poscar": poscar_abs_path,
        "protocol": "UZH" if protocol_choice != "2" else "GTH",
        "basis_set_file": basis_file_path,
        "potential_file": potential_file_path,
        "elements": {elem: count for elem, count in element_counts.items()},
        "charge_spin": decision.as_dict(),
    })
    print("\n" + "="*50 + f"\n🎉 全胞变胞晶格优化配置重组成功！\n -> 完全体高精脚本路径 : {cell_opt_inp_abs_path}\n"
          f" -> CHARGE={decision.charge}  MULTIPLICITY={decision.multiplicity}  "
          f"UKS={'T' if decision.uks else 'F'}\n" + "="*50)  #[cite: 7]
    # 本命令只生成输入文件、从不提交作业：把下一步（以及要填的准确文件名）当场说清楚。
    print("➔ 下一步：python cp2kflow.py slurm      # 输入文件名填 cell_opt.inp，再 sbatch cp2k_slurm.sh")
    print("   （cell 只生成 cell_opt.inp，不提交作业；提交前确认脚本里的 INPUT_FILE 是 cell_opt.inp。）")