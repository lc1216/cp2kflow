import os
import sys
import shutil
import glob
import re

from core import config
from core import cp2kinp
from core import slurm
from core import slurmgen
from .common import build_with_multiwfn, load_inherited_config
from core.fsutil import find_structure_file


#: 面板里可选的高级 GW 关键字：(settings 键, CP2K 关键字名)。
#: 只有值非空时才写出，避免把未核对的默认值硬编码进产物。
_GW_OPTIONAL_KEYS = ()

#: GW / PDOS 面板的推荐默认值。
#: ⚠️ 关键字与取值依据 CP2K 手册核对（备忘见 tests/README.md），改动前先核对，勿凭印象加关键字。
#: 已核实的要点：
#:   * &RI_RPA 与 &GW 的开关都是**段行上的 lone keyword**（SECTION_PARAMETERS，默认 F），
#:     写成裸段等于没启用 —— 必须写 `&RI_RPA .TRUE.` / `&GW .TRUE.`
#:   * SELF_CONSISTENCY 只有三个合法值：G0W0 / evGW0 / evGW（默认 G0W0）
#:   * QUADRATURE_POINTS 在 &RI_RPA（默认 40）；CORR_MOS_OCC/VIRT、EV_GW_ITER 在 &GW（默认 10/10/1）
#:   * 平面波截断与过滤阈值在 &WF_CORRELATION/&INTEGRALS/&WFC_GPW，**不在 &GW 下**
GW_DEFAULTS = {
    "self_consistency": "EVGW0",     # &RI_RPA/&GW 的自洽层级：G0W0 / evGW0 / evGW
    "quadrature_points": "30",       # &RI_RPA 频率积分点数（手册默认 40）
    "corr_mos_occ": "10",            # &GW 修正的占据轨道数（自 HOMO 起）
    "corr_mos_virt": "10",           # &GW 修正的空轨道数（自 LUMO 起）
    "pdos_nlumo": "100",             # 投影/总态密度展开的最低空轨道数
    "pdos_components": "T",          # 分量输出
    "pdos_append": "F",              # 追加模式
}

#: 面板"高级选项"里可填的键（留空则不写出对应关键字）
_GW_ADVANCED_KEYS = (
    ("ev_gw_iter", "EV_GW_ITER（evGW 自洽最大迭代数，手册默认 1）"),
    ("added_mos", "SCF/ADDED_MOS（额外分子轨道数；官方 GW 输入都不写，除非你确实需要）"),
    ("wfc_gpw_cutoff", "WFC_GPW/CUTOFF（平面波截断，手册默认 300）"),
    ("wfc_gpw_rel_cutoff", "WFC_GPW/REL_CUTOFF（相对截断，官方输入与 &MGRID 保持一致）"),
    ("wfc_gpw_eps_filter", "WFC_GPW/EPS_FILTER（过滤阈值，手册默认 1.0E-9）"),
)


def _missing_ri_aux(parent_kinds):
    """列出缺少 RI 辅助基组（BASIS_SET RI_AUX ...）的 &KIND 元素。

    CP2K 官方 GW 输入（tests/QS/regtest-gw，19/19）每一类元素都写了
    `BASIS_SET RI_AUX RI_DZVP-GTH`；RI-RPA/GW 依赖它，缺失会导致计算失败。
    """
    missing = []
    for kind in parent_kinds:
        if not any("RI_AUX" in line.text.upper() for line in kind.lines):
            missing.append(kind.arg.upper() or "?")
    return missing


def _looser_than(value, reference):
    """value 是否比 reference 更宽松（数值更大）。无法解析时返回 False。"""
    try:
        return float(value) > reference
    except (TypeError, ValueError):
        return False


def cp2k_version_hint(cwd="."):
    """从提交脚本/输入文件路径里嗅探 CP2K 版本（形如 cp2k-2026.2），只用于提示。"""
    pattern = re.compile(r'cp2k[-_](\d{4})[._-](\d)')
    for name in sorted(os.listdir(cwd)):
        if not (name.endswith(".sh") or name.endswith(".inp")):
            continue
        try:
            with open(os.path.join(cwd, name), 'r', encoding='utf-8', errors='ignore') as fh:
                match = pattern.search(fh.read())
        except OSError:
            continue
        if match:
            return (int(match.group(1)), int(match.group(2)))
    return None


def collect_gw_settings(settings=None):
    """收集 GW/PDOS 参数。

    settings 给定时直接使用（spec / 非交互调用），否则进入交互面板；
    任何一项留空都用推荐默认值，因此"一路回车"等于沿用既有产物。
    """
    if settings is not None:
        merged = dict(GW_DEFAULTS)
        merged.update({k: v for k, v in dict(settings).items() if v is not None})
        return merged

    print("\n======================================================================")
    print(" 📈 GW / PDOS 参数面板（每项直接回车 = 推荐值）")
    print("======================================================================")
    merged = dict(GW_DEFAULTS)
    print("  [1/6] GW 自洽层级 SELF_CONSISTENCY: [1] G0W0  [2] evGW0  [3] evGW")
    choice = input(f"        请输入选项 [默认 {merged['self_consistency']}]: ").strip()
    merged["self_consistency"] = {"1": "G0W0", "2": "EVGW0", "3": "EVGW"}.get(choice,
                                                                             merged["self_consistency"])
    for index, (key, label) in enumerate((
            ("quadrature_points", "频率积分点数 QUADRATURE_POINTS"),
            ("corr_mos_occ", "修正占据轨道数 CORR_MOS_OCC"),
            ("corr_mos_virt", "修正空轨道数 CORR_MOS_VIRT"),
            ("pdos_nlumo", "态密度最低空轨道数 NLUMO"),
            ("pdos_components", "分量输出 COMPONENTS (T/F)"),
    ), start=2):
        merged[key] = input(f"  [{index}/6] {label} [默认 {merged[key]}]: ").strip() or merged[key]

    if input("  -> 是否展开高级选项（EV_GW_ITER / 平面波截断 / 过滤阈值）? [y/N]: "
             ).strip().lower() == 'y':
        for key, label in _GW_ADVANCED_KEYS:
            value = input(f"     -> {label} [直接回车 = 不写出该关键字]: ").strip()
            if value:
                merged[key] = value
    return merged


def run_pdos_workflow(profile="cpu", gw_settings=None):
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

    # 收集 GW / PDOS 参数（交互面板或调用方给定）
    gw = collect_gw_settings(gw_settings)

    # GW 前提检查：RI 辅助基组 / 精度 / CP2K 版本相关的段形式
    missing_ri = _missing_ri_aux(parent_kinds)
    if missing_ri:
        print("  ⚠️  [GW 前提] 以下 &KIND 段缺少 RI 辅助基组 (BASIS_SET RI_AUX ...)："
              + ", ".join(missing_ri))
        print("       CP2K 官方 GW 输入 (tests/QS/regtest-gw，19/19) 每类元素都写了 "
              "`BASIS_SET RI_AUX RI_DZVP-GTH`；RI-RPA/GW 依赖它，缺失会导致计算失败。")
    if _looser_than(eps_scf_val, 1.0e-7) or _looser_than(eps_default_val, 1.0e-15):
        print(f"  ⚠️  [GW 精度] 当前 EPS_SCF={eps_scf_val} / EPS_DEFAULT={eps_default_val} "
              "比官方 GW 输入宽松（1.0E-7 / 1.0E-15）；GW 对特征值精度敏感，建议收紧。")
    version = cp2k_version_hint(cwd)
    if version and version >= (2026, 2):
        print(f"  ⚠️  [版本] 嗅探到 CP2K {version[0]}.{version[1]}：该版本起 PDOS 已迁到 "
              "&PRINT/&DOS/&PDOS 之下，而本工具生成的是 ≤2026.1 的 &PRINT/&PDOS 形式，请自行调整。")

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
    final_lines.append("      SCF_GUESS ATOMIC\n")
    if gw.get("added_mos"):
        final_lines.append(f"      ADDED_MOS {gw['added_mos']}\n")
    # ⚠️ 不强制 &OT：CP2K 官方 tests/QS/regtest-gw 下 19 份 GW 输入全部不指定
    #    SCF 算法（只用 EPS_SCF/MAX_SCF/SCF_GUESS），此前强制 OT 与官方做法不一致。
    final_lines.append("    &END SCF\n\n")
    
    final_lines.append("    &XC\n")
    final_lines.append("      &XC_FUNCTIONAL PBE\n")
    final_lines.append("      &END XC_FUNCTIONAL\n")
    final_lines.append("      &WF_CORRELATION\n")
    # ⚠️ &RI_RPA 与 &GW 都是"段行 lone keyword"式开关，写成裸段等于没启用（手册核对）
    final_lines.append("        &RI_RPA .TRUE.\n")
    final_lines.append(f"          QUADRATURE_POINTS {gw['quadrature_points']}\n")
    final_lines.append("          &GW .TRUE.\n")
    final_lines.append(f"            SELF_CONSISTENCY {gw['self_consistency']}\n")
    final_lines.append(f"            CORR_MOS_OCC {gw['corr_mos_occ']}\n")
    final_lines.append(f"            CORR_MOS_VIRT {gw['corr_mos_virt']}\n")
    if gw.get("ev_gw_iter"):
        final_lines.append(f"            EV_GW_ITER {gw['ev_gw_iter']}\n")
    final_lines.append("          &END GW\n")
    # &HF 的交换份额：官方 19/19 输入都显式写 FRACTION 1.0 + &SCREENING，缺了它
    # 交换项份额取决于 CP2K 默认值，RPA/GW 的自能会与官方设置不一致。
    final_lines.append("          &HF\n")
    final_lines.append("            FRACTION 1.0000000\n")
    final_lines.append("            &SCREENING\n")
    final_lines.append("              EPS_SCHWARZ 1.0E-6\n")
    final_lines.append("              SCREEN_ON_INITIAL_P FALSE\n")
    final_lines.append("            &END SCREENING\n")
    final_lines.append("          &END HF\n")
    final_lines.append("        &END RI_RPA\n")
    # 平面波截断与过滤阈值属于 &WF_CORRELATION/&INTEGRALS/&WFC_GPW，不在 &GW 下（手册核对）
    if gw.get("wfc_gpw_cutoff") or gw.get("wfc_gpw_eps_filter") or gw.get("wfc_gpw_rel_cutoff"):
        final_lines.append("        &INTEGRALS\n")
        final_lines.append("          &WFC_GPW\n")
        if gw.get("wfc_gpw_cutoff"):
            final_lines.append(f"            CUTOFF {gw['wfc_gpw_cutoff']}\n")
        if gw.get("wfc_gpw_rel_cutoff"):
            final_lines.append(f"            REL_CUTOFF {gw['wfc_gpw_rel_cutoff']}\n")
        if gw.get("wfc_gpw_eps_filter"):
            final_lines.append(f"            EPS_FILTER {gw['wfc_gpw_eps_filter']}\n")
        final_lines.append("          &END WFC_GPW\n")
        final_lines.append("        &END INTEGRALS\n")
    final_lines.append("      &END WF_CORRELATION\n")
    final_lines.append("    &END XC\n\n")
    
    final_lines.append("    &PRINT\n")
    # 版本相关（手册逐版核对）：&PRINT/&PDOS 在 CP2K ≤ 2026.1 有效；
    # 2026.2/trunk 起 PDOS 迁到 &PRINT/&DOS 之下。此处生成的是前者（关键词已逐条核实）。
    final_lines.append("      &PDOS\n")
    final_lines.append(f"        APPEND {gw['pdos_append']}\n")
    final_lines.append(f"        COMPONENTS {gw['pdos_components']}\n")
    final_lines.append(f"        NLUMO {gw['pdos_nlumo']}\n")
    final_lines.append("      &END PDOS\n")
    final_lines.append("    &END PRINT\n")
    final_lines.append("  &END DFT\n")
    
    final_lines.append("&END FORCE_EVAL\n")
    
    with open("dos.inp", 'w', encoding='utf-8') as f:
        f.writelines(final_lines)
        
    os.chdir(cwd)
    print("\n" + "="*50 + "\n🎉 超胞纯 Gamma 点规范化继承版 GW-DOS 规整完毕！\n -> 完美缩位控制流及 Slurm 脚本已安全落盘 : dos/\n" + "="*50)