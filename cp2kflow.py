import os
import sys

# 确保脚本根目录加入 Python 搜索路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from help_menu import print_help_menu
from opt import run_cell_opt_workflow, run_geo_opt_workflow
from aimd import run_aimd_single_workflow, run_aimd_grad_workflow
from neb import run_neb1_workflow, run_neb2_workflow, run_neb3_workflow
import conv
import restart
import convert
import esc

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
        run_cell_opt_workflow()
    elif cmd_arg == 'geo':
        run_geo_opt_workflow()
    elif cmd_arg == 'dos':
        esc.run_pdos_workflow()
        
    elif cmd_arg == 'neb1':
        run_neb1_workflow(base_dir_arg) 
    elif cmd_arg == 'neb2':
        run_neb2_workflow(base_dir_arg)
    elif cmd_arg == 'neb3':
        frame_arg = sys.argv[2] if len(sys.argv) > 2 else "-1"
        run_neb3_workflow(frame_arg) 
        
    elif cmd_arg == 'aimd_single':
        target_dir = sys.argv[2] if len(sys.argv) > 2 else "md"
        run_aimd_single_workflow(target_dir)
    elif cmd_arg == 'aimd_grad':
        target_dir = sys.argv[2] if len(sys.argv) > 2 else "gradient_md"
        run_aimd_grad_workflow(target_dir)
        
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