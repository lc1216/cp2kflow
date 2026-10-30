import os
import sys
import glob
import shutil
import re
from datetime import datetime

import slurmgen
from core.fsutil import backup_file, select_file


#: 轨迹 / 日志 / 脚本一律按 `utf-8-sig` 读（BOM 容错）。
#: Windows 编辑器与 PowerShell 5.1 的 `Set-Content -Encoding utf8` 都会写出 UTF-8 BOM，
#: 用纯 `utf-8` 读会让**首行**多出一个不可见字符：XYZ 第一行的原子数、cell/ener 第一行的
#: Step 号、日志第一行的锚点全都解析失败 —— 于是探测器报"无重叠"并静默跳过清洗，
#: 或者分块错位把第一帧当真丢掉。`utf-8-sig` 对没有 BOM 的文件与 `utf-8` 完全等价。


# =========================================================================
# 🧰 公共工具：主日志识别
# =========================================================================
def _is_main_log_name(name):
    """判断是否为"用户主日志"，排除纯数字作业日志、Slurm 标准输出、备份与本工具产物。"""
    base = os.path.basename(name)
    if os.path.splitext(base)[0].isdigit():
        return False
    lower = base.lower()
    if lower.startswith("slurm-"):
        return False
    if lower.endswith(".bak") or lower.endswith("-restart.out"):
        return False
    return True


def discover_restart_files():
    """按 PROJECT 前缀分组发现断点文件。

    CP2K 的命名约定是 `<PROJECT>-<n>.restart`，其中 `-1` 恒为"最新写出"的那个
    （BACKUP_COPIES 会把更老的轮转成 -2、-3…）。返回 {project: [文件...]}。
    """
    groups = {}
    for path in glob.glob("*.restart"):
        base = os.path.basename(path)
        if ".bak" in base.lower():
            continue
        match = re.match(r'^(.*?)-\d+\.restart$', base, re.I)
        project = match.group(1) if match else os.path.splitext(base)[0]
        groups.setdefault(project, []).append(path)
    return groups


def pick_latest_restart(candidates):
    """同项目内挑最新断点：优先 `-1`（CP2K 语义上恒为最新），否则按修改时间。"""
    def sort_key(path):
        match = re.search(r'-(\d+)\.restart$', os.path.basename(path), re.I)
        number = int(match.group(1)) if match else 10 ** 6
        return (number != 1, -os.path.getmtime(path))

    return sorted(candidates, key=sort_key)[0]


def describe_auxiliary_restarts():
    """给出波函数断点 / 已启用 EXT_RESTART 的提示（不改变主流程）。"""
    notes = []
    wfn_files = sorted(set(glob.glob("*RESTART.wfn") + glob.glob("*.wfn")))
    if wfn_files:
        notes.append("💡 检测到波函数断点 " + ", ".join(wfn_files[:3])
                     + "（若要直接从波函数续算，请在输入文件里使用 &EXT_RESTART）")
    ext_restart = []
    for path in glob.glob("*.inp"):
        try:
            with open(path, 'r', encoding='utf-8-sig', errors='ignore') as fh:
                if "&EXT_RESTART" in fh.read().upper():
                    ext_restart.append(path)
        except OSError:
            continue
    if ext_restart:
        notes.append("💡 以下输入文件已包含 &EXT_RESTART: " + ", ".join(sorted(ext_restart)[:3]))
    return notes


def run_restart_workflow(profile="cpu"):
    print("\n======================================================================================\n 🔄 CP2K 通用前缀重启引擎 (restart): 正在动态衍生自适应控制流...\n======================================================================================")
    
    # 1. 自动化检索当前工作区内的 Slurm 算力提交母版脚本
    slurm_script_src = "cp2k_slurm.sh"
    generated_master = False
    if not os.path.exists(slurm_script_src):
        sh_files = [f for f in glob.glob("*.sh") if f != "cp2k_restart.sh"]
        if sh_files:
            slurm_script_src = sh_files[0]
        else:
            # 没有任何母版也能干活：用内置 profile 现场生成
            generated_master = True
            slurm_script_src = "(内置 profile 现场生成)"

    slurm_script_target = "cp2k_restart.sh"
            
    # 2. 刚性搜寻最新的有效断点重启文件 (*.restart)，多 PROJECT 时让用户选
    groups = discover_restart_files()
    if not groups:
        print("❌ [错误] 未发掘到任何有效的 CP2K 断点重启文件 (*.restart)！")
        sys.exit(1)

    newest_per_project = {name: pick_latest_restart(files) for name, files in groups.items()}
    if len(groups) > 1:
        print(" -> 检测到多个 PROJECT 的断点文件（避免误接力别人的计算）:")
        for name in sorted(newest_per_project):
            latest = newest_per_project[name]
            print(f"    [{name}] 共 {len(groups[name])} 个断点 -> 最新 {os.path.basename(latest)}")
        latest_restart = select_file(
            sorted(newest_per_project.values(), key=os.path.getmtime, reverse=True),
            prompt="请选择要接力的 PROJECT 断点文件")
    else:
        only_project = next(iter(groups))
        latest_restart = newest_per_project[only_project]
        if len(groups[only_project]) > 1:
            print(f" -> PROJECT [{only_project}] 共 {len(groups[only_project])} 个断点，"
                  f"按 CP2K 语义选用最新的一份")

    for note in describe_auxiliary_restarts():
        print(" -> " + note)

    print(f" -> 检测到最新激活的断点文件   : {latest_restart}")
    print(f" -> 探测到 Slurm 母版脚本模板  : {slurm_script_src}")
    print(f" -> 目标将衍生并修改的重启脚本 : {slurm_script_target}")
    
    # 3. 读取母版脚本内容（没有母版时由内置 profile 渲染），并动态解析出合规的、非纯数字的 OUTPUT_FILE
    if generated_master:
        print(" -> 未找到任何 *.sh 母版：将由内置 profile 现场生成提交脚本")
        # 本地 profile 文件在这里点名（没有文件时零输出）；cwd 已在 run_restart_command 里切到目标目录。
        slurmgen.announce_profile_sources(".")
        restart_profile = slurmgen.get_profile(profile, target_dir=".")
        print(slurmgen.describe_resources(restart_profile))
        lines = slurmgen.render(restart_profile, input_file="cp2k.inp",
                                output_file="cp2k.out", job_name="cp2k").splitlines(keepends=True)
    else:
        with open(slurm_script_src, 'r', encoding='utf-8-sig', errors='ignore') as f:
            lines = f.readlines()
        
    current_out = None
    for line in lines:
        match_out = re.match(r'^\s*OUTPUT_FILE\s*=\s*["\']?([^"\']+)["\']?', line)
        if match_out:
            val = match_out.group(1)
            if _is_main_log_name(val):
                current_out = val
                break
            
    if not current_out:
        out_files = glob.glob("*.out")
        valid_outs = [f for f in out_files if _is_main_log_name(f)]
        if valid_outs:
            current_out = sorted(valid_outs, key=os.path.getmtime, reverse=True)[0]
        else:
            current_out = "aimd.out"

    # 4. 安全归档与就地覆写：将合规的旧日志（如 aimd.out）重命名为 aimd.out.bak
    if os.path.exists(current_out):
        bak_name = f"{current_out}.bak"
        if os.path.exists(bak_name):
            # 固定名 .bak 是 `restart out` 的缝合锚点，必须保住；
            # 但上一份备份不能被直接删掉 —— 轮转成带时间戳的名字留档。
            rotated = backup_file(bak_name, suffix=".bak", overwrite=False)
            if rotated:
                print(f" -> ♻️  上一份备份已轮转为 {os.path.basename(rotated)}")
        shutil.move(current_out, bak_name)
        print(f" -> ⚖️  [非数字安全滤镜]: 纯数字任务日志（如 222.out/552.out）已被安全忽略保护")
        print(f" -> 🔄 已将原有主日志 {current_out} 成功重命名归档为 : {bak_name}")
    else:
        print(f" -> 💡 未发现既往主日志 {current_out}，新任务将直接全新写出")
        
    # 5. 核心语法解析：同时动态覆写新脚本中的 INPUT_FILE 和 OUTPUT_FILE 变量
    new_lines = slurmgen.rewrite_slurm_script(lines, input_file=latest_restart,
                                           output_file=current_out, job_name="cp2k_restart")
        
    with open(slurm_script_target, 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
    print(f" 🎉 重启脚本自适应衍生成功 -> {slurm_script_target}")
    print(f"    [输入锁定] INPUT_FILE=\"{latest_restart}\"")
    print(f"    [输出锁定] OUTPUT_FILE=\"{current_out}\" (续跑数据将直连写入此文件)")
    
    print(f"\n 💡 脚本配置已全部就绪。请检查无误后，手动在终端输入下述命令提交接力任务：")
    print(f"    👉 sbatch {slurm_script_target}")
    print("======================================================================================\n")


def run_pos_clean_workflow():
    """
    🧼 扩展模块一：基于特征识别与安全另存为机制的 POS 位置轨迹清洗引擎
    """
    print("\n======================================================================================\n 🧼 CP2K 位置轨迹时空重叠清洗中心 (restart pos): 开始扫描冗冗历史帧...\n======================================================================================")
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
    xyz_files = [f for f in glob.glob("*.xyz") if "frc" in f.lower() and "-restart" not in f.lower()]
    if not xyz_files:
        print("❌ [提示] 当前工作区内未发现任何符合条件（文件名含 'frc'）的 *.xyz 受力轨迹数据文件，跳过清洗。")
        print("======================================================================================\n")
        return
    _execute_core_xyz_clean_stream(xyz_files, "受力")


def _execute_core_xyz_clean_stream(xyz_files, label_text):
    for xyz_file in xyz_files:
        base, ext = os.path.splitext(xyz_file)
        new_xyz_file = f"{base}-restart{ext}"
        print(f" -> 正在解析原始{label_text}轨迹文件: {xyz_file} ...")
        
        with open(xyz_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
            lines = f.readlines()
            
        blocks = []
        idx = 0
        total_lines = len(lines)
        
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
                
                if first_occ_idx != -1:
                    removed_count = len(clean_blocks) - first_occ_idx
                    duplicate_counter += removed_count
                    clean_blocks = clean_blocks[:first_occ_idx]
                    
                clean_blocks.append(block)
            else:
                clean_blocks.append(block)
                
        with open(new_xyz_file, 'w', encoding='utf-8') as f:
            for block in clean_blocks:
                f.writelines(block)
                
        print(f"    ✅ 清洗完成！新{label_text}轨迹数据已独立安全导出至: {new_xyz_file}")
        if duplicate_counter > 0:
            print(f"    🚀 [成果对账]: 成功识别并清洗掉该轨道中 {duplicate_counter} 帧因续跑产生的重叠冗余步。")
        else:
            print(f"    干净 [GREEN]: 该轨迹步数序号 i 递增状态顺畅，未发现重叠帧。")
            
    print("======================================================================================\n")


def run_cell_clean_workflow():
    """
    🧼 扩展模块三：基于一列步数检测与安全另存为机制的 CELL 晶胞轨迹清洗引擎
    """
    print("\n======================================================================================\n 🧼 CP2K 晶胞轨迹时空重叠清洗中心 (restart cell): 开始扫描冗余历史行...\n======================================================================================")
    cell_files = [f for f in glob.glob("*.cell") if "-restart" not in f.lower()]
    if not cell_files:
        print("❌ [提示] 当前工作区内未发现任何符合条件的 *.cell 晶胞参数轨迹数据文件，跳过清洗。")
        print("======================================================================================\n")
        return

    for cell_file in cell_files:
        base, ext = os.path.splitext(cell_file)
        new_cell_file = f"{base}-restart{ext}"
        print(f" -> 正在解析原始晶胞轨迹文件: {cell_file} ...")
        
        with open(cell_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
            lines = f.readlines()
            
        header_lines = []
        parsed_data = []
        duplicate_counter = 0
        
        for line in lines:
            tokens = line.strip().split()
            if not tokens: continue
            try:
                step_num = int(tokens[0])
                first_occ_idx = -1
                for idx, (s_num, _) in enumerate(parsed_data):
                    if s_num == step_num:
                        first_occ_idx = idx
                        break
                if first_occ_idx != -1:
                    removed_count = len(parsed_data) - first_occ_idx
                    duplicate_counter += removed_count
                    parsed_data = parsed_data[:first_occ_idx]
                    
                parsed_data.append((step_num, line))
            except ValueError:
                header_lines.append(line)
                
        with open(new_cell_file, 'w', encoding='utf-8') as f:
            f.writelines(header_lines)
            for _, line_content in parsed_data:
                f.write(line_content)
                
        print(f"    ✅ 清洗完成！新晶胞参数文件已独立安全导出至: {new_cell_file}")
        if duplicate_counter > 0:
            print(f"    🚀 [成果对账]: 成功识别并剔除该晶格轨道中 {duplicate_counter} 行因续跑产生的重叠冗余步。")
        else:
            print(f"    干净 [GREEN]: 该晶胞参数轨迹步数序号递增状态顺畅，未发现重叠行。")
            
    print("======================================================================================\n")


def run_ener_clean_workflow():
    """
    🧼 🌟 全新扩展模块五：基于首列步数检测与安全另存为机制的 ENER 热力学能量轨迹清洗引擎
    """
    print("\n======================================================================================\n 🧼 CP2K 能量轨迹时空重叠清洗中心 (restart ener): 开始扫描冗余历史行...\n======================================================================================")
    
    # 筛选当前目录下所有的 .ener 文件（排除处理生成的 -restart.ener 文件）
    ener_files = [f for f in glob.glob("*.ener") if "-restart" not in f.lower()]
    if not ener_files:
        print("❌ [提示] 当前工作区内未发现任何符合条件的 *.ener 能量热力学轨迹数据文件，跳过清洗。")
        print("======================================================================================\n")
        return

    for ener_file in ener_files:
        base, ext = os.path.splitext(ener_file)
        new_ener_file = f"{base}-restart{ext}"
        print(f" -> 正在解析原始能量轨迹文件: {ener_file} ...")
        
        with open(ener_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
            lines = f.readlines()
            
        header_lines = []
        parsed_data = []  # 存放结构: [(step_num, line_content), ...]
        duplicate_counter = 0
        
        for line in lines:
            tokens = line.strip().split()
            if not tokens:
                continue
            try:
                # 刚性解析第一列 Step Nr. 步数标号
                step_num = int(tokens[0])
                
                # 逆向搜寻当前能量数据流中是否已经存在相同的步数序号
                first_occ_idx = -1
                for idx, (s_num, _) in enumerate(parsed_data):
                    if s_num == step_num:
                        first_occ_idx = idx
                        break
                
                # 🎯 能量斩断：如果发现步数产生重复，将两档重复步之间的行全部扔掉
                if first_occ_idx != -1:
                    removed_count = len(parsed_data) - first_occ_idx
                    duplicate_counter += removed_count
                    parsed_data = parsed_data[:first_occ_idx]
                    
                parsed_data.append((step_num, line))
            except ValueError:
                # 如果第一列以 # 开头或包含英文字母（如 # Step Nr.），则归入顶端表头挂起保护
                header_lines.append(line)
                
        # 将无时空重叠、干干净净的热力学数据独立另存导出
        with open(new_ener_file, 'w', encoding='utf-8') as f:
            f.writelines(header_lines)
            for _, line_content in parsed_data:
                f.write(line_content)
                
        print(f"    ✅ 清洗完成！新热力学能量文件已独立安全导出至: {new_ener_file}")
        if duplicate_counter > 0:
            print(f"    🚀 [成果对账]: 成功识别并剔除该能量参数轨道中 {duplicate_counter} 行因续跑产生的重叠冗余步。")
        else:
            print(f"    干净 [GREEN]: 该能量热力学轨迹步数序号递增状态顺畅，未发现重叠行。")
            
    print("======================================================================================\n")


def run_out_clean_workflow():
    """
    🧼 扩展模块四：基于首帧阶跃锚点对齐算法的 OUTPUT 文本主日志无缝拼接引擎
    """
    print("\n======================================================================================\n 🧼 CP2K 输出日志时空缝合中心 (restart out): 开始对齐拼接历史日志...\n======================================================================================")
    
    out_files = glob.glob("*.out")
    valid_outs = [f for f in out_files if _is_main_log_name(f)]
            
    if not valid_outs:
        print("❌ [提示] 当前工作区内未发现任何合规（非纯数字）的 *.out 主日志数据文件，跳过拼接。")
        print("======================================================================================\n")
        return

    for out_file in valid_outs:
        bak_file = f"{out_file}.bak"
        if not os.path.exists(bak_file):
            print(f" ⚠️  未发掘到对应的历史备份日志 {bak_file}，无法建立双回路对账缝合，跳过。")
            continue
            
        base_name = os.path.splitext(out_file)[0]
        restart_out_file = f"{base_name}-restart.out"
        
        print(f" -> 正在建立时空缝合对账: {out_file} <══> {bak_file}")
        
        with open(out_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
            out_lines = f.readlines()
        with open(bak_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
            bak_lines = f.readlines()
            
        first_step = None
        out_split_idx = -1
        for idx, line in enumerate(out_lines):
            if "MD| Step number" in line:
                match = re.search(r'MD\|\s*Step\s*number\s+(\d+)', line)
                if match:
                    first_step = int(match.group(1))
                    out_split_idx = idx
                    break
                    
        if first_step is None or out_split_idx == -1:
            print(f"    ⚠️  新日志 {out_file} 中未发现任何 'MD| Step number' 物理迭代标记，无法建立锚点。")
            continue
            
        print(f"    🎯 成功捕获续跑日志起始交伞步号 N = {first_step}")
        
        bak_split_idx = -1
        for idx, line in enumerate(bak_lines):
            if "MD| Step number" in line:
                match = re.search(r'MD\|\s*Step\s*number\s+(\d+)', line)
                if match and int(match.group(1)) == first_step:
                    bak_split_idx = idx
                    break
                    
        if bak_split_idx == -1:
            print(f"    ⚠️  在历史备份日志 {bak_file} 中未检索到对应的步号 {first_step}，切片对齐失败。")
            continue
            
        trimmed_bak = bak_lines[:bak_split_idx]
        trimmed_out = out_lines[out_split_idx:]
        
        combined_lines = trimmed_bak + trimmed_out
        with open(restart_out_file, 'w', encoding='utf-8') as f:
            f.writelines(combined_lines)
            
        print(f"    ✅ 缝合大闸闭合成功！全新连续日志文件已独立安全导出至: {restart_out_file}")
        print(f"    🚀 [接力对账成功]: 成功切除边界冗余，全量数据在 Step {first_step} 完成原子级合龙。")
        
    print("======================================================================================\n")


# =========================================================================
# 🤖 Orchestrator 智能诊断判定决策树（全面五合一并轨）
# =========================================================================

def _internal_xyz_has_duplicates(xyz_file):
    if not os.path.exists(xyz_file): return False
    with open(xyz_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
        lines = f.readlines()
    idx = 0
    total_lines = len(lines)
    seen_i = set()
    while idx < total_lines:
        if not lines[idx].strip():
            idx += 1; continue
        try:
            num_atoms = int(lines[idx].strip())
            block_len = 1 + 1 + num_atoms
            if idx + block_len <= total_lines:
                comment_line = lines[idx + 1]
                match = re.search(r'i\s*=\s*(\d+)', comment_line)
                if match:
                    current_i = int(match.group(1))
                    if current_i in seen_i: return True
                    seen_i.add(current_i)
            idx += block_len
        except ValueError:
            idx += 1
    return False


def _internal_cell_has_duplicates(cell_file):
    if not os.path.exists(cell_file): return False
    seen_steps = set()
    with open(cell_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
        for line in f:
            tokens = line.strip().split()
            if not tokens: continue
            try:
                step_num = int(tokens[0])
                if step_num in seen_steps: return True
                seen_steps.add(step_num)
            except ValueError:
                continue
    return False


def _internal_ener_has_duplicates(ener_file):
    """静默探查探测器：解析判断能量热力学流中第一列 Step Nr. 是否存在回溯重叠"""
    if not os.path.exists(ener_file): return False
    seen_steps = set()
    with open(ener_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
        for line in f:
            tokens = line.strip().split()
            if not tokens: continue
            try:
                step_num = int(tokens[0])
                if step_num in seen_steps: return True
                seen_steps.add(step_num)
            except ValueError:
                continue
    return False


def _internal_out_can_stitch(out_file):
    bak_file = f"{out_file}.bak"
    if not os.path.exists(out_file) or not os.path.exists(bak_file): return False
    with open(out_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
        for line in f:
            if "MD| Step number" in line:
                match = re.search(r'MD\|\s*Step\s*number\s+(\d+)', line)
                if match:
                    first_step = int(match.group(1))
                    with open(bak_file, 'r', encoding='utf-8-sig', errors='ignore') as bf:
                        for bline in bf:
                            if "MD| Step number" in bline:
                                bmatch = re.search(r'MD\|\s*Step\s*number\s+(\d+)', bline)
                                if bmatch and int(bmatch.group(1)) == first_step: return True
                    break
    return False


# =========================================================================
# 🤖 统一入口：`restart` 自动识别（无子命令）与位置参数解析
# =========================================================================

#: `restart` 的合法显式子命令。第一个位置参数**只有命中这张表**才被当子命令，
#: 否则一律当目录 —— 这样 `restart md` 与 `restart ./somewhere` 不会互相误判。
RESTART_SUBCOMMANDS = ("pos", "frc", "cell", "ener", "out", "md", "continue")


def resolve_restart_args(positionals):
    """把 `restart [目录] [子命令]` 的位置参数解析成 (sub_command, target_dir)。

    唯一规则（帮助文本与 docs/cli.md 同步）：
    - 第一个位置参数命中 RESTART_SUBCOMMANDS → 它是子命令，第二个（可选）才是目录；
    - 否则第一个就是目录，第二个（若给出）必须也是子命令；
    - 一个都没有 → (None, ".")，即自动识别模式。
    """
    args = [a for a in positionals if a]
    if not args:
        return None, "."
    head = args[0].lower()
    if head in RESTART_SUBCOMMANDS:
        if len(args) > 2:
            raise ValueError("restart {} 只接受一个可选目录，收到多余参数: {}".format(
                args[0], " ".join(args[2:])))
        return head, (args[1] if len(args) > 1 else ".")
    target_dir = args[0]
    if len(args) == 1:
        return None, target_dir
    if len(args) == 2 and args[1].lower() in RESTART_SUBCOMMANDS:
        return args[1].lower(), target_dir
    raise ValueError("无法识别的 restart 参数: {}（子命令只能是 {}）".format(
        " ".join(args[1:]), "/".join(RESTART_SUBCOMMANDS)))


def detect_restart_targets():
    """只读体检：一次性探明"有什么可清洗 / 可缝合 / 可接力"，不写任何文件。"""
    groups = discover_restart_files()
    restart_files = sorted(f for files in groups.values() for f in files)
    pos_files = [f for f in glob.glob("*.xyz") if "pos" in f.lower() and "-restart" not in f.lower()]
    frc_files = [f for f in glob.glob("*.xyz") if "frc" in f.lower() and "-restart" not in f.lower()]
    cell_files = [f for f in glob.glob("*.cell") if "-restart" not in f.lower()]
    ener_files = [f for f in glob.glob("*.ener") if "-restart" not in f.lower()]
    valid_outs = [f for f in glob.glob("*.out") if _is_main_log_name(f)]
    return {
        "pos": [f for f in pos_files if _internal_xyz_has_duplicates(f)],
        "frc": [f for f in frc_files if _internal_xyz_has_duplicates(f)],
        "cell": [f for f in cell_files if _internal_cell_has_duplicates(f)],
        "ener": [f for f in ener_files if _internal_ener_has_duplicates(f)],
        "out": [f for f in valid_outs if _internal_out_can_stitch(f)],
        "restarts": restart_files,
        "groups": groups,
    }


def format_detection_summary(detected):
    """一行体检结论（自动识别模式的第一条输出，永远是同一格式）。"""
    def mark(key):
        return "有" if detected.get(key) else "无"

    return ("  [自动识别] pos 重叠: {} | frc: {} | cell: {} | ener: {} | "
            "主日志+备份可缝合: {} | 断点: {} 个").format(
                mark("pos"), mark("frc"), mark("cell"), mark("ener"),
                mark("out"), len(detected.get("restarts") or ()))


def run_auto_workflow(profile="cpu"):
    """🔄 统一自动识别入口（今天的裸 `restart`）。

    先打印一行体检测定，再**按固定顺序**执行所有适用的动作：
    1) pos 2) frc 3) cell 4) ener 5) out 清洗/缝合（复用既有实现，产物名不变）
    6) continue 断点接力续跑（仅在探测到 *.restart 时；唯一会归档/改名主日志的一步）

    全程非破坏 & 幂等：清洗只写 *-restart.* 新文件；什么也没探测到时
    只打印一行提示、不落任何文件，并返回 0。
    """
    print("\n======================================================================================\n"
          " 🤖 CP2K 断点统一入口 (restart): 自动识别体检 -> 按需执行所有适用动作\n"
          "======================================================================================")

    detected = detect_restart_targets()
    print(format_detection_summary(detected))

    actions = []
    if detected["pos"]:
        actions.append(("pos", "位置轨迹重叠清洗", run_pos_clean_workflow))
    if detected["frc"]:
        actions.append(("frc", "受力轨迹重叠清洗", run_frc_clean_workflow))
    if detected["cell"]:
        actions.append(("cell", "晶胞轨迹重叠清洗", run_cell_clean_workflow))
    if detected["ener"]:
        actions.append(("ener", "能量轨迹重叠清洗", run_ener_clean_workflow))
    if detected["out"]:
        actions.append(("out", "主日志与备份缝合", run_out_clean_workflow))
    if detected["restarts"]:
        actions.append(("continue", "断点接力续跑",
                        lambda: run_restart_workflow(profile=profile)))

    if not actions:
        print("  [自动识别] 未检测到任何可处理的断点或重叠数据"
              "（*.restart / pos·frc·cell·ener 重叠 / 主日志+备份可缝合），"
              "无需动作，未写入任何文件。")
        print("======================================================================================\n")
        return 0

    total = len(actions)
    for index, (name, label, handler) in enumerate(actions, 1):
        print(f" -> [自动动作 {index}/{total}] {label} ({name})")
        handler()

    print("  ✅ [自动识别] 全部适用动作已完成；未探测到的项目一律跳过，未改动其相关文件。")
    print("======================================================================================\n")
    return 0


def run_restart_command(sub_command=None, target_dir=".", profile="cpu"):
    """CLI 统一入口：切到目标目录 → 执行子命令（None = 自动识别）→ 还原工作目录。"""
    previous_cwd = os.getcwd()
    os.chdir(target_dir)
    try:
        if sub_command is None:
            return run_auto_workflow(profile=profile)
        if sub_command == 'continue':
            # 旧版裸 `restart` 的精确句柄：只做断点接力，不做任何清洗。
            run_restart_workflow(profile=profile)
            return 0
        handlers = {
            'pos': run_pos_clean_workflow,
            'frc': run_frc_clean_workflow,
            'cell': run_cell_clean_workflow,
            'ener': run_ener_clean_workflow,
            'out': run_out_clean_workflow,
            'md': run_md_clean_workflow,
        }
        handler = handlers.get(sub_command)
        if handler is None:
            print(f"[错误] 未知 restart 子命令: {sub_command}")
            return 1
        handler()
        return 0
    finally:
        os.chdir(previous_cwd)


def run_md_clean_workflow():
    """
    🤖 全自动五合一管家一体化排查总指挥大闸
    """
    print("\n======================================================================================\n 🤖 AIMD 全自动化智能排查中心 (restart md): 正在一键扫描分析数据矩阵...\n======================================================================================")
    
    pos_files = [f for f in glob.glob("*.xyz") if "pos" in f.lower() and "-restart" not in f.lower()]
    frc_files = [f for f in glob.glob("*.xyz") if "frc" in f.lower() and "-restart" not in f.lower()]
    cell_files = [f for f in glob.glob("*.cell") if "-restart" not in f.lower()]
    ener_files = [f for f in glob.glob("*.ener") if "-restart" not in f.lower()]
    
    out_files = glob.glob("*.out")
    valid_outs = [f for f in out_files if _is_main_log_name(f)]
            
    execute_pos = False
    execute_frc = False
    execute_cell = False
    execute_ener = False
    execute_out = False
    
    print(" 🔍 [第一阶段：全域资产扫描与重叠度体检]")
    
    # 判定 1：POS
    for pf in pos_files:
        if _internal_xyz_has_duplicates(pf):
            execute_pos = True
            print(f"   -> [⚠️ 发现重叠] 探测到位置轨迹 {pf} 内部存在时空重叠帧。")
    if not pos_files: print("   -> [无动作] 未检测到符合过滤条件的 *.xyz 位置轨迹文件。")
        
    # 判定 2：FRC
    for ff in frc_files:
        if _internal_xyz_has_duplicates(ff):
            execute_frc = True
            print(f"   -> [⚠️ 发现重叠] 探测到受力轨迹 {ff} 内部存在时空重叠帧。")
    if not frc_files: print("   -> [无动作] 未检测到符合过滤条件的 *.xyz 受力轨迹文件。")
        
    # 判定 3：CELL
    for cf in cell_files:
        if _internal_cell_has_duplicates(cf):
            execute_cell = True
            print(f"   -> [⚠️ 发现重叠] 探测到晶胞轨迹 {cf} 中第一列 Step 存在回溯重叠行。")
    if not cell_files: print("   -> [无动作] 未检测到符合过滤条件的 *.cell 晶胞轨迹文件。")
        
    # 判定 4：ENER
    for ef in ener_files:
        if _internal_ener_has_duplicates(ef):
            execute_ener = True
            print(f"   -> [⚠️ 发现重叠] 探测到能量轨迹 {ef} 中第一列 Step Nr. 存在回溯重叠行。")
    if not ener_files: print("   -> [无动作] 未检测到符合过滤条件的 *.ener 能量热力学轨迹文件。")
        
    # 判定 5：OUT
    for of in valid_outs:
        if _internal_out_can_stitch(of):
            execute_out = True
            print(f"   -> [⚠️ 发现断层] 探测到输出日志 {of} 及其备份具备合龙拼接对齐锚点。")
    if not valid_outs: print("   -> [无动作] 未检测到符合过滤条件的非纯数字主日志 *.out 文件。")
        
    print("\n 🚀 [第二阶段：流控制决策树分流集群打击]")
    if not (execute_pos or execute_frc or execute_cell or execute_ener or execute_out):
        print("   🎉 [完美状态] 经深度诊断：当前目录下所有变胞/受力/位置/能量数据块均处于健康递增态，无需清洗！")
    else:
        if execute_pos: run_pos_clean_workflow()
        if execute_frc: run_frc_clean_workflow()
        if execute_cell: run_cell_clean_workflow()
        if execute_ener: run_ener_clean_workflow()
        if execute_out: run_out_clean_workflow()
            
    print("======================================================================================\n")