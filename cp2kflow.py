import os
import shutil
import sys

# 确保脚本根目录加入 Python 搜索路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# setup 只用标准库，必须在 numpy/ase 之前处理，便于在裸 Python 里先创建 conda 环境
_cli_mode = sys.argv[2].lower() if len(sys.argv) > 2 else ""

if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1].lower() == "setup":
    from setup_env import run_setup_workflow
    run_setup_workflow(_cli_mode or "cpu")
    sys.exit(0)

from setup_env import load_env_file

if _cli_mode == "gpu" and len(sys.argv) > 1 and sys.argv[1].lower() == "slurm":
    load_env_file(os.path.join(os.path.expanduser("~"), ".cp2kflow", "env_gpu.sh"), override=True)
else:
    load_env_file()

from help_menu import print_help_menu
from packer import run_pack_workflow
from opt import run_cell_opt_workflow, run_geo_opt_workflow
from aimd import (run_aimd_single_workflow, run_aimd_grad_workflow, run_aimd_restart_workflow, run_aimd_merge_workflow, run_aimd_grad_opt_workflow, run_aimd_grad_aimd_workflow)
from neb import run_neb_endpoint_workflow, run_neb_interpolation_workflow, run_neb_relay_workflow
import conv
import restart
import convert
import esc
from slurm import run_slurm_workflow

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print_help_menu()
        sys.exit(1)
        
    cmd_arg = sys.argv[1].lower()
    base_dir_arg = sys.argv[2] if len(sys.argv) > 2 else ("md" if cmd_arg in ['aimd_single', 'aimd_grad'] else "neb")
    
    # =========================================================================
    # 🟢 核心命令路由控制枢纽
    # =========================================================================
    if cmd_arg == 'cell':
        cell_target = sys.argv[2] if len(sys.argv) > 2 else None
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
                    sys.exit(1)

            os.chdir(target_dir)
            try:
                run_cell_opt_workflow()
            finally:
                os.chdir(src_dir)
        else:
            run_cell_opt_workflow()
    elif cmd_arg == 'geo':
        run_geo_opt_workflow()
    elif cmd_arg == 'dos':
        esc.run_pdos_workflow()
    elif cmd_arg == 'pack':
        run_pack_workflow()
    elif cmd_arg == 'slurm':
        run_slurm_workflow(gpu=(_cli_mode == "gpu"))
        
    elif cmd_arg == 'neb_endpoint':
        run_neb_endpoint_workflow(base_dir_arg)
    elif cmd_arg == 'neb_interpolation':
        run_neb_interpolation_workflow(base_dir_arg)
    elif cmd_arg == 'neb':
        # 一键模式：阶段 1（端点建模并提交）+ 阶段 2（等待收敛、插值并提交 NEB）
        run_neb_endpoint_workflow(base_dir_arg)
        run_neb_interpolation_workflow(base_dir_arg)
    elif cmd_arg in ['neb_relay', 'neb_continue']:
        frame_arg = sys.argv[2] if len(sys.argv) > 2 else "-1"
        run_neb_relay_workflow(frame_arg)
        
    elif cmd_arg == 'aimd_single':
        target_dir = sys.argv[2] if len(sys.argv) > 2 else None
        run_aimd_single_workflow(target_dir)
    elif cmd_arg == 'aimd_grad_opt':
        target = sys.argv[2] if len(sys.argv) > 2 else "gradient_opt"
        run_aimd_grad_opt_workflow(target)
    elif cmd_arg == 'aimd_grad_aimd':
        target = sys.argv[2] if len(sys.argv) > 2 else "gradient_opt"
        run_aimd_grad_aimd_workflow(target)
    elif cmd_arg == 'aimd_grad':
        target_dir = sys.argv[2] if len(sys.argv) > 2 else "gradient_md"
        run_aimd_grad_workflow(target_dir)
    elif cmd_arg == 'aimd_restart':
        src_dir = sys.argv[2] if len(sys.argv) > 2 else "."
        run_aimd_restart_workflow(src_dir)
    elif cmd_arg == 'aimd_merge':
        old_dir = sys.argv[2] if len(sys.argv) > 2 else None
        restart_dir = sys.argv[3] if len(sys.argv) > 3 else None
        target_dir = sys.argv[4] if len(sys.argv) > 4 else None
        run_aimd_merge_workflow(old_dir, restart_dir, target_dir)
        
    elif cmd_arg == 'restart':
        if len(sys.argv) > 2:
            sub_flag = sys.argv[2].lower()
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
                sys.exit(1)
        else:
            restart.run_restart_workflow()
            
    elif cmd_arg == 'convert':
        if len(sys.argv) > 2:
            sub_flag = sys.argv[2].lower()
            if sub_flag == 'pdb':
                convert.run_pdb_to_contcar_workflow()
            elif sub_flag == 'pdb_xyz':
                convert.run_pdb_to_cell_xyz_workflow()
            else:
                print_help_menu()
                sys.exit(1)
        else:
            print_help_menu()
            sys.exit(1)
        
    elif cmd_arg == 'conv':
        sub_arg = sys.argv[2].lower() if len(sys.argv) > 2 else None
        if sub_arg in ['neb_energy', 'e']:
            conv.run_neb_energy_workflow()
        elif sub_arg in ['neb_force', 'f']:
            conv.run_neb_force_workflow()
        elif sub_arg in ['neb_traj', 't']:
            frame_arg = sys.argv[3] if len(sys.argv) > 3 else "-1"
            conv.run_neb_traj_workflow(frame_arg)
        elif sub_arg is None:
            conv.run_convergence_workflow()
        else:
            print_help_menu()
            sys.exit(1)
    elif cmd_arg in ['help', 'h', '-h', '--help']:
        print_help_menu()
    else:
        print_help_menu()
        sys.exit(1)