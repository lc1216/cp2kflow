"""🟢 CP2KFLOW 命令行入口：命令行只剩**一个**开关。

    python cp2kflow.py <命令> [目录] [--no-submit]

其余控制（提交脚本配方 profile / 每波并行上限 / CI-NEB / NPT 定向 VIRIAL /
恢复次数 / 升级级别 / Slurm 状态 / 自旋·电荷·多重度 / CP2K data 目录 / Multiwfn /
自定义 MAG-U 表 / 自定义 profile …）一律**在执行过程中提问**：
每次都打印可接受的取值并给出默认值，回车即默认，因此"一路回车"与旧版默认行为一致。

用户可见的 8 个环境变量已**取消**（`CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` /
`CP2KFLOW_MULTIWFN` / `CP2KFLOW_WALLTIME` / `CP2KFLOW_TM_TABLE` /
`CP2KFLOW_SLURM_PROFILES` / `CP2KFLOW_DEBUG` / `CP2KFLOW_LEGACY_POSCAR` /
`CP2KFLOW_CP2K_BIN`）：
设了就在命令开始时逐个**大声点名并忽略**，代替它们的是下面的按需提问。
脚本/CI 请走 `spec` 的 options（含同名运行时选项），那是唯一的非交互通道。

哪些提问"按需才问"（回车 = 保持现状）：
- **CP2K data 目录**：只在自动探测失败、且这条命令真的会用到它时才问——即自己解析基组/势文件的
  `cell`/`dos`，或会生成提交脚本、脚本里要 `export CP2K_DATA_DIR` 的 `neb`/`neb3`/`aimd_*`/
  `restart` 接力分支；回车 = 跳过（脚本里仍写路径占位）；
- **Multiwfn**：只在默认 `Multiwfn` 不在 PATH 上、且这条命令真的会调 Multiwfn 时才问；
- **自定义 MAG/U 表（JSON）**：只在真的会消费这张表的 `cell` 里问（`geo`/`dos` 都从母版继承）；
- **自定义 profile（JSON）/ 自定义 CP2K 可执行文件路径**：会生成提交脚本的命令里先问 y/N
  （默认 N），答 y 才问路径；
- **墙钟**：沿用 `neb`/`aimd_*` 里既有的提问，回车 = 默认值。
未处理异常现在**总是**打印完整堆栈（`CP2KFLOW_DEBUG` 已彻底取消）。

结构：命令的**全部事实**（名字/别名、菜单那一行、调用的点分路径、会问哪些问题、
spec 的 workflow 与提问顺序、能不能提交）都声明在 `core/registry.py` 一张表里；
本文件只做"查表 → 分派"，`cli/clihelp.py` 只做"查表 → 渲染"，`cli/spec.py` 只做"查表 → 派生"。
加一条命令 = 注册表加一行 + 新写一个工作流模块，本文件一行都不用改。
本文件因此只剩两块：**入口**（`main`：先扫出 `--no-submit` 下推给 `ui`，再交给路由）
与**路由**（`_dispatch` 查表 → 具名处理器 / 通用分派）；其余几块各自成模块、全部收在
`cli/` 包里，都不依赖 ASE：`cli/cli_args.py` 管开关表面与已取消的环境变量、
`cli/wizard.py` 管按需提问、`cli/handlers.py` 管需要专门编排的具名处理器、
`cli/spec.py` 管非交互规格的解析与执行（依赖方向仍是向下的：`cli/` → `flows/` /
`ui` / `slurmgen` / `core`；`core/` 保持"不 import flows/"与"不 import cli"不变）。
`ui.py` / `slurmgen.py` 是 `flows/` 也要 import 的共享层，故**留在仓库根**，不进 `cli/`。
"""

import importlib
import os
import sys

# 确保脚本根目录加入 Python 搜索路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cli.clihelp import print_help_menu
from core import registry
import ui
from cli import wizard

# -------------------------------------------------------------------------
# 🔁 向后兼容再导出：测试与外部脚本仍可写 `cp2kflow.<名字>`。补丁生效位置由调用点决定：
# `_ASKERS` / `_HANDLERS` / 开关校验由本文件**就地查**（补 `cp2kflow.*` 生效）；
# `_prepare_command` 走 `cli.wizard.` 模块对象（补 `cli.wizard._prepare_command` 才生效）。
# -------------------------------------------------------------------------
from cli.cli_args import (                                             # noqa: F401
    ALLOWED_FLAGS, REMOVED_FLAGS,
    _announce_cancelled_env_vars, _kept_flags, _positionals, _reject_removed_flags,
)
from cli.handlers import (                                             # noqa: F401
    _HANDLERS, _cmd_conv, _cmd_convert, _cmd_help, _cmd_recover, _cmd_restart,
    _cmd_scf, _cmd_slurm, _cmd_spec, _generate_slurm_script,
)
from cli.wizard import (                                               # noqa: F401
    DATA_DIR_COMMANDS, MULTIWFN_COMMANDS, SUBMIT_SCRIPT_COMMANDS, TM_TABLE_COMMANDS,
    _ASKERS, _ask_cp2k_bin, _ask_data_dir, _ask_multiwfn, _ask_profile,
    _ask_slurm_profiles, _ask_tm_table, _ask_workflow_name, _looks_like_binary_path,
    _multiwfn_found, _prepare_command, _restart_generates_script,
)


# =========================================================================
# 🟢 分派：查注册表 → 通用工作流 / 具名处理器
# =========================================================================
def resolve_command(name):
    """按名字或别名取回注册表条目（大小写不敏感）；未注册返回 None。"""
    return registry.lookup(name)


def _resolve_target(target):
    """把表里的 `(模块点分路径, 函数名)` 解析成可调用对象（**惰性导入**）。

    通用分派因此不必为每条命令写 `from ... import ...`：
    缺少依赖（如没装 ASE）也只影响真正需要它的那条命令。
    """
    module_name, func_name = target
    module = importlib.import_module(module_name)
    return getattr(module, func_name)


def _run_registered_workflow(entry, positionals, generate_only):
    """通用分派：按表里的声明问问题、组装参数、调用工作流。

    提问顺序 = 注册表 `prompts` 的顺序；答案以关键字参数下发；
    `--no-submit` 由 `passes_dry_run` / `passes_submit_flag` 决定怎么下推；
    第一个位置参数（目录/帧号）由 `positional_default` 决定要不要传、默认传什么。
    """
    wizard._prepare_command(entry.name)
    kwargs = {}
    for key in entry.prompts:
        asker = _ASKERS.get(key)
        if asker is None:
            raise KeyError(
                f"命令 {entry.name} 声明的提问 {key!r} 没有实现"
                f"（core/registry.py ↔ cp2kflow._ASKERS 不一致）")
        kwarg, value = asker(kwargs)
        kwargs[kwarg] = value
    if entry.passes_dry_run:
        kwargs["dry_run"] = generate_only
    if entry.passes_submit_flag:
        kwargs["submit"] = not generate_only
    target = entry.dispatch_target()
    if not target:
        raise RuntimeError(f"命令 {entry.name} 既没有声明 handler 也没有可用的 target"
                           f"（core/registry.py）")
    args = ()
    if entry.positional_default is not None:
        args = (positionals[0] if positionals else entry.positional_default,)
    _resolve_target(target)(*args, **kwargs)
    return 0


def _run_entry(entry, positionals, generate_only, template):
    """按条目声明分派：有 `handler` 走具名处理器，否则走通用分派。"""
    if entry.handler:
        return _HANDLERS[entry.handler](entry, positionals, generate_only, template)
    return _run_registered_workflow(entry, positionals, generate_only)


def _dispatch(args):
    """🟢 核心命令路由控制枢纽：返回进程退出码（0 成功 / 1 参数或路由错误）。

    路由是**纯查表**：命令名/别名、要调哪个模块、要问什么，全部来自
    `core/registry.py`。本函数只负责参数校验与两条分派路径的取舍。
    所有工作流模块都在分派时**惰性导入**：`help` / `restart` / `convert` 因此
    在没装 ASE 的机器上也能用，缺少依赖时只影响真正需要它的命令。
    """
    if not args:
        print_help_menu()
        return 1

    # 已取消/未知开关先于一切解析：绝不让它的取值被当成目录名
    problem = _reject_removed_flags(args)
    if problem is not None:
        print(problem)
        return 1

    cmd_arg = args[0].lower()
    positionals = _positionals(args)
    no_submit, template = _kept_flags(args)
    # 已取消的环境变量：放在开关校验之后（错误信息要保持"唯一输出"），
    # 但在任何业务逻辑之前——设了就一条一行点名，绝不静默忽略。
    _announce_cancelled_env_vars()
    entry = resolve_command(cmd_arg)
    # `--template` 只是 spec 的区分符：哪条命令接受它由注册表声明。
    # 放在未知命令判断之前，错误信息与旧版逐字节一致（取值绝不被当成目录名）。
    if template and (entry is None or not entry.accepts_template):
        print("[错误] --template 只对 spec 有效：python cp2kflow.py spec --template [workflow]")
        return 1
    if entry is None:
        print_help_menu()
        return 1
    # 唯一的提交控制决策：--no-submit → 只生成不提交。
    # 各工作流的 "只生成" 参数仍叫 dry_run，语义未变，故无需改签名。
    return _run_entry(entry, positionals, no_submit, template)


def main(argv=None):
    """CLI 入口：统一兜底异常，避免把原始堆栈混进正常输出。

    未处理异常**总是**打印完整堆栈（`CP2KFLOW_DEBUG` 已彻底取消：一个隐藏的环境变量
    比直接显示栈更糟——栈走 stderr，正常输出仍留在 stdout）。
    """
    args = list(sys.argv[1:] if argv is None else argv)
    # 全局提交开关：--no-submit 也必须在启动处下推给 ui —— daemonize 同样吃这个开关，
    # 否则演练模式下依旧会起后台守护（只挡 sbatch 是不够的）。
    if any(a.lower().startswith("--no-submit") for a in args):
        ui.set_submit_enabled(False)
    try:
        return _dispatch(args)
    except KeyboardInterrupt:
        print("\n[中断] 已取消当前工作流（请检查工作目录内是否有生成的半成品文件）。")
        return 130
    except Exception as exc:
        import traceback
        print(f"\n[错误] 工作流执行失败: {type(exc).__name__}: {exc}")
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
