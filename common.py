import os
import sys
import glob
import re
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

def _newest(paths):
    if not paths:
        return None
    return max(paths, key=lambda p: (os.path.getmtime(p), p))


def _preferred_trajectory(folder_path, suffix):
    """优先 -pos-1 轨迹，否则取指定后缀的所有轨迹中最新的一帧文件。"""
    preferred = glob.glob(os.path.join(folder_path, f"*-pos-1.{suffix}"))
    if preferred:
        candidates = preferred
    else:
        candidates = [
            p for p in glob.glob(os.path.join(folder_path, f"*.{suffix}"))
            if "frc" not in os.path.basename(p).lower()
            and "force" not in os.path.basename(p).lower()
        ]
    return _newest(list(dict.fromkeys(candidates)))


def parse_last_frame(folder_path):
    """读取最新一帧结构；支持 xyz，并在有 cell 文件时兼容 PDB。"""
    cell_files = glob.glob(os.path.join(folder_path, "*.cell"))
    traj_file = _preferred_trajectory(folder_path, "xyz")
    fallback_pdb = None
    if traj_file is None:
        fallback_pdb = _preferred_trajectory(folder_path, "pdb")
    if not cell_files or (traj_file is None and fallback_pdb is None):
        return None
    cell_vectors = None
    with open(_newest(cell_files), 'r', encoding='utf-8') as f:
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
    atoms = ase_read(traj_file or fallback_pdb, index='-1')
    atoms.set_cell(cell_vectors)
    atoms.set_pbc(True)
    return atoms

def parse_last_frame_with_explicit_cell(folder_path, cell_vectors):
    """🚀【固胞高速通道】：使用从 .inp 中提取出来的绝对晶胞参数来封装最后一帧结构"""
    traj_file = _preferred_trajectory(folder_path, "xyz")
    if traj_file is None:
        traj_file = _preferred_trajectory(folder_path, "pdb")
    if traj_file is None:
        print(f"[错误] 文件夹 '{folder_path}' 内未检测到有效的结构轨迹文件 (.xyz/.pdb)！")
        return None
    atoms = ase_read(traj_file, index='-1')
    atoms.set_cell(cell_vectors)
    atoms.set_pbc(True)
    return atoms


# =========================================================================
# 🔁 能量单位换算（eV <-> Hartree）：交互层用 eV 输入，.inp 内仍写 Ha
# =========================================================================
HARTREE_TO_EV = 27.211386245988


def ev_to_hartree(ev):
    """把 eV 能量换算为 CP2K 内部使用的 Hartree。"""
    return float(ev) / HARTREE_TO_EV


def hartree_to_ev(hartree):
    """把 Hartree 换算为 eV（用于交互提示与日志显示）。"""
    return float(hartree) * HARTREE_TO_EV

def stage_relative_data_files(src_dir, dst_dir, inp_path):
    """把输入里相对路径的 BASIS_SET_FILE_NAME / POTENTIAL_FILE_NAME 文件复制到子目录。

    newbasis/newpotentials 现在是相对路径；AIMD/NEB/DOS 会在子目录里运行，
    如果不复制，CP2K 会在子目录找不到这些文件。
    """
    import shutil
    if not os.path.exists(inp_path):
        return []
    copied = []
    with open(inp_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not (s.startswith("BASIS_SET_FILE_NAME") or s.startswith("POTENTIAL_FILE_NAME")):
                continue
            parts = s.split(None, 1)
            if len(parts) < 2:
                continue
            name = parts[1].strip()
            if os.path.isabs(name) or name.startswith(".."):
                continue
            src = os.path.join(src_dir, name)
            dst = os.path.join(dst_dir, name)
            if os.path.exists(src) and not os.path.exists(dst):
                shutil.copy2(src, dst)
                copied.append(name)
    return copied


def parse_eps_scf(text, default_ev=1.0e-5):
    """解析 EPS_SCF 输入：裸数字/eV 视为 eV，Ha 后缀视为 Hartree。

    支持 ``1.0E-5``、``1.0E-5eV``、``1.0E-6Ha``、``1.0E-6 hartree``。
    返回 ``(hartree, unit)``，unit 为 ``"eV"`` 或 ``"Ha"``。
    """
    s = str(text).strip().replace(" ", "")
    # 数字部分只允许一个指数标记，避免把 eV 的 e 吃进数字
    number = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    m = re.match(rf"^({number})([A-Za-z.]*)$", s)
    if not m:
        raise ValueError(f"无法解析 EPS_SCF: {text!r}")
    value = float(m.group(1))
    unit = m.group(2).lower()
    if unit in ("", "ev"):
        return value / HARTREE_TO_EV, "eV"
    if unit in ("ha", "hartree", "eh", "au", "a.u."):
        return value, "Ha"
    raise ValueError(f"无法识别 EPS_SCF 单位: {m.group(2)!r}")
