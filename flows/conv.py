import os
import sys
import glob
import re
import numpy as np
from .common import parse_cell_from_inp, ase_read, ase_write, find_mic
from core.fsutil import write_job_params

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
        pressure = re.search(r'Internal pressure\s*\[bar\]\s+([-\d\.eE+]+)', block)
        pressure_conv = re.search(r'Pressure is converged\s+(\w+)', block)
        if step_num and energy:
            valid_records.append({
                "step": int(step_num.group(1)), "energy": energy.group(1),
                "max_step": f"{max_step.group(1)} [{max_step_conv.group(1)}]" if max_step and max_step_conv else "N/A",
                "rms_step": f"{rms_step.group(1)} [{rms_step_conv.group(1)}]" if rms_step and rms_step_conv else "N/A",
                "max_grad": f"{max_grad.group(1)} [{max_grad_conv.group(1)}]" if max_grad and max_grad_conv else "N/A",
                "rms_grad": f"{rms_grad.group(1)} [{rms_grad_conv.group(1)}]" if rms_grad and rms_grad_conv else "N/A",
                # CELL_OPT 专有：内压（GEO_OPT 日志里没有 → N/A）
                "pressure": f"{pressure.group(1)} [{pressure_conv.group(1)}]" if pressure and pressure_conv else "N/A",
            })
    if not valid_records: 
        print("⚠️ [提示] 未能从优化日志中提取到有效的几何收敛步数据。")
        sys.exit(0)
    print(f"{'Step':^6} | {'Total energy':^16} | {'Maximum step size':^21} | {'RMS step size':^21} | {'Maximum gradient':^20} | {'RMS gradient':^20} | {'Internal pressure [bar]':^24}\n" + "-" * 145)
    for r in valid_records: print(f"{r['step']:^6} | {r['energy']:<16} | {r['max_step']:<21} | {r['rms_step']:<21} | {r['max_grad']:<20} | {r['rms_grad']:<20} | {r['pressure']:<24}")

HARTREE_TO_EV = 27.211386


def neb_barrier(energies_hartree):
    """用 ASE 的平滑拟合给出真实势垒 / 反应能 / TS 位置。

    返回 dict(barrier_eV, dE_eV, ts_index, ts_frac, raw_span_eV, fitted)。
    数据不足或拟合退化时退回"原始极差"，并用 fitted=False 标记，
    这样上层报告不会把退化数据当成可信势垒。

    说明：NEB 日志里只有能量没有几何，因此这里按"镜像等间距"构造路径坐标
    （x = i/(n-1)）再对能量做三次样条 —— 这正是 NEBTools/forcecurve 的行为，
    比旧实现的 max-min 极差更接近真实势垒（极差会把鞍点前后的抖动也算进去）。
    """
    energies = [float(e) for e in energies_hartree]
    n = len(energies)
    raw_span = (max(energies) - min(energies)) * HARTREE_TO_EV if n else 0.0
    ts_index = int(np.argmax(energies)) if n else 0
    if n < 3:
        return {"barrier_eV": raw_span, "dE_eV": 0.0, "ts_index": ts_index,
                "ts_frac": (ts_index / (n - 1)) if n > 1 else 0.0,
                "raw_span_eV": raw_span, "fitted": False}
    try:
        from ase import Atoms
        from ase.calculators.singlepoint import SinglePointCalculator
        from ase.utils.forcecurve import fit_images

        images = []
        for i, energy in enumerate(energies):
            atoms = Atoms("H", positions=[(float(i), 0.0, 0.0)],
                          cell=[float(n), 1.0, 1.0], pbc=True)
            atoms.calc = SinglePointCalculator(atoms, energy=energy,
                                               forces=np.zeros((1, 3)))
            images.append(atoms)

        fit = fit_images(images)
        fit_energies = np.asarray(fit.fit_energies, dtype=float)
        fit_path = np.asarray(fit.fit_path, dtype=float)
        # 注意 fit_path 是累计路径长度（单位 Å），需自行归一化到 0–1 才能当"路径进度"
        span = float(fit_path[-1] - fit_path[0]) if fit_path.size else 0.0
        peak = int(np.argmax(fit_energies))
        ts_frac = float((fit_path[peak] - fit_path[0]) / span) if span > 0 else 0.5
        ts_frac = float(np.clip(ts_frac, 0.0, 1.0))
        return {
            "barrier_eV": float(np.max(fit_energies)) * HARTREE_TO_EV,
            "dE_eV": (energies[-1] - energies[0]) * HARTREE_TO_EV,
            "ts_index": int(round(ts_frac * (n - 1))),
            "ts_frac": ts_frac,
            "raw_span_eV": raw_span,
            "fitted": True,
        }
    except Exception:
        return {"barrier_eV": raw_span, "dE_eV": (energies[-1] - energies[0]) * HARTREE_TO_EV,
                "ts_index": ts_index, "ts_frac": ts_index / (n - 1),
                "raw_span_eV": raw_span, "fitted": False}


def collect_neb_steps():
    """收集 NEB 每一步的镜像能量。

    返回 (steps, source)：steps 为 [(step, [energies...])]，source 说明数据来源。
    优先解析主日志 neb.out 的 `STEP NUMBER = n ... ENERGIES [au] = ...` 块；
    没有时回落到各 `*-BAND*.out`，并且**按 step 号对齐**（旧实现按行号对齐，
    某个镜像多跑一步就会整体错位，势垒全错）。
    """
    steps = []
    candidates = ["neb.out"] + sorted(
        f for f in glob.glob("*.out")
        if not os.path.splitext(os.path.basename(f))[0].isdigit()
        and "slurm" not in f.lower() and "-BAND" not in f and "-r-" not in f)
    for path in candidates:
        if not os.path.exists(path):
            continue
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        blocks = re.findall(
            r'STEP NUMBER\s*=\s*(\d+).*?ENERGIES \[au\]\s*=\s*([-\d\.\s]+?)'
            r'(?=\n\s*(?:BAND TOTAL ENERGY|DISTANCES REP|\*{10,}))', content, re.DOTALL)
        parsed = [(int(step_str), [float(x) for x in energies_str.split()])
                  for step_str, energies_str in blocks]
        parsed = [(step, energies) for step, energies in parsed if energies]
        if parsed:
            # 只认真正含 BAND 步块的文件（旧实现会拿"最新的 .out"就开解析）
            return parsed, f"{path} (STEP NUMBER 块)"

    files = glob.glob("*-BAND*.out")
    if not files:
        return [], "无"

    per_replica = {}
    for path in files:
        match = re.search(r'-BAND(\d+)\.out', path, re.I)
        if not match:
            continue
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        pairs = re.findall(r'STEP NUMBER\s*=\s*(\d+)\s*.*?'
                           r'ENERGY\|\s*Total FORCE_EVAL\s*.*?energy\s*\[hartree\]\s*:\s*([-\d\.]+)',
                           content, re.I | re.DOTALL)
        if pairs:
            per_replica[int(match.group(1))] = [(int(s), float(e)) for s, e in pairs]
            continue
        energies = re.findall(r'ENERGY\|\s*Total FORCE_EVAL\s*.*?\s*energy\s*\[hartree\]\s*:\s*([-\d\.]+)',
                              content, re.I)
        if not energies:
            energies = re.findall(r'Total energy:\s+([-\d\.]+)', content, re.I)
        per_replica[int(match.group(1))] = [(None, float(e)) for e in energies]

    if not per_replica:
        return [], "无"

    aligned = all(all(step is not None for step, _ in rows) for rows in per_replica.values())
    if aligned:
        by_step = {}
        for replica_idx in sorted(per_replica):
            for step, energy in per_replica[replica_idx]:
                by_step.setdefault(step, {})[replica_idx] = energy
        replicas = sorted(per_replica)
        steps = [(step, [by_step[step][r] for r in replicas if r in by_step[step]])
                 for step in sorted(by_step)]
        steps = [(step, energies) for step, energies in steps if len(energies) == len(replicas)]
        return steps, f"*-BAND*.out（按 STEP NUMBER 对齐，{len(replicas)} 个镜像）"

    min_len = min(len(rows) for rows in per_replica.values())
    replicas = sorted(per_replica)
    steps = [(i, [per_replica[r][i][1] for r in replicas]) for i in range(min_len)]
    return steps, f"*-BAND*.out（⚠️ 日志无 STEP NUMBER，退回按行号对齐，{len(replicas)} 个镜像）"


def run_neb_energy_workflow(window_size=15, json_path=None):
    print("\n======================================================================================\n 📊 NEB Energy Monitor (conv neb_energy): Compiling Replica Energy Trajectories...\n======================================================================================")
    
    if len(sys.argv) > 3 and sys.argv[2].lower() in ['neb_energy', 'e']:
        try: window_size = int(sys.argv[3])
        except ValueError: window_size = 15

    all_steps_data, source = collect_neb_steps()
    if not all_steps_data:
        print("⚠️ [提示] 尚未捕获到有效的 NEB 步数能量数据（计算可能刚启动或正在进行首步 SCF 迭代，请稍后刷新）。")
        return
    print(f"  ➔ [数据来源]: {source}")

    # 每步用平滑拟合求真实势垒 / TS 位置（旧实现只算 max-min 极差）
    metrics = {}
    for step_num, row_energies in all_steps_data:
        metrics[step_num] = neb_barrier(row_energies)

    n_rep = len(all_steps_data[0][1])
    header = "  Step  "
    for idx in range(1, n_rep + 1): header += f" | {'BAND'+str(idx):^14}"
    header += f" | {'Barrier(eV)':^13} | {'Max-Min(eV)':^12} | {'TS#':^5} | {'Topology'}"
    header_line = "-" * (8 + n_rep * 17 + 16 + 15 + 8 + 12)
    print(header + "\n" + header_line)

    valid_steps, barriers = [], []
    topo_pass_flags, topo_status_strings = {}, {}

    for step_num, row_energies in all_steps_data:
        row_str = f"   {step_num:<3}  "
        for val in row_energies:
            row_str += f" | {val:>14.6f}"

        metric = metrics[step_num]
        barrier = metric["barrier_eV"]
        row_str += f" | {barrier:>13.4f} | {metric['raw_span_eV']:>12.4f} | {metric['ts_index']+1:>5}"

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
        barriers.append(barrier)
        print(row_str)

    max_min_vals = barriers          # 报告与推荐逻辑统一改用平滑拟合势垒
    total_valid = len(max_min_vals)
    recommended = None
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
        print(f"  -> 平均扩散势垒（平滑拟合）           : {avg_unfiltered:.4f} ± {np.std(vals_unfiltered):.4f} eV (波动区间: {min(vals_unfiltered):.4f} - {max(vals_unfiltered):.4f} eV)")
        print(f"  -> 窗口最大峰谷差 Variance          : {max(vals_unfiltered)-min(vals_unfiltered):.4f} eV")
        print(f"  🚀 【推荐参考过渡态帧】              : 推荐选用历史 Step 【{rec_step_unfiltered}】")
        print(f"     [拓扑状态审计]                    : 目标帧拓扑形态为 {topo_status_strings[rec_step_unfiltered]}")
        _m = metrics[rec_step_unfiltered]
        print(f"     [势垒/TS 定位]                    : 前向势垒 {_m['barrier_eV']:.4f} eV | "
              f"反应能 ΔE {_m['dE_eV']:.4f} eV | TS 位于路径 x={_m['ts_frac']:.3f} (第 {_m['ts_index']+1} 个镜像)"
              + ("" if _m["fitted"] else " ⚠️ 拟合退化，退回极差估计"))
        recommended = {"approach": "Approach 1 (Unfiltered)", "step": int(rec_step_unfiltered),
                       "barrier_eV": _m["barrier_eV"], "dE_eV": _m["dE_eV"],
                       "ts_index": _m["ts_index"] + 1, "ts_frac": _m["ts_frac"]}
        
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
            _mf = metrics[rec_step_filtered]
            print(f"     [势垒/TS 定位]                    : 前向势垒 {_mf['barrier_eV']:.4f} eV | "
                  f"反应能 ΔE {_mf['dE_eV']:.4f} eV | TS 位于路径 x={_mf['ts_frac']:.3f} (第 {_mf['ts_index']+1} 个镜像)")
            recommended = {"approach": "Approach 2 (Filtered)", "step": int(rec_step_filtered),
                           "barrier_eV": _mf["barrier_eV"], "dE_eV": _mf["dE_eV"],
                           "ts_index": _mf["ts_index"] + 1, "ts_frac": _mf["ts_frac"]}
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
                _mi = metrics[rec_step_filtered]
                recommended = {"approach": "Approach 2 (孤立健康帧)", "step": int(rec_step_filtered),
                               "barrier_eV": _mi["barrier_eV"], "dE_eV": _mi["dE_eV"],
                               "ts_index": _mi["ts_index"] + 1, "ts_frac": _mi["ts_frac"]}
            else:
                print(" ❌ 【Approach 2: Filtered Topology】 物理构型警报触发")
                print("-"*95)
                print("  🚨 [拓扑异常] : 当前所有历史优化步均未呈现标准单峰构型。")
                print("  💡 [优化建议] : 若能带产生严重锯齿或塌陷，可使用 `neb3` 回溯较早帧并切换 DIIS 优化算法。")
        print("="*95 + "\n")

    # 导出结构化结果，便于自行绘图/写报告
    payload = {
        "source": source,
        "window_size": actual_window,
        "barrier_definition": "平滑拟合势垒 = max(spline(E_path)) - E_IS（镜像等间距假设）",
        "steps": [
            {"step": step, "energies_hartree": rows, "topology": topo_status_strings[step], **metrics[step]}
            for step, rows in all_steps_data
        ],
        "recommended": recommended,
    }
    target = json_path or "neb_energy.json"
    if write_job_params(target, payload):
        print(f"  ➔ [数据导出]: 已写出 {target}（每步势垒/ΔE/TS 位置/拓扑 + 推荐帧）")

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