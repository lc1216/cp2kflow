import os
import sys
import glob
import re
import numpy as np
import ui
from core import config
from core import cp2kinp
from core import recovery
from core import slurm
from core import slurmgen
from ..common import (ase_read, ase_write, find_mic, NEB, parse_cell_from_inp,
                      parse_last_frame_with_explicit_cell, load_inherited_config,
                      compute_charge_multiplicity, ask_charge_multiplicity,
                      print_charge_spin_report, write_job_params,
                      build_with_multiwfn)

#: 端点守护轮询间隔（秒）；排队拥堵时长时间等待属正常现象
WATCH_POLL_SECONDS = 30

#: 单个目录自动恢复的轮数硬上限：即便集群持续 NODE_FAIL，
#: 守护循环也必须在有限轮内停下，绝不能把工作流拖成死循环。
MAX_RECOVER_ROUNDS = 5

#: 守护监听单轮等待的墙钟上限（秒）。查询本身失败时 `slurm.wait_for` 会保守地"继续等"，
#: 因此这里必须给一个上限，保证**后台守护进程一定会在有限时间内退出**（不会变僵尸）。
#: 24 小时远大于任何端点几何优化的合理时长，触顶即视为异常并要求人工确认。
_WATCH_TIMEOUT_SECONDS = 24 * 3600


def _recovery_line(directory, attempt, result):
    """把 core.recovery 的判定渲染成一行 [恢复] 日志。

    打印只留在工作流这一层：core.recovery 保持安静，便于被别的入口复用。
    """
    return (f"  [恢复] 第 {attempt} 次尝试 [{os.path.basename(os.path.normpath(directory))}] "
            f"类别 {result['category']} / 动作 {result['action']}：{result['message']}")


def check_opt_convergence(work_dir, out_file="geo_opt.out"):
    """精准核查几何优化是否达成收敛标准"""
    out_path = os.path.join(work_dir, out_file)
    if not os.path.exists(out_path):
        return False
    with open(out_path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    return "GEOMETRY OPTIMIZATION COMPLETED" in content

def load_structure_from_dir(folder, explicit_cell):
    """优先抓取 CONTCAR；若无，则解析轨迹中的最后一帧收敛坐标"""
    contcar_file = os.path.join(folder, "CONTCAR")
    if os.path.exists(contcar_file):
        try:
            atoms = ase_read(contcar_file, format="vasp")
            print(f"  [成功] 从 '{folder}' 目录找到并解析 CONTCAR 结构。")
            return atoms
        except Exception:
            pass
    return parse_last_frame_with_explicit_cell(folder, explicit_cell)

def _wait_endpoints_then_build_and_submit_path(
        work_dir, *, is_dir, fs_dir, job_is, job_fs, recover_attempts=0,
        n_replicas=9, interp_method="idpp", k_spring=0.05, nsteps_it=3,
        opt_type="md", max_steps_val=300, ci_neb=False, ci_steps=5,
        max_dr="1.0E-03", rms_dr="5.0E-04", max_force="1.0E-04", rms_force="1.0E-04",
        profile="cpu", dry_run=False, chosen_walltime=None,
        log_file_path=None, log=None):
    """等待 IS/FS 端点离开队列 → 收敛校验 → 可选自动恢复 → 插值建档 → 提交 NEB 路径作业。

    这是"等待 + 后处理"的**唯一实现**：`run_neb_workflow` 把它交给 `ui.daemonize()`：

    - POSIX：double-fork 进后台守护，命令行提交完即可返回（并打印守护日志路径）；
    - 没有 `os.fork` 的平台（Windows 开发机）：由 `daemonize` **前台阻塞执行**，
      行为与改动前逐字一致（既有回归全部走这条路径）；
    - `--no-submit`（全局提交开关关闭）：不起守护，只写日志并当轮同步执行。

    三条路径调用的都是这一个函数，因此不存在会互相漂移的第二份实现。

    `log_file_path` / `log` 由 `ui.daemonize()` 注入（契约要求回调必须接受 `log_file_path=`）。
    返回 0 = 流水线走完；返回 1 = 端点未收敛 / 端点结构读取失败；成功时返回最终 NEB 的
    Job ID（`None` 表示没能提交成功）。失败时**不**再 `sys.exit`，因为 POSIX 上这里跑在
    守护进程里，没有"调用方进程"可以退出——退出码由调用方按返回值决定。
    """
    def _log(message=""):
        if log is not None:
            log(message)

    # ---------------------------------------------------------
    # [4/4] 守护监听 ➔ （可选）失败自动恢复 ➔ 收敛后全自动插值建档并提交 NEB
    # ---------------------------------------------------------
    print(f"\n🔍 [Stage 2/3] 等待端点作业离开队列"
          f"（每 {WATCH_POLL_SECONDS} 秒轮询一次状态）...")
    _log(f"[守护] 开始等待端点作业: IS={job_is} FS={job_fs}"
         f"（每 {WATCH_POLL_SECONDS} 秒轮询一次）")

    def _tick(states, elapsed):
        stamp = f"{int(elapsed // 60)}m{int(elapsed % 60):02d}s"
        detail = " | ".join(f"{jid}:{st}" for jid, st in states.items())
        print(f"  -> [{stamp}] {detail}", end="\r")

    # 端点失败后的处置全部交给 core.recovery 裁决：
    #   只有 SCF 未收敛才升级 &SCF 后重投；瞬时节点故障原样重投；
    #   超时/内存/磁盘/未知一律不自动重投，只打印该改什么。
    tracked = {is_dir: job_is, fs_dir: job_fs}
    attempts_left = {is_dir: recover_attempts, fs_dir: recover_attempts}
    rounds_used = {is_dir: 0, fs_dir: 0}
    endpoint_states = {}

    while True:
        result = slurm.wait_for(list(tracked.values()),
                                poll_seconds=WATCH_POLL_SECONDS, on_tick=_tick,
                                timeout=_WATCH_TIMEOUT_SECONDS)
        print()

        for directory, jid in tracked.items():
            endpoint_states[directory] = result.states.get(jid, slurm.UNKNOWN_STATE)
        failed_ids = set(result.failed)

        # "查不动"（控制节点抖动 / 队列命令不可用）绝不能当成"跑完了"：
        # 状态既不在 ACTIVE 也不在 FINISHED 就是没查到，交给人工排查而不是继续后处理。
        unqueryable = sorted(jid for jid, st in result.states.items()
                             if st not in slurm.ACTIVE_STATES and st not in slurm.FINISHED_STATES)
        if unqueryable:
            print(f"\n  ❌ 端点作业状态无法确认（Job {', '.join(unqueryable)}）："
                  f"队列查询持续失败或未返回可用状态。")
            print("  ⚠️  不能据此认为作业已完成；请检查登录节点/控制节点后重跑本流水线。")
            return 1

        if result.timed_out:
            print(f"\n  ❌ 等待端点作业超时（守护监听上限 "
                  f"{_WATCH_TIMEOUT_SECONDS // 3600} 小时），端点仍未离开队列。")
            print("  ⚠️  请确认端点作业状态（squeue/sacct）后重跑；本流程不会被无限拖住。")
            return 1

        if result.failed:
            print("\n  ❌ 端点作业异常结束：")
            for jid in result.failed:
                print(f"     {slurm.job_report(jid)}")
        else:
            print("\n  💡 IS 与 FS 计算均已退出队列，正在校验收敛完整性...")

        is_done = check_opt_convergence(is_dir)
        fs_done = check_opt_convergence(fs_dir)
        converged = {is_dir: is_done, fs_dir: fs_done}

        if recover_attempts <= 0:
            break  # 未开启自动恢复：完全保持原有行为

        resubmitted = False
        for directory in (is_dir, fs_dir):
            if tracked.get(directory) not in failed_ids and converged[directory]:
                continue
            if attempts_left[directory] <= 0 or rounds_used[directory] >= MAX_RECOVER_ROUNDS:
                print(f"  [恢复] [{os.path.basename(os.path.normpath(directory))}] 停止自动恢复："
                      f"剩余次数 {attempts_left[directory]}，已尝试 {rounds_used[directory]} 轮"
                      f"（单目录上限 {MAX_RECOVER_ROUNDS} 轮），不再自动重投")
                continue

            rounds_used[directory] += 1
            outcome = recovery.recover_directory(
                directory, state=endpoint_states.get(directory),
                attempts_left=attempts_left[directory], submit=not dry_run)
            print(_recovery_line(directory, rounds_used[directory], outcome))

            if (outcome["action"] in ("escalate_resubmit", "resubmit_same")
                    and outcome.get("job_id")):
                attempts_left[directory] -= 1
                tracked[directory] = outcome["job_id"]
                resubmitted = True

        if not resubmitted:
            break  # 无可重投的恢复动作：交回原有失败处理
        print(f"  🔁 [恢复] 已自动重投端点作业并重回守护监听"
              f"（IS 剩余 {attempts_left[is_dir]} 次 / FS 剩余 {attempts_left[fs_dir]} 次）")

    if not (is_done and fs_done):
        print(f"  ❌ 端点优化未完全收敛或异常退出！(IS 收敛: {is_done}, FS 收敛: {fs_done})")
        print("  ⚠️ 中断自动化流，请进入对应子目录排查日志。")
        return 1
    print("  🎉 [成功]: IS 与 FS 端点几何优化均已收敛达标！")

    print("\n\n🚀 [Stage 3/3] 端点就绪！立即自动启动跨周期插值与 NEB 任务组装...")
    path_dir = os.path.join(work_dir, 'path')
    xyz_dir = os.path.join(path_dir, 'xyz')
    os.makedirs(xyz_dir, exist_ok=True)

    is_inp_path = os.path.join(is_dir, "geo_opt.inp")
    is_cell = parse_cell_from_inp(is_inp_path)
    fs_cell = parse_cell_from_inp(os.path.join(fs_dir, "geo_opt.inp"))
    is_opt_atoms = load_structure_from_dir(is_dir, is_cell)
    fs_opt_atoms = load_structure_from_dir(fs_dir, fs_cell)
    if is_opt_atoms is None or fs_opt_atoms is None:
        print(f"[错误] 端点结构读取失败（IS={'OK' if is_opt_atoms is not None else '缺失'}, "
              f"FS={'OK' if fs_opt_atoms is not None else '缺失'}）。")
        print(f"       请确认 {is_dir} / {fs_dir} 内存在 CONTCAR 或 *-pos-1.xyz 收敛轨迹。")
        return 1

    cell, pbc = is_opt_atoms.get_cell(), is_opt_atoms.get_pbc()
    diff_mic, _ = find_mic(fs_opt_atoms.get_positions() - is_opt_atoms.get_positions(), cell, pbc)
    fs_opt_atoms.set_positions(is_opt_atoms.get_positions() + diff_mic)

    # 路径插值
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
    migrating_idx, framework_idx = np.where(dist >= adaptive_threshold)[0], np.where(dist < adaptive_threshold)[0]

    from ase import Atoms
    overlay_structure = Atoms(symbols=[is_opt_atoms[i].symbol for i in framework_idx], positions=np.mean(all_pos[:, framework_idx, :], axis=0), cell=cell, pbc=pbc)
    for i in range(len(images)): 
        overlay_structure += Atoms(symbols=[is_opt_atoms[k].symbol for k in migrating_idx], positions=all_pos[i, migrating_idx, :])
    ase_write(os.path.join(xyz_dir, "POSCAR_overlay"), overlay_structure, format="vasp", direct=True)

    for idx, img in enumerate(images):
        fname = "reactant.xyz" if idx == 0 else ("product.xyz" if idx == len(images)-1 else f"replica_{idx:02d}.xyz")
        ase_write(os.path.join(xyz_dir, fname), img, format="xyz")

    # Multiwfn 模版缝合生成 neb.inp
    ase_write(os.path.join(path_dir, "POSCAR"), is_opt_atoms, format="vasp", direct=True)
    abs_poscar = os.path.abspath(os.path.join(path_dir, "POSCAR"))
    abs_neb_inp = os.path.abspath(os.path.join(path_dir, "neb.inp"))
    commands = [abs_poscar, "cp2k", abs_neb_inp, "-1", "8", "0", "q"]
    if not build_with_multiwfn(commands, abs_neb_inp, cwd=path_dir):
        print("[错误] Multiwfn 未能写出 neb.inp，已中止流水线（避免误用陈旧文件）。")
        return 1

    # 读取并精细缝合 neb.inp
    total_cores = 64
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as sf:
            total_cores = slurm.read_task_count(sf.readlines(), 64)
    nproc_rep = max(1, int(total_cores // n_replicas))

    if os.path.exists(abs_neb_inp):
        with open(abs_neb_inp, 'r', encoding='utf-8') as f: neb_lines = f.readlines()
        try:
            doc = cp2kinp.parse(neb_lines)
        except cp2kinp.InpParseError as exc:
            print(f"[错误] Multiwfn 产出的 neb.inp 结构不合法: {exc}")
            return 1

        motion = doc.ensure("MOTION")
        band = motion.ensure("BAND")

        band.set("NPROC_REP", nproc_rep)
        band.set("NUMBER_OF_REPLICA", n_replicas)
        band.set("K_SPRING", k_spring)
        band.set("NSTEPS_IT", nsteps_it)

        optimize = band.ensure("OPTIMIZE_BAND")
        optimize.replace_body([f"      OPT_TYPE {opt_type.upper()}\n",
                               "      OPTIMIZE_END_POINTS F\n"])
        if opt_type == 'md':
            md_block = optimize.append_section("MD", lines=["        TIMESTEP [fs] 0.5\n"])
            md_block.append_section("VEL_CONTROL", lines=["          ANNEALING 0.95\n"])
            optimize.append_section("DIIS", lines=[f"        MAX_STEPS {max_steps_val}\n"])
        else:
            optimize.append_section("DIIS", lines=[
                f"        MAX_STEPS {max_steps_val}\n",
                "        MAX_STEPSIZE 0.05\n",
                "        N_DIIS 3\n",
                "        NO_LS T\n",
                "        MAX_SD_STEPS 5\n",
            ])

        convergence = band.ensure("CONVERGENCE_CONTROL")
        convergence.replace_body([
            f"      MAX_DR       {max_dr}\n",
            f"      RMS_DR       {rms_dr}\n",
            f"      MAX_FORCE    {max_force}\n",
            f"      RMS_FORCE    {rms_force}\n",
        ])
        # &CONVERGENCE_INFO 的开关是段行上的 lone keyword
        doc.drop_sections("CONVERGENCE_INFO")
        cinfo = band.append_section("CONVERGENCE_INFO", args="ON")
        cinfo.append_section("EACH", lines=["        BAND 1\n"])

        # 爬坡像 CI-NEB：&CI_NEB 段存在即启用（NSTEPS_IT = 切到 CI 前的 IT-NEB 步数）
        doc.drop_sections("CI_NEB", path="MOTION/BAND")
        if ci_neb:
            band.append_section("CI_NEB", lines=[f"      NSTEPS_IT {ci_steps}\n"])
            print(f"  -> [CI-NEB] 已启用爬坡像：先做 {ci_steps} 步 IT-NEB 后切换到 CI 算法")

        # 结构来源改用 &TOPOLOGY 指向活页夹里的 xyz 序列
        subsys = doc.find("FORCE_EVAL/SUBSYS")
        if subsys is not None:
            doc.drop_sections("COORD", path="FORCE_EVAL/SUBSYS")
            subsys.append_section("TOPOLOGY", lines=[
                "      COORD_FILE_NAME xyz/reactant.xyz\n",
                "      COORDINATE XYZ\n",
            ])

        # 镜像链：先用模板里的旧链清空，再按 n_replicas 重建
        doc.drop_sections("REPLICA", path="MOTION/BAND")
        band.append_section("REPLICA", lines=["      COORD_FILE_NAME xyz/reactant.xyz\n"])
        for r_idx in range(1, n_replicas - 1):
            band.append_section("REPLICA", lines=[
                f"      COORD_FILE_NAME xyz/replica_{r_idx:02d}.xyz\n"])
        band.append_section("REPLICA", lines=["      COORD_FILE_NAME xyz/product.xyz\n"])

        # &MOTION/&PRINT：重启存档控制（&RESTART_HISTORY 同样是段行 lone keyword）
        doc.drop_sections("PRINT")
        printer = motion.append_section("PRINT")
        printer.append_section("RESTART", lines=["      BACKUP_COPIES 1\n"]).append_section(
            "EACH", lines=["        BAND 1\n"])
        printer.append_section("RESTART_HISTORY", args="OFF")

        with open(abs_neb_inp, 'w', encoding='utf-8') as f:
            f.writelines(doc.dump().splitlines(keepends=True))

    # 提交脚本：有母版就改写，没有就用内置 profile 现场生成
    slurmgen.ensure_script(path_dir, input_file="neb.inp", output_file="neb.out",
                           walltime=chosen_walltime, job_name="cp2k_neb",
                           profile=profile, source_dir=".")

    print("\n🚀 正在提交最终 NEB 橡皮筋优化作业...")
    # A1：单作业提交统一走 ui.submit_task（与 aimd_single 等同一出口；
    # --no-submit 由 ui.plan_submission 短路，只回显不提交）
    job_neb = ui.submit_task(path_dir, dry_run=dry_run, submit=True)
    if not job_neb:
        # 路径作业是"投递后即返回"——本流程不等待它跑完，因此这里唯一能判定的失败是
        # "没能提交成功"。只做诊断、绝不自动重投（submit=False、attempts_left=0），
        # 免得在真实故障未知时改输入或白烧机时。
        outcome = recovery.recover_directory(path_dir, state=None, attempts_left=0,
                                            submit=False)
        print(_recovery_line(path_dir, 1, outcome))
        print("     （NEB 路径作业为投递后即返回，本流程不等待其运行；以上分类仅供参考，"
              "请按建议排查后再重投）")

    # 收尾通报留在**回调内部**：前台/演练模式下它照旧打在终端（与改动前一致），
    # POSIX 分离后它随 stdout 重定向进守护日志，用户可用返回的日志路径跟进。
    print("\n" + "=" * 70)
    print(f"🎉 【NEB 全自动流水线部署成功】")
    print(f"  -> NEB 任务工作区 : {os.path.abspath(path_dir)}")
    print(f"  -> 当前 NEB Job ID : {job_neb}")
    if job_neb:
        print(f"  -> 提交后可随时查看: squeue -j {job_neb}    /    sacct -j {job_neb}")
    print("=" * 70 + "\n")
    _log(f"[守护] NEB 流水线部署完成，路径作业 Job ID = {job_neb}")
    return job_neb


def run_neb_workflow(base_dir="neb", spin=None, charge=None, mult=None,
                     dry_run=False, no_wait=False, skip_endpoints=False, profile="cpu",
                     ci_neb=None, ci_steps=None, recover_attempts=0):
    print("\n" + "=" * 70)
    print(f"    🌟 NEB 一体化全自动工作流: 端点建档优化 ➔ 守护监听 ➔ 路径自动插值提交")
    print(f"    工作区根目录: [{base_dir}]")
    print("=" * 70)

    # -------------------------------------------------------------
    # [1/4] 校验前置优化基底与输入文件
    # -------------------------------------------------------------
    geo_template = "geo_opt.inp"
    contcar_path = "CONTCAR"
    if not os.path.exists(geo_template):
        print(f"[错误] 无法定位到母版模板 {geo_template} 文件！")
        sys.exit(1)
    if not os.path.exists(contcar_path):
        print(f"[错误] 无法在当前目录下找到前置结构文件 {contcar_path}！")
        sys.exit(1)

    optimized_atoms = ase_read(contcar_path, format="vasp")
    with open(geo_template, 'r', encoding='utf-8') as f:
        geo_inp_lines = f.readlines()

    # 物理账本：电荷/自旋/价电子数统一由 common 的裁决函数负责
    cfg = load_inherited_config(geo_inp_lines)

    elements_map = {}
    for global_idx, atom in enumerate(optimized_atoms):
        sym = atom.symbol
        if sym not in elements_map: elements_map[sym] = []
        elements_map[sym].append(global_idx)

    print("\n📊 当前结构元素分布清单:")
    for elem, entries in elements_map.items():
        info = cfg.kinds.get(elem.upper())
        q_text = info.q if info and info.q is not None else "未知"
        print(f"  -> 元素 【{elem}】: 共包含 {len(entries)} 个原子 (单原子价电子 q = {q_text})")

    # -------------------------------------------------------------
    # [2/4] 一次性收集全部参数（端点参数 + NEB 路径参数）
    # -------------------------------------------------------------
    print("\n[🎯 第一部分: IS/FS 缺陷端点建模配置]")
    while True:
        target_elem = input("  -> 请输入要迁移的原子种类 (如 Na): ").strip()
        matched = next((e for e in elements_map if e.upper() == target_elem.upper()), None)
        if matched:
            target_elem = matched
            break
        print(f"     [错误] 元素 {target_elem} 不在当前体系中，请重新输入！")

    elem_entries = elements_map[target_elem]
    total_count = len(elem_entries)
    print(f"     锁定元素 【{target_elem}】 (局部编号范围: 1 - {total_count})")
    while True:
        try:
            idx_start = int(input(f"  -> 请输入【IS 起点原子】的局部序号 (1-{total_count}): "))
            idx_target = int(input(f"  -> 请输入【FS 终点空位】的局部序号 (1-{total_count}): "))
            if idx_start != idx_target and 1 <= idx_start <= total_count and 1 <= idx_target <= total_count:
                break
            print("     [错误] 起点与终点序号不能相同，且须在有效范围内！")
        except ValueError: pass

    if spin is None:
        default_spin = "y" if cfg.uks else "n"
        spin_choice = input(f"  -> 是否考虑自旋极化 (UKS)? [y/n, 默认{default_spin}]: ").strip().lower()
        consider_spin = cfg.uks if not spin_choice else (spin_choice != 'n')
    else:
        consider_spin = bool(spin)
        print(f"  -> 是否考虑自旋极化 (UKS)? 已按点名值锁定为 {'开启' if consider_spin else '关闭'}")

    # 净电荷 / 自旋多重度：紧跟自旋提问；回车 = 不点名，行为与改动前一致。
    # 继承值来自母版 geo_opt.inp 的 CHARGE（端点删原子后电子数会变，故默认仍是继承值）。
    charge, mult = ask_charge_multiplicity(charge, mult, parent_charge=cfg.charge)

    print("\n[🎯 第二部分: NEB 橡皮筋路径优化参数配置]")
    n_replicas = int(input("  -> 请输入 NEB 路径总图像数 NUMBER_OF_REPLICA [默认 9]: ").strip() or "9")
    nsteps_it = int(input("  -> 请输入 IT 模式热身步数 NSTEPS_IT [默认 3]: ").strip() or "3")
    k_spring = float(input("  -> 请输入弹簧常数 K_SPRING [默认 0.05]: ").strip() or "0.05")
    interp_method = 'idpp' if input("  -> 空间插值算法: [1] IDPP (推荐)  [2] Linear [默认1]: ").strip() != '2' else 'linear'
    opt_type = 'diis' if input("  -> 优化算法策略: [1] MD 阻尼退火  [2] DIIS 极限门禁 [默认1]: ").strip() == '2' else 'md'
    max_steps_val = 300
    if opt_type == 'diis':
        max_steps_val = int(input("  -> 请输入最大优化步数 [默认 300]: ").strip() or "300")

    # 爬坡像 CI-NEB：&MOTION/&BAND/&CI_NEB（段的存在即启用 CI 算法）
    if ci_neb is None:
        ci_neb = input("  -> 是否启用爬坡像 CI-NEB (&CI_NEB)? [y/n, 默认n]: ").strip().lower() == 'y'
    else:
        print(f"  -> 是否启用爬坡像 CI-NEB (&CI_NEB)? 由命令行开关锁定为 "
              f"{'启用' if ci_neb else '关闭'}")
    if ci_neb and ci_steps is None:
        ci_steps = int(input("  -> 先做多少步 IT-NEB 再切换 CI 算法 NSTEPS_IT [默认 5]: ").strip() or "5")
    ci_steps = int(ci_steps or 5)

    # 收敛力学控制标准
    conv_input = input("  -> 请输入受力阈值 (单位: eV/Å) [直接回车默认 0.05]: ").strip().lower()
    target_ev = float(conv_input) if conv_input and conv_input != 'n' else 0.05
    max_force_val = target_ev / 51.422067
    max_force = f"{max_force_val:.2E}"
    rms_force = f"{(max_force_val / 1.5):.2E}"
    max_dr    = f"{(max_force_val / 2.25):.2E}"
    rms_dr    = f"{(max_force_val / 4.5):.2E}"

    # Slurm 运行时间设置
    default_walltime = config.default_walltime()
    if os.path.exists("cp2k_slurm.sh"):
        with open("cp2k_slurm.sh", 'r', encoding='utf-8') as f_sh:
            default_walltime = slurm.read_walltime(f_sh.readlines(), default_walltime)
    walltime_input = input(f"  -> 请输入 Slurm 计算时限限制 [默认 {default_walltime}]: ").strip()
    chosen_walltime = slurm.normalize_walltime(walltime_input, default_walltime)

    # -------------------------------------------------------------
    # [3/4] 自动构建 IS/FS 优化目录并提交计算
    # -------------------------------------------------------------
    global_start_idx = elem_entries[idx_start - 1]
    global_target_idx = elem_entries[idx_target - 1]

    is_atoms = optimized_atoms.copy()
    target_pos = is_atoms[global_target_idx].position.copy()
    del is_atoms[global_target_idx]

    fs_atoms = is_atoms.copy()
    moving_idx_in_is = global_start_idx - 1 if global_start_idx > global_target_idx else global_start_idx
    fs_atoms[moving_idx_in_is].position = target_pos

    # ⚛️ 统一裁决：IS 与 FS 组分相同，共用同一份账本，且删原子后按剩余磁矩重算
    endpoint_decision = compute_charge_multiplicity(
        is_atoms, cfg.kinds,
        parent_charge=cfg.charge, parent_mult=cfg.multiplicity, parent_uks=consider_spin,
        charge_override=charge, mult_override=mult, spin_override=spin,
        label="NEB 端点 (IS/FS)",
    )
    print_charge_spin_report(endpoint_decision, title="电子/自旋对账单（NEB 端点）")
    new_charge = endpoint_decision.charge
    new_mult = endpoint_decision.multiplicity
    new_uks = endpoint_decision.uks

    is_dir = os.path.join(base_dir, 'IS')
    fs_dir = os.path.join(base_dir, 'FS')
    os.makedirs(is_dir, exist_ok=True)
    os.makedirs(fs_dir, exist_ok=True)

    # 写入端点 geo_opt.inp
    for d, cur_atoms, role in [(is_dir, is_atoms, "IS"), (fs_dir, fs_atoms, "FS")]:
        if skip_endpoints and os.path.exists(os.path.join(d, "geo_opt.inp")):
            print(f"  ⏭  [跳过端点] 保留既有 {d}/geo_opt.inp，不覆盖")
            continue
        new_inp_lines = []
        skip_coord = False
        for line in geo_inp_lines:
            cl = line.strip().upper()
            if cl.startswith("&COORD"):
                skip_coord = True
                new_inp_lines.append("    &COORD\n")
                for at in cur_atoms:
                    new_inp_lines.append(f"      {at.symbol:<8} {at.position[0]:>14.8f} {at.position[1]:>14.8f} {at.position[2]:>14.8f}\n")
                new_inp_lines.append("    &END COORD\n")
                continue
            if skip_coord:
                if cl.startswith("&END COORD"): skip_coord = False
                continue
            if cl.startswith("CHARGE"):
                new_inp_lines.append(f"    CHARGE {new_charge}\n"); continue
            if cl.startswith("MULTIPLICITY"):
                new_inp_lines.append(f"    MULTIPLICITY {new_mult}\n"); continue
            if cl.startswith("UKS"):
                new_inp_lines.append(f"    UKS {' .TRUE.' if new_uks else ' .FALSE.'}\n"); continue
            new_inp_lines.append(line)
            
        with open(os.path.join(d, "geo_opt.inp"), 'w', encoding='utf-8') as f:
            f.writelines(new_inp_lines)

        write_job_params(os.path.join(d, "endpoint.job.json"), {
            "workflow": "neb_endpoint",
            "role": role,
            "source_template": os.path.abspath(geo_template),
            "moving_element": target_elem,
            "n_atoms": len(cur_atoms),
            "charge_spin": endpoint_decision.as_dict(),
        })

        # 提交脚本：有母版就改写，没有就用内置 profile 现场生成
        slurmgen.ensure_script(d, input_file="geo_opt.inp", output_file="geo_opt.out",
                               walltime=chosen_walltime, job_name=f"cp2k_neb_{role.lower()}",
                               profile=profile, source_dir=".")

    print("\n🚀 [Stage 1/3] 正在全自动提交 IS 与 FS 结构优化...")
    job_is = job_fs = None
    if skip_endpoints:
        print("\n⏭  [跳过端点] 跳过端点提交与等待，直接校验既有收敛状态。")
        for _d in (is_dir, fs_dir):
            if not check_opt_convergence(_d):
                print(f"  ⚠️  {_d} 未检测到 GEOMETRY OPTIMIZATION COMPLETED，"
                      f"将尝试直接用现有轨迹插值。")
    else:
        job_is = slurm.submit(is_dir, dry_run=dry_run)
        job_fs = slurm.submit(fs_dir, dry_run=dry_run)

        if dry_run:
            print("\n[--no-submit] 已生成全部输入文件与提交脚本，未真正提交作业；")
            print("         检查无误后去掉 --no-submit 重跑即可。")
            return

        if not job_is or not job_fs:
            print("\n❌ 端点作业未能提交（IS: %s, FS: %s）。" % (job_is, job_fs))
            print("   若本机不是 Slurm 集群，请用 --no-submit 只生成输入；或在登录节点执行。")
            sys.exit(1)

        if no_wait:
            print("\n⏸  [不等待] 已提交端点作业，不再等待。")
            print(f"   IS Job = {job_is}   FS Job = {job_fs}")
            print("   端点收敛后重跑本流水线时，在"
                  "「是否跳过端点建档/提交/等待」处回答 y（或 spec 传 skip_endpoints=true），"
                  "可直接进入插值+提交 NEB 阶段。")
            return

    # 等待 + 后处理只有一份实现：交给 ui.daemonize()。
    #   · POSIX：double-fork 进后台，命令行提交完即可返回（日志路径一并打印）；
    #   · 无 os.fork 的平台（本机 Windows）：前台阻塞执行，行为与改动前完全一致；
    #   · --no-submit（全局提交开关关闭）：不起守护，只写日志并当轮同步执行。
    daemon_log = os.path.join(base_dir, "neb.daemon.log")
    _daemon = ui.daemonize(
        _wait_endpoints_then_build_and_submit_path,
        base_dir,
        is_dir=is_dir, fs_dir=fs_dir, job_is=job_is, job_fs=job_fs,
        recover_attempts=recover_attempts, n_replicas=n_replicas,
        interp_method=interp_method, k_spring=k_spring, nsteps_it=nsteps_it,
        opt_type=opt_type, max_steps_val=max_steps_val,
        ci_neb=ci_neb, ci_steps=ci_steps,
        max_dr=max_dr, rms_dr=rms_dr, max_force=max_force, rms_force=rms_force,
        profile=profile, dry_run=dry_run, chosen_walltime=chosen_walltime,
        log_file=daemon_log,
    )
    if _daemon == 1:
        # 端点未收敛 / 端点结构读取失败：前台与演练模式下回调直接把 1 返回来，
        # 这里保持改动前「一行人话 + 退出码 1」的收尾。
        sys.exit(1)
    if isinstance(_daemon, int) and _daemon > 1:
        # POSIX 分离成功：命令行可以立刻返回，后处理在守护进程里继续。
        print(f"  -> 后处理已交给后台守护进程（PID {_daemon}）继续执行；")
        print(f"     跟进进度: tail -f {os.path.abspath(daemon_log)}")
