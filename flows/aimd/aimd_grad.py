import os
import sys
import random

import ui

from core import config
from core import slurm
from core import slurmgen
from ..common import (ase_read, parse_last_frame, find_structure_file, load_inherited_config,
                      compute_charge_multiplicity, ask_charge_multiplicity,
                      print_charge_spin_report, write_job_params)
from .utils import (rebuild_inp_for_aimd, normalize_barostat_virial, barostat_virial_help,
                    is_constant_pressure_ensemble)

#: 批量提交时"每波等待结束"的墙钟上限（秒）；查询失败时 `slurm.wait_for` 会保守地继续等，
#: 因此这里必须有上限，保证后台守护进程一定能在有限时间内退出。
WAVE_WAIT_TIMEOUT_SECONDS = 24 * 3600


def _submit_gradient_waves(work_dir, *, sub_dirs, max_parallel=0, dry_run=False,
                           timeout=WAVE_WAIT_TIMEOUT_SECONDS,
                           log_file_path=None, log=None):
    """批量提交梯度子任务（`--max-parallel` 时逐波提交并**等待上一波结束**）。

    这是 aimd_grad 唯一的"等待"环节，抽成可调用对象后由 `ui.daemonize()` 决定跑在哪：

    - POSIX：后台守护进程里逐波提交+等待，命令行提交完即可返回；
    - 没有 `os.fork` 的平台（Windows 开发机）：前台阻塞执行，行为与改动前一致；
    - `--no-submit`：不起守护，只回显不提交。

    三条路径共用这一个函数，因此不存在会漂移的第二份实现。
    """
    def _log(message=""):
        if log is not None:
            log(message)

    if dry_run:
        # 演练模式：只回显将执行的批量提交命令（与改动前逐字一致）
        print(f"[--no-submit] 以下为将执行的批量提交命令（{len(sub_dirs)} 个，未真正提交）:")
        slurm.submit_many(sub_dirs, dry_run=True)
        return []

    if not sub_dirs:
        return []

    wave_note = f"（每波最多 {max_parallel} 个，等待上一波结束）" if max_parallel else ""
    print(f"🚀 开始批量提交 {len(sub_dirs)} 个梯度任务{wave_note}...")
    _log(f"[守护] 开始批量提交 {len(sub_dirs)} 个梯度任务{wave_note}")
    submitted = slurm.submit_many(sub_dirs, max_parallel=max_parallel, timeout=timeout)
    ok = sum(1 for jid in submitted.values() if jid)
    print(f"\n🎉 提交完毕：成功 {ok} / {len(sub_dirs)}")
    for directory, job_id in submitted.items():
        print(f"  -> {os.path.basename(directory):<28} {job_id or '未提交'}")
        _log(f"[守护] {os.path.basename(directory)} -> {job_id or '未提交'}")
    return list(submitted.items())


def run_aimd_grad_workflow(target_dir="gradient_md", spin=None, charge=None, mult=None,
                           submit=True, max_parallel=0, dry_run=False, profile="cpu",
                           velocity_seed=None, keep_inherited_velocity=False,
                           barostat_virial=None):
    print("\n" + "=" * 68)
    print(f"    工作流 (aimd_grad): 梯度累计扣取原子 AIMD 全自动建档 -> [{target_dir}]")
    print("=" * 68)
    
    geo_template = "geo_opt.inp"
    if not os.path.exists(geo_template):
        print("❌ 未找到 geo_opt.inp 模板文件，请确保处于结构优化后的工作目录！")
        sys.exit(1)
        
    base_atoms = parse_last_frame(".")
    if base_atoms is None:
        fallback = find_structure_file(("POSCAR.relaxed", "POSCAR"))
        if fallback is None:
            print("❌ 未检测到任何可用结构文件（轨迹 / POSCAR.relaxed / POSCAR）！")
            sys.exit(1)
        base_atoms = ase_read(fallback)
        print(f"  -> [结构兜底] 轨迹缺失，改用 {fallback}")
    with open(geo_template, 'r', encoding='utf-8') as f:
        geo_inp_lines = f.readlines()
        
    # 解析继承的母版体系关键参数（电荷/自旋统一走 common 的裁决函数）
    cfg = load_inherited_config(geo_inp_lines)
    ot_is_on = any(
        l.split('#')[0].split('!')[0].strip().upper().startswith("&OT") and "OFF" not in l.upper()
        for l in geo_inp_lines
    )

    all_symbols = base_atoms.get_chemical_symbols()
    element_counts = {sym.upper(): all_symbols.count(sym) for sym in set(all_symbols)}
    
    print("\n📊 当前基底体系化学元素统计清单:")
    for elem, count in element_counts.items():
        print(f"  -> 元素 【{elem:<2}】: 包含 {count:>3} 个原子")
    
    # 1. 目标原子、梯度步长与扣取模式设定
    target_elem = input("\n[1/5] 🎯 请输入期望梯度扣取的原子种类 (如 Li/Na): ").strip()
    matched_elem = next((e for e in element_counts if e.upper() == target_elem.upper()), None)
    if not matched_elem:
        print(f"❌ 体系中未找到指定元素: {target_elem}")
        sys.exit(1)
        
    total_count = element_counts[matched_elem]
    while True:
        try:
            step_del = int(input(f" -> 请输入每次扣取的原子梯度数量 (如 1 为每次扣 1 个, 2 为每次扣 2 个, 最大 {total_count}): ").strip() or "1")
            if 1 <= step_del <= total_count:
                break
            print(f"     [错误] 扣取梯度数量必须在 1 到 {total_count} 之间！")
        except ValueError:
            pass

    # 🌟 新增模式选择分支 (0 模式 vs 1 模式)
    mode_choice = "0"
    if step_del > 1:
        print("\n  💡 扣取偏置模式设定:")
        print(f"     [0] 模式 0: 从当前全原子数 {total_count} 开始向下阶梯保留 (保留数: {total_count}, {total_count - step_del}, {total_count - 2 * step_del}...)")
        print(f"     [1] 模式 1: 首次先扣取 1 个原子，后续阶梯扣取 (保留数: {total_count - 1}, {total_count - 1 - step_del}, {total_count - 1 - 2 * step_del}...)")
        while True:
            mode_input = input("  -> 请选择梯度起始模式 (0/1) [默认 0]: ").strip() or "0"
            if mode_input in ['0', '1']:
                mode_choice = mode_input
                break
            print("     [错误] 请输入 0 或 1！")
    else:
        print("  💡 检测到梯度步长为 1，模式 0 与模式 1 路径相同，默认按连续逐个扣取运行。")

    max_del_input = input(f"\n -> 请输入最大累计扣除原子上限 [默认最多扣完 {total_count} 个]: ").strip()
    max_del = int(max_del_input) if max_del_input else total_count
    max_del = min(max_del, total_count)

    # 2. 伪随机种子设定（保证同结构同种子顺序严格一致）
    seed_input = input(" -> 请输入随机种子 RANDOM_SEED (整数) [默认 42]: ").strip()
    seed_val = int(seed_input) if seed_input else 42
    random.seed(seed_val)
    print(f"    🔒 随机种子已锁定: SEED = {seed_val}")

    # 3. 自洽场求解算法选择
    scf_choice = "keep"
    if ot_is_on:
        print("\n[2/5] ⚡ 电子步 SCF 求解策略:")
        print("  [1] 保持母版 OT-CG (推荐，最为稳健)")
        print("  [2] 换装高速 OT-DIIS (绝缘体/宽带隙加速推荐)")
        print("  [3] 关闭 OT，退回传统对角化+Broyden混合 (金属/导体体系适用)")
        scf_input = input(" -> 请选择自洽流策略 [默认 1]: ").strip()
        if scf_input == '2': scf_choice = "ot_diis"
        elif scf_input == '3': scf_choice = "diis_diag"

    # 4. 动力学控制参数配置（支持总时长与步数换算、系综与控温选择）
    print("\n[3/5] ⏱️ 动力学时长、系综与热力学参数控制:")
    timestep = float(input("  -> 积分时间步长 TIMESTEP (fs) [默认 1.0]: ").strip() or "1.0")
    
    time_or_steps = input("  -> 是否通过总时长 (ps) 设定模拟长度? [y/n, 默认 n 直接指定步数]: ").strip().lower()
    if time_or_steps == 'y':
        total_time_ps = float(input("     -> 模拟总时长 (ps) [默认 10.0]: ").strip() or "10.0")
        steps = int((total_time_ps * 1000.0) / timestep)
        print(f"     => 自动换算总步数 STEPS = {steps}")
    else:
        steps = int(input("  -> 动力学总步数 STEPS [默认 10000]: ").strip() or "10000")
        
    temp = float(input("  -> 模拟温度 TEMPERATURE (K) [默认 300.0]: ").strip() or "300.0")
    ensemble = input("  -> 系综选择 (NVT / NPT / NVE) [默认 NVT]: ").strip().upper() or "NVT"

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
    
    csvr_timecon = "50.0"
    if ensemble in ["NVT", "NPT"]:
        csvr_timecon = input("  -> CSVR控温阻尼时间常数 TIMECON (fs) [默认 50.0]: ").strip() or "50.0"
    
    baro_press = "1.0"
    baro_timecon = "100.0"
    if ensemble == "NPT":
        baro_press = input("  -> NPT 控压 PRESSURE (bar) [默认 1.0]: ").strip() or "1.0"
        baro_timecon = input("  -> NPT 控压时间常数 TIMECON (fs) [默认 100.0]: ").strip() or "100.0"

    # 5. 收敛标准（eV 单位换算）与轨迹输出落盘
    print("\n[4/5] 🔬 收敛精度门禁与输出配置:")
    print("  -> SCF 收敛判定标准 (单位: eV)")
    print("     [默认推荐]: 常规 AIMD 平衡精度推荐 1.0E-5 eV (约 3.67E-7 Hartree)")
    eps_scf_ev_str = input("  -> 请输入 EPS_SCF 能量收敛门禁 (eV) [默认 1.0E-5]: ").strip() or "1.0E-5"
    try:
        eps_scf_ev = float(eps_scf_ev_str)
        eps_scf_hartree = eps_scf_ev / 27.211386
        eps_scf_val = f"{eps_scf_hartree:.3E}"
        print(f"     => 自动换算至 CP2K 原生单位: {eps_scf_val} Hartree")
    except ValueError:
        eps_scf_val = "3.67E-7"

    print_freq = input("  -> 轨迹/晶胞落盘频率 (MD 步数) [默认 10]: ").strip() or "10"
    restart_freq = input("  -> 断点 RESTART 存档周期 [默认 1000]: ").strip() or "1000"
    backup_copies = input("  -> RESTART 备份份数 [默认 2]: ").strip() or "2"
    print_forces = True if input("  -> 是否输出受力轨迹 (*-frc-1.xyz)? [y/n, 默认 n]: ").strip().lower() == 'y' else False

    # 6. Slurm 计算时间配置
    print("\n[5/5] ⏳ HPC Slurm 调度计算时间控制:")
    default_walltime = config.default_walltime()
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
            default_walltime = slurm.read_walltime(f_sh.readlines(), default_walltime)

    walltime_input = input(f"  -> 请输入 Slurm 作业最大运行时间限制 [默认 {default_walltime}]: ").strip()
    chosen_walltime = slurm.normalize_walltime(walltime_input, default_walltime)
    print(f"     => Slurm 计算墙钟时间已设定为: {chosen_walltime}")

    # 净电荷 / 自旋多重度：本命令**没有**"是否考虑自旋极化 UKS"提问（UKS 一律继承母版），
    # 且裁决发生在下面的逐阶段循环里——只在循环之前问一次（点名值对全部阶段生效，
    # 派生多重度仍按各阶段剩余磁矩重算）；回车 = 不点名，行为与改动前一致。
    charge, mult = ask_charge_multiplicity(charge, mult, parent_charge=cfg.charge)

    # 生成全局随机打乱抽取序列（全生命周期同种子完全同序）
    elem_indices = [i for i, sym in enumerate(all_symbols) if sym.upper() == matched_elem.upper()]
    shuffled_del_pool = random.sample(elem_indices, len(elem_indices))

    # 🌟 核心序列算法：计算每个阶段需要“累计扣除”的原子数序列
    gradient_stages = []
    if step_del == 1 or mode_choice == "0":
        # 模式 0: 累计扣除 0, step_del, 2*step_del, ...
        curr = 0
        while curr <= max_del:
            gradient_stages.append(curr)
            curr += step_del
    else:
        # 模式 1 (step_del > 1): 首次扣除 1 个，之后每次增加 step_del 个
        # 对应保留原子数为 total_count - 1, total_count - 1 - step_del, ...
        curr = 1
        while curr <= max_del:
            gradient_stages.append(curr)
            curr += step_del

    os.makedirs(target_dir, exist_ok=True)
    summary_log = [
        f"梯度扣取主元素: {matched_elem}\n",
        f"基底该元素总原子数: {total_count}\n",
        f"梯度每次扣除步长: {step_del}\n",
        f"梯度起始模式 (Mode): {mode_choice} ({'标准全量递减' if mode_choice == '0' else '首次预扣1个翻转奇偶性'})\n",
        f"伪随机种子 RANDOM_SEED: {seed_val}\n",
        f"SCF 收敛标准: {eps_scf_ev_str} eV ({eps_scf_val} Hartree)\n",
        f"Slurm 计算时限: {chosen_walltime}\n",
        "=" * 60 + "\n"
    ]

    print(f"\n🚀 开始级联部署梯度子任务 (共 {len(gradient_stages)} 个梯度阶段)...")
    print(f"    保留原子数规划路径: {[total_count - d for d in gradient_stages]}")

    for grad_idx, num_del in enumerate(gradient_stages):
        remain_count = total_count - num_del
        # 文件夹命名附带保留数与扣除数，便于直观识别
        folder_name = f"grad_{grad_idx:02d}_del{num_del:02d}_left{remain_count:02d}"
        sub_dir = os.path.join(target_dir, folder_name)
        os.makedirs(sub_dir, exist_ok=True)

        accumulated_del_indices = shuffled_del_pool[:num_del]
        keep_indices = [i for i in range(len(all_symbols)) if i not in accumulated_del_indices]
        folder_atoms = base_atoms[keep_indices]

        # ⚛️ 统一裁决：扣掉过渡金属后多重度随之下降，而不是被压成 1/2
        decision = compute_charge_multiplicity(
            folder_atoms, cfg.kinds,
            parent_charge=cfg.charge, parent_mult=cfg.multiplicity, parent_uks=cfg.uks,
            charge_override=charge,
            mult_override=mult if num_del == 0 else None,   # 显式多重度只锁基准(未扣取)态
            spin_override=spin,
            label=f"aimd_grad 阶段 {grad_idx:02d}（已扣 {num_del}）",
        )
        if grad_idx == 0:
            print_charge_spin_report(decision, title="电子/自旋对账单（基准态，其余阶段同规则推导）")
        folder_charge, folder_mult, folder_uks = decision.charge, decision.multiplicity, decision.uks

        del_id_str = ", ".join(map(str, sorted([i + 1 for i in accumulated_del_indices]))) if accumulated_del_indices else "无 (初始完整态)"
        summary_log.append(f"[{folder_name}] 扣除数: {num_del:2d} | 剩余保留数: {remain_count:2d} | 剔除序号: {del_id_str} | CHARGE={folder_charge}, MULT={folder_mult}\n")
        print(f" -> 编译目录 [{folder_name}]: 累计扣除 {num_del:2d} 个 (剩余 {remain_count:2d} 个) | CHARGE: {folder_charge}, MULT: {folder_mult}")

        aimd_inp = rebuild_inp_for_aimd(
            orig_lines=geo_inp_lines,
            current_atoms=folder_atoms,
            steps=steps,
            timestep=timestep,
            temp=temp,
            ensemble=ensemble,
            scf_choice=scf_choice,
            final_charge=folder_charge,
            final_mult=folder_mult,
            inherited_uks=folder_uks,
            print_forces=print_forces,
            print_freq=print_freq,
            restart_freq=restart_freq,
            backup_copies=backup_copies,
            csvr_timecon=csvr_timecon,
            eps_scf_val=eps_scf_val,
            baro_press=baro_press,
            baro_timecon=baro_timecon,
            barostat_virial=barostat_virial,
            velocity_seed=velocity_seed,
            keep_inherited_velocity=keep_inherited_velocity,
            source=os.path.abspath(geo_template)
        )

        with open(os.path.join(sub_dir, "aimd.inp"), 'w', encoding='utf-8') as f:
            f.writelines(aimd_inp)
        write_job_params(os.path.join(sub_dir, "aimd.job.json"), {
            "workflow": "aimd_grad",
            "stage": grad_idx,
            "folder": folder_name,
            "source_template": os.path.abspath(geo_template),
            "deleted_count": num_del,
            "remaining_count": remain_count,
            "deleted_atoms": sorted(i + 1 for i in accumulated_del_indices),
            "md": {"steps": steps, "timestep_fs": timestep, "temperature_K": temp, "ensemble": ensemble,
                   "scf_choice": scf_choice, "print_forces": print_forces,
                   "barostat_virial": barostat_virial},
            "charge_spin": decision.as_dict(),
        })

        slurmgen.ensure_script(sub_dir, input_file="aimd.inp", output_file="aimd.out",
                               walltime=chosen_walltime, job_name=f"cp2k_grad_{grad_idx:02d}",
                               profile=profile, source_dir=".")

    # 导出对账记录
    with open(os.path.join(target_dir, "gradient_records.txt"), 'w', encoding='utf-8') as f_rec:
        f_rec.writelines(summary_log)

    print("\n" + "=" * 68)
    print("🎉 【aimd_grad 梯度扣取 AIMD 任务部署完成】")
    print(f"📁 梯度总目录路径 : {os.path.abspath(target_dir)}")
    print(f"📄 原子扣除审计对账单 : {os.path.abspath(os.path.join(target_dir, 'gradient_records.txt'))}")
    print(f"⏰ Slurm 最大运行时间 : {chosen_walltime}")
    print("=" * 68 + "\n")

    sub_dirs = [os.path.join(target_dir, d) for d in sorted(os.listdir(target_dir))
                if os.path.isdir(os.path.join(target_dir, d))]

    if dry_run:
        # --no-submit：不起守护、不提交，只回显（与改动前逐字一致）。
        # 这里不经 daemonize，是因为全局提交开关此刻已关闭，daemonize 也只会同步回显一遍。
        print(f"[--no-submit] 以下为将执行的批量提交命令（{len(sub_dirs)} 个，未真正提交）:")
        slurm.submit_many(sub_dirs, dry_run=True)
        return

    if submit:
        # "逐波提交 + 等待上一波"只有一份实现：交给 ui.daemonize()。
        #   · POSIX：double-fork 进后台，命令行提交完即可返回（日志路径一并打印）；
        #   · 无 os.fork 的平台（本机 Windows）：前台阻塞执行，行为与改动前完全一致；
        #   · --no-submit（全局提交开关关闭）：不起守护，只写日志并当轮同步执行。
        daemon_log = os.path.join(target_dir, "aimd_grad.daemon.log")
        _daemon = ui.daemonize(
            _submit_gradient_waves,
            target_dir,
            sub_dirs=sub_dirs, max_parallel=max_parallel, dry_run=dry_run,
            log_file=daemon_log,
        )
        if isinstance(_daemon, int) and _daemon > 1:
            print(f"  -> 批量提交与逐波等待已交给后台守护进程（PID {_daemon}）继续执行；")
            print(f"     跟进进度: tail -f {os.path.abspath(daemon_log)}")
    else:
        print("💡 提示：本次只建档不提交（调用方显式 submit=False）。")
        print("   · 默认行为是建档后直接批量提交： python cp2kflow.py aimd_grad <目录>"
              "（并行上限在执行过程中提问）")
        print("   · 只想生成不提交：                  python cp2kflow.py aimd_grad <目录> --no-submit")
        print(f"   · 或手动执行： for d in {target_dir}/*/; do (cd \"$d\" && sbatch cp2k_slurm.sh); done")
    print()