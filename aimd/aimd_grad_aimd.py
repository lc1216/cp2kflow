import os
import sys

from manifest import write_manifest
from common import (
    parse_cell_from_inp,
    parse_eps_scf,
    parse_last_frame,
    parse_last_frame_with_explicit_cell,
    stage_relative_data_files,
)
from aimd.grad_common import (
    ask_submit,
    ask_walltime,
    balance_charge,
    batch_submit,
    parse_dft_props,
    parse_initial_multiplicity,
    parse_q_map,
    rewrite_slurm,
)
from aimd.utils import rebuild_inp_for_aimd, replace_cell_block


def _cell_done(sub):
    out = os.path.join(sub, "cell_opt.out")
    if not os.path.exists(out):
        return False, "缺少 cell_opt.out"
    with open(out, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read().lower()
    if ("cell optimization completed" not in text
            and "geometry optimization completed" not in text):
        if "maximum number of optimization steps reached" in text:
            return False, "达到最大优化步数但未收敛"
        return False, "cell_opt 尚未完成/未收敛"
    has_xyz = os.path.exists(os.path.join(sub, "cell_opt-pos-1.xyz"))
    has_pdb = os.path.exists(os.path.join(sub, "cell_opt-pos-1.pdb"))
    if not (has_xyz or has_pdb):
        return False, "缺少 cell_opt-pos-1.xyz/.pdb"
    return True, ""


def run_aimd_grad_aimd_workflow(target_dir="gradient_opt"):
    print("\n" + "=" * 68)
    print("  阶段 2 (aimd_grad_aimd): 未收敛跳过 + 批量生成/提交 AIMD")
    print("=" * 68)

    target = os.path.abspath(target_dir)
    if not os.path.isdir(target):
        print(f"[错误] 目录不存在: {target}")
        sys.exit(1)

    subs = sorted(
        os.path.join(target, d)
        for d in os.listdir(target)
        if d.startswith("grad_") and os.path.isdir(os.path.join(target, d))
    )
    if not subs:
        print(f"[错误] {target} 下没有 grad_* 目录")
        sys.exit(1)

    geo_inp = os.path.join(subs[0], "cell_opt.inp")
    if not os.path.exists(geo_inp):
        print(f"[错误] 缺少 {geo_inp}")
        sys.exit(1)
    with open(geo_inp, "r", encoding="utf-8") as f:
        geo_lines = f.readlines()
    inherited_uks, ot_on = parse_dft_props(geo_lines)
    initial_mult = parse_initial_multiplicity(geo_lines)
    q_map = parse_q_map(geo_lines)

    print("\n[1/3] 动力学参数")
    timestep = float(input("  -> TIMESTEP (fs) [默认 1.0]: ").strip() or "1.0")
    by_time = input("  -> 用总时长 (ps) 指定长度? [y/n, 默认 n]: ").strip().lower()
    if by_time == "y":
        ps = float(input("     总时长 (ps) [默认 10.0]: ").strip() or "10.0")
        steps = int(ps * 1000.0 / timestep)
    else:
        steps = int(input("  -> 总步数 STEPS [默认 10000]: ").strip() or "10000")
    temp = float(input("  -> TEMPERATURE (K) [默认 300.0]: ").strip() or "300.0")
    ensemble = input("  -> ENSEMBLE (NVT/NPT/NVE) [默认 NVT]: ").strip().upper() or "NVT"

    csvr_timecon = "50.0"
    if ensemble in ("NVT", "NPT"):
        csvr_timecon = input("  -> CSVR TIMECON (fs) [默认 50.0]: ").strip() or "50.0"
    baro_press, baro_timecon = "1.0", "100.0"
    if ensemble == "NPT":
        baro_press = input("  -> PRESSURE (bar) [默认 1.0]: ").strip() or "1.0"
        baro_timecon = input("  -> 控压 TIMECON (fs) [默认 100.0]: ").strip() or "100.0"

    scf_choice = "keep"
    if ot_on:
        print("\n[2/3] SCF 策略")
        print("  [1] 保持母版 OT")
        print("  [2] OT-DIIS")
        print("  [3] 关闭 OT，用对角化+Broyden")
        choice = input("  选择 [默认 1]: ").strip() or "1"
        if choice == "2":
            scf_choice = "ot_diis"
        elif choice == "3":
            scf_choice = "diis_diag"

    raw = input("\n  -> EPS_SCF [默认 1.0E-5 eV；也可 1.0E-6Ha]: ").strip() or "1.0E-5"
    try:
        eps_h, _ = parse_eps_scf(raw)
    except ValueError:
        eps_h, _ = parse_eps_scf("1.0E-5")
    eps_val = f"{eps_h:.3E}"

    print("\n[3/3] 输出与 Slurm")
    print_freq = input("  -> 轨迹/晶胞输出频率 [默认 10]: ").strip() or "10"
    restart_freq = input("  -> RESTART 周期 [默认 1000]: ").strip() or "1000"
    backup_copies = input("  -> RESTART 备份数 [默认 2]: ").strip() or "2"
    print_forces = input("  -> 输出受力轨迹? [y/n, 默认 n]: ").strip().lower() == "y"
    walltime = ask_walltime()

    summary = [
        f"阶段: AIMD\n",
        f"STEPS: {steps}\n",
        f"TIMESTEP: {timestep}\n",
        f"TEMPERATURE: {temp}\n",
        f"ENSEMBLE: {ensemble}\n",
        f"EPS_SCF: {eps_val} Ha\n",
        f"Slurm: {walltime}\n",
        "=" * 60 + "\n",
    ]

    created = []
    skipped = 0
    for sub in subs:
        name = os.path.basename(sub)
        if os.path.exists(os.path.join(sub, "aimd.inp")):
            print(f"  [跳过] {name}: aimd.inp 已存在，不覆盖")
            summary.append(f"[{name}] 跳过：aimd.inp 已存在\n")
            skipped += 1
            continue

        done, reason = _cell_done(sub)
        if not done:
            print(f"  [跳过] {name}: {reason}")
            summary.append(f"[{name}] 跳过：{reason}\n")
            skipped += 1
            continue

        geo_path = os.path.join(sub, "cell_opt.inp")
        with open(geo_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        atoms = parse_last_frame(sub)
        if atoms is None:
            cell = parse_cell_from_inp(geo_path)
            atoms = parse_last_frame_with_explicit_cell(sub, cell) if cell else None
        if atoms is None:
            print(f"  [跳过] {name}: 无法读取优化后结构")
            summary.append(f"[{name}] 跳过：无法读取优化后结构\n")
            skipped += 1
            continue

        charge, mult, valence = balance_charge(
            atoms, q_map, inherited_uks, initial_mult=initial_mult
        )
        inp_lines = rebuild_inp_for_aimd(
            orig_lines=lines,
            current_atoms=atoms,
            steps=steps,
            timestep=timestep,
            temp=temp,
            ensemble=ensemble,
            scf_choice=scf_choice,
            final_charge=charge,
            final_mult=mult,
            inherited_uks=inherited_uks,
            print_forces=print_forces,
            print_freq=print_freq,
            restart_freq=restart_freq,
            backup_copies=backup_copies,
            csvr_timecon=csvr_timecon,
            eps_scf_val=eps_val,
            baro_press=baro_press,
            baro_timecon=baro_timecon,
        )
        inp_lines = replace_cell_block(inp_lines, atoms.cell)
        inp_path = os.path.join(sub, "aimd.inp")
        with open(inp_path, "w", encoding="utf-8") as f:
            f.writelines(inp_lines)
        write_manifest(
            sub,
            workflow="aimd_grad_aimd",
            input="aimd.inp",
            total_steps=int(steps),
            timestep_fs=float(timestep),
            temperature_K=float(temp),
            ensemble=ensemble,
            status="created",
        )

        if os.path.exists(os.path.join(sub, "cp2k_slurm.sh")):
            rewrite_slurm(os.path.join(sub, "cp2k_slurm.sh"), "aimd.inp", "aimd.out", "grad_aimd", walltime)
        else:
            print(f"  [提示] {name}: 缺少 cp2k_slurm.sh，AIMD 输入已生成")

        stage_relative_data_files(os.getcwd(), sub, inp_path)
        summary.append(f"[{name}] AIMD 已生成 | CHARGE={charge}, MULT={mult}, VALENCE={valence}\n")
        print(f"  [生成] {name}: AIMD, CHARGE={charge}, MULT={mult}")
        created.append(sub)

    with open(os.path.join(target, "gradient_aimd_records.txt"), "w", encoding="utf-8") as f:
        f.writelines(summary)

    print(f"\n生成 {len(created)} 个 AIMD，跳过 {skipped} 个")
    if created and ask_submit(len(created), "AIMD"):
        batch_submit(created)
    else:
        print("未提交；可手动执行：")
        print(f"  for d in {target}/grad_*/; do (cd \"$d\" && sbatch cp2k_slurm.sh); done")


if __name__ == "__main__":
    run_aimd_grad_aimd_workflow(sys.argv[1] if len(sys.argv) > 1 else "gradient_opt")
