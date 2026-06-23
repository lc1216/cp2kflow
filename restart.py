import os
import sys
import glob
import shutil
import re
from datetime import datetime

def run_restart_workflow():
    print("\n======================================================================================\n 🔄 CP2K 通用前缀重启引擎 (restart): 正在动态衍生自适应控制流...\n======================================================================================")
    
    # 1. 自动化检索当前工作区内的 Slurm 算力提交母版脚本
    slurm_script_src = "cp2k_slurm.sh"
    if not os.path.exists(slurm_script_src):
        # 如果找不到默认的 cp2k_slurm.sh，则扫描除 cp2k_restart.sh 以外的其他 .sh 脚本作为母版
        sh_files = [f for f in glob.glob("*.sh") if f != "cp2k_restart.sh"]
        if sh_files:
            slurm_script_src = sh_files[0]
        else:
            print("❌ [错误] 当前目录下未检测到任何 Slurm 母版提交脚本 (*.sh)！")
            sys.exit(1)

    # 刚性锁死衍生出的独立重启脚本名称
    slurm_script_target = "cp2k_restart.sh"
            
    # 2. 刚性搜寻最新的有效断点重启文件 (*.restart)
    restart_files = [f for f in glob.glob("*.restart") if ".bak" not in f.lower()]
    if not restart_files:
        print("❌ [错误] 未发掘到任何有效的 CP2K 断点重启文件 (*.restart)！")
        print("   请确认上一次计算是否已经成功运行并输出了至少一帧 Checkpoint。")
        sys.exit(1)
        
    # 按照文件最后修改时间降序排列，确保精准截取绝对最新的那一帧断点文件名
    latest_restart = sorted(restart_files, key=os.path.getmtime, reverse=True)[0]
    
    print(f" -> 检测到最新激活的断点文件   : {latest_restart}")
    print(f" -> 探测到 Slurm 母版脚本模板  : {slurm_script_src}")
    print(f" -> 目标将衍生并修改的重启脚本 : {slurm_script_target}")
    
    # 3. 读取母版脚本内容，并动态解析出原有的 OUTPUT_FILE 命名规则
    with open(slurm_script_src, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
        
    current_out = None
    for line in lines:
        match_out = re.match(r'^\s*OUTPUT_FILE\s*=\s*["\']?([^"\']+)["\']?', line)
        if match_out:
            current_out = match_out.group(1)
            
    if not current_out:
        base_prefix = latest_restart.split('-')[0] if '-' in latest_restart else os.path.splitext(latest_restart)[0]
        current_out = f"{base_prefix}.out"

    if "_restart.out" in current_out.lower():
        target_log = current_out
    else:
        base_log_name = os.path.splitext(current_out)[0]
        target_log = f"{base_log_name}_restart.out"
        
    # 4. 安全防护：原始的主日志原封不动。仅当存在历史 target_log 时进行时间戳备份
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if os.path.exists(target_log):
        log_bak = f"{target_log}.bak_{timestamp}"
        shutil.move(target_log, log_bak)
        print(f" -> 检测到既往重启日志，已自动隔离归档 : {log_bak}")
    else:
        print(f" -> 原始主日志 {current_out} 保持原样，未做任何改动")
        
    # 5. 核心语法解析：同时动态覆写新脚本中的 INPUT_FILE 和 OUTPUT_FILE 变量
    new_lines = []
    for line in lines:
        if re.match(r'^\s*INPUT_FILE\s*=', line):
            leading_spaces = len(line) - len(line.lstrip())
            line = f"{' ' * leading_spaces}INPUT_FILE=\"{latest_restart}\"\n"
        elif re.match(r'^\s*OUTPUT_FILE\s*=', line):
            leading_spaces = len(line) - len(line.lstrip())
            line = f"{' ' * leading_spaces}OUTPUT_FILE=\"{target_log}\"\n"
        new_lines.append(line)
        
    # 6. 将重组完成的控制流数据写入独立的 cp2k_restart.sh 目标脚本中
    with open(slurm_script_target, 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
    print(f" 🎉 重启脚本自适应衍生成功 -> {slurm_script_target}")
    print(f"    [输入自适应] INPUT_FILE=\"{latest_restart}\"")
    print(f"    [输出自适应] OUTPUT_FILE=\"{target_log}\"")
    
    print(f"\n 💡 脚本配置已全部就绪。请检查无误后，手动在终端输入下述命令提交接力任务：")
    print(f"    👉 sbatch {slurm_script_target}")
    print("======================================================================================\n")


def run_pos_clean_workflow():
    """
    🧼 扩展模块一：基于特征识别与安全另存为机制的 POS 位置轨迹清洗引擎
    """
    print("\n======================================================================================\n 🧼 CP2K 位置轨迹时空重叠清洗中心 (restart pos): 开始扫描冗余历史帧...\n======================================================================================")
    
    # 严格特征过滤：筛选文件名包含 "pos" 且以 ".xyz" 结尾的文件，排除处理生成的 -restart.xyz 文件
    xyz_files = [f for f in glob.glob("*.xyz") if "pos" in f.lower() and "-restart" not in f.lower()]
    if not xyz_files:
        print("❌ [提示] 当前工作区内未发现任何符合条件（文件名含 'pos'）的 *.xyz 位置轨迹数据文件，跳过清洗。")
        print("======================================================================================\n")
        return

    _execute_core_xyz_clean_stream(xyz_files, "位置")


def run_frc_clean_workflow():
    """
    🧼 扩展模块二：基于特征识别与安全另存为机制的 FRC 受力轨迹清洗引擎
    """
    print("\n======================================================================================\n 🧼 CP2K 受力轨迹时空重叠清洗中心 (restart frc): 开始扫描冗余历史帧...\n======================================================================================")
    
    # 严格特征过滤：筛选文件名包含 "frc" 且以 ".xyz" 结尾的文件，排除处理生成的 -restart.xyz 文件
    xyz_files = [f for f in glob.glob("*.xyz") if "frc" in f.lower() and "-restart" not in f.lower()]
    if not xyz_files:
        print("❌ [提示] 当前工作区内未发现任何符合条件（文件名含 'frc'）的 *.xyz 受力轨迹数据文件，跳过清洗。")
        print("======================================================================================\n")
        return

    _execute_core_xyz_clean_stream(xyz_files, "受力")


def _execute_core_xyz_clean_stream(xyz_files, label_text):
    """
    🎯 核心算法私有函数：执行原子数匹配分块与单向线性回溯截断清洗
    """
    for xyz_file in xyz_files:
        base, ext = os.path.splitext(xyz_file)
        new_xyz_file = f"{base}-restart{ext}"
        print(f" -> 正在解析原始{label_text}轨迹文件: {xyz_file} ...")
        
        with open(xyz_file, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
            
        blocks = []
        idx = 0
        total_lines = len(lines)
        
        # 1. 块解析器核心分块逻辑
        while idx < total_lines:
            if not lines[idx].strip():
                idx += 1
                continue
            try:
                num_atoms = int(lines[idx].strip())
                block_len = 1 + 1 + num_atoms
                if idx + block_len <= total_lines:
                    blocks.append(lines[idx : idx + block_len])
                idx += block_len
            except ValueError:
                idx += 1
                
        if not blocks:
            print(f"    ⚠️  文件 {xyz_file} 未能解析出合规的 XYZ 数据块。")
            continue
            
        # 2. 线性回溯时间切片截断核心控制流
        clean_blocks = []
        duplicate_counter = 0
        
        for block in blocks:
            comment_line = block[1]
            match = re.search(r'i\s*=\s*(\d+)', comment_line)
            
            if match:
                current_i = int(match.group(1))
                
                first_occ_idx = -1
                for cb_idx, cb in enumerate(clean_blocks):
                    cb_match = re.search(r'i\s*=\s*(\d+)', cb[1])
                    if cb_match and int(cb_match.group(1)) == current_i:
                        first_occ_idx = cb_idx
                        break
                
                # 斩断截取：只保留第一次出现该步数之前的数据，当前新步数（第二版高精续跑数据）直接接力续上
                if first_occ_idx != -1:
                    removed_count = len(clean_blocks) - first_occ_idx
                    duplicate_counter += removed_count
                    clean_blocks = clean_blocks[:first_occ_idx]
                    
                clean_blocks.append(block)
            else:
                clean_blocks.append(block)
                
        # 3. 安全另存为新文件，不触碰原历史文件
        with open(new_xyz_file, 'w', encoding='utf-8') as f:
            for block in clean_blocks:
                f.writelines(block)
                
        print(f"    ✅ 清洗完成！新{label_text}轨迹数据已独立安全导出至: {new_xyz_file}")
        if duplicate_counter > 0:
            print(f"    🚀 [成果对账]: 成功识别并清洗掉该轨道中 {duplicate_counter} 帧因续跑产生的重叠冗余步。")
        else:
            print(f"    干净 [GREEN]: 该轨迹步数序号 i 递增状态顺畅，未发现重叠帧。")
            
    print("======================================================================================\n")