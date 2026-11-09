import os
import re
import subprocess
import sys
import time

import numpy as np

from common import ase_write, find_mic, NEB, parse_cell_from_inp, stage_relative_data_files
from neb.utils import (
    check_opt_convergence,
    is_job_running,
    load_structure_from_dir,
    read_job_state,
    read_walltime_from_script,
    submit_slurm_job,
)


def run_neb_interpolation_workflow(base_dir="neb"):
    """NEB 第 2 阶段：等待 IS/FS 收敛 ➔ 插值路径 ➔ 组装 neb.inp ➔ 提交 NEB。"""
    if base_dir == "neb" and not os.path.exists(os.path.join(base_dir, 'IS')) and os.path.exists('IS'):
        base_dir = "."

    print("\n" + "=" * 70)
    print("    🧭 NEB-interpolation 路径生成: 等待端点收敛 ➔ 插值 ➔ 组装并提交 NEB")
    print(f"    工作区根目录: [{base_dir if base_dir != '.' else os.path.basename(os.getcwd())}]")
    print("=" * 70)

    is_dir = os.path.join(base_dir, 'IS')
    fs_dir = os.path.join(base_dir, 'FS')
    path_dir = os.path.join(base_dir, 'path')
    xyz_dir = os.path.join(path_dir, 'xyz')
    if not os.path.exists(is_dir) or not os.path.exists(fs_dir):
        print(f"[错误] 未找到端点目录: {is_dir} / {fs_dir}")
        print("       请先运行 `python cp2kflow.py neb_endpoint` 生成并提交端点。")
        sys.exit(1)
    if not os.path.exists(os.path.join(is_dir, "geo_opt.inp")) or not os.path.exists(os.path.join(fs_dir, "geo_opt.inp")):
        print("[错误] IS/FS 目录内缺少 geo_opt.inp，无法提取晶胞与电子步参数。")
        sys.exit(1)

    os.makedirs(xyz_dir, exist_ok=True)

    # -------------------------------------------------------------
    # [1/4] 等待端点收敛（优先用 neb_endpoint 留下的 Job ID 判断终态）
    # -------------------------------------------------------------
    state = read_job_state(base_dir)
    job_is = state.get("is_job")
    job_fs = state.get("fs_job")
    known_jobs = bool(job_is or job_fs)

    print("\n🔍 [Stage 2/2] 等待 IS/FS 端点几何优化收敛（每 30 秒探测一次）...")
    if known_jobs:
        print(f"  -> 交接读到的 Job ID: IS={job_is} | FS={job_fs}")
    else:
        print("  -> 未读到 Job ID 交接文件，改为轮询 geo_opt.out 的收敛标记（异常退出时请 Ctrl-C）")

    while True:
        is_done = check_opt_convergence(is_dir)
        fs_done = check_opt_convergence(fs_dir)
        if is_done and fs_done:
            print("\n  🎉 [成功]: IS 与 FS 端点几何优化均已收敛达标！")
            break

        if known_jobs:
            is_active = is_job_running(job_is)
            fs_active = is_job_running(job_fs)
            if not is_active and not fs_active:
                print(f"\n  ❌ 端点优化未完全收敛或异常退出！(IS 收敛: {is_done}, FS 收敛: {fs_done})")
                print("  ⚠️ 请进入对应子目录排查日志。")
                sys.exit(1)
            status_str = (f"IS [Job {job_is}]: {'RUNNING' if is_active else 'DONE'} | "
                          f"FS [Job {job_fs}]: {'RUNNING' if fs_active else 'DONE'}")
        else:
            status_str = f"IS 收敛: {is_done} | FS 收敛: {fs_done}"

        print(f"  -> [{time.strftime('%Y-%m-%d %H:%M:%S')}] 监控中: {status_str}", end="\r")
        time.sleep(30)

    # -------------------------------------------------------------
    # [2/4] NEB 路径参数
    # -------------------------------------------------------------
    print("\n[🎯 NEB 路径参数配置]")
    n_replicas = int(input("  -> 请输入 NEB 路径总图像数 NUMBER_OF_REPLICA [默认 9]: ").strip() or "9")
    nsteps_it = int(input("  -> 请输入 IT 模式热身步数 NSTEPS_IT [默认 3]: ").strip() or "3")
    k_spring = float(input("  -> 请输入弹簧常数 K_SPRING [默认 0.05]: ").strip() or "0.05")
    interp_method = 'idpp' if input("  -> 空间插值算法: [1] IDPP (推荐)  [2] Linear [默认1]: ").strip() != '2' else 'linear'
    opt_type = 'diis' if input("  -> 优化算法策略: [1] MD 阻尼退火  [2] DIIS 极限门禁 [默认1]: ").strip() == '2' else 'md'
    max_steps_val = 300
    if opt_type == 'diis':
        max_steps_val = int(input("  -> 请输入最大优化步数 [默认 300]: ").strip() or "300")

    conv_input = input("  -> 请输入受力阈值 (单位: eV/Å) [直接回车默认 0.05]: ").strip().lower()
    target_ev = float(conv_input) if conv_input and conv_input != 'n' else 0.05
    max_force_val = target_ev / 51.422067
    max_force = f"{max_force_val:.2E}"
    rms_force = f"{(max_force_val / 1.5):.2E}"
    max_dr = f"{(max_force_val / 2.25):.2E}"
    rms_dr = f"{(max_force_val / 4.5):.2E}"

    default_walltime = state.get("walltime") or read_walltime_from_script()
    walltime_input = input(f"  -> NEB 任务 Slurm 时限 [默认 {default_walltime}]: ").strip()
    chosen_walltime = walltime_input
    if not chosen_walltime:
        chosen_walltime = default_walltime
    elif chosen_walltime.isdigit():
        chosen_walltime = f"{chosen_walltime}:00:00"

    # -------------------------------------------------------------
    # [3/4] 读取端点、MIC 对齐、插值、导出 xyz 与叠加 POSCAR
    # -------------------------------------------------------------
    print("\n🚀 [Stage 3] 端点就绪，开始跨周期插值与 NEB 任务组装...")
    is_inp_path = os.path.join(is_dir, "geo_opt.inp")
    is_cell = parse_cell_from_inp(is_inp_path)
    fs_cell = parse_cell_from_inp(os.path.join(fs_dir, "geo_opt.inp"))
    is_opt_atoms = load_structure_from_dir(is_dir, is_cell)
    fs_opt_atoms = load_structure_from_dir(fs_dir, fs_cell)
    if is_opt_atoms is None or fs_opt_atoms is None:
        print("[错误] 无法从端点目录读取收敛结构（CONTCAR 或轨迹末帧）。")
        sys.exit(1)

    cell, pbc = is_opt_atoms.get_cell(), is_opt_atoms.get_pbc()
    diff_mic, _ = find_mic(fs_opt_atoms.get_positions() - is_opt_atoms.get_positions(), cell, pbc)
    fs_opt_atoms.set_positions(is_opt_atoms.get_positions() + diff_mic)

    images = [is_opt_atoms] + [is_opt_atoms.copy() for _ in range(n_replicas - 2)] + [fs_opt_atoms]
    neb_obj = NEB(images, method='improvedtangent')
    try:
        neb_obj.interpolate(method=interp_method, mic=False)
    except Exception:
        neb_obj.interpolate(method='linear', mic=False)

    # 识别迁移离子并输出轨迹叠加 POSCAR_overlay
    all_pos = np.array([img.get_positions() for img in images])
    dist = np.array([np.linalg.norm(find_mic(all_pos[-1][i] - all_pos[0][i], cell, True)[0]) for i in range(len(images[0]))])
    adaptive_threshold = max(1.8, np.max(dist) * 0.65)
    migrating_idx = np.where(dist >= adaptive_threshold)[0]
    framework_idx = np.where(dist < adaptive_threshold)[0]

    from ase import Atoms
    overlay_structure = Atoms(
        symbols=[is_opt_atoms[i].symbol for i in framework_idx],
        positions=np.mean(all_pos[:, framework_idx, :], axis=0),
        cell=cell,
        pbc=pbc,
    )
    for i in range(len(images)):
        overlay_structure += Atoms(symbols=[is_opt_atoms[k].symbol for k in migrating_idx],
                                   positions=all_pos[i, migrating_idx, :])
    ase_write(os.path.join(xyz_dir, "POSCAR_overlay"), overlay_structure, format="vasp", direct=True)

    for idx, img in enumerate(images):
        fname = "reactant.xyz" if idx == 0 else (
            "product.xyz" if idx == len(images) - 1 else f"replica_{idx:02d}.xyz")
        ase_write(os.path.join(xyz_dir, fname), img, format="xyz")

    # -------------------------------------------------------------
    # [4/4] Multiwfn 生成 neb.inp 骨架 ➔ 逐段缝合 ➔ 提交
    # -------------------------------------------------------------
    ase_write(os.path.join(path_dir, "POSCAR"), is_opt_atoms, format="vasp", direct=True)
    abs_poscar = os.path.abspath(os.path.join(path_dir, "POSCAR"))
    abs_neb_inp = os.path.abspath(os.path.join(path_dir, "neb.inp"))
    cmd_stream = f"{abs_poscar}\ncp2k\n{abs_neb_inp}\n-1\n8\n0\nq\n"
    subprocess.run(["bash", "-ic", "Multiwfn"], input=cmd_stream, text=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=path_dir)

    total_cores = 64
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as sf:
            sl_content = sf.read()
        m_cores = re.search(r'--ntasks-per-node=(\d+)', sl_content)
        if m_cores:
            total_cores = int(m_cores.group(1))
    nproc_rep = max(1, int(total_cores // n_replicas))

    if os.path.exists(abs_neb_inp):
        with open(abs_neb_inp, 'r', encoding='utf-8') as f:
            neb_lines = f.readlines()
        final_neb_lines = []
        idx = 0
        in_optimize_band = in_coord = in_replica = False
        while idx < len(neb_lines):
            line = neb_lines[idx]
            cleaned = line.strip().upper()
            if cleaned.startswith("&PRINT"):
                while idx < len(neb_lines) and not neb_lines[idx].strip().upper().startswith("&END PRINT"):
                    idx += 1
                idx += 1
                continue
            if cleaned.startswith("NPROC_REP"):
                final_neb_lines.append(f"    NPROC_REP {nproc_rep}\n")
                idx += 1
                continue
            if cleaned.startswith("NUMBER_OF_REPLICA"):
                final_neb_lines.append(f"    NUMBER_OF_REPLICA {n_replicas}\n")
                if not any(l.strip().upper().startswith("K_SPRING") for l in neb_lines):
                    final_neb_lines.append(f"    K_SPRING {k_spring}\n")
                idx += 1
                continue
            if cleaned.startswith("K_SPRING"):
                final_neb_lines.append(f"    K_SPRING {k_spring}\n")
                idx += 1
                continue
            if cleaned.startswith("NSTEPS_IT"):
                final_neb_lines.append(f"      NSTEPS_IT  {nsteps_it}\n")
                idx += 1
                continue
            if cleaned.startswith("&OPTIMIZE_BAND"):
                in_optimize_band = True
                if opt_type == 'md':
                    final_neb_lines.extend([
                        "    &OPTIMIZE_BAND\n", "      OPT_TYPE MD\n", "      OPTIMIZE_END_POINTS F\n",
                        "      &MD\n", "        TIMESTEP [fs] 0.5\n", "        &VEL_CONTROL\n",
                        "          ANNEALING 0.95\n", "        &END VEL_CONTROL\n", "      &END MD\n",
                        "      &DIIS\n", f"        MAX_STEPS {max_steps_val}\n", "      &END DIIS\n",
                        "    &END OPTIMIZE_BAND\n",
                    ])
                else:
                    final_neb_lines.extend([
                        "    &OPTIMIZE_BAND\n", "      OPT_TYPE DIIS\n", "      OPTIMIZE_END_POINTS F\n",
                        "      &DIIS\n", f"        MAX_STEPS {max_steps_val}\n",
                        "        MAX_STEPSIZE 0.05\n", "        N_DIIS 3\n", "        NO_LS T\n",
                        "        MAX_SD_STEPS 5\n", "      &END DIIS\n", "    &END OPTIMIZE_BAND\n",
                    ])
                idx += 1
                continue
            if in_optimize_band:
                if cleaned.startswith("&END OPTIMIZE_BAND"):
                    in_optimize_band = False
                idx += 1
                continue
            if cleaned.startswith("&COORD"):
                in_coord = True
                final_neb_lines.append(
                    "    &TOPOLOGY\n      COORD_FILE_NAME xyz/reactant.xyz\n      COORDINATE XYZ\n    &END TOPOLOGY\n")
                idx += 1
                continue
            if in_coord:
                if cleaned.startswith("&END COORD"):
                    in_coord = False
                idx += 1
                continue
            if cleaned.startswith("&REPLICA"):
                in_replica = True
                idx += 1
                continue
            if in_replica:
                if cleaned == "&END" or cleaned.startswith("&END REPLICA"):
                    in_replica = False
                idx += 1
                continue
            if cleaned.startswith("&END BAND"):
                final_neb_lines.extend([
                    "    &CONVERGENCE_CONTROL\n",
                    f"      MAX_DR       {max_dr}\n",
                    f"      RMS_DR       {rms_dr}\n",
                    f"      MAX_FORCE    {max_force}\n",
                    f"      RMS_FORCE    {rms_force}\n",
                    "    &END CONVERGENCE_CONTROL\n\n",
                    "    &CONVERGENCE_INFO ON\n      &EACH\n        BAND 1\n      &END EACH\n    &END CONVERGENCE_INFO\n\n",
                    "    &REPLICA\n      COORD_FILE_NAME xyz/reactant.xyz\n    &END REPLICA\n",
                ])
                for r_idx in range(1, n_replicas - 1):
                    final_neb_lines.append(
                        f"    &REPLICA\n      COORD_FILE_NAME xyz/replica_{r_idx:02d}.xyz\n    &END REPLICA\n")
                final_neb_lines.extend([
                    "    &REPLICA\n      COORD_FILE_NAME xyz/product.xyz\n    &END REPLICA\n",
                    line,
                    "  &PRINT\n    &RESTART_HISTORY OFF\n    &END RESTART_HISTORY\n"
                    "    &RESTART\n      BACKUP_COPIES 1\n      &EACH\n        BAND 1\n      &END EACH\n"
                    "    &END RESTART\n  &END PRINT\n",
                ])
                idx += 1
                continue
            final_neb_lines.append(line)
            idx += 1
        with open(abs_neb_inp, 'w', encoding='utf-8') as f:
            f.writelines(final_neb_lines)
        stage_relative_data_files(os.getcwd(), path_dir, abs_neb_inp)
    else:
        print("[错误] Multiwfn 未能生成 neb.inp 骨架，请检查 Multiwfn 是否可用。")
        sys.exit(1)

    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
            sl_lines = f_sh.readlines()
        new_sl_lines = []
        t_set = False
        for l in sl_lines:
            if re.match(r'^\s*#SBATCH\s+(-t|--time=)', l):
                new_sl_lines.append(f"#SBATCH -t {chosen_walltime}\n")
                t_set = True
            elif l.strip().startswith("INPUT_FILE="):
                new_sl_lines.append('INPUT_FILE="neb.inp"\n')
            elif l.strip().startswith("OUTPUT_FILE="):
                new_sl_lines.append('OUTPUT_FILE="neb.out"\n')
            else:
                new_sl_lines.append(l)
        if not t_set:
            new_sl_lines.insert(1, f"#SBATCH -t {chosen_walltime}\n")
        with open(os.path.join(path_dir, "cp2k_slurm.sh"), 'w', encoding='utf-8') as f_sh:
            f_sh.writelines(new_sl_lines)

    print("\n🚀 正在提交最终 NEB 橡皮筋优化作业...")
    job_neb = submit_slurm_job(path_dir)
    print("\n" + "=" * 70)
    print("🎉 【NEB-interpolation 路径组装与提交完成】")
    print(f"  -> NEB 任务工作区 : {os.path.abspath(path_dir)}")
    print(f"  -> 当前 NEB Job ID : {job_neb}")
    print("=" * 70 + "\n")
