def _find_section_end(lines, start_idx, end_tag):
    """返回 [start_idx, EOF) 内第一处 &END ... 的行号；找不到返回 None。"""
    end_tag = end_tag.strip().upper()
    for i in range(start_idx, len(lines)):
        if lines[i].strip().upper().startswith(end_tag):
            return i
    return None


def rebuild_inp_for_aimd(orig_lines, current_atoms, steps, timestep, temp, ensemble, scf_choice, 
                        final_charge, final_mult, inherited_uks, print_forces,
                        print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val,
                        baro_press="1.0", baro_timecon="100.0", source="geo_opt.inp"):
    """🧠 高精动力学状态机流式文本编译器：深度支持 NVT / NVE / NPT 全系综与手动 I/O 控制线

    source 仅用于出错时指出模板来源；模板缺段时抛 ValueError（而不是 IndexError 或静默截断）。
    """
    final_lines = []
    idx = 0
    in_global = False
    in_subsys = False
    in_scf = False
    in_outer_scf = False
    motion_seen = False
    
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
                end_idx = _find_section_end(orig_lines, idx, "&END COORD")
                if end_idx is None:
                    raise ValueError(f"模板的 &COORD 段缺少 &END COORD 结束标记（来源: {source}）")
                final_lines.append("    &COORD\n")
                for atom in current_atoms:
                    final_lines.append(f"      {atom.symbol:<10}    {atom.position[0]:>14.8f}    {atom.position[1]:>14.8f}    {atom.position[2]:>14.8f}\n")
                final_lines.append("    &END COORD\n")
                idx = end_idx + 1; continue
            if s.startswith("&END SUBSYS"):
                in_subsys = False
                final_lines.append(line)
                idx += 1; continue
            final_lines.append(line)
            idx += 1; continue

        if s.startswith("&QS") and not s.startswith("&END"):
            end_idx = _find_section_end(orig_lines, idx, "&END QS")
            if end_idx is None:
                raise ValueError(f"模板的 &QS 段缺少 &END QS 结束标记（来源: {source}）")
            final_lines.append(line)
            for ql in orig_lines[idx + 1:end_idx]:
                if not (ql.strip().upper().startswith("EXTRAPOLATION")):
                    final_lines.append(ql)
            final_lines.append("      EXTRAPOLATION ASPC\n")
            final_lines.append("      EXTRAPOLATION_ORDER 3\n")
            final_lines.append(orig_lines[end_idx])
            idx = end_idx + 1; continue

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
                end_idx = _find_section_end(orig_lines, idx, "&END SCF")
                if end_idx is None:
                    raise ValueError(f"模板的 &SCF 段缺少 &END SCF 结束标记（来源: {source}）")
                idx = end_idx + 1; continue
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
                end_idx = _find_section_end(orig_lines, idx, "&END SCF")
                if end_idx is None:
                    raise ValueError(f"模板的 &SCF 段缺少 &END SCF 结束标记（来源: {source}）")
                idx = end_idx + 1; continue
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

        if s.startswith("&MOTION") and not s.startswith("&END"):
            motion_seen = True
            end_idx = _find_section_end(orig_lines, idx, "&END MOTION")
            if end_idx is None:
                raise ValueError(f"模板的 &MOTION 段缺少 &END MOTION 结束标记（来源: {source}）")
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
            
            final_lines.append("&END MOTION\n")
            idx = end_idx + 1; continue

        final_lines.append(line)
        idx += 1

    if not motion_seen:
        raise ValueError(f"模板缺少 &MOTION 段，无法改写为 AIMD（来源: {source}）")

    return final_lines