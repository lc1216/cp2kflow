import os
import sys
import glob
import re
import time
import shutil
import subprocess
import numpy as np

# =========================================================================
# 🛠 基础依赖环境检测与自适应对齐防线
# =========================================================================
try:
    import scipy.integrate
    if hasattr(scipy.integrate, 'cumulative_trapezoid') and not hasattr(scipy.integrate, 'cumtrapz'):
        scipy.integrate.cumtrapz = scipy.integrate.cumulative_trapezoid
    elif hasattr(scipy.integrate, 'cumtrapz') and not hasattr(scipy.integrate, 'cumulative_trapezoid'):
        scipy.integrate.cumulative_trapezoid = scipy.integrate.cumtrapz
except ImportError:
    pass

try:
    try:
        import ase.mep.neb as ase_neb_mod
        from ase.mep import NEB
    except ImportError:
        import ase.neb as ase_neb_mod
        from ase.neb import NEB

    class NEBOptimizableWrapper:
        def __init__(self, neb):
            self.neb = neb
            
        def get_positions(self):
            pos_list = []
            for img in self.neb.images[1:-1]:
                pos_list.append(img.get_positions().ravel())
            return np.concatenate(pos_list)
            
        def set_positions(self, x):
            n_images = len(self.neb.images) - 2
            natoms = len(self.neb.images[0])
            x_reshaped = np.asarray(x).reshape(n_images, natoms, 3)
            for idx, img in enumerate(self.neb.images[1:-1]):
                img.set_positions(x_reshaped[idx])
                
        def get_gradient(self):
            return (-self.neb.get_forces()).ravel()
            
        def gradient_norm(self, gradient):
            grad = np.asarray(gradient).reshape(-1, 3)
            return np.sqrt((grad**2).sum(axis=-1)).max()
            
        def get_value(self):
            return 0.0

        def converged(self, gradient, fmax):
            return self.gradient_norm(gradient) < fmax
            
        def __ase_optimizable__(self):
            return self

    ase_neb_mod.NEB.__ase_optimizable__ = lambda self: NEBOptimizableWrapper(self)
    NEB.__ase_optimizable__ = lambda self: NEBOptimizableWrapper(self)

    from ase.io import read as ase_read
    from ase.io import write as ase_write
    from ase.geometry import find_mic
except ImportError as e:
    import traceback
    print("\n" + "!"*60)
    print(f"[⚠️ 核心警报] 基础环境ASE测试未通过，脚本触发 ImportError:")
    print(f"具体原因: {e}")
    print("-"*60)
    traceback.print_exc()
    print("!"*60 + "\n")
    sys.exit(1)

# =========================================================================
# 🛡 通用安全文件工具（归档 / 选择 / Multiwfn 调用防线）
# =========================================================================
def backup_file(path, suffix=".bak", overwrite=False):
    """把已存在的文件安全归档，返回归档路径；文件不存在则返回 None。

    overwrite=True  → 固定写成 <path><suffix>（覆盖旧归档，适合"自动生成的产物"）
    overwrite=False → 写成带时间戳的 <path>.<YYYYmmdd-HHMMSS><suffix>（绝不覆盖，适合用户数据）
    """
    if not os.path.exists(path):
        return None
    if overwrite:
        target = path + suffix
        if os.path.exists(target):
            os.remove(target)
        shutil.move(path, target)
        return target
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = f"{path}.{stamp}{suffix}"
    seq = 1
    while os.path.exists(target):
        target = f"{path}.{stamp}-{seq}{suffix}"
        seq += 1
    shutil.move(path, target)
    return target


#: 结构兜底优先级：CONTCAR（外部/convert 产出）> POSCAR.relaxed（geo 产出）> POSCAR（用户原始输入）
DEFAULT_STRUCTURE_ORDER = ("CONTCAR", "POSCAR.relaxed", "POSCAR")


def find_structure_file(candidates=DEFAULT_STRUCTURE_ORDER):
    """按优先级返回第一个存在的结构文件路径；都不存在返回 None。

    注意 POSCAR.relaxed 的位置：P0-4 之后 geo 不再覆盖 POSCAR，若不在这里优先
    取用松弛结构，下游（dos/aimd 的兜底路径）会静默退回未松弛的原始晶胞。
    """
    for name in candidates:
        if os.path.exists(name):
            return name
    return None


def select_file(candidates, prompt="请选择要处理的文件", default=1):
    """候选唯一时直接返回；多个候选时列出编号让用户选择。"""
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    print(f"\n  {prompt}:")
    for i, name in enumerate(candidates, 1):
        print(f"    [{i}] {name}")
    while True:
        raw = input(f"  -> 请输入序号 (1-{len(candidates)}, 默认 {default}): ").strip()
        if not raw:
            return candidates[default - 1]
        try:
            idx = int(raw)
            if 1 <= idx <= len(candidates):
                return candidates[idx - 1]
        except ValueError:
            pass
        print("     [错误] 输入无效，请重新输入！")


def build_with_multiwfn(commands, expect_path, label="Multiwfn", cwd=None):
    """调用 Multiwfn 生成 CP2K 输入文件，返回是否成功。

    与旧实现的关键差别：
      1. 先把旧的 expect_path 归档成 .bak，杜绝"Multiwfn 失败后拿陈旧文件继续做手术"；
      2. 检查返回码，并在产物缺失时给出明确原因（而不是静默继续）。
    """
    stale = backup_file(expect_path, suffix=".bak", overwrite=True)
    if stale:
        print(f"  -> [安全归档] 旧的 {os.path.basename(expect_path)} 已归档为 "
              f"{os.path.basename(stale)}（防止误用陈旧产物）")

    input_stream = "\n".join(commands) + "\n"
    try:
        res = subprocess.run(["bash", "-ic", label], input=input_stream, text=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=cwd)
    except FileNotFoundError as exc:
        print(f"[错误] 无法启动 {label}: {exc}")
        print("       本功能依赖 Linux 下的 bash 与 Multiwfn。")
        return False
    except Exception as exc:
        print(f"[错误] {label} 自动交互管道异常: {exc}")
        return False

    if not os.path.exists(expect_path):
        print(f"[错误] {label} 未能写出目标文件: {expect_path}")
        print(f"       (返回码 {res.returncode}) 请确认 Multiwfn 可用且版本支持当前任务号。")
        return False
    if res.returncode != 0:
        print(f"  ⚠️  {label} 返回码为 {res.returncode}，但目标文件已生成，继续执行。")
    return True


# =========================================================================
# 🧠 通用结构解析与高精强解核心函数
# =========================================================================
def parse_cell_from_inp(inp_path):
    """🧠【物理固胞直连】：直接从指定的 .inp 文件中解耦晶格矢量"""
    if not os.path.exists(inp_path):
        print(f"[错误] 无法定位端点配置文件: {inp_path}")
        return None
    cell_vectors = []
    with open(inp_path, 'r', encoding='utf-8') as f:
        for line in f:
            cleaned = line.strip().upper()
            if cleaned.startswith('A ') or cleaned.startswith('B ') or cleaned.startswith('C '):
                parts = cleaned.split()
                if len(parts) >= 4:
                    try:
                        vec = [float(parts[1]), float(parts[2]), float(parts[3])]
                        cell_vectors.append(vec)
                    except ValueError:
                        pass
    if len(cell_vectors) == 3:
        return cell_vectors
    return None

def parse_last_frame(folder_path):
    """基础数据向后兼容保留，主要服务初始 Bulk 变胞结构提取"""
    cell_files = glob.glob(os.path.join(folder_path, "*.cell"))
    xyz_files = glob.glob(os.path.join(folder_path, "*-pos-1.xyz")) + glob.glob(os.path.join(folder_path, "*.xyz"))
    xyz_files = list(dict.fromkeys(xyz_files))
    if not cell_files or not xyz_files:
        return None
    cell_vectors = None
    with open(cell_files[0], 'r', encoding='utf-8') as f:
        valid_lines = []
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split()
            if len(parts) >= 11:
                valid_lines.append(parts)
        if valid_lines:
            last_cell = valid_lines[-1]
            cell_vectors = [
                [float(last_cell[2]), float(last_cell[3]), float(last_cell[4])],
                [float(last_cell[5]), float(last_cell[6]), float(last_cell[7])],
                [float(last_cell[8]), float(last_cell[9]), float(last_cell[10])]
            ]
    if cell_vectors is None: return None
    atoms = ase_read(xyz_files[0], index='-1')
    atoms.set_cell(cell_vectors)
    atoms.set_pbc(True)
    return atoms

def parse_last_frame_with_explicit_cell(folder_path, cell_vectors):
    """🚀【固胞高速通道】：使用从 .inp 中提取出来的绝对晶胞参数来封装最后一帧结构"""
    xyz_files = glob.glob(os.path.join(folder_path, "*-pos-1.xyz")) + glob.glob(os.path.join(folder_path, "*.xyz"))
    xyz_files = list(dict.fromkeys(xyz_files))
    if not xyz_files:
        print(f"[错误] 文件夹 '{folder_path}' 内未检测到 any 有效的结构轨迹文件 (.xyz)！")
        return None
    atoms = ase_read(xyz_files[0], index='-1')
    atoms.set_cell(cell_vectors)
    atoms.set_pbc(True)
    return atoms