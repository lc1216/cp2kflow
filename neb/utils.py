import json
import os
import re
import subprocess

from common import ase_read, parse_last_frame_with_explicit_cell

# 阶段间交接文件：neb_endpoint 写、neb_interpolation 读（记录 IS/FS 的 Job ID 与时间限制）
JOB_STATE_FILE = "neb_jobs.json"


def submit_slurm_job(work_dir, script_name="cp2k_slurm.sh"):
    """提交 Slurm 任务并返回作业号 Job ID"""
    sh_path = os.path.join(work_dir, script_name)
    if not os.path.exists(sh_path):
        print(f"❌ [{work_dir}] 未找到提交脚本 {script_name}")
        return None
    res = subprocess.run(["sbatch", script_name], cwd=work_dir, capture_output=True, text=True)
    if res.returncode == 0:
        m = re.search(r'Submitted batch job (\d+)', res.stdout)
        job_id = m.group(1) if m else "UNKNOWN"
        print(f"  -> 成功提交任务 [{work_dir}] | Job ID: {job_id}")
        return job_id
    else:
        print(f"❌ 任务提交失败 [{work_dir}]: {res.stderr.strip()}")
        return None


def is_job_running(job_id):
    """查询 Slurm 队列确认作业是否处于排队或运行状态"""
    if not job_id or job_id == "UNKNOWN":
        return False
    res = subprocess.run(["squeue", "-j", str(job_id)], capture_output=True, text=True)
    return str(job_id) in res.stdout


def check_opt_convergence(work_dir, out_file="geo_opt.out"):
    """精准核查几何优化是否达成收敛标准"""
    out_path = os.path.join(work_dir, out_file)
    if not os.path.exists(out_path):
        return False
    with open(out_path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    return "GEOMETRY OPTIMIZATION COMPLETED" in content


def load_structure_from_dir(folder, explicit_cell):
    """优先抓取 CONTCAR；若无，则解析轨迹中的最后一帧收敛坐标"""
    contcar_file = os.path.join(folder, "CONTCAR")
    if os.path.exists(contcar_file):
        try:
            atoms = ase_read(contcar_file, format="vasp")
            print(f"  [成功] 从 '{folder}' 目录找到并解析 CONTCAR 结构。")
            return atoms
        except Exception:
            pass
    return parse_last_frame_with_explicit_cell(folder, explicit_cell)


def read_walltime_from_script(script_path="cp2k_slurm.sh", default="120:00:00"):
    """从 #SBATCH -t / --time= 行读取时限，供下一阶段继承。"""
    if not os.path.exists(script_path):
        return default
    with open(script_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            m = re.match(r'^\s*#SBATCH\s+(-t|--time=)\s*(\S+)', line)
            if m:
                return m.group(2)
    return default


def write_job_state(base_dir, **state):
    """记录阶段交接信息（Job ID、时限等），供 neb_interpolation 读取。"""
    os.makedirs(base_dir, exist_ok=True)
    path = os.path.join(base_dir, JOB_STATE_FILE)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return path


def read_job_state(base_dir):
    """读取 neb_endpoint 留下的交接信息；不存在或损坏时返回空字典。"""
    path = os.path.join(base_dir, JOB_STATE_FILE)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}
