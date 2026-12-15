#!/usr/bin/env python3
"""cp2kflow 命令行入口。

所有命令的导入与执行都放在 main() 内，避免 import 本模块时修改
sys.path/环境变量，也便于测试入口函数。
"""

import os
import shutil
import sys

# 确保脚本根目录加入 Python 搜索路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _aimd_single_args(argv):
    raw = argv[1:]
    flags = {a.lower() for a in raw if a.startswith("--")}
    positionals = [a for a in raw if not a.startswith("--")]
    return (positionals[0] if positionals else None), ("--force" in flags), ("--no-submit" not in flags)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        from help_menu import print_help_menu
        print_help_menu()
        return 1

    cmd = argv[0].lower()

    if cmd in ("version", "--version"):
        from config import VERSION
        print(f"cp2kflow v.{VERSION}")
        return 0

    # setup 只用标准库，必须在 numpy/ase 之前处理，便于在裸 Python 里先创建环境。
    if cmd == "setup":
        from setup_env import run_setup_workflow
        run_setup_workflow(argv[1].lower() if len(argv) > 1 else "cpu")
        return 0

    if cmd in ("help", "h", "-h", "--help"):
        from help_menu import print_help_menu
        print_help_menu()
        return 0

    # gpu 是 slurm 的 profile 参数；其他命令沿用默认 CPU profile。
    gpu_slurm = cmd == "slurm" and len(argv) > 1 and argv[1].lower() == "gpu"
    from setup_env import load_env_file
    if gpu_slurm:
        from config import env_file
        load_env_file(
            env_file(gpu=True),
            override=True,
        )
        os.environ["CP2KFLOW_ENV_FILE"] = env_file(gpu=True)
    else:
        load_env_file()

    # 命令模块在环境加载后导入，避免导入阶段读取到旧的 CP2K_DATA_DIR。
    from help_menu import print_help_menu
    from packer import run_pack_workflow
    from opt import run_cell_opt_workflow, run_geo_opt_workflow
    from aimd import (
        run_aimd_single_workflow,
        run_aimd_grad_workflow,
        run_aimd_restart_workflow,
        run_aimd_merge_workflow,
        run_aimd_grad_opt_workflow,
        run_aimd_grad_aimd_workflow,
    )
    from neb import (
        run_neb_endpoint_workflow,
        run_neb_interpolation_workflow,
        run_neb_relay_workflow,
    )
    import conv
    import restart
    import convert
    import esc
    from slurm import run_slurm_workflow

    base_dir_arg = argv[1] if len(argv) > 1 else (
        "md" if cmd in ("aimd_single", "aimd_grad") else "neb"
    )

    if cmd == "cell":
        cell_target = argv[1] if len(argv) > 1 else None
        if cell_target:
            src_dir = os.getcwd()
            target_dir = os.path.abspath(cell_target)
            os.makedirs(target_dir, exist_ok=True)

            dst_poscar = os.path.join(target_dir, "POSCAR")
            if not os.path.exists(dst_poscar):
                copied = False
                for name in ("CONTCAR", "POSCAR"):
                    src = os.path.join(src_dir, name)
                    if os.path.isfile(src):
                        shutil.copy2(src, dst_poscar)
                        print(f"  ➔ [结构复制]: {src} -> {dst_poscar}")
                        copied = True
                        break
                if not copied:
                    print("[错误] 当前目录没有 CONTCAR 或 POSCAR，无法创建 cell 任务目录。")
                    return 1

            os.chdir(target_dir)
            try:
                run_cell_opt_workflow()
            finally:
                os.chdir(src_dir)
        else:
            run_cell_opt_workflow()
    elif cmd == "geo":
        run_geo_opt_workflow()
    elif cmd == "dos":
        esc.run_pdos_workflow()
    elif cmd == "pack":
        run_pack_workflow()
    elif cmd == "slurm":
        run_slurm_workflow(gpu=gpu_slurm)
    elif cmd == "neb_endpoint":
        run_neb_endpoint_workflow(base_dir_arg)
    elif cmd == "neb_interpolation":
        run_neb_interpolation_workflow(base_dir_arg)
    elif cmd == "neb":
        run_neb_endpoint_workflow(base_dir_arg)
        run_neb_interpolation_workflow(base_dir_arg)
    elif cmd in ("neb_relay", "neb_continue"):
        run_neb_relay_workflow(argv[1] if len(argv) > 1 else "-1")
    elif cmd == "aimd_single":
        target_dir, force, auto_submit = _aimd_single_args(argv)
        run_aimd_single_workflow(target_dir, force=force, auto_submit=auto_submit)
    elif cmd == "aimd_grad_opt":
        run_aimd_grad_opt_workflow(argv[1] if len(argv) > 1 else "gradient_opt")
    elif cmd == "aimd_grad_aimd":
        run_aimd_grad_aimd_workflow(argv[1] if len(argv) > 1 else "gradient_opt")
    elif cmd == "aimd_grad":
        print(
            "  ⚠️  aimd_grad 是旧版批量 AIMD 命令；推荐使用 "
            "aimd_grad_opt + aimd_grad_aimd。"
        )
        run_aimd_grad_workflow(argv[1] if len(argv) > 1 else "gradient_md")
    elif cmd == "aimd_restart":
        run_aimd_restart_workflow(argv[1] if len(argv) > 1 else ".")
    elif cmd == "aimd_merge":
        old_dir = argv[1] if len(argv) > 1 else None
        restart_dir = argv[2] if len(argv) > 2 else None
        target_dir = argv[3] if len(argv) > 3 else None
        run_aimd_merge_workflow(old_dir, restart_dir, target_dir)
    elif cmd == "restart":
        if len(argv) > 1:
            sub_flag = argv[1].lower()
            if sub_flag == "pos":
                restart.run_pos_clean_workflow()
            elif sub_flag == "frc":
                restart.run_frc_clean_workflow()
            elif sub_flag == "cell":
                restart.run_cell_clean_workflow()
            elif sub_flag == "ener":
                restart.run_ener_clean_workflow()
            elif sub_flag == "out":
                restart.run_out_clean_workflow()
            elif sub_flag == "md":
                restart.run_md_clean_workflow()
            else:
                print_help_menu()
                return 1
        else:
            restart.run_restart_workflow()
    elif cmd == "convert":
        if len(argv) > 1:
            sub_flag = argv[1].lower()
            if sub_flag == "pdb":
                convert.run_pdb_to_contcar_workflow()
            elif sub_flag == "pdb_xyz":
                convert.run_pdb_to_cell_xyz_workflow()
            else:
                print_help_menu()
                return 1
        else:
            print_help_menu()
            return 1
    elif cmd == "conv":
        sub_arg = argv[1].lower() if len(argv) > 1 else None
        if sub_arg in ("neb_energy", "e"):
            conv.run_neb_energy_workflow()
        elif sub_arg in ("neb_force", "f"):
            conv.run_neb_force_workflow()
        elif sub_arg in ("neb_traj", "t"):
            conv.run_neb_traj_workflow(argv[2] if len(argv) > 2 else "-1")
        elif sub_arg is None:
            conv.run_convergence_workflow()
        else:
            print_help_menu()
            return 1
    else:
        print_help_menu()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
