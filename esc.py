import os
import sys
import shutil
import glob

import config
import cp2kinp
import slurm
import slurmgen
from common import build_with_multiwfn, load_inherited_config
from fsutil import find_structure_file


def run_pdos_workflow(profile="cpu"):
    print("\n==================================================")
    print("  🚀 工作流: 基于优化超胞的纯 Gamma 点 GW-DOS 架构  ")
    print("==================================================")
    
    cwd = os.getcwd()
    source_name = find_structure_file()
    if source_name is None:
        print("[错误] 当前工作流启动失败！目录下未检测到可用的结构底相"
              "（CONTCAR / POSCAR.relaxed / POSCAR 至少需要一个）。")
        sys.exit(1)
    source_structure = os.path.join(cwd, source_name)
    if source_name == "CONTCAR":
        print("  ➔ [母版对账]: 成功锁定弛豫松弛态全量结构文件 CONTCAR")
    elif source_name == "POSCAR.relaxed":
        print("  ➔ [母版对账]: 未发现 CONTCAR，改用 geo 工作流产出的松弛结构 POSCAR.relaxed")
    else:
        print("  ⚠️  [母版对账]: 未发现 CONTCAR/POSCAR.relaxed，自动退化拉取初始结构 POSCAR")
        
    dos_dir = os.path.join(cwd, "dos")
    if not os.path.exists(dos_dir):
        os.makedirs(dos_dir)
        print(f"  ➔ [空间拓荒]: 成功创建独立的电子结构工作夹: {dos_dir}")
        
    target_poscar = os.path.join(dos_dir, "POSCAR")
    shutil.copy(source_structure, target_poscar)
    
    target, action = slurmgen.ensure_script(dos_dir, input_file="dos.inp", output_file="dos.out",
                                           job_name="cp2k_dos", profile=profile, source_dir=cwd)
    note = {"generated": "内置 profile 现场生成",
            "rewritten": "在上级母版基础上改写",
            "reused": "沿用既有脚本"}.get(action, action)
    print(f"  🎉 [脚本就绪]: dos/cp2k_slurm.sh（{note}），INPUT/OUTPUT 已锁定为 dos.inp / dos.out")

    # 1. 初始化高精度自适应继承账本
    try:
        basis_set_file, potential_file = config.resolve_basis_files("uzh")
        print(f"  ➔ [数据目录]: 自动定位到 {os.path.dirname(basis_set_file)}")
    except config.ConfigError as exc:
        basis_set_file = config.UZH_BASIS
        potential_file = config.UZH_POTENTIAL
        print(f"  ⚠️  [数据目录]: 未能自动定位 CP2K data 目录（{exc.__class__.__name__}），"
              f"将沿用母版中的文件路径")
    charge_val = "0"
    mult_val = "1"
    uks_val = " .FALSE."
    cutoff_val = "500"
    rel_cutoff_val = "60"
    eps_scf_val = "1.0E-6"
    eps_default_val = "1.0E-11"

    # 2. 挂载母版：结构化解析（Phase 5），物理参量与 &KIND 磁性账本一次性解耦
    parent_inp = None
    for f in glob.glob(os.path.join(cwd, "*.inp")):
        if "cell_opt" in f.lower() or "geo_opt" in f.lower():
            parent_inp = f
            break
    if not parent_inp:
        inps = [f for f in glob.glob(os.path.join(cwd, "*.inp")) if "dos.inp" not in f]
        if inps: parent_inp = inps[0]

    parent_kinds = []
    if parent_inp:
        print(f"  ➔ [参数继承]: 成功挂载上一级主控制流母版 {os.path.basename(parent_inp)}")
        with open(parent_inp, 'r', encoding='utf-8') as f:
            parent_lines = f.readlines()
        cfg = load_inherited_config(parent_lines)
        basis_set_file = cfg.basis_set_file or basis_set_file
        potential_file = cfg.potential_file or potential_file
        charge_val = str(cfg.charge)
        mult_val = str(cfg.multiplicity)
        uks_val = " .TRUE." if cfg.uks else " .FALSE."
        cutoff_val = cfg.cutoff or cutoff_val
        rel_cutoff_val = cfg.rel_cutoff or rel_cutoff_val
        eps_scf_val = cfg.eps_scf or eps_scf_val
        eps_default_val = cfg.eps_default or eps_default_val
        try:
            parent_doc = cp2kinp.parse(parent_lines)
            parent_kinds = [kind.clone() for kind in parent_doc.iter_sections("KIND")]
        except cp2kinp.InpParseError as exc:
            print(f"  ⚠️  母版结构解析失败（{exc}），将不继承 &KIND 账本。")
        print(f"  🎉 [参数对账成功]: 母版物理参量已解耦，继承 &KIND 段 {len(parent_kinds)} 个。")
    else:
        print("  ⚠️  [参数对账警报]: 未发现变胞母版，将启用系统标准安全默认值。")

    # 3. 强行切入 dos 目录激活 Multiwfn 自动建模
    os.chdir(dos_dir)
    commands = ["POSCAR", "cp2k", "dos.inp", "0", "q"]
    if not build_with_multiwfn(commands, os.path.join(dos_dir, "dos.inp")):
        print("[错误] Multiwfn 未能就地写出目标控制流元文件 dos.inp，已中止。")
        os.chdir(cwd)
        sys.exit(1)
        
    # 4. 仅从 Multiwfn 导出的文件中提取纯几何结构数据（结构化解析）
    with open("dos.inp", 'r', encoding='utf-8') as f:
        m_lines = f.readlines()

    cell_lines = []
    coord_lines = []
    try:
        mw_doc = cp2kinp.parse(m_lines)
    except cp2kinp.InpParseError as exc:
        print(f"[错误] Multiwfn 产出的 dos.inp 结构不合法: {exc}")
        os.chdir(cwd)
        sys.exit(1)
    cell_sec = mw_doc.find_deep("CELL")
    coord_sec = mw_doc.find_deep("COORD")
    if cell_sec is None or coord_sec is None:
        print("[错误] Multiwfn 产物中缺少 &CELL 或 &COORD 段，无法提取几何结构。")
        os.chdir(cwd)
        sys.exit(1)
    cell_lines = [line.text.strip() for line in cell_sec.lines if line.text.strip()]
    coord_lines = [line.text.strip() for line in coord_sec.lines if line.text.strip()]

    # 5. 黄金顺序模板重组
    final_lines = []
    final_lines.append("&GLOBAL\n")
    final_lines.append("  PROJECT dos\n")
    final_lines.append("  RUN_TYPE ENERGY\n")
    final_lines.append("  PRINT_LEVEL LOW\n")
    final_lines.append("&END GLOBAL\n\n")
    
    final_lines.append("&FORCE_EVAL\n")
    final_lines.append("  METHOD Quickstep\n\n")
    
    # &SUBSYS 拓扑结构置于上方
    final_lines.append("  &SUBSYS\n")
    final_lines.append("    &CELL\n")
    for line in cell_lines:
        final_lines.append(f"      {line}\n")
    final_lines.append("    &END CELL\n\n")
    
    final_lines.append("    &COORD\n")
    for line in coord_lines:
        final_lines.append(f"      {line}\n")
    final_lines.append("    &END COORD\n\n")
    
    # 完美注入继承来的 &KIND 磁性账本（含 &DFT_PLUS_U 等嵌套段，结构化克隆）
    for kind in parent_kinds:
        final_lines.append(kind.text())
        final_lines.append("\n")
        
    final_lines.append("  &END SUBSYS\n\n")
    
    # &DFT 电子步控制块沉底
    final_lines.append("  &DFT\n")
    final_lines.append(f"    BASIS_SET_FILE_NAME  {basis_set_file}\n")
    final_lines.append(f"    POTENTIAL_FILE_NAME  {potential_file}\n")
    final_lines.append(f"    CHARGE        {charge_val}\n")
    final_lines.append(f"    MULTIPLICITY  {mult_val}\n")
    final_lines.append(f"    UKS           {uks_val}\n\n")
    
    final_lines.append("    &QS\n")
    final_lines.append(f"      EPS_DEFAULT  {eps_default_val}\n")
    final_lines.append("    &END QS\n\n")
    
    final_lines.append("    &MGRID\n")
    final_lines.append(f"      CUTOFF  {cutoff_val}\n")
    final_lines.append(f"      REL_CUTOFF  {rel_cutoff_val}\n")
    final_lines.append("    &END MGRID\n\n")
    
    final_lines.append("    &SCF\n")
    final_lines.append("      MAX_SCF 500\n")
    final_lines.append(f"      EPS_SCF {eps_scf_val}\n")
    final_lines.append("      &OT ON\n")
    final_lines.append("        MINIMIZER DIIS\n")
    final_lines.append("        PRECONDITIONER FULL_SINGLE_INVERSE\n")
    final_lines.append("      &END OT\n")
    final_lines.append("    &END SCF\n\n")
    
    final_lines.append("    &XC\n")
    final_lines.append("      &XC_FUNCTIONAL PBE\n")
    final_lines.append("      &END XC_FUNCTIONAL\n")
    final_lines.append("      &WF_CORRELATION\n")
    final_lines.append("        &RI_RPA\n")
    final_lines.append("          QUADRATURE_POINTS 30\n")
    final_lines.append("          &GW\n")
    final_lines.append("            SELF_CONSISTENCY EVGW0\n")
    final_lines.append("          &END GW\n")
    final_lines.append("        &END RI_RPA\n")
    final_lines.append("      &END WF_CORRELATION\n")
    final_lines.append("    &END XC\n\n")
    
    final_lines.append("    &PRINT\n")
    final_lines.append("      &PDOS\n")
    final_lines.append("        APPEND F\n")
    final_lines.append("        COMPONENTS T\n")
    final_lines.append("        NLUMO 100\n")
    final_lines.append("      &END PDOS\n")
    final_lines.append("    &END PRINT\n")
    final_lines.append("  &END DFT\n")
    
    final_lines.append("&END FORCE_EVAL\n")
    
    with open("dos.inp", 'w', encoding='utf-8') as f:
        f.writelines(final_lines)
        
    os.chdir(cwd)
    print("\n" + "="*50 + "\n🎉 超胞纯 Gamma 点规范化继承版 GW-DOS 规整完毕！\n -> 完美缩位控制流及 Slurm 脚本已安全落盘 : dos/\n" + "="*50)