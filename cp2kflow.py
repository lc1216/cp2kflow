import os
import sys

# 确保脚本根目录加入 Python 搜索路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from help_menu import print_help_menu
from common import cli_overrides
from opt import run_cell_opt_workflow, run_geo_opt_workflow
from aimd import run_aimd_single_workflow, run_aimd_grad_workflow
from neb import run_neb_workflow, run_neb3_workflow
import conv
import restart
import convert
import esc


def _dispatch(args, overrides=None):
    """🟢 核心命令路由控制枢纽：返回进程退出码（0 成功 / 1 参数或路由错误）。"""
    overrides = overrides or {"spin": None, "charge": None, "mult": None}
    if not args:
        print_help_menu()
        return 1

    cmd_arg = args[0].lower()
    # 过滤全局开关（--spin/--no-spin/--charge N/--mult N），避免被当成目录名吞掉
    positionals = [a for a in args[1:] if not a.startswith("--")]

    if cmd_arg == 'cell':
        run_cell_opt_workflow(**overrides)
    elif cmd_arg == 'geo':
        run_geo_opt_workflow()
    elif cmd_arg == 'dos':
        esc.run_pdos_workflow()

    elif cmd_arg == 'neb':
        run_neb_workflow(positionals[0] if positionals else "neb", **overrides)
    elif cmd_arg == 'neb3':
        run_neb3_workflow(positionals[0] if positionals else "-1")

    elif cmd_arg == 'aimd_single':
        run_aimd_single_workflow(positionals[0] if positionals else "md", **overrides)
    elif cmd_arg == 'aimd_grad':
        run_aimd_grad_workflow(positionals[0] if positionals else "gradient_md", **overrides)

    elif cmd_arg == 'restart':
        if positionals:
            sub_flag = positionals[0].lower()
            if sub_flag == 'pos':
                restart.run_pos_clean_workflow()
            elif sub_flag == 'frc':
                restart.run_frc_clean_workflow()
            elif sub_flag == 'cell':
                restart.run_cell_clean_workflow()
            elif sub_flag == 'ener':
                restart.run_ener_clean_workflow()
            elif sub_flag == 'out':
                restart.run_out_clean_workflow()
            elif sub_flag == 'md':
                restart.run_md_clean_workflow()
            else:
                print_help_menu()
                return 1
        else:
            restart.run_restart_workflow()

    elif cmd_arg == 'convert':
        if positionals:
            sub_flag = positionals[0].lower()
            if sub_flag == 'pdb':
                convert.run_pdb_to_contcar_workflow()
            elif sub_flag == 'pdb_xyz':
                convert.run_pdb_to_cell_xyz_workflow()
            else:
                print_help_menu()
                return 1
        else:
            print_help_menu()
            return 1

    elif cmd_arg == 'conv':
        sub_arg = positionals[0].lower() if positionals else None
        if sub_arg in ['neb_energy', 'e']:
            conv.run_neb_energy_workflow()
        elif sub_arg in ['neb_force', 'f']:
            conv.run_neb_force_workflow()
        elif sub_arg in ['neb_traj', 't']:
            frame_arg = positionals[1] if len(positionals) > 1 else "-1"
            conv.run_neb_traj_workflow(frame_arg)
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
        return _dispatch(args, cli_overrides(args))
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
