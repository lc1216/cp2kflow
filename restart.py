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
            
    # 2. 刚性搜寻最新的有效断点重启文件 (*.restart) —— 解除前缀束缚，全面兼容 aimd/neb/opt
    restart_files = [f for f in glob.glob("*.restart") if ".bak" not in f.lower()]
    if not restart_files:
        print("❌ [错误] 未发掘到任何有效的 CP2K 断点重启文件 (*.restart)！")
        print("   请确认上一次计算是否已经成功运行并输出了至少一帧 Checkpoint。")
        sys.exit(1)
        
    # 按照文件最后修改时间降序排列，精准截取绝对最新的那一帧断点文件名
    latest_restart = sorted(restart_files, key=os.path.getmtime, reverse=True)[0]
    
    print(f" -> 检测到最新激活的断点文件   : {latest_restart}")
    print(f" -> 探测到 Slurm 母版脚本模板  : {slurm_script_src}")
    print(f" -> 目标将衍生并修改的重启脚本 : {slurm_script_target}")
    
    # 3. 读取母版脚本内容，并动态解析出原有的 OUTPUT_FILE 命名规则，实现前缀全自适应
    with open(slurm_script_src, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
        
    current_out = None
    for line in lines:
        # 匹配未被 # 注释掉的激活态 OUTPUT_FILE 赋值行
        match_out = re.match(r'^\s*OUTPUT_FILE\s*=\s*["\']?([^"\']+)["\']?', line)
        if match_out:
            current_out = match_out.group(1)
            
    if not current_out:
        # 极端保底退化策略：如果母版里实在没写，就根据最新的 restart 文件剥离出前缀来构建
        base_prefix = latest_restart.split('-')[0] if '-' in latest_restart else os.path.splitext(latest_restart)[0]
        current_out = f"{base_prefix}.out"

    # 依据提取到的原有前缀，智能组装对应的 restart 输出文件名 (如 neb.out -> neb_restart.out)
    if "_restart.out" in current_out.lower():
        target_log = current_out
    else:
        base_log_name = os.path.splitext(current_out)[0]
        target_log = f"{base_log_name}_restart.out"
        
    # 4. 安全防护：原始的主日志（如 aimd.out/neb.out）原封不动。仅当存在历史 target_log 时进行时间戳备份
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
        # 匹配开头不带 # 号的激活态 INPUT_FILE 赋值行
        if re.match(r'^\s*INPUT_FILE\s*=', line):
            leading_spaces = len(line) - len(line.lstrip())  # 保持原汁原味的排版缩进
            line = f"{' ' * leading_spaces}INPUT_FILE=\"{latest_restart}\"\n"
            
        # 匹配开头不带 # 号的激活态 OUTPUT_FILE 赋值行
        elif re.match(r'^\s*OUTPUT_FILE\s*=', line):
            leading_spaces = len(line) - len(line.lstrip())  # 保持原汁原味的排版缩进
            line = f"{' ' * leading_spaces}OUTPUT_FILE=\"{target_log}\"\n"
            
        new_lines.append(line)
        
    # 6. 将重组完成的控制流数据写入独立的 cp2k_restart.sh 目标脚本中
    with open(slurm_script_target, 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
    print(f" 🎉 重启脚本自适应衍生成功 -> {slurm_script_target}")
    print(f"    [输入自适应] INPUT_FILE=\"{latest_restart}\"")
    print(f"    [输出自适应] OUTPUT_FILE=\"{target_log}\"")
    
    # 7. 纯文本终端手动提交引导
    print(f"\n 💡 脚本配置已全部就绪。请检查无误后，手动在终端输入下述命令提交接力任务：")
    print(f"    👉 sbatch {slurm_script_target}")
    print("======================================================================================\n")