"""🧭 具名处理器：需要专门编排的命令（注册表里 `handler=` 指向它们）。

只有"位置参数规则 / 子命令 / 就地诊断升级 / 生成脚本 / 打印菜单"这类命令才需要
一个处理器；普通计算类型走 `cp2kflow._run_registered_workflow` 的通用分派，
加一条命令不必在这里加任何东西（注册表里 `handler` 留空即可）。

为什么单独成模块
----------------
每个处理器都是一段完整的"小工作流"（解析位置参数 → 诊断/改写 → 提交/打印）。
它们留在入口文件里会把"命令是怎么被派出去的"淹没在细节里。

依赖同包的 `clihelp` / `wizard`（提问）、顶层共享模块 `ui`，以及 `slurmgen` / `spec` /
`flows.*`——后者全部是**函数内惰性 import**，所以没装 ASE 的机器上 `slurm` / `scf` /
`recover` / `spec` / `restart` / `convert` / `conv` / `help` 全都照样能用。

落在 `cli/` 包内：本模块**必须**引用 `flows.*`（那就是它的工作），而 `core/` 的硬约束是
"不 import flows/"（见 docs/architecture.md）——所以它不能放进 `core/`。同包导入用绝对形式
（`from cli import wizard`），调用点一律走**模块对象**（`wizard._prepare_command(...)`）：
`mock.patch.object(wizard, "_prepare_command")` 才打得中——按值绑进来的函数会让补丁
变成静默空操作。
"""

import os

import ui
from cli import wizard
from cli.clihelp import print_help_menu
from core import config


# =========================================================================
# 🖥 slurm：提交脚本生成器（细项也改为提问）
# =========================================================================
#: 生成命令写下的 job.json → 它产出的输入文件名；**顺序即探测优先级**。
_DETECTABLE_JOBS = (
    ("cell_opt.job.json", "cell_opt.inp"),
    ("geo_opt.job.json", "geo_opt.inp"),
    ("aimd.job.json", "aimd.inp"),
)


def _detect_input_file(target_dir):
    """判定 `slurm` 的 INPUT_FILE 默认值，返回 `(文件名, 来源说明)`。

    优先级（先命中先返回）：
      1. ``cell_opt.job.json`` 在 **且** ``cell_opt.inp`` 在 → ``cell_opt.inp``
      2. ``geo_opt.job.json``  在 **且** ``geo_opt.inp``  在 → ``geo_opt.inp``
      3. ``aimd.job.json``     在 **且** ``aimd.inp``     在 → ``aimd.inp``
      4. 目录里有 ``cp2k.inp`` → ``cp2k.inp``
      5. 目录里恰好一个 ``*.inp`` → 那个文件
      6. 兜底 → ``cp2k.inp``（目录不存在 / 没有 .inp / 有多个互不相关的 .inp）

    为什么 job.json 优先：它是生成命令亲手写下的"这份输入属于哪个工作流"的凭证，
    比文件名本身更可信；但只有当对应的 .inp 真的存在时才采信，避免一份过期
    job.json 把默认值指到一个并不存在的名字上。
    """
    if not os.path.isdir(target_dir):
        return "cp2k.inp", "默认"
    for job_name, inp_name in _DETECTABLE_JOBS:
        if os.path.isfile(os.path.join(target_dir, job_name)) \
                and os.path.isfile(os.path.join(target_dir, inp_name)):
            return inp_name, f"自动探测：由 {job_name} 判定"
    if os.path.isfile(os.path.join(target_dir, "cp2k.inp")):
        return "cp2k.inp", "自动探测：目录里有 cp2k.inp"
    inps = sorted(name for name in os.listdir(target_dir)
                  if name.lower().endswith(".inp")
                  and os.path.isfile(os.path.join(target_dir, name)))
    if len(inps) == 1:
        return inps[0], "目录里唯一的 .inp"
    return "cp2k.inp", "默认"


def _report_input_presence(target_dir, input_file):
    """生成脚本前把"输入文件到底在不在"当场说清楚（不提问、不阻断）。

    这是队列里 `if [ ! -f "$INPUT_FILE" ] ... exit 1` 的**生成阶段前移**：
    缺输入在本地就能看见，不必浪费一次排队往返。
    """
    input_path = os.path.join(target_dir, input_file)
    if os.path.isfile(input_path):
        print(f"  ✓ 输入文件已就位: {input_path}")
        return
    print(f"  ⚠️  [警告] 目标目录里没有 {input_file} —— 该脚本一旦提交会在队列里立刻 exit 1。")
    print("      如果输入还没生成：先运行对应的生成命令（例如 `python cp2kflow.py cell`）；")
    print("      如果名字不对：这里填的就是脚本里的 INPUT_FILE，可重新运行本命令修正。")


def _generate_slurm_script(positionals):
    """`cp2kflow slurm [目录]`：按提问收集的细项生成提交脚本（不再需要外源 .sh 母版）。"""
    import slurmgen
    from core.fsutil import backup_file

    target_dir = positionals[0] if positionals else "."
    # 自动读取的本地 profile 文件在这里点名（没有文件时零输出）：必须在提问/生成之前，
    # 这样"配方列表里为什么多了个 gpu_h200"当场就有答案。
    slurmgen.announce_profile_sources(target_dir)
    wizard._prepare_command("slurm")
    profile_name = wizard._ask_profile(target_dir)
    input_default, input_source = _detect_input_file(target_dir)
    input_file = ui.ask(f"  -> 输入文件名 INPUT_FILE  [{input_source}]",
                        default=input_default).strip() or input_default
    output_default = os.path.splitext(input_file)[0] + ".out"
    output_file = ui.ask("  -> 输出文件名 OUTPUT_FILE", default=output_default).strip() \
        or output_default
    profile = slurmgen.get_profile(profile_name, target_dir=target_dir)
    job_name = ui.ask("  -> 作业名（#SBATCH -J）", default=profile.job_name).strip() \
        or profile.job_name
    profile = slurmgen.get_profile(profile_name, target_dir=target_dir, job_name=job_name)
    print_only = ui.ask_yes_no("  -> 是否只打印脚本内容、不落盘", default=False)

    # 输入文件是否存在，在**生成阶段**就当场说清楚：缺输入不该等到队列里才 exit 1。
    _report_input_presence(target_dir, input_file)

    text = slurmgen.render(profile, input_file=input_file, output_file=output_file)
    if print_only:
        print(text, end="")
        return 0

    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, slurmgen.DEFAULT_SCRIPT)
    archived = backup_file(target)
    if archived:
        print(f"  -> 原有 {os.path.basename(target)} 已归档为 {os.path.basename(archived)}")
    slurmgen.write_script(target, profile, input_file=input_file, output_file=output_file)
    print(f"🎉 已生成提交脚本: {target}")
    print(f"   配方 profile = {profile_name} | 输入 = {input_file} | 输出 = {output_file}"
          f" | 作业名 = {job_name}")
    print(slurmgen.describe_resources(profile))
    print(f"   CP2K_BIN   = {slurmgen.resolve_cp2k_binary(profile)}")
    data_dir = profile.cp2k_data_dir or config.find_cp2k_data_dir()
    print(f"   data 目录   = {data_dir or '未探测到（脚本中已给出注释占位）'}")
    print(f"   提交方式   : cd {target_dir} && sbatch {slurmgen.DEFAULT_SCRIPT}")
    return 0


# =========================================================================
# 🧭 具名处理器：需要专门编排的命令（注册表里 `handler=` 指向它们）
# =========================================================================
# 只有"位置参数规则 / 子命令 / 就地诊断升级 / 生成脚本 / 打印菜单"这类命令才需要
# 一个处理器；普通计算类型走下面的通用分派，加一条命令不必在这里加任何东西。
def _cmd_slurm(entry, positionals, generate_only, template):
    """`slurm [目录]`：按提问收集的细项生成提交脚本。"""
    return _generate_slurm_script(positionals)


def _cmd_scf(entry, positionals, generate_only, template):
    """`scf [目录]`：诊断 → 升级 &SCF → （默认）重投。"""
    from flows import scf_guard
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
    # 需要在提问时同时打印可接受取值；回车 = 按阶梯自动推导（旧默认行为）
    level = wizard._ask_scf_level()
    if level is not None:
        plan["next_level"] = level
    applied = scf_guard.apply_level(inp_path, plan["next_level"])
    print(f"  ➔ 已升级 : 级别 {applied['level']}（{applied['label']}）| EPS_SCF={applied['eps_scf']}")
    if applied["backup"]:
        print(f"  ➔ 原输入已备份: {os.path.basename(applied['backup'])}")
    # 升级后默认直接重投；--no-submit 时只回显手动 sbatch（submit_task 内部处理）
    ui.submit_task(target_dir, dry_run=generate_only)
    return 0


def _cmd_recover(entry, positionals, generate_only, template):
    """`recover [目录]`：失败分类 → 自动恢复（只有 SCF 才改输入）。"""
    from flows import recovery
    import slurmgen
    target_dir = positionals[0] if positionals else "."
    if not os.path.isdir(target_dir):
        print(f"[错误] 目录不存在: {target_dir}")
        return 1
    attempts, state = wizard._ask_recover_options()
    if recovery.scf_guard.find_log(target_dir) is None and not state:
        print(f"[错误] {target_dir} 里没找到日志文件（*.out / *.log）。")
        print("       若只想按 Slurm 状态恢复，请在提问处回答 y 并给出状态码"
              "（如 OUT_OF_MEMORY / TIMEOUT / NODE_FAIL）。")
        return 1
    result = recovery.recover_directory(target_dir, state=state,
                                        attempts_left=attempts,
                                        submit=not generate_only)
    print(f"  ➔ 分类 : {result['category']}（{result['reason']}）")
    if result.get("evidence"):
        print(f"     证据: ...{result['evidence']}...")
    print(f"  ➔ 处置 : {result['message']}")
    if result.get("advice"):
        print(f"     建议: {result['advice']}")
    if result["action"] in ("escalate_resubmit", "resubmit_same") and not result["job_id"]:
        print(f"     手动提交: cd {target_dir} && sbatch {slurmgen.DEFAULT_SCRIPT}")
    return 0 if result["category"] != "unknown" else 1


def _cmd_spec(entry, positionals, generate_only, template):
    """`spec <规格.json>` / `spec --template [workflow]`：非交互通道。"""
    from cli import spec as spec_module
    if template:
        workflow = positionals[0] if positionals else wizard._ask_workflow_name()
        return spec_module.print_template(workflow)
    if not positionals:
        print("用法: python cp2kflow.py spec <规格文件.json>")
        print("      python cp2kflow.py spec --template [workflow]"
              "（不给 workflow 会列出可选项并询问）")
        return 1
    return spec_module.run_spec_file(positionals[0],
                                     dry_run=True if generate_only else None)


def _cmd_restart(entry, positionals, generate_only, template):
    """`restart [目录] [子命令]`：统一入口。"""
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
    # 只有真的会生成/改写接力脚本时才问配方与自定义 profile（纯清洗、没断点都不问）
    generates_script = wizard._restart_generates_script(sub_command, target_dir)
    wizard._prepare_command(entry.name, generates_script=generates_script)
    profile = wizard._ask_profile(target_dir) if generates_script else "cpu"
    return restart.run_restart_command(sub_command, target_dir, profile=profile)


def _cmd_convert(entry, positionals, generate_only, template):
    """`convert pdb|pdb_xyz`：PDB 轨迹逆向提取。"""
    from flows import convert
    if positionals and positionals[0].lower() == 'pdb':
        convert.run_pdb_to_contcar_workflow()
    elif positionals and positionals[0].lower() == 'pdb_xyz':
        convert.run_pdb_to_cell_xyz_workflow()
    else:
        print_help_menu()
        return 1
    return 0


def _cmd_conv(entry, positionals, generate_only, template):
    """`conv [neb_energy|neb_force|neb_traj] [步数/帧号]`：收敛与能带监控。"""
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
    return 0


def _cmd_help(entry, positionals, generate_only, template):
    """`help` 及其别名：打印执行向导。"""
    print_help_menu()
    return 0


#: 注册表 `handler` 字段 → 具名处理器实现。
#: 表里声明了却没有实现的处理器会在分派时立刻报错（防漂移测试也守着这条）。
_HANDLERS = {
    "slurm": _cmd_slurm,
    "scf": _cmd_scf,
    "recover": _cmd_recover,
    "spec": _cmd_spec,
    "restart": _cmd_restart,
    "convert": _cmd_convert,
    "conv": _cmd_conv,
    "help": _cmd_help,
}
