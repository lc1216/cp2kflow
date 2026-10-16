import os
import sys
import random

import ui

from core import config
from core import slurm
from core import slurmgen
from ..common import (ase_read, ase_write, parse_last_frame, find_structure_file,
                      load_inherited_config, compute_charge_multiplicity,
                      ask_charge_multiplicity, print_charge_spin_report,
                      write_job_params)
from .utils import (rebuild_inp_for_aimd, normalize_barostat_virial, barostat_virial_help,
                    is_constant_pressure_ensemble)


def _submit_single_aimd(work_dir, *, dry_run=False, log_file_path=None, log=None):
    """提交单点 AIMD 作业（统一走 `ui.submit_task`）。

    单点 AIMD 是"投递后即返回"的任务：本命令**没有**等待环节，因此这里的"后处理"
    只有提交确认与结果回显。仍把它抽成可调用对象并交给 `ui.daemonize()`，理由是：

    - 与 neb / aimd_grad 保持同一形状（"提交 + 收尾"都经由 daemonize）；
    - POSIX 上命令行提交完即可返回，收尾输出随 stdout 重定向进守护日志；
    - 没有 `os.fork` 的平台（Windows 开发机）与 `--no-submit` 演练模式下
      由 daemonize **前台同步执行**，用户可见输出与改动前逐字一致。
    """
    def _log(message=""):
        if log is not None:
            log(message)

    job_id = ui.submit_task(work_dir, dry_run=dry_run, submit=True)
    if job_id:
        _log(f"[守护] AIMD 作业已提交: Job ID {job_id}")
    else:
        _log("[守护] AIMD 作业未提交（演练模式或提交失败）")
    return job_id

def run_aimd_single_workflow(target_dir="md", spin=None, charge=None, mult=None,
                             dry_run=False, profile="cpu",
                             velocity_seed=None, keep_inherited_velocity=False,
                             barostat_virial=None):
    print("\n==================================================")
    print(f"    工作流 (aimd_single): 单点特异性高级 AIMD 反应区构建 -> [主目录: {target_dir}]    ")
    print("==================================================")
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template): sys.exit(1)
        
    optimized_atoms = parse_last_frame(".")
    if optimized_atoms is None:
        fallback = find_structure_file(("POSCAR.relaxed", "POSCAR"))
        if fallback is None:
            print("[错误] 未检测到任何可用结构文件（轨迹 / POSCAR.relaxed / POSCAR）！")
            sys.exit(1)
        optimized_atoms = ase_read(fallback)
        print(f"  -> [结构兜底] 轨迹缺失，改用 {fallback}")
    with open(geo_template, 'r', encoding='utf-8') as f: geo_inp_lines = f.readlines()
        
    cfg = load_inherited_config(geo_inp_lines)
    ot_is_on = any(
        l.split('#')[0].split('!')[0].strip().upper().startswith("&OT") and "OFF" not in l.upper()
        for l in geo_inp_lines
    )

    all_symbols = optimized_atoms.get_chemical_symbols()
    element_counts = {sym.upper(): all_symbols.count(sym) for sym in set(all_symbols)}
    
    print(" 📊 当前平衡态晶胞化学元素总清单:")
    for elem, count in element_counts.items(): print(f"  -> 元素 【{elem:<2}】: 共包含 {count:>3} 个原子")
    
    del_choice = input("是否执行原子剔除操作以构建离子脱嵌态/缺陷状态? [y/n, 默认n]: ").strip().lower()
    deleted_indices = []

    if del_choice == 'y':
        target_elem = input(" -> 请输入要迁移的原子种类标签 (如 Na): ").strip()
        matched_elem = next((e for e in element_counts if e.upper() == target_elem.upper()), None)
        if not matched_elem: sys.exit(1)
            
        total_count = element_counts[matched_elem]
        num_to_delete = int(input(f" -> 请输入期望剔除的原子个数 (1 - {total_count}): ").strip())
        method_choice = input("    [1] 随机剔除  [2] 指定剔除\n -> 请输入选项 (1/2): ").strip()
        elem_indices = [i for i, sym in enumerate(all_symbols) if sym.upper() == matched_elem.upper()]
        
        if method_choice == '1':
            seed_input = input("  -> 请输入伪随机种子 RANDOM_SEED (整数) [直接回车默认完全随机]: ").strip()
            if seed_input:
                try:
                    random.seed(int(seed_input))
                    print(f"    🔒 已成功死锁当前环境伪随机发生器种子 = {seed_input}")
                except ValueError: pass
            deleted_indices = random.sample(elem_indices, num_to_delete)
            print(f" 🎉 随机选中全局原子序号: {', '.join(map(str, sorted([idx + 1 for idx in deleted_indices])))}")
        elif method_choice == '2':
            idx_str = input(f" -> 请输入指定【{matched_elem}】的局部相对编号 (1 - {total_count}, 如 1,2,7): ").strip()
            local_indices = [int(x) - 1 for x in idx_str.split(",") if x.strip()]
            deleted_indices = [elem_indices[li] for li in local_indices if 0 <= li < len(elem_indices)]
            print(f" 🎉 精准锁定并映射全局原子序号: {', '.join(map(str, sorted([idx + 1 for idx in deleted_indices])))}")
            
        keep_indices = [i for i in range(len(all_symbols)) if i not in deleted_indices]
        optimized_atoms = optimized_atoms[keep_indices]

    # 净电荷 / 自旋多重度：本命令**没有**"是否考虑自旋极化 UKS"提问（UKS 一律继承母版），
    # 因此紧接原子剔除之后、在电荷/自旋裁决之前问；回车 = 不点名，行为与改动前一致。
    charge, mult = ask_charge_multiplicity(charge, mult, parent_charge=cfg.charge)

    # ⚛️ 统一裁决：删原子后按剩余过渡金属磁矩重算，而不是只看奇偶
    decision = compute_charge_multiplicity(
        optimized_atoms, cfg.kinds,
        parent_charge=cfg.charge, parent_mult=cfg.multiplicity, parent_uks=cfg.uks,
        charge_override=charge, mult_override=mult, spin_override=spin,
        label="aimd_single " + ("缺陷态" if deleted_indices else "完整态"),
    )
    print_charge_spin_report(decision, title="电子/自旋对账单（aimd_single）")

    scf_choice = "keep"
    if ot_is_on:
        print("\n [1] 保持稳健 OT CG大循环  [2] 换装高速 OT DIIS  [3] 关闭OT强退回传统对角化Broyden混合")
        scf_input = input(" -> 请选择自洽流重组策略 [默认1]: ").strip()
        if scf_input == '2': scf_choice = "ot_diis"
        elif scf_input == '3': scf_choice = "diis_diag"

    steps = int(input("  -> STEPS         [默认 10000]: ").strip() or "10000")
    timestep = float(input("  -> TIMESTEP (fs) [默认 1.0]: ").strip() or "1.0")
    temp = float(input("  -> TEMPERATURE(K)[默认 300]: ").strip() or "300")
    ensemble = input("  -> ENSEMBLE      [默认 NVT]: ").strip().upper() or "NVT"

    # 定向晶胞弛豫（&MD/&BAROSTAT VIRIAL）只在定压系综里有意义，故紧跟系综提问；
    # 调用方显式给了 barostat_virial 时跳过提问（并说明是调用方锁定的）。
    if barostat_virial is None:
        if is_constant_pressure_ensemble(ensemble):
            print(f"     {barostat_virial_help()}")
            while True:
                raw = ui.ask("  -> 定向晶胞弛豫 VIRIAL 分量（仅 NPT_F 支持）", "XYZ")
                try:
                    barostat_virial = normalize_barostat_virial(raw)
                    break
                except ValueError as exc:
                    print(f"     ⚠️  {exc}")
            if barostat_virial == "XYZ":
                print("  -> [VIRIAL] 已接受 VIRIAL XYZ（各向同性：不筛选分量，保持所选系综）")
            else:
                print(f"  -> [VIRIAL] 已接受 VIRIAL {barostat_virial}"
                      "（定向弛豫仅 NPT_F 支持，系综将强制换挡为 NPT_F）")
        else:
            print(f"  -> [VIRIAL] 系综 {ensemble} 非定压：跳过定向弛豫提问（保持各向同性 XYZ）")
    else:
        barostat_virial = normalize_barostat_virial(barostat_virial)
        print(f"  -> [VIRIAL] 调用方已锁定 barostat_virial={barostat_virial}（跳过交互提问）")

    # 初速度：默认丢弃母版里显式指定的 &SUBSYS/&VELOCITY，由 CP2K 按 TEMPERATURE 重新生成
    if input("  -> 是否沿用母版 &SUBSYS/&VELOCITY 里显式指定的初速度? "
             "[y/n, 默认n = 按 TEMPERATURE 重新随机生成]: ").strip().lower() == 'y':
        keep_inherited_velocity = True
    if velocity_seed is None:
        seed_input = input("  -> 初速度随机种子 &GLOBAL/SEED [整数, 直接回车用 CP2K 默认 2000]: ").strip()
        velocity_seed = int(seed_input) if seed_input else None
    
    print_freq = input("  -> 轨迹/力学输出频率 [默认 10]: ").strip() or "10"
    restart_freq = input("  -> 断点重启生成频率 [默认 1000]: ").strip() or "1000"
    backup_copies = input("  -> 重启滚存帧保留数  [默认 2]: ").strip() or "2"
    csvr_timecon = input("  -> 控温常数 TIMECON [默认 50.0]: ").strip() or "50.0"
    baro_press = input("  -> 压力 PRESSURE [默认 1.0 bar]: ").strip() or "1.0"
    baro_timecon = input("  -> 控压常数 TIMECON [默认 100.0]: ").strip() or "100.0"
    eps_scf_val = input("  -> 电子步自洽门禁精度 [默认 1.0E-6]: ").strip() or "1.0E-6"
    print_forces = True if input("  -> 是否输出受力轨迹文件 (Forces Trajectory)? [y/n]: ").strip().lower() == 'y' else False

    # Slurm 运行时间设置
    default_walltime = config.default_walltime()
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
            default_walltime = slurm.read_walltime(f_sh.readlines(), default_walltime)
    walltime_input = input(f"  -> 请输入 Slurm 计算时限限制 [默认 {default_walltime}]: ").strip()
    chosen_walltime = slurm.normalize_walltime(walltime_input, default_walltime)

    aimd_inp_content = rebuild_inp_for_aimd(geo_inp_lines, optimized_atoms, steps, timestep, temp, ensemble, scf_choice, 
                                            decision.charge, decision.multiplicity, decision.uks, print_forces,
                                            print_freq, restart_freq, backup_copies, csvr_timecon, eps_scf_val, baro_press, baro_timecon,
                                            barostat_virial=barostat_virial,
                                            velocity_seed=velocity_seed,
                                            keep_inherited_velocity=keep_inherited_velocity,
                                            source=os.path.abspath(geo_template))
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "aimd.inp"), 'w', encoding='utf-8') as f: f.writelines(aimd_inp_content)
    write_job_params(os.path.join(target_dir, "aimd.job.json"), {
        "workflow": "aimd_single",
        "source_template": os.path.abspath(geo_template),
        "deleted_atoms": sorted(i + 1 for i in deleted_indices),
        "n_atoms": len(optimized_atoms),
        "md": {"steps": steps, "timestep_fs": timestep, "temperature_K": temp, "ensemble": ensemble,
               "scf_choice": scf_choice, "print_forces": print_forces,
               "barostat_virial": barostat_virial},
        "charge_spin": decision.as_dict(),
    })
    
    slurmgen.ensure_script(target_dir, input_file="aimd.inp", output_file="aimd.out",
                           walltime=chosen_walltime, job_name="cp2k_aimd",
                           profile=profile, source_dir=".")

    print(f"\n✅ AIMD1 工作区建档完毕: {os.path.abspath(target_dir)}")

    # 提交 + 收尾只有一份实现：交给 ui.daemonize()。
    #   · POSIX：进后台守护，命令行提交完即可返回（日志路径一并打印）；
    #   · 无 os.fork 的平台（本机 Windows）：前台阻塞执行，行为与改动前完全一致；
    #   · --no-submit（全局提交开关关闭）：不起守护，只写日志并当轮同步执行。
    # 单点 AIMD 没有等待环节，守护只负责提交与收尾，因此不会长时间占用命令行。
    daemon_log = os.path.join(target_dir, "aimd_single.daemon.log")
    _daemon = ui.daemonize(
        _submit_single_aimd,
        target_dir,
        dry_run=dry_run,
        log_file=daemon_log,
    )
    if isinstance(_daemon, int) and _daemon > 1:
        print(f"  -> 提交收尾已交给后台守护进程（PID {_daemon}）继续执行；")
        print(f"     跟进进度: tail -f {os.path.abspath(daemon_log)}")
