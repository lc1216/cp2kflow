import os
import sys
import glob
import re
import numpy as np
from common import parse_cell_from_inp, ase_read, ase_write, find_mic

def run_convergence_workflow():
    print("\n======================================================================================\n 📊 Core Monitoring Center (conv): Analyzing the latest optimization logs...\n======================================================================================")
    out_files = [f for f in glob.glob("*.out") if not os.path.splitext(os.path.basename(f))[0].isdigit() and "slurm" not in f.lower()]
    if not out_files: sys.exit(1)
    target_out = sorted(out_files, key=os.path.getmtime, reverse=True)[0]
    with open(target_out, 'r', encoding='utf-8', errors='ignore') as f: content = f.read()
    steps_data = re.split(r'OPT\|\s*\*{40,}', content); valid_records = []
    for block in steps_data:
        if "Step number" not in block: continue
        step_num = re.search(r'Step number\s+(\d+)', block)
        energy = re.search(r'Total energy\s+\[hartree\]\s+([-\d\.]+)', block)
        max_step = re.search(r'Maximum step size\s+([\d\.]+)', block); max_step_conv = re.search(r'Maximum step size is converged\s+(\w+)', block)
        rms_step = re.search(r'RMS step size\s+([\d\.]+)', block); rms_step_conv = re.search(r'RMS step size is converged\s+(\w+)', block)
        max_grad = re.search(r'Maximum gradient\s+([\d\.]+)', block); max_grad_conv = re.search(r'Maximum gradient is converged\s+(\w+)', block)
        rms_grad = re.search(r'RMS gradient\s+([\d\.]+)', block); rms_grad_conv = re.search(r'RMS gradient is converged\s+(\w+)', block)
        if step_num and energy:
            valid_records.append({
                "step": int(step_num.group(1)), "energy": energy.group(1),
                "max_step": f"{max_step.group(1)} [{max_step_conv.group(1)}]" if max_step and max_step_conv else "N/A",
                "rms_step": f"{rms_step.group(1)} [{rms_step_conv.group(1)}]" if rms_step and rms_step_conv else "N/A",
                "max_grad": f"{max_grad.group(1)} [{max_grad_conv.group(1)}]" if max_grad and max_grad_conv else "N/A",
                "rms_grad": f"{rms_grad.group(1)} [{rms_grad_conv.group(1)}]" if rms_grad and rms_grad_conv else "N/A"
            })
    if not valid_records: sys.exit(0)
    print(f"{'Step':^6} | {'Total energy':^16} | {'Maximum step size':^21} | {'RMS step size':^21} | {'Maximum gradient':^20} | {'RMS gradient':^20}\n" + "-" * 118)
    for r in valid_records: print(f"{r['step']:^6} | {r['energy']:<16} | {r['max_step']:<21} | {r['rms_step']:<21} | {r['max_grad']:<20} | {r['rms_grad']:<20}")

def run_neb_energy_workflow(window_size=15):
    print("\n======================================================================================\n 📊 NEB Energy Monitor (conv neb_energy): Compiling Replica Energy Trajectories...\n======================================================================================")
    
    # 🧠 Dynamic CLI parameter parser for sliding window size 'n'
    if len(sys.argv) > 3 and sys.argv[2].lower() in ['neb_energy', 'e']:
        try: window_size = int(sys.argv[3])
        except ValueError: window_size = 15

    files = glob.glob("*-BAND*.out")
    if not files: sys.exit(1)
    file_map = {int(re.search(r'-BAND(\d+)\.out', f, re.I).group(1)): f for f in files if re.search(r'-BAND(\d+)\.out', f, re.I)}
    sorted_indices = sorted(file_map.keys()); replica_energies = {}; max_steps = 0
    
    for idx in sorted_indices:
        with open(file_map[idx], 'r', encoding='utf-8', errors='ignore') as f_obj: content = f_obj.read()
        macro_markers = [m.start() for m in re.finditer(r'RMS DISPLACEMENT', content)]
        step_energies, last_pos = [], 0
        for pos in macro_markers:
            window = content[max(last_pos, pos - 8000):pos]
            energies = re.findall(r'Total energy:\s+([-\d\.]+)', window)
            if not energies: energies = re.findall(r'ENERGY\|\s*Total FORCE_EVAL\s*.*?\s*energy\s*\[hartree\]\s*([-\d\.]+)', window)
            step_energies.append(float(energies[-1]) if energies else None)
            last_pos = pos
        replica_energies[idx] = step_energies; max_steps = max(max_steps, len(step_energies))
        
    header = f"  Step  "
    for idx in sorted_indices: header += f" | {'BAND'+str(idx):^14}"
    header += f" | {'Max-Min (eV)':^16} | {'Topology Diagnosis'}"
    header_line = "-" * (8 + len(sorted_indices)*17 + 19 + 25)
    print(header + "\n" + header_line)
    
    valid_steps, max_min_vals = [], []
    topo_pass_flags = {} 
    topo_status_strings = {} 
    
    for step in range(max_steps):
        row_str, row_energies = f"   {step:<3}  ", []
        for idx in sorted_indices:
            el = replica_energies[idx]
            if step < len(el) and el[step] is not None:
                row_str += f" | {el[step]:>14.6f}"; row_energies.append(el[step])
            else: row_str += f" | {'N/A':^14}"
            
        if row_energies and len(row_energies) == len(sorted_indices): 
            max_min_val = (max(row_energies) - min(row_energies)) * 27.2114
            row_str += f" | {max_min_val:>16.4f}"
            
            # 🌟 Spatial Topology Filter Engine
            is_energy = row_energies[0]
            fs_energy = row_energies[-1]
            has_sink = False
            
            # 1. Catch unphysical energy collapse / structural artifacts
            for i in range(1, len(row_energies) - 1):
                if row_energies[i] < is_energy and row_energies[i] < fs_energy:
                    has_sink = True
                if row_energies[i] < row_energies[i-1] and row_energies[i] < row_energies[i+1]:
                    has_sink = True
            
            # 2. Catch multi-peak sawtooth spin-state hopping oscillations
            diffs = [row_energies[k+1] - row_energies[k] for k in range(len(row_energies)-1)]
            signs = [1 if d > 1e-7 else (-1 if d < -1e-7 else 0) for d in diffs]
            signs = [s for s in signs if s != 0]
            sign_changes = sum(1 for k in range(len(signs)-1) if signs[k] != signs[k+1])
            
            if has_sink:
                status_str = "Collapsed"
                is_topo_healthy = False
            elif sign_changes >= 2:
                status_str = "Oscillated"
                is_topo_healthy = False
            else:
                status_str = "Single-Peak"
                is_topo_healthy = True
                
            topo_pass_flags[step] = is_topo_healthy
            topo_status_strings[step] = status_str
            row_str += f" | {status_str}"
            
            valid_steps.append(step)
            max_min_vals.append(max_min_val)
        else:
            row_str += f" | {'N/A':^16} | Null"
            topo_pass_flags[step] = False
            topo_status_strings[step] = "Null"
        print(row_str)
        
    total_valid = len(max_min_vals)
    if total_valid > 0:
        actual_window = min(window_size, total_valid)
        
        # =========================================================================
        # 🟢 Approach 1: Unfiltered Topology (Pure Mathematical Sliding Window)
        # =========================================================================
        best_range_unfiltered = float('inf')
        best_start_unfiltered = 0
        for i in range(total_valid - actual_window + 1):
            window_slice = max_min_vals[i : i + actual_window]
            window_range = max(window_slice) - min(window_slice)
            if window_range < best_range_unfiltered:
                best_range_unfiltered = window_range
                best_start_unfiltered = i
                
        vals_unfiltered = max_min_vals[best_start_unfiltered : best_start_unfiltered + actual_window]
        steps_unfiltered = valid_steps[best_start_unfiltered : best_start_unfiltered + actual_window]
        avg_unfiltered = np.mean(vals_unfiltered)
        rec_step_unfiltered = steps_unfiltered[np.argmin([abs(v - avg_unfiltered) for v in vals_unfiltered])]
        
        print("\n" + "="*95)
        print(f" 📊 【Approach 1: Unfiltered Topology】 Sliding Window Optimization ({actual_window} Steps: Step {steps_unfiltered[0]} - Step {steps_unfiltered[-1]})")
        print("-"*95)
        # 🌟 Realigned with absolute fluctuation range bounds and standard deviations inline
        print(f"  -> Average Diffusion Barrier        : {avg_unfiltered:.4f} ± {np.std(vals_unfiltered):.4f} eV (Range: {min(vals_unfiltered):.4f} - {max(vals_unfiltered):.4f} eV)")
        print(f"  -> Window Max-Min Range Variance    : {max(vals_unfiltered)-min(vals_unfiltered):.4f} eV")
        print(f"  🚀 【Recommended TS Frame Solution】 : Strongly recommend using historical Step 【{rec_step_unfiltered}】")
        print(f"     [Blind Spot Warning] : This choice is purely mathematical. Target frame topology state: {topo_status_strings[rec_step_unfiltered]}")
        
        # =========================================================================
        # 🔵 Approach 2: Filtered Topology (Rigid Shape-Constrained Physical Defense Window)
        # =========================================================================
        best_range_filtered = float('inf')
        best_start_filtered = -1
        
        for i in range(total_valid - actual_window + 1):
            window_steps = valid_steps[i : i + actual_window]
            if all(topo_pass_flags[st] for st in window_steps):
                window_slice = max_min_vals[i : i + actual_window]
                window_range = max(window_slice) - min(window_slice)
                if window_range < best_range_filtered:
                    best_range_filtered = window_range
                    best_start_filtered = i
                    
        print("\n" + "="*95)
        if best_start_filtered != -1:
            vals_filtered = max_min_vals[best_start_filtered : best_start_filtered + actual_window]
            steps_filtered = valid_steps[best_start_filtered : best_start_filtered + actual_window]
            avg_filtered = np.mean(vals_filtered)
            rec_step_filtered = steps_filtered[np.argmin([abs(v - avg_filtered) for v in vals_filtered])]
            
            print(f" 📈 【Approach 2: Filtered Topology】 Physical Single-Peak Window ({actual_window} Steps: Step {steps_filtered[0]} - Step {steps_filtered[-1]})")
            print("-"*95)
            # 🌟 Realigned with absolute fluctuation range bounds and standard deviations inline
            print(f"  -> Clean Average Diffusion Barrier  : {avg_filtered:.4f} ± {np.std(vals_filtered):.4f} eV (Range: {min(vals_filtered):.4f} - {max(vals_filtered):.4f} eV)")
            print(f"  -> Nominal Window Max-Min Variance  : {max(vals_filtered)-min(vals_filtered):.4f} eV")
            print(f"  🚀 【Recommended TS Frame Solution】 : Safely locked using historical Step 【{rec_step_filtered}】")
            print(f"     [Physical Endorsement] : Validated as a nominal single-peak diffusion profile. Zero unphysical artifacts detected.")
        else:
            # Fallback Branch: Retrieve the single best isolated healthy frame
            isolated_healthy_steps = [st for st in valid_steps if topo_pass_flags[st]]
            if isolated_healthy_steps:
                healthy_vals = [max_min_vals[valid_steps.index(st)] for st in isolated_healthy_steps]
                rec_step_filtered = isolated_healthy_steps[np.argmin(healthy_vals)] 
                rec_barrier = min(healthy_vals)
                
                print(" 📈 【Approach 2: Filtered Topology】 Global Fallback Retrieval Engaged")
                print("-"*95)
                print(f"  ⚠️ [Log] No continuous {actual_window}-step platform passed the strict topology verification rule.")
                print(f"  🚀 【Recommended TS Frame Solution】 : Cross-fault selection locked at Step 【{rec_step_filtered}】")
                print(f"     [Single-Frame Alignment] : Barrier = {rec_barrier:.4f} eV. This is the sole remaining [Single-Peak] survivor.")
            else:
                print(" ❌ 【Approach 2: Filtered Topology】 Physical Meltdown Alarm Triggered!")
                print("-"*95)
                print("  🚨 [Fatal Profile Error] : NO STEP in the entire optimization history complies with a single-peak profile.")
                print("  💡 [Expert Troubleshooting Guide] : Electronic state or path coordinates have fundamentally decoupled.")
                print("                     Run `python cp2kflow.py neb3 [Early Healthy Step]` to rewind the path timewave,")
                print("                     and enforce [DIIS Minimizer] with tweaked K_SPRING parameters for rigid spin/charge correction.")
        print("="*95 + "\n")

def run_neb_force_workflow():
    print("\n======================================================================================\n 📊 NEB Convergence Control (conv neb_force): Extracting Global Path Convergence Metrics...\n======================================================================================")
    band_files = glob.glob("*-BAND1.out") + glob.glob("*-BAND01.out") + glob.glob("*-BAND1.log")
    if not band_files: band_files = [f for f in glob.glob("*.out") if not os.path.splitext(os.path.basename(f))[0].isdigit() and "slurm" not in f.lower()]
    if not band_files: sys.exit(1)
    target_out = sorted(band_files, key=os.path.getmtime, reverse=True)[0]
    print(f" -> Scanning NEB optimization convergence log deeply: {target_out}")
    with open(target_out, 'r', encoding='utf-8', errors='ignore') as f_obj: lines = f_obj.readlines()
    
    records, current_step, idx = [], 0, 0
    while idx < len(lines):
        match_step = re.search(r'STEP\s*NUMBER\s*:\s*(\d+)', lines[idx], re.I) or re.search(r'Band\s+Step\s+Nr\s*.\s*:\s*(\d+)', lines[idx], re.I)
        if match_step: current_step = int(match_step.group(1))
        if "RMS DISPLACEMENT" in lines[idx]:
            window = "".join(lines[max(0, idx-2):min(len(lines), idx+8)])
            rms_disp = re.search(r'RMS DISPLACEMENT\s*[=:]?\s*([-\d\.]+)\s*\[\s*([-\d\.]+)\s*\]\s*\(\s*(\w+)\)', window, re.I)
            max_disp = re.search(r'MAX DISPLACEMENT\s*[=:]?\s*([-\d\.]+)\s*\[\s*([-\d\.]+)\s*\]\s*\(\s*(\w+)\)', window, re.I)
            rms_force = re.search(r'RMS FORCE\s*[=:]?\s*([-\d\.]+)\s*\[\s*([-\d\.]+)\s*\]\s*\(\s*(\w+)\)', window, re.I)
            max_force = re.search(r'MAX FORCE\s*[=:]?\s*([-\d\.]+)\s*\[\s*([-\d\.]+)\s*\]\s*\(\s*(\w+)\)', window, re.I)
            if rms_disp and max_disp and rms_force and max_force:
                records.append({"step": current_step, "rms_disp": f"{rms_disp.group(1)} [{rms_disp.group(2)}] ( {rms_disp.group(3)} )", "max_disp": f"{max_disp.group(1)} [{max_disp.group(2)}] ( {max_disp.group(3)} )", "rms_force": f"{rms_force.group(1)} [{rms_force.group(2)}] ( {rms_force.group(3)} )", "max_force": f"{max_force.group(1)} [{max_force.group(2)}] ( {max_force.group(3)} )"})
        idx += 1
    header = f"{'Step':^6} | {'RMS Displacement':^26} | {'Max Displacement':^26} | {'RMS Force':^22} | {'Max Force':^22}"
    print(header + f"\n{'-'*6}-+-{'-'*26}-+-{'-'*26}-+-{'-'*22}-+-{'-'*22}")
    for r in records: print(f"{r['step']:^6} | {r['rms_disp']:<26} | {r['max_disp']:<26} | {r['rms_force']:<22} | {r['max_force']:<22}")

def run_neb_traj_workflow(frame_idx="-1"):
    try: idx_to_read = int(frame_idx)
    except ValueError: idx_to_read = -1
    print("\n======================================================================================")
    print(f"   📊 Core Data Analysis (conv neb_traj): Fetching path coordinate overlay at step {idx_to_read if idx_to_read != -1 else 'relaxed'}...")
    print("======================================================================================")
    xyz_candidates = list(dict.fromkeys(glob.glob("*-pos-Replica_nr_*-1.xyz") + glob.glob("*-pos-Replica_nr_*.xyz")))
    if not xyz_candidates: sys.exit(1)
    file_map = {int(re.search(r'Replica_nr_(\d+)', f).group(1)): f for f in xyz_candidates if re.search(r'Replica_nr_(\d+)', f)}
    sorted_indices = sorted(file_map.keys())
    
    inp_path = "neb.inp" if os.path.exists("neb.inp") else glob.glob("*.inp")[0]
    cell_vectors = parse_cell_from_inp(inp_path)
    if cell_vectors is None: sys.exit(1)
    
    images = []
    for idx in sorted_indices:
        try:
            atoms = ase_read(file_map[idx], index=idx_to_read)
            atoms.set_cell(cell_vectors); atoms.set_pbc(True); images.append(atoms)
        except Exception: sys.exit(1)
            
    all_pos = np.array([img.get_positions() for img in images])
    dist = np.array([np.linalg.norm(find_mic(all_pos[-1][i] - all_pos[0][i], cell_vectors, True)[0]) for i in range(len(images[0]))])
    adaptive_threshold = max(1.8, np.max(dist) * 0.65)
    migrating_idx, framework_idx = np.where(dist >= adaptive_threshold)[0], np.where(dist < adaptive_threshold)[0]
    
    from ase import Atoms
    overlay_structure = Atoms(symbols=[images[0][i].symbol for i in framework_idx], positions=np.mean(all_pos[:, framework_idx, :], axis=0), cell=cell_vectors, pbc=True)
    migrating_symbols = [images[0][i].symbol for i in migrating_idx]
    for step_idx in range(len(images)):
        overlay_structure += Atoms(symbols=migrating_symbols, positions=all_pos[step_idx, migrating_idx, :])
        
    output_path = f"POSCAR_overlay_step_{idx_to_read}" if idx_to_read != -1 else "POSCAR_overlay_relaxed"
    ase_write(output_path, overlay_structure, format="vasp", direct=True)
    print("\n" + "="*50 + f"\n🎉 [NEB Path Overlay Rendering Complete]\n -> Target file exported: {os.path.abspath(output_path)}\n" + "="*50)