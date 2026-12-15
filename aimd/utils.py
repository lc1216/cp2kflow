def rebuild_inp_for_aimd(orig_lines, current_atoms, steps, timestep, temp, ensemble, scf_choice, 
                        final_charge, final_mult, inherited_uks, print_forces,
                        print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val,
                        baro_press="1.0", baro_timecon="100.0"):
    """🧠 高精动力学状态机流式文本编译器：深度支持 NVT / NVE / NPT 全系综与手动 I/O 控制线"""
    final_lines = []
    idx = 0
    in_global = False
    in_subsys = False
    skip_coord = False
    in_scf = False
    in_outer_scf = False
    
    while idx < len(orig_lines):
        line = orig_lines[idx]
        cleaned = line.strip()
        s = cleaned.upper()
        
        if not cleaned or cleaned.startswith('#') or cleaned.startswith('!'):
            final_lines.append(line)
            idx += 1; continue
            
        if s.startswith("&GLOBAL"):
            in_global = True
            final_lines.append(line)
            idx += 1; continue
        if in_global:
            if s.startswith("RUN_TYPE"):
                final_lines.append("  RUN_TYPE MD\n")
                idx += 1; continue
            if s.startswith("PROJECT"):
                final_lines.append("  PROJECT aimd\n")
                idx += 1; continue
            if s.startswith("&END GLOBAL"):
                in_global = False
                final_lines.append(line)
                idx += 1; continue
            final_lines.append(line)
            idx += 1; continue

        if s.startswith("&SUBSYS"):
            in_subsys = True
            final_lines.append(line)
            idx += 1; continue
        if in_subsys:
            if s.startswith("&COORD"):
                skip_coord = True
                final_lines.append("    &COORD\n")
                for atom in current_atoms:
                    final_lines.append(f"      {atom.symbol:<10}    {atom.position[0]:>14.8f}    {atom.position[1]:>14.8f}    {atom.position[2]:>14.8f}\n")
                final_lines.append("    &END COORD\n")
                idx += 1; continue
            if skip_coord:
                if s.startswith("&END COORD"):
                    skip_coord = False
                idx += 1; continue
            if s.startswith("&END SUBSYS"):
                in_subsys = False
                final_lines.append(line)
                idx += 1; continue
            final_lines.append(line)
            idx += 1; continue

        if s.startswith("&QS"):
            final_lines.append(line)
            idx += 1
            while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END QS"):
                ql = orig_lines[idx]
                if not (ql.strip().upper().startswith("EXTRAPOLATION")):
                    final_lines.append(ql)
                idx += 1
            final_lines.append("      EXTRAPOLATION ASPC\n")
            final_lines.append("      EXTRAPOLATION_ORDER 3\n")
            final_lines.append(orig_lines[idx])
            idx += 1; continue

        if s.startswith("&DFT") and not s.startswith("&END"):
            final_lines.append(line)
            final_lines.append(f"    CHARGE          {final_charge}\n")
            final_lines.append(f"    MULTIPLICITY    {final_mult}\n")
            final_lines.append(f"    UKS             {' .TRUE.' if inherited_uks else ' .FALSE.'}\n")
            idx += 1; continue

        if s.startswith("CHARGE") or s.startswith("MULTIPLICITY") or s.startswith("UKS"):
            idx += 1; continue

        if s.startswith("&SCF") and not s.startswith("&END"):
            if scf_choice == "diis_diag":
                final_lines.append("    &SCF\n")
                final_lines.append("      &OT OFF\n      &END OT\n")
                final_lines.append("      SCF_GUESS ATOMIC\n")
                final_lines.append(f"      EPS_SCF {eps_scf_val}\n")
                final_lines.append("      MAX_SCF 400\n")
                final_lines.append("      ADDED_MOS 200\n")
                final_lines.append("      &SMEAR ON\n")
                final_lines.append("        METHOD FERMI_DIRAC\n")
                final_lines.append("        ELECTRONIC_TEMPERATURE [K] 800\n")
                final_lines.append("      &END SMEAR\n")
                final_lines.append("      &MIXING\n")
                final_lines.append("        METHOD BROYDEN_MIXING\n")
                final_lines.append("        ALPHA 0.03\n")
                final_lines.append("        NBROYDEN 8\n")
                final_lines.append("      &END MIXING\n")
                final_lines.append("    &END SCF\n")
                while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END SCF"): 
                    idx += 1
                idx += 1; continue
            elif scf_choice == "ot_diis":
                final_lines.append("    &SCF\n")
                final_lines.append("      SCF_GUESS ATOMIC\n")
                final_lines.append("      MAX_SCF 400\n")
                final_lines.append(f"      EPS_SCF {eps_scf_val}\n")
                final_lines.append("      &OT ON\n")
                final_lines.append("        MINIMIZER DIIS\n")
                final_lines.append("        PRECONDITIONER FULL_SINGLE_INVERSE\n")
                final_lines.append("      &END OT\n")
                final_lines.append("      &OUTER_SCF\n")
                final_lines.append("        MAX_SCF 10\n")
                final_lines.append(f"        EPS_SCF {eps_scf_val}\n")
                final_lines.append("      &END OUTER_SCF\n")
                final_lines.append("    &END SCF\n")
                while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END SCF"): 
                    idx += 1
                idx += 1; continue
            else:
                in_scf = True
                final_lines.append(line)
                idx += 1; continue
        
        if in_scf:
            if s.startswith("EPS_SCF"):
                final_lines.append(f"      EPS_SCF {eps_scf_val}\n")
                idx += 1; continue
            if s.startswith("&OUTER_SCF"):
                in_outer_scf = True
                final_lines.append(line)
                idx += 1; continue
            if in_outer_scf:
                if s.startswith("MAX_SCF"):
                    final_lines.append("        MAX_SCF 10\n")
                    idx += 1; continue
                if s.startswith("EPS_SCF"):
                    final_lines.append(f"        EPS_SCF {eps_scf_val}\n")
                    idx += 1; continue
                if s.startswith("&END OUTER_SCF"):
                    in_outer_scf = False
                    final_lines.append(line)
                    idx += 1; continue
            if s.startswith("&END SCF"):
                in_scf = False
                final_lines.append(line)
                idx += 1; continue
            if s.startswith("&PRINT"):
                while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END PRINT"): 
                    idx += 1
                idx += 1; continue
            final_lines.append(line)
            idx += 1; continue

        if s.startswith("&MOTION"):
            final_lines.append(line)
            final_lines.append("  &MD\n")
            md_ensemble = "NPT_I" if ensemble == "NPT" else ensemble
            final_lines.append(f"    ENSEMBLE {md_ensemble}\n")
            final_lines.append(f"    STEPS {steps}\n")
            final_lines.append(f"    TIMESTEP {timestep}\n")
            final_lines.append(f"    TEMPERATURE {temp}\n")
            
            if ensemble == "NPT":
                final_lines.append("    &BAROSTAT\n")
                final_lines.append(f"      PRESSURE [bar] {baro_press}\n")
                final_lines.append(f"      TIMECON {baro_timecon}\n")
                final_lines.append("    &END BAROSTAT\n")
            
            if ensemble in ["NVT", "NPT"]:
                final_lines.append("    &THERMOSTAT\n")
                final_lines.append("      REGION GLOBAL\n")
                final_lines.append("      TYPE CSVR\n")
                final_lines.append("      &CSVR\n")
                final_lines.append(f"        TIMECON {csvr_timecon}\n")
                final_lines.append("      &END CSVR\n")
                final_lines.append("    &END THERMOSTAT\n")
            final_lines.append("  &END MD\n")
            
            final_lines.append("  &PRINT\n")
            final_lines.append("    &TRAJECTORY\n")
            final_lines.append(f"      &EACH\n        MD {print_freq}\n      &END EACH\n")
            final_lines.append("      FORMAT xyz\n")
            final_lines.append("    &END TRAJECTORY\n")
            
            if print_forces:
                final_lines.append("    &FORCES\n")
                final_lines.append(f"      &EACH\n        MD {print_freq}\n      &END EACH\n")
                final_lines.append("      FORMAT xyz\n")
                final_lines.append("    &END FORCES\n")
                
            final_lines.append("    &CELL\n")
            final_lines.append(f"      &EACH\n        MD {print_freq}\n      &END EACH\n")
            final_lines.append("    &END CELL\n")
            final_lines.append("    &RESTART\n")
            final_lines.append(f"      BACKUP_COPIES {backup_copies}\n")
            final_lines.append("      &EACH\n")
            final_lines.append(f"        MD {restart_freq}\n")
            final_lines.append("      &END EACH\n")
            final_lines.append("    &END RESTART\n")
            final_lines.append("    &RESTART_HISTORY OFF\n    &END RESTART_HISTORY\n")
            final_lines.append("  &END PRINT\n")
            
            while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END MOTION"): 
                idx += 1
            final_lines.append("&END MOTION\n")
            idx += 1; continue

        final_lines.append(line)
        idx += 1
        
    return final_lines

def rebuild_inp_for_geo(orig_lines, current_atoms, final_charge, final_mult, inherited_uks,
                        relax_cell=False):
    """替换扣原子后的坐标/晶胞；relax_cell=True 时生成 CELL_OPT，否则 GEO_OPT。"""
    final_lines = []
    idx = 0
    in_global = False
    in_subsys = False
    in_cell = False
    skip_coord = False
    in_dft = False

    while idx < len(orig_lines):
        line = orig_lines[idx]
        s = line.split("#")[0].strip().upper()

        if s.startswith("&GLOBAL"):
            in_global = True
            final_lines.append(line)
            idx += 1
            continue
        if in_global:
            if s.startswith("RUN_TYPE"):
                final_lines.append("  RUN_TYPE CELL_OPT\n" if relax_cell else "  RUN_TYPE GEO_OPT\n")
                idx += 1
                continue
            if s.startswith("PROJECT"):
                final_lines.append("  PROJECT cell_opt\n" if relax_cell else "  PROJECT geo_opt\n")
                idx += 1
                continue
            if s.startswith("&END GLOBAL"):
                in_global = False
                final_lines.append(line)
                idx += 1
                continue
            final_lines.append(line)
            idx += 1
            continue

        if s.startswith("&SUBSYS"):
            in_subsys = True
            final_lines.append(line)
            idx += 1
            continue
        if in_subsys:
            if s.startswith("&CELL") and not s.startswith("&END"):
                in_cell = True
                final_lines.append("    &CELL\n")
                labels = ("A", "B", "C")
                for label, vec in zip(labels, current_atoms.cell):
                    final_lines.append(
                        f"      {label} {vec[0]:.10f} {vec[1]:.10f} {vec[2]:.10f}\n"
                    )
                final_lines.append("    &END CELL\n")
                idx += 1
                continue
            if in_cell:
                if s.startswith("&END CELL"):
                    in_cell = False
                idx += 1
                continue
            if s.startswith("&COORD"):
                skip_coord = True
                final_lines.append("    &COORD\n")
                for atom in current_atoms:
                    final_lines.append(
                        f"      {atom.symbol:<10}    {atom.position[0]:>14.8f}    "
                        f"{atom.position[1]:>14.8f}    {atom.position[2]:>14.8f}\n"
                    )
                final_lines.append("    &END COORD\n")
                idx += 1
                continue
            if skip_coord:
                if s.startswith("&END COORD"):
                    skip_coord = False
                idx += 1
                continue
            if s.startswith("&END SUBSYS"):
                in_subsys = False
                final_lines.append(line)
                idx += 1
                continue
            final_lines.append(line)
            idx += 1
            continue

        if s.startswith("&DFT") and not s.startswith("&END"):
            in_dft = True
            final_lines.append(line)
            final_lines.append(f"    CHARGE          {final_charge}\n")
            final_lines.append(f"    MULTIPLICITY    {final_mult}\n")
            final_lines.append(f"    UKS             {' .TRUE.' if inherited_uks else ' .FALSE.'}\n")
            idx += 1
            continue
        if in_dft:
            if s.startswith("CHARGE") or s.startswith("MULTIPLICITY") or s.startswith("UKS"):
                idx += 1
                continue
            if s.startswith("&END DFT"):
                in_dft = False
            final_lines.append(line)
            idx += 1
            continue

        if s.startswith("&MOTION"):
            final_lines.append(line)
            idx += 1
            converted = False
            while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END MOTION"):
                ml = orig_lines[idx]
                mu = ml.strip().upper()
                if mu.startswith("&CONSTRAINT"):
                    while idx < len(orig_lines) and not orig_lines[idx].strip().upper().startswith("&END CONSTRAINT"):
                        idx += 1
                    idx += 1
                    continue
                if mu.startswith("&GEO_OPT"):
                    if relax_cell:
                        final_lines.append(ml.replace("&GEO_OPT", "&CELL_OPT"))
                    else:
                        final_lines.append(ml)
                    converted = True
                elif mu.startswith("&END GEO_OPT"):
                    if relax_cell:
                        final_lines.append(ml.replace("&END GEO_OPT", "&END CELL_OPT"))
                    else:
                        final_lines.append(ml)
                elif mu.startswith("&CELL_OPT"):
                    if relax_cell:
                        final_lines.append(ml)
                    else:
                        final_lines.append(ml.replace("&CELL_OPT", "&GEO_OPT"))
                    converted = True
                elif mu.startswith("&END CELL_OPT"):
                    if relax_cell:
                        final_lines.append(ml)
                    else:
                        final_lines.append(ml.replace("&END CELL_OPT", "&END GEO_OPT"))
                else:
                    final_lines.append(ml)
                idx += 1
            if not converted:
                if relax_cell:
                    final_lines.append("  &CELL_OPT\n    MAX_ITER 200\n  &END CELL_OPT\n")
                else:
                    final_lines.append("  &GEO_OPT\n    MAX_ITER 200\n  &END GEO_OPT\n")
            if idx < len(orig_lines):
                final_lines.append(orig_lines[idx])
                idx += 1
            continue

        final_lines.append(line)
        idx += 1

    return final_lines

def replace_cell_block(lines, cell):
    """把 &SUBSYS 内的 &CELL 替换为给定晶胞；不碰 &PRINT &CELL。"""
    if cell is None:
        return lines
    out = []
    idx = 0
    in_subsys = False
    while idx < len(lines):
        line = lines[idx]
        s = line.split("#")[0].strip().upper()
        if s.startswith("&SUBSYS"):
            in_subsys = True
            out.append(line)
            idx += 1
            continue
        if s.startswith("&END SUBSYS"):
            in_subsys = False
            out.append(line)
            idx += 1
            continue
        if in_subsys and s.startswith("&CELL") and not s.startswith("&END"):
            out.append(line)
            labels = ("A", "B", "C")
            for label, vec in zip(labels, cell):
                out.append(f"      {label} {vec[0]:.10f} {vec[1]:.10f} {vec[2]:.10f}\n")
            while idx < len(lines) and not lines[idx].strip().upper().startswith("&END CELL"):
                idx += 1
            if idx < len(lines):
                out.append(lines[idx])
            idx += 1
            continue
        out.append(line)
        idx += 1
    return out


def ensure_geo_outputs(lines):
    """确保 GEO_OPT/CELL_OPT 输出 xyz 轨迹和 cell 文件。

    阶段 2 依赖 ``cell_opt-pos-1.xyz`` 和 ``cell_opt-1.cell``。不同
    Multiwfn/母版输入可能只打印 PDB，因此在阶段 1 生成输入时统一补齐。
    """
    lines = list(lines)

    def section_name(line):
        return line.split("#")[0].strip().upper()

    def is_section(line, name):
        s = section_name(line)
        return s == f"&{name}" or s.startswith(f"&{name} ")

    motion_start = None
    motion_end = None
    for i, line in enumerate(lines):
        if is_section(line, "MOTION"):
            motion_start = i
        elif motion_start is not None and section_name(line).startswith("&END MOTION"):
            motion_end = i
            break
    if motion_start is None or motion_end is None:
        return lines

    print_start = None
    print_end = None
    for i in range(motion_start, motion_end):
        if is_section(lines[i], "PRINT"):
            print_start = i
            for j in range(i + 1, motion_end):
                if section_name(lines[j]).startswith("&END PRINT"):
                    print_end = j
                    break
            break

    if print_start is None:
        block = [
            "    &PRINT\n",
            "      &TRAJECTORY\n",
            "        FORMAT xyz\n",
            "      &END TRAJECTORY\n",
            "      &CELL\n",
            "      &END CELL\n",
            "    &END PRINT\n",
        ]
        return lines[:motion_end] + block + lines[motion_end:]

    if print_end is None:
        return lines

    inner = lines[print_start + 1:print_end]
    traj_start = None
    traj_end = None
    for i, line in enumerate(inner):
        if is_section(line, "TRAJECTORY"):
            traj_start = i
            for j in range(i + 1, len(inner)):
                if section_name(inner[j]).startswith("&END TRAJECTORY"):
                    traj_end = j
                    break
            break

    if traj_start is None:
        inner.extend([
            "      &TRAJECTORY\n",
            "        FORMAT xyz\n",
            "      &END TRAJECTORY\n",
        ])
    elif traj_end is not None:
        format_index = None
        for i in range(traj_start + 1, traj_end):
            if section_name(inner[i]).startswith("FORMAT"):
                if format_index is None:
                    inner[i] = "        FORMAT xyz\n"
                else:
                    inner[i] = ""
                format_index = i
        if format_index is None:
            inner.insert(traj_end, "        FORMAT xyz\n")
        inner = [line for line in inner if line]

    if not any(is_section(line, "CELL") for line in inner):
        inner.extend([
            "      &CELL\n",
            "      &END CELL\n",
        ])

    return lines[:print_start + 1] + inner + lines[print_end:]
