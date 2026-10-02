"""AIMD 输入改写器：基于 cp2kinp 的结构化编辑（Phase 5 迁移）。

旧实现是"逐行状态机 + 直接下标"，缺段时会 IndexError 或静默截断；
现在只做四件事：改关键字、替换 COORD 段体、重建 SCF、重建 MOTION/MD/PRINT。
未触碰的内容（注释、&KIND、&XC……）原样保留。
"""

from core import cp2kinp

#: MD 打印控制块（&MOTION/&PRINT 下的子段）
_PRINT_TRAJECTORY = "&TRAJECTORY"
_PRINT_FORCES = "&FORCES"
_PRINT_CELL = "&CELL"
_PRINT_RESTART = "&RESTART"


def _each(md_freq):
    return [f"        MD {md_freq}\n"]


def _scf_body_diis_diag(eps_scf_val):
    """关闭 OT，退回传统对角化 + Broyden 混合（金属/导体体系）。"""
    return [
        "      &OT OFF\n      &END OT\n",
        "      SCF_GUESS ATOMIC\n",
        f"      EPS_SCF {eps_scf_val}\n",
        "      MAX_SCF 400\n",
        "      ADDED_MOS 200\n",
        "      &SMEAR ON\n",
        "        METHOD FERMI_DIRAC\n",
        "        ELECTRONIC_TEMPERATURE [K] 800\n",
        "      &END SMEAR\n",
        "      &MIXING\n",
        "        METHOD BROYDEN_MIXING\n",
        "        ALPHA 0.03\n",
        "        NBROYDEN 8\n",
        "      &END MIXING\n",
    ]


def _scf_body_ot_diis(eps_scf_val):
    """保持 OT，但换成 DIIS 加速 + OUTER_SCF 大循环。"""
    return [
        "      SCF_GUESS ATOMIC\n",
        "      MAX_SCF 400\n",
        f"      EPS_SCF {eps_scf_val}\n",
        "      &OT ON\n",
        "        MINIMIZER DIIS\n",
        "        PRECONDITIONER FULL_SINGLE_INVERSE\n",
        "      &END OT\n",
        "      &OUTER_SCF\n",
        "        MAX_SCF 10\n",
        f"        EPS_SCF {eps_scf_val}\n",
        "      &END OUTER_SCF\n",
    ]


def rebuild_inp_for_aimd(orig_lines, current_atoms, steps, timestep, temp, ensemble, scf_choice, 
                        final_charge, final_mult, inherited_uks, print_forces,
                        print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val,
                        baro_press="1.0", baro_timecon="100.0",
                        velocity_seed=None, keep_inherited_velocity=False,
                        source="geo_opt.inp"):
    """🧠 高精动力学状态机流式文本编译器：深度支持 NVT / NVE / NPT 全系综与手动 I/O 控制线

    模板结构不合法或缺少必需段时抛 ValueError（而不是 IndexError / 静默截断），
    source 仅用于在错误信息里指明模板来源。返回行列表，供 writelines 使用。

    初速度处理（依据 CP2K 手册：&VELOCITY 是 FORCE_EVAL>SUBSYS 下的**显式速度数据**段，
    本身没有温度关键字；按温度生成初速度由 &MD 的 TEMPERATURE 控制）：
    - 默认**丢弃**母版里继承来的 &SUBSYS/&VELOCITY，改由 CP2K 按 &MD TEMPERATURE
      重新随机生成初速度（keep_inherited_velocity=True 时才保留母版的显式速度）；
    - velocity_seed 给定时写 &GLOBAL/SEED，让这次随机初速度可复现。
    """
    try:
        doc = cp2kinp.parse(orig_lines)
    except cp2kinp.InpParseError as exc:
        raise ValueError(f"模板结构不合法（来源: {source}）: {exc}") from exc

    subsys = doc.find("FORCE_EVAL/SUBSYS")
    motion = doc.find("MOTION")
    for required, path in ((subsys, "FORCE_EVAL/SUBSYS"), (motion, "MOTION")):
        if required is None:
            raise ValueError(f"模板缺少 &{path} 段，无法改写为 AIMD（来源: {source}）")

    # 1. &GLOBAL：改成 MD 任务
    doc.ensure("GLOBAL").set("RUN_TYPE", "MD")
    doc.ensure("GLOBAL").set("PROJECT", "aimd")

    # 2. &COORD：整体替换为当前（可能已删原子）的坐标
    coord = subsys.first("COORD")
    if coord is None:
        raise ValueError(f"模板缺少 FORCE_EVAL/SUBSYS/COORD 段（来源: {source}）")
    coord.replace_body([
        f"      {atom.symbol:<10}    {atom.position[0]:>14.8f}"
        f"    {atom.position[1]:>14.8f}    {atom.position[2]:>14.8f}\n"
        for atom in current_atoms
    ])

    # 3. &QS：强制 ASPC 外推（MD 必需）
    qs = doc.ensure("FORCE_EVAL/DFT/QS")
    qs.drop("EXTRAPOLATION")
    qs.drop("EXTRAPOLATION_ORDER")
    qs.set("EXTRAPOLATION", "ASPC")
    qs.set("EXTRAPOLATION_ORDER", 3)

    # 4. &DFT：电荷 / 多重度 / UKS（由 common 的裁决函数给出）
    dft = doc.require("FORCE_EVAL/DFT")
    dft.set("CHARGE", final_charge)
    dft.set("MULTIPLICITY", final_mult)
    dft.set("UKS", " .TRUE." if inherited_uks else " .FALSE.")

    # 5. &SCF：按策略重建，或只调精度（保持母版设置）
    scf = dft.first("SCF")
    if scf is not None:
        if scf_choice == "diis_diag":
            scf.replace_body(_scf_body_diis_diag(eps_scf_val))
        elif scf_choice == "ot_diis":
            scf.replace_body(_scf_body_ot_diis(eps_scf_val))
        else:
            scf.set("EPS_SCF", eps_scf_val)
            outer = scf.first("OUTER_SCF")
            if outer is not None:
                outer.set("MAX_SCF", 10)
                outer.set("EPS_SCF", eps_scf_val)
            # MD 期间不必反复写 wfn：丢掉 &SCF/&PRINT
            scf.body = [item for item in scf.body
                        if not (isinstance(item, cp2kinp.Section) and item.name == "PRINT")]

    # 6. &MOTION：丢掉旧的运动控制段，重建 &MD / &PRINT
    #    ⚠️ &CONSTRAINT（冻结原子/固定底部层）必须保留：静默丢掉会改变物理条件
    motion.drop_children(keep=("CONSTRAINT",))
    if motion.first("CONSTRAINT") is not None:
        print("  -> [约束继承] 已保留母版 &MOTION/&CONSTRAINT 冻结原子设置")
    md_ensemble = "NPT_I" if ensemble == "NPT" else ensemble
    # 定压系综（NPT_I / NPT_F / NPT_IA / NPE_F / NPE_I）都需要控压段；
    # 控温段只有含温度控制的系综才需要（NPE_* 是"恒压不控温"）
    needs_barostat = md_ensemble.startswith(("NPT", "NPE"))
    needs_thermostat = md_ensemble.startswith(("NVT", "NPT", "LANGEVIN", "ISOKIN"))
    md = motion.append_section("MD", lines=[
        f"    ENSEMBLE {md_ensemble}\n",
        f"    STEPS {steps}\n",
        f"    TIMESTEP {timestep}\n",
        f"    TEMPERATURE {temp}\n",
    ])
    if needs_barostat:
        md.append_section("BAROSTAT", lines=[
            f"      PRESSURE [bar] {baro_press}\n",
            f"      TIMECON {baro_timecon}\n",
        ])
    if needs_thermostat:
        thermostat = md.append_section("THERMOSTAT", lines=[
            "      REGION GLOBAL\n",
            "      TYPE CSVR\n",
        ])
        thermostat.append_section("CSVR", lines=[f"        TIMECON {csvr_timecon}\n"])

    # 6b. 初速度（依据 CP2K 手册核对结果）
    #     &VELOCITY 是 FORCE_EVAL>SUBSYS 下的**显式速度数据**段（无温度关键字），
    #     按温度生成初速度由 &MD 的 TEMPERATURE 控制。母版里若残留显式初速度，
    #     不清掉就会被静默沿用 —— 默认丢弃，只有显式要求时才保留。
    if doc.find("FORCE_EVAL/SUBSYS/VELOCITY") is not None:
        if keep_inherited_velocity:
            print("  -> [初速度] 保留母版 &SUBSYS/&VELOCITY 中显式指定的初速度")
        else:
            doc.drop_path("FORCE_EVAL/SUBSYS/VELOCITY")
            print("  -> [初速度] 已丢弃母版 &SUBSYS/&VELOCITY：改由 CP2K 按 &MD 的 TEMPERATURE "
                  "重新随机生成初速度")
    if velocity_seed is not None:
        doc.ensure("GLOBAL").set("SEED", velocity_seed)
        print(f"  -> [初速度] 已写入 &GLOBAL/SEED {velocity_seed}：本次随机初速度可复现")

    printer = motion.append_section("PRINT")
    printer.append_section("TRAJECTORY", lines=["      FORMAT xyz\n"]).append_section(
        "EACH", lines=_each(print_freq))
    if print_forces:
        printer.append_section("FORCES", lines=["      FORMAT xyz\n"]).append_section(
            "EACH", lines=_each(print_freq))
    printer.append_section("CELL").append_section("EACH", lines=_each(print_freq))
    printer.append_section("RESTART", lines=[f"      BACKUP_COPIES {backup_copies}\n"]).append_section(
        "EACH", lines=_each(restart_freq))
    # &RESTART_HISTORY 的开关是"段行上的 lone keyword"，不能写成段内单独一行
    printer.append_section("RESTART_HISTORY", args="OFF")

    return doc.dump().splitlines(keepends=True)
