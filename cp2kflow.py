import os
import sys

# 确保脚本根目录加入 Python 搜索路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from clihelp import print_help_menu
import ui


def _overrides(args):
    """惰性解析 --spin/--no-spin/--charge/--mult（只有真正用到的工作流才 import common）。"""
    from flows.common import cli_overrides
    return cli_overrides(args)


#: 需要跟一个数值/取值的开关，避免其取值被当成位置参数（目录名/帧号）
VALUE_FLAGS = {"--charge", "--mult", "--max-parallel", "--poll",
               "--profile", "--input", "--output", "--job-name",
               "--ci-steps", "--level", "--attempts", "--state",
               "--scf-fallback", "--npt-virial"}


def _positionals(args):
    """过滤全局开关与其数值，避免 --no-spin / --max-parallel 4 被当成目录名吞掉。"""
    out = []
    i = 1
    while i < len(args):
        token = args[i]
        if token.startswith("--"):
            if token in VALUE_FLAGS:
                i += 2          # 连它的数值一起跳过
                continue
            i += 1
            continue
        out.append(token)
        i += 1
    return out


def _run_flags(args):
    """解析提交/编排类开关（与物理量开关分开，这些不需要 ASE）。

    提交控制只有一个开关 `--no-submit`；`--dry-run` 是它的**兼容别名**
    （效果完全相同），`--submit` 也是兼容别名（提交本就是默认行为，故为无副作用空操作）。
    两个别名都不进帮助菜单，只在 docs/commands.md 里登记。
    """
    flags = {"dry_run": False, "no_submit": False, "no_wait": False, "skip_endpoints": False,
             "submit": False, "max_parallel": 0, "profile": None,
             "input_file": None, "output_file": None, "job_name": None,
             "print_only": False, "ci_neb": None, "ci_steps": None, "template": False,
             "level": None, "attempts": None, "state": None,
             "scf_fallback": 0, "npt_virial": None}
    value_flags = {"--profile": "profile", "--input": "input_file",
                   "--output": "output_file", "--job-name": "job_name"}
    i = 1
    while i < len(args):
        token = args[i]
        key, eq, inline = token.partition("=")
        if token == "--no-submit":
            flags["no_submit"] = True
        elif token == "--dry-run":
            # 兼容别名：旧脚本里的 --dry-run 与 --no-submit 完全等价
            flags["dry_run"] = True
            flags["no_submit"] = True
        elif token == "--no-wait":
            flags["no_wait"] = True
        elif token == "--skip-endpoints":
            flags["skip_endpoints"] = True
        elif token == "--submit":
            # 兼容别名：提交已是默认行为，接受但不改变任何行为
            flags["submit"] = True
        elif token == "--print":
            flags["print_only"] = True
        elif token == "--template":
            flags["template"] = True
        elif token == "--ci-neb":
            flags["ci_neb"] = True
        elif token == "--no-ci-neb":
            flags["ci_neb"] = False
        elif key == "--ci-steps":
            raw = inline if eq else (args[i + 1] if i + 1 < len(args) else None)
            try:
                flags["ci_steps"] = int(raw)
            except (TypeError, ValueError):
                raise ValueError(f"--ci-steps 需要一个整数，收到 {raw!r}")
            if not eq:
                i += 1
        elif key == "--npt-virial":
            raw = inline if eq else (args[i + 1] if i + 1 < len(args) else None)
            if raw is None:
                raise ValueError("--npt-virial 后面缺少取值（XYZ / X / Y / Z / XY / XZ / YZ）")
            flags["npt_virial"] = raw
            if not eq:
                i += 1
        elif key == "--scf-fallback":
            raw = inline if eq else (args[i + 1] if i + 1 < len(args) else None)
            try:
                flags["scf_fallback"] = int(raw)
            except (TypeError, ValueError):
                raise ValueError(f"--scf-fallback 需要一个整数，收到 {raw!r}")
            if not eq:
                i += 1
        elif key == "--attempts":
            raw = inline if eq else (args[i + 1] if i + 1 < len(args) else None)
            try:
                flags["attempts"] = int(raw)
            except (TypeError, ValueError):
                raise ValueError(f"--attempts 需要一个整数，收到 {raw!r}")
            if not eq:
                i += 1
        elif key == "--state":
            raw = inline if eq else (args[i + 1] if i + 1 < len(args) else None)
            if raw is None:
                raise ValueError("--state 后面缺少取值（如 OUT_OF_MEMORY / TIMEOUT / NODE_FAIL）")
            flags["state"] = raw
            if not eq:
                i += 1
        elif key == "--level":
            raw = inline if eq else (args[i + 1] if i + 1 < len(args) else None)
            try:
                flags["level"] = int(raw)
            except (TypeError, ValueError):
                raise ValueError(f"--level 需要一个整数，收到 {raw!r}")
            if not eq:
                i += 1
        elif key == "--max-parallel":
            raw = inline if eq else (args[i + 1] if i + 1 < len(args) else None)
            try:
                flags["max_parallel"] = int(raw)
            except (TypeError, ValueError):
                raise ValueError(f"--max-parallel 需要一个整数，收到 {raw!r}")
            if not eq:
                i += 1
        elif key in value_flags:
            raw = inline if eq else (args[i + 1] if i + 1 < len(args) else None)
            if raw is None:
                raise ValueError(f"{key} 后面缺少取值")
            flags[value_flags[key]] = raw
            if not eq:
                i += 1
        i += 1
    return flags


def _generate_slurm_script(args, flags, positionals):
    """`cp2kflow slurm`：按 profile 生成提交脚本（不再需要外源 .sh 母版）。"""
    from core import slurmgen
    from core.fsutil import backup_file
    from core import slurm

    target_dir = positionals[0] if positionals else "."
    input_file = flags["input_file"] or "cp2k.inp"
    output_file = flags["output_file"] or (os.path.splitext(input_file)[0] + ".out")
    profile_name = flags["profile"] or "cpu"
    profile = slurmgen.get_profile(profile_name, job_name=flags["job_name"])

    text = slurmgen.render(profile, input_file=input_file, output_file=output_file)
    if flags["print_only"]:
        print(text, end="")
        return 0

    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, slurm.DEFAULT_SCRIPT)
    archived = backup_file(target)
    if archived:
        print(f"  -> 原有 {os.path.basename(target)} 已归档为 {os.path.basename(archived)}")
    slurmgen.write_script(target, profile, input_file=input_file, output_file=output_file)
    print(f"🎉 已生成提交脚本: {target}")
    print(f"   配方 profile = {profile_name} | 输入 = {input_file} | 输出 = {output_file}")
    print(f"   CP2K_BIN   = {slurmgen.resolve_cp2k_binary(profile)}")
    data_dir = profile.cp2k_data_dir or __import__("core.config", fromlist=["config"]).find_cp2k_data_dir()
    print(f"   data 目录   = {data_dir or '未探测到（脚本中已给出注释占位）'}")
    print(f"   提交方式   : cd {target_dir} && sbatch {slurm.DEFAULT_SCRIPT}")
    return 0


def _dispatch(args):
    """🟢 核心命令路由控制枢纽：返回进程退出码（0 成功 / 1 参数或路由错误）。

    所有工作流模块都在分支内**惰性导入**：`help` / `restart` / `convert` 因此
    在没装 ASE 的机器上也能用，缺少依赖时只影响真正需要它的命令。
    """
    if not args:
        print_help_menu()
        return 1

    cmd_arg = args[0].lower()
    positionals = _positionals(args)
    flags = _run_flags(args)
    profile = flags["profile"] or "cpu"
    # 唯一的提交控制决策：--no-submit（及其兼容别名 --dry-run）→ 只生成不提交。
    # 各工作流的 "只生成" 参数仍叫 dry_run，语义未变，故无需改签名。
    generate_only = flags["no_submit"] or flags["dry_run"]

    if cmd_arg == 'cell':
        from flows.opt import run_cell_opt_workflow
        run_cell_opt_workflow(**_overrides(args))

    elif cmd_arg == 'geo':
        from flows.opt import run_geo_opt_workflow
        run_geo_opt_workflow()

    elif cmd_arg == 'dos':
        from flows import esc
        esc.run_pdos_workflow(profile=profile)

    elif cmd_arg == 'slurm':
        return _generate_slurm_script(args, flags, positionals)

    elif cmd_arg == 'neb':
        from flows.neb.neb import run_neb_workflow
        run_neb_workflow(positionals[0] if positionals else "neb",
                         dry_run=generate_only, no_wait=flags["no_wait"],
                         skip_endpoints=flags["skip_endpoints"], profile=profile,
                         ci_neb=flags["ci_neb"], ci_steps=flags["ci_steps"],
                         recover_attempts=flags["scf_fallback"],
                         **_overrides(args))

    elif cmd_arg == 'scf':
        from core import scf_guard
        from core import slurm
        target_dir = positionals[0] if positionals else "."
        if not os.path.isdir(target_dir):
            print(f"[错误] 目录不存在: {target_dir}")
            return 1
        log_path = scf_guard.find_log(target_dir)
        if log_path is None:
            print(f"[错误] {target_dir} 里没找到日志文件（*.out / *.log）")
            return 1
        inp_path = scf_guard.find_input(target_dir, log_path)
        if inp_path is None:
            print(f"[错误] {target_dir} 里没找到输入文件（*.inp）")
            return 1
        with open(inp_path, "r", encoding="utf-8") as fh:
            current_level = scf_guard.detect_current_level(fh.readlines())
        plan = scf_guard.plan_recovery(scf_guard.read_log(log_path), current_level)
        print(f"  ➔ 日志 : {log_path}")
        print(f"  ➔ 输入 : {inp_path}（当前 SCF 级别 {current_level}）")
        print(f"  ➔ 诊断 : {plan['reason']}")
        if plan["evidence"]:
            print(f"     证据: ...{plan['evidence']}...")
        print(f"  ➔ 处置 : {plan['action_text']}")
        # --no-submit 只压住提交，不压住流程本身：照样升级 &SCF 并留档，
        # 只是最后的 ui.submit_task 只回显手动 sbatch（与 recover 的语义一致）。
        if plan["action"] != "escalate":
            return 0 if plan["action"] != "investigate" else 1
        if flags["level"] is not None:
            plan["next_level"] = flags["level"]
        applied = scf_guard.apply_level(inp_path, plan["next_level"])
        print(f"  ➔ 已升级 : 级别 {applied['level']}（{applied['label']}）| EPS_SCF={applied['eps_scf']}")
        if applied["backup"]:
            print(f"  ➔ 原输入已备份: {os.path.basename(applied['backup'])}")
        # 升级后默认直接重投；--no-submit 时只回显手动 sbatch（submit_task 内部处理）
        ui.submit_task(target_dir, dry_run=generate_only)

    elif cmd_arg == 'recover':
        from core import recovery
        from core import slurm
        target_dir = positionals[0] if positionals else "."
        if not os.path.isdir(target_dir):
            print(f"[错误] 目录不存在: {target_dir}")
            return 1
        if recovery.scf_guard.find_log(target_dir) is None and not flags["state"]:
            print(f"[错误] {target_dir} 里没找到日志文件（*.out / *.log）；"
                  "若只想按 Slurm 状态恢复，请加 --state <STATE>")
            return 1
        attempts = flags["attempts"] if flags["attempts"] is not None else 1
        result = recovery.recover_directory(target_dir, state=flags["state"],
                                            attempts_left=attempts,
                                            submit=not generate_only)
        print(f"  ➔ 分类 : {result['category']}（{result['reason']}）")
        if result.get("evidence"):
            print(f"     证据: ...{result['evidence']}...")
        print(f"  ➔ 处置 : {result['message']}")
        if result.get("advice"):
            print(f"     建议: {result['advice']}")
        if result["action"] in ("escalate_resubmit", "resubmit_same") and not result["job_id"]:
            print(f"     手动提交: cd {target_dir} && sbatch {slurm.DEFAULT_SCRIPT}")
        return 0 if result["category"] != "unknown" else 1

    elif cmd_arg == 'spec':
        from core import spec as spec_module
        if flags["template"]:
            if not positionals:
                print("用法: python cp2kflow.py spec --template <workflow>")
                return 1
            return spec_module.print_template(positionals[0])
        if not positionals:
            print("用法: python cp2kflow.py spec <规格文件.json>   |   spec --template <workflow>")
            return 1
        return spec_module.run_spec_file(positionals[0],
                                         dry_run=True if generate_only else None)

    elif cmd_arg == 'neb3':
        from flows.neb.neb3 import run_neb3_workflow
        run_neb3_workflow(positionals[0] if positionals else "-1", profile=profile)

    elif cmd_arg == 'aimd_single':
        from flows.aimd import run_aimd_single_workflow
        run_aimd_single_workflow(positionals[0] if positionals else "md",
                                 dry_run=generate_only, profile=profile,
                                 barostat_virial=flags["npt_virial"],
                                 **_overrides(args))

    elif cmd_arg == 'aimd_grad':
        from flows.aimd import run_aimd_grad_workflow
        run_aimd_grad_workflow(positionals[0] if positionals else "gradient_md",
                               submit=not generate_only, max_parallel=flags["max_parallel"],
                               dry_run=generate_only, profile=profile,
                               barostat_virial=flags["npt_virial"], **_overrides(args))

    elif cmd_arg == 'restart':
        # 统一入口：`restart [目录] [子命令]`。
        # 规则：第一个位置参数**只有恰好是已知子命令名**才当子命令，否则当目录；
        # 于是裸 `restart` / `restart ./somewhere` 走自动识别，
        # `restart md` / `restart ./somewhere md` 走显式覆盖。
        from flows import restart
        try:
            sub_command, target_dir = restart.resolve_restart_args(positionals)
        except ValueError as exc:
            print(f"[错误] {exc}")
            print_help_menu()
            return 1
        if not os.path.isdir(target_dir):
            print(f"[错误] 目录不存在: {target_dir}")
            return 1
        return restart.run_restart_command(sub_command, target_dir, profile=profile)

    elif cmd_arg == 'convert':
        from flows import convert
        if positionals and positionals[0].lower() == 'pdb':
            convert.run_pdb_to_contcar_workflow()
        elif positionals and positionals[0].lower() == 'pdb_xyz':
            convert.run_pdb_to_cell_xyz_workflow()
        else:
            print_help_menu()
            return 1

    elif cmd_arg == 'conv':
        from flows import conv
        sub_arg = positionals[0].lower() if positionals else None
        if sub_arg in ['neb_energy', 'e']:
            conv.run_neb_energy_workflow()
        elif sub_arg in ['neb_force', 'f']:
            conv.run_neb_force_workflow()
        elif sub_arg in ['neb_traj', 't']:
            conv.run_neb_traj_workflow(positionals[1] if len(positionals) > 1 else "-1")
        elif sub_arg is None:
            conv.run_convergence_workflow()
        else:
            print_help_menu()
            return 1

    elif cmd_arg in ['help', 'h', '-h', '--help']:
        print_help_menu()
        return 0

    else:
        print_help_menu()
        return 1

    return 0


def main(argv=None):
    """CLI 入口：统一兜底异常，避免把原始堆栈直接甩给用户。"""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        return _dispatch(args)
    except KeyboardInterrupt:
        print("\n[中断] 已取消当前工作流（请检查工作目录内是否有生成的半成品文件）。")
        return 130
    except Exception as exc:
        print(f"\n[错误] 工作流执行失败: {type(exc).__name__}: {exc}")
        if os.environ.get("CP2KFLOW_DEBUG") == "1":
            import traceback
            traceback.print_exc()
        else:
            print("       （设置环境变量 CP2KFLOW_DEBUG=1 可打印完整堆栈）")
        return 1


if __name__ == "__main__":
    sys.exit(main())
