import os
import sys

# 确保脚本根目录加入 Python 搜索路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from help_menu import print_help_menu


def _overrides(args):
    """惰性解析 --spin/--no-spin/--charge/--mult（只有真正用到的工作流才 import common）。"""
    from common import cli_overrides
    return cli_overrides(args)


#: 需要跟一个数值的开关，避免其数值被当成位置参数（目录名/帧号）
VALUE_FLAGS = {"--charge", "--mult", "--max-parallel", "--poll"}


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
    """解析提交/编排类开关（与物理量开关分开，这些不需要 ASE）。"""
    flags = {"dry_run": False, "no_wait": False, "skip_endpoints": False,
             "submit": False, "max_parallel": 0}
    i = 1
    while i < len(args):
        token = args[i]
        if token == "--dry-run":
            flags["dry_run"] = True
        elif token == "--no-wait":
            flags["no_wait"] = True
        elif token == "--skip-endpoints":
            flags["skip_endpoints"] = True
        elif token == "--submit":
            flags["submit"] = True
        elif token == "--max-parallel" or token.startswith("--max-parallel="):
            raw = args[i + 1] if token == "--max-parallel" and i + 1 < len(args) else token.split("=", 1)[-1]
            try:
                flags["max_parallel"] = int(raw)
            except (TypeError, ValueError):
                raise ValueError(f"--max-parallel 需要一个整数，收到 {raw!r}")
            if token == "--max-parallel":
                i += 1
        i += 1
    return flags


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

    if cmd_arg == 'cell':
        from opt import run_cell_opt_workflow
        run_cell_opt_workflow(**_overrides(args))

    elif cmd_arg == 'geo':
        from opt import run_geo_opt_workflow
        run_geo_opt_workflow()

    elif cmd_arg == 'dos':
        import esc
        esc.run_pdos_workflow()

    elif cmd_arg == 'neb':
        from neb import run_neb_workflow
        run_neb_workflow(positionals[0] if positionals else "neb",
                         dry_run=flags["dry_run"], no_wait=flags["no_wait"],
                         skip_endpoints=flags["skip_endpoints"], **_overrides(args))

    elif cmd_arg == 'neb3':
        from neb import run_neb3_workflow
        run_neb3_workflow(positionals[0] if positionals else "-1")

    elif cmd_arg == 'aimd_single':
        from aimd import run_aimd_single_workflow
        run_aimd_single_workflow(positionals[0] if positionals else "md",
                                 dry_run=flags["dry_run"], **_overrides(args))

    elif cmd_arg == 'aimd_grad':
        from aimd import run_aimd_grad_workflow
        run_aimd_grad_workflow(positionals[0] if positionals else "gradient_md",
                               submit=flags["submit"], max_parallel=flags["max_parallel"],
                               dry_run=flags["dry_run"], **_overrides(args))

    elif cmd_arg == 'restart':
        import restart
        if positionals:
            sub_flag = positionals[0].lower()
            handlers = {
                'pos': restart.run_pos_clean_workflow,
                'frc': restart.run_frc_clean_workflow,
                'cell': restart.run_cell_clean_workflow,
                'ener': restart.run_ener_clean_workflow,
                'out': restart.run_out_clean_workflow,
                'md': restart.run_md_clean_workflow,
            }
            if sub_flag not in handlers:
                print_help_menu()
                return 1
            handlers[sub_flag]()
        else:
            restart.run_restart_workflow()

    elif cmd_arg == 'convert':
        import convert
        if positionals and positionals[0].lower() == 'pdb':
            convert.run_pdb_to_contcar_workflow()
        elif positionals and positionals[0].lower() == 'pdb_xyz':
            convert.run_pdb_to_cell_xyz_workflow()
        else:
            print_help_menu()
            return 1

    elif cmd_arg == 'conv':
        import conv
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
