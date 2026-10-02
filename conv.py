import os
import sys
import glob
import re
import numpy as np
from common import parse_cell_from_inp, ase_read, ase_write, find_mic

def run_convergence_workflow():
    print("\n======================================================================================\n 📊 Core Monitoring Center (conv): Analyzing the latest optimization logs...\n======================================================================================")
    out_files = [f for f in glob.glob("*.out") if not os.path.splitext(os.path.basename(f))[0].isdigit() and "slurm" not in f.lower()]
    if not out_files: 
        print("[错误] 当前目录下未找到有效的 *.out 优化日志文件！")
        sys.exit(1)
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
    if not valid_records: 
        print("⚠️ [提示] 未能从优化日志中提取到有效的几何收敛步数据。")
        sys.exit(0)
    print(f"{'Step':^6} | {'Total energy':^16} | {'Maximum step size':^21} | {'RMS step size':^21} | {'Maximum gradient':^20} | {'RMS gradient':^20}\n" + "-" * 118)
    for r in valid_records: print(f"{r['step']:^6} | {r['energy']:<16} | {r['max_step']:<21} | {r['rms_step']:<21} | {r['max_grad']:<20} | {r['rms_grad']:<20}")

def run_neb_energy_workflow(window_size=15):
    print("\n======================================================================================\n 📊 NEB Energy Monitor (conv neb_energy): Compiling Replica Energy Trajectories...\n======================================================================================")
    
    if len(sys.argv) > 3 and sys.argv[2].lower() in ['neb_energy', 'e']:
        try: window_size = int(sys.argv[3])
        except ValueError: window_size = 15

    all_steps_data = []

    candidate_main_outs = ["neb.out"] + [f for f in glob.glob("*.out") if not os.path.splitext(os.path.basename(f))[0].isdigit() and "slurm" not in f.lower() and "-BAND" not in f and "-r-" not in f]
    main_out = candidate_main_outs[0] if os.path.exists(candidate_main_outs[0]) else (candidate_main_outs[1] if len(candidate_main_outs) > 1 else None)

    if main_out and os.path.exists(main_out):
        with open(main_out, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        
        blocks = re.findall(r'STEP NUMBER\s*=\s*(\d+).*?ENERGIES \[au\]\s*=\s*([-\d\.\s]+?)(?=\n\s*(?:BAND TOTAL ENERGY|DISTANCES REP|\*{10,}))', content, re.DOTALL)
        for step_str, energies_str in blocks:
            energies = [float(x) for x in energies_str.strip().split()]
            if energies:
                all_steps_data.append((int(step_str), energies))

    if not all_steps_data:
        files = glob.glob("*-BAND*.out")
        if files:
            file_map = {int(re.search(r'-BAND(\d+)\.out', f, re.I).group(1)): f for f in files if re.search(r'-BAND(\d+)\.out', f, re.I)}
            sorted_indices = sorted(file_map.keys())
            replica_energies = {}
            for idx in sorted_indices:
                with open(file_map[idx], 'r', encoding='utf-8', errors='ignore') as f_obj:
                    c = f_obj.read()
                energies = re.findall(r'ENERGY\|\s*Total FORCE_EVAL\s*.*?\s*energy\s*\[hartree\]\s*:\s*([-\d\.]+)', c, re.I)
                if not energies:
                    energies = re.findall(r'Total energy:\s+([-\d\.]+)', c, re.I)
                replica_energies[idx] = [float(e) for e in energies]
            
            min_steps = min(len(replica_energies[idx]) for idx in sorted_indices) if sorted_indices else 0
            for step in range(min_steps):
                all_steps_data.append((step, [replica_energies[idx][step] for idx in sorted_indices]))

    if not all_steps_data:
        print("⚠️ [提示] 尚未捕获到有效的 NEB 步数能量数据（计算可能刚启动或正在进行首步 SCF 迭代，请稍后刷新）。")
        return

    n_rep = len(all_steps_data[0][1])
    header = f"  Step  "
    for idx in range(1, n_rep + 1): header += f" | {'BAND'+str(idx):^14}"
    header += f" | {'Max-Min (eV)':^16} | {'Topology Diagnosis'}"
    header_line = "-" * (8 + n_rep * 17 + 19 + 25)
    print(header + "\n" + header_line)

    valid_steps, max_min_vals = [], []
    topo_pass_flags, topo_status_strings = {}, {}

    for step_num, row_energies in all_steps_data:
        row_str = f"   {step_num:<3}  "
        for val in row_energies:
            row_str += f" | {val:>14.6f}"

        max_min_val = (max(row_energies) - min(row_energies)) * 27.211386
        row_str += f" | {max_min_val:>16.4f}"

        is_energy, fs_energy = row_energies[0], row_energies[-1]
        has_sink = False
        for i in range(1, len(row_energies) - 1):
            if row_energies[i] < is_energy and row_energies[i] < fs_energy:
                has_sink = True
            if row_energies[i] < row_energies[i-1] and row_energies[i] < row_energies[i+1]:
                has_sink = True

        diffs = [row_energies[k+1] - row_energies[k] for k in range(len(row_energies)-1)]
        signs = [1 if d > 1e-7 else (-1 if d < -1e-7 else 0) for d in diffs]
        signs = [s for s in signs if s != 0]
        sign_changes = sum(1 for k in range(len(signs)-1) if signs[k] != signs[k+1])

        if has_sink:
            status_str, is_topo_healthy = "Collapsed", False
        elif sign_changes >= 2:
            status_str, is_topo_healthy = "Oscillated", False
        else:
            status_str, is_topo_healthy = "Single-Peak", True

        topo_pass_flags[step_num] = is_topo_healthy
        topo_status_strings[step_num] = status_str
        row_str += f" | {status_str}"

        valid_steps.append(step_num)
        max_min_vals.append(max_min_val)
        print(row_str)

    total_valid = len(max_min_vals)
    if total_valid > 0:
        actual_window = min(window_size, total_valid)
        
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
        print(f" 📊 【Approach 1: Unfiltered Topology】 纯数学滑动窗口收敛评估 ({actual_window} 步: Step {steps_unfiltered[0]} - Step {steps_unfiltered[-1]})")
        print("-"*95)
        print(f"  -> 平均扩散势垒跨度 (Max-Min)         : {avg_unfiltered:.4f} ± {np.std(vals_unfiltered):.4f} eV (波动区间: {min(vals_unfiltered):.4f} - {max(vals_unfiltered):.4f} eV)")
        print(f"  -> 窗口最大峰谷差 Variance          : {max(vals_unfiltered)-min(vals_unfiltered):.4f} eV")
        print(f"  🚀 【推荐参考过渡态帧】              : 推荐选用历史 Step 【{rec_step_unfiltered}】")
        print(f"     [拓扑状态审计]                    : 目标帧拓扑形态为 {topo_status_strings[rec_step_unfiltered]}")
        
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
            
            print(f" 📈 【Approach 2: Filtered Topology】 严格单峰物理防御窗口 ({actual_window} 步: Step {steps_filtered[0]} - Step {steps_filtered[-1]})")
            print("-"*95)
            print(f"  -> 纯净单峰平均扩散势垒              : {avg_filtered:.4f} ± {np.std(vals_filtered):.4f} eV (波动区间: {min(vals_filtered):.4f} - {max(vals_filtered):.4f} eV)")
            print(f"  -> 物理窗口势垒波动方差              : {max(vals_filtered)-min(vals_filtered):.4f} eV")
            print(f"  🚀 【推荐参考过渡态帧】              : 稳固锁定历史 Step 【{rec_step_filtered}】")
            print(f"     [物理认证背书]                    : 经严格拓扑校验，确认为理想单峰扩散构型。")
        else:
            isolated_healthy_steps = [st for st in valid_steps if topo_pass_flags[st]]
            if isolated_healthy_steps:
                healthy_vals = [max_min_vals[valid_steps.index(st)] for st in isolated_healthy_steps]
                rec_step_filtered = isolated_healthy_steps[np.argmin(healthy_vals)] 
                rec_barrier = min(healthy_vals)
                
                print(" 📈 【Approach 2: Filtered Topology】 全局单点健康帧回退检索")
                print("-"*95)
                print(f"  ⚠️ [提示] 尚未出现连续 {actual_window} 步完全通过拓扑校验的平台期。")
                print(f"  🚀 【推荐参考过渡态帧】              : 锁定最优孤立健康帧 Step 【{rec_step_filtered}】")
                print(f"     [单帧参数]                        : 对应扩散势垒 = {rec_barrier:.4f} eV (状态: Single-Peak)")
            else:
                print(" ❌ 【Approach 2: Filtered Topology】 物理构型警报触发")
                print("-"*95)
                print("  🚨 [拓扑异常] : 当前所有历史优化步均未呈现标准单峰构型。")
                print("  💡 [优化建议] : 若能带产生严重锯齿或塌陷，可使用 `neb3` 回溯较早帧并切换 DIIS 优化算法。")
        print("="*95 + "\n")

def run_neb_force_workflow():
    print("\n======================================================================================\n 📊 NEB Convergence Control (conv neb_force): Extracting Global Path Convergence Metrics...\n======================================================================================")
    
    files = sorted(glob.glob("*-BAND*.out"))
    if not files:
        files = [f for f in glob.glob("*.out") if not os.path.splitext(os.path.basename(f))[0].isdigit() and "slurm" not in f.lower() and "-r-" not in f]
    
    if not files:
        print("[错误] 未找到任何可用于提取 NEB 受力收敛的日志文件！")
        sys.exit(1)

    step_metrics = {}

    for fname in files:
        band_match = re.search(r'-BAND(\d+)\.out', fname, re.I)
        band_id = int(band_match.group(1)) if band_match else 0

        try:
            with open(fname, 'r', encoding='utf-8', errors='ignore') as f_obj:
                lines = f_obj.readlines()
        except Exception:
            continue

        current_step = 0
        step_found_explicitly = False
        seq_step = 0

        for idx, line in enumerate(lines):
            match_step = (re.search(r'STEP\s*NUMBER\s*:\s*(\d+)', line, re.I) or 
                          re.search(r'Band\s+Step\s+Nr\s*.\s*:\s*(\d+)', line, re.I) or 
                          re.search(r'STEP NUMBER\s*=\s*(\d+)', line, re.I) or
                          re.search(r'Step\s+number\s+(\d+)', line, re.I))
            if match_step:
                current_step = int(match_step.group(1))
                step_found_explicitly = True

            if "RMS DISPLACEMENT" in line:
                window = "".join(lines[max(0, idx-2):min(len(lines), idx+8)])
                rms_disp = re.search(r'RMS DISPLACEMENT\s*[=:]?\s*([-\d\.]+)\s*\[\s*([-\d\.]+)\s*\]', window, re.I)
                max_disp = re.search(r'MAX DISPLACEMENT\s*[=:]?\s*([-\d\.]+)\s*\[\s*([-\d\.]+)\s*\]', window, re.I)
                rms_force = re.search(r'RMS FORCE\s*[=:]?\s*([-\d\.]+)\s*\[\s*([-\d\.]+)\s*\]', window, re.I)
                max_force = re.search(r'MAX FORCE\s*[=:]?\s*([-\d\.]+)\s*\[\s*([-\d\.]+)\s*\]', window, re.I)

                if rms_disp and max_disp and rms_force and max_force:
                    actual_step = current_step if step_found_explicitly else seq_step
                    seq_step += 1

                    if actual_step not in step_metrics:
                        step_metrics[actual_step] = {
                            'rms_disp': [],
                            'max_disp': [],
                            'rms_force': [],
                            'max_force': []
                        }

                    step_metrics[actual_step]['rms_disp'].append((float(rms_disp.group(1)), rms_disp.group(2), band_id))
                    step_metrics[actual_step]['max_disp'].append((float(max_disp.group(1)), max_disp.group(2), band_id))
                    step_metrics[actual_step]['rms_force'].append((float(rms_force.group(1)), rms_force.group(2), band_id))
                    step_metrics[actual_step]['max_force'].append((float(max_force.group(1)), max_force.group(2), band_id))

    if not step_metrics:
        print("⚠️ [提示] 遍历所有日志均未捕获到能带受力/位移收敛记录（可能尚未完成首步力学弛豫计算）。")
        return

    sorted_steps = sorted(step_metrics.keys())
    records = []

    for st in sorted_steps:
        m = step_metrics[st]
        
        def format_max_metric(entry_list):
            if not entry_list:
                return "N/A"
            val, target, band_id = max(entry_list, key=lambda x: x[0])
            try:
                target_val = float(target)
                conv_str = "YES" if val <= target_val else "NO"
            except ValueError:
                conv_str = "N/A"
            return f"{val:<8.5f} [ {target} ] ( {conv_str:>3} )"

        records.append({
            "step": st,
            "rms_disp": format_max_metric(m['rms_disp']),
            "max_disp": format_max_metric(m['max_disp']),
            "rms_force": format_max_metric(m['rms_force']),
            "max_force": format_max_metric(m['max_force'])
        })

    print(f" -> 已完成全路径能带扫描：四项指标均动态取各 Replica 中【最大残差】作为最严格全局收敛判据。")
    header = f"{'Step':^6} | {'RMS Displacement':^26} | {'Max Displacement':^26} | {'RMS Force':^22} | {'Max Force':^22}"
    print(header + f"\n{'-'*6}-+-{'-'*26}-+-{'-'*26}-+-{'-'*22}-+-{'-'*22}")
    for r in records: 
        print(f"{r['step']:^6} | {r['rms_disp']:<26} | {r['max_disp']:<26} | {r['rms_force']:<22} | {r['max_force']:<22}")

def run_neb_traj_workflow(frame_idx="-1"):
    try: idx_to_read = int(frame_idx)
    except ValueError: idx_to_read = -1
    print("\n======================================================================================")
    print(f"   📊 Core Data Analysis (conv neb_traj): Fetching path coordinate overlay at step {idx_to_read if idx_to_read != -1 else 'relaxed'}...")
    print("======================================================================================")
    xyz_candidates = list(dict.fromkeys(glob.glob("*-pos-Replica_nr_*-1.xyz") + glob.glob("*-pos-Replica_nr_*.xyz")))
    if not xyz_candidates: 
        print("[错误] 未能在当前目录找到任何 Replica 结构轨迹 (*-pos-Replica_nr_*.xyz)！")
        sys.exit(1)
    file_map = {int(re.search(r'Replica_nr_(\d+)', f).group(1)): f for f in xyz_candidates if re.search(r'Replica_nr_(\d+)', f)}
    sorted_indices = sorted(file_map.keys())
    
    if os.path.exists("neb.inp"):
        inp_path = "neb.inp"
    else:
        inps = sorted(glob.glob("*.inp"))
        if not inps:
            print("[错误] 当前目录下未找到任何 *.inp 文件（需要 neb.inp 提供晶胞参数）！")
            sys.exit(1)
        inp_path = inps[0]
    cell_vectors = parse_cell_from_inp(inp_path)
    if cell_vectors is None: 
        print("[错误] 无法从输入文件提取晶胞参数！")
        sys.exit(1)
    
    images = []
    for idx in sorted_indices:
        try:
            atoms = ase_read(file_map[idx], index=idx_to_read)
            atoms.set_cell(cell_vectors); atoms.set_pbc(True); images.append(atoms)
        except Exception as e: 
            print(f"[错误] 解析 {file_map[idx]} 发生异常: {e}")
            sys.exit(1)
            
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