import os
import sys
import glob
import json
import re
import time
import shutil
import subprocess
import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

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
# ⚛️ 电荷 / 自旋"单一真相源"
#    所有工作流（cell / geo / dos / neb / aimd）都必须经由此处决定
#    CHARGE / MULTIPLICITY / UKS，避免各自为政写出互相矛盾的输入。
# =========================================================================
_Q_SUFFIX_RE = re.compile(r'[-_][qQ](\d+)')
_FLOAT_RE = re.compile(r'[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?')
_INT_RE = re.compile(r'[-+]?\d+')


class ChargeSpinError(ValueError):
    """电子数/多重度无法自洽时抛出（携带可直接照做的修复建议）。"""


@dataclass
class KindInfo:
    """一个 &KIND 块的物理账本。"""
    element: str
    basis_set: Optional[str] = None
    potential: Optional[str] = None
    q: Optional[int] = None                 # 价电子数（由 -qN 后缀解析）
    magnetization: Optional[float] = None   # 初始磁矩（≈ 未成对电子数）
    hubbard_u: Optional[float] = None
    hubbard_l: Optional[int] = None


@dataclass
class InheritedConfig:
    """从母版 .inp 继承的关键物理量。"""
    charge: int = 0
    multiplicity: int = 1
    uks: bool = False
    project: Optional[str] = None
    run_type: Optional[str] = None
    basis_set_file: Optional[str] = None
    potential_file: Optional[str] = None
    cutoff: Optional[str] = None
    rel_cutoff: Optional[str] = None
    eps_scf: Optional[str] = None
    eps_default: Optional[str] = None
    kinds: Dict[str, KindInfo] = field(default_factory=dict)


@dataclass
class ChargeSpinDecision:
    charge: int
    multiplicity: int
    uks: bool
    total_valence: int
    n_electrons: int
    valence_known: bool
    missing_elements: List[str] = field(default_factory=list)
    unpaired: float = 0.0
    source: str = ""
    notes: List[str] = field(default_factory=list)
    per_element: List[Tuple[str, int, Optional[int], Optional[float], Optional[float]]] = field(default_factory=list)

    def as_dict(self):
        return {
            "charge": self.charge,
            "multiplicity": self.multiplicity,
            "uks": self.uks,
            "total_valence": self.total_valence,
            "n_electrons": self.n_electrons,
            "valence_known": self.valence_known,
            "missing_elements": self.missing_elements,
            "unpaired_from_kinds": self.unpaired,
            "multiplicity_source": self.source,
            "notes": self.notes,
            "per_element": [
                {"element": e, "count": n, "q": q, "magnetization": m, "hubbard_u": u}
                for e, n, q, m, u in self.per_element
            ],
        }


def _first_float(text):
    m = _FLOAT_RE.search(text)
    return float(m.group(0)) if m else None


def _last_int(text):
    hits = _INT_RE.findall(text)
    return int(hits[-1]) if hits else None


def _strip_kind_blocks(lines):
    """产出 &KIND 块之外的行（避免把块内关键字当成全局设置）。"""
    inside = False
    for raw in lines:
        up = raw.split('#')[0].split('!')[0].strip().upper()
        if up.startswith("&KIND") and not up.startswith("&END"):
            inside = True
            continue
        if up.startswith("&END KIND"):
            inside = False
            continue
        if not inside:
            yield raw


def parse_kind_blocks(lines) -> Dict[str, KindInfo]:
    """解析所有 &KIND 块：基组/势/价电子数/初始磁矩/Hubbard U。"""
    kinds: Dict[str, KindInfo] = {}
    cur: Optional[KindInfo] = None
    in_u = False

    for raw in lines:
        cl = raw.split('#')[0].split('!')[0].strip()
        if not cl:
            continue
        up = cl.upper()

        if up.startswith("&KIND") and not up.startswith("&END"):
            parts = cl.split()
            name = parts[1].upper() if len(parts) > 1 else "UNKNOWN"
            cur = kinds.setdefault(name, KindInfo(element=name))
            in_u = False
            continue
        if cur is None:
            continue
        if up.startswith("&END KIND"):
            cur = None
            in_u = False
            continue
        if up.startswith("&DFT_PLUS_U"):
            in_u = True
            continue
        if up.startswith("&END DFT_PLUS_U"):
            in_u = False
            continue

        if up.startswith("BASIS_SET"):
            parts = cl.split()
            if len(parts) > 1:
                cur.basis_set = parts[1]
                m = _Q_SUFFIX_RE.search(parts[1])
                if m:
                    cur.q = int(m.group(1))
            continue
        if up.startswith("POTENTIAL"):
            parts = cl.split()
            if len(parts) > 1:
                cur.potential = parts[1]
                if cur.q is None:
                    m = _Q_SUFFIX_RE.search(parts[1])
                    if m:
                        cur.q = int(m.group(1))
            continue
        if up.startswith("MAGNETIZATION"):
            val = _first_float(cl)
            if val is not None:
                cur.magnetization = val
            continue
        if in_u:
            if up.startswith("U_MINUS_J"):
                val = _first_float(cl)
                if val is not None:
                    cur.hubbard_u = val
            m = re.match(r'^L\s+(\d+)\s*$', up)
            if m:
                cur.hubbard_l = int(m.group(1))

    return kinds


def load_inherited_config(lines) -> InheritedConfig:
    """从母版 .inp 提取 CHARGE / MULTIPLICITY / UKS / 文件路径 / 各 &KIND 账本。"""
    cfg = InheritedConfig()
    cfg.kinds = parse_kind_blocks(lines)

    for raw in _strip_kind_blocks(lines):
        cl = raw.split('#')[0].split('!')[0].strip()
        if not cl:
            continue
        up = cl.upper()
        parts = cl.split()

        if up.startswith("PROJECT") and len(parts) > 1:
            cfg.project = parts[1]
        elif up.startswith("RUN_TYPE") and len(parts) > 1:
            cfg.run_type = parts[1].upper()
        elif up.startswith("CHARGE"):
            val = _last_int(cl)
            if val is not None:
                cfg.charge = val
        elif up.startswith("MULTIPLICITY"):
            val = _last_int(cl)
            if val is not None:
                cfg.multiplicity = val
        elif up.startswith("UKS"):
            cfg.uks = ("TRUE" in up) or (".T." in up)
        elif up.startswith("BASIS_SET_FILE_NAME") and len(parts) > 1:
            cfg.basis_set_file = parts[1]
        elif up.startswith("POTENTIAL_FILE_NAME") and len(parts) > 1:
            cfg.potential_file = parts[1]
        elif up.startswith("REL_CUTOFF") and len(parts) > 1:
            cfg.rel_cutoff = parts[-1]
        elif up.startswith("CUTOFF") and len(parts) > 1:
            cfg.cutoff = parts[-1]
        elif up.startswith("EPS_DEFAULT") and len(parts) > 1:
            cfg.eps_default = parts[-1]
        elif up.startswith("EPS_SCF") and len(parts) > 1 and cfg.eps_scf is None:
            cfg.eps_scf = parts[-1]      # 取第一处（内层 SCF），而非 &OUTER_SCF 的

    return cfg


def _symbols_of(atoms) -> List[str]:
    if hasattr(atoms, "get_chemical_symbols"):
        return [s.upper() for s in atoms.get_chemical_symbols()]
    return [str(s).upper() for s in atoms]


def compute_charge_multiplicity(atoms, kinds, *, parent_charge=0, parent_mult=1, parent_uks=False,
                                charge_override=None, mult_override=None, spin_override=None,
                                label="体系") -> ChargeSpinDecision:
    """由「当前实际原子组成 + 母版 &KIND 账本」推出自洽的 CHARGE / MULTIPLICITY / UKS。

    规则（这是全工具唯一允许决定这三个量的地方）：
      1. q 全部已知时 N = Σq - CHARGE；任一元缺 q 则跳过奇偶校验并提示。
      2. UKS 关闭（RKS）：N 必须为偶数，否则报错并给出 --spin / --charge 建议，
         绝不再"偷偷加电荷"或写一个被 RKS 忽略的 MULTIPLICITY。
      3. UKS 开启：多重度优先由 Σ(&KIND MAGNETIZATION) + 1 得到（支持删原子后自动
         重算），无任何 MAGNETIZATION 时才沿用母版多重度；
         若与 N 奇偶冲突则 ±1 微调（沿用 +1）。
      4. 命令行 --charge / --mult / --spin 优先级最高。
    """
    symbols = _symbols_of(atoms)
    counts: Dict[str, int] = {}
    for s in symbols:
        counts[s] = counts.get(s, 0) + 1

    uks = parent_uks if spin_override is None else bool(spin_override)
    charge = int(parent_charge if charge_override is None else charge_override)

    total_valence = 0
    unpaired = 0.0
    mag_known = False
    missing: List[str] = []
    per_element: List[Tuple[str, int, Optional[int], Optional[float], Optional[float]]] = []

    for elem in sorted(counts):
        n = counts[elem]
        info = kinds.get(elem)
        q = info.q if info else None
        mag = info.magnetization if info else None
        u = info.hubbard_u if info else None

        if q is None:
            missing.append(elem)
        else:
            total_valence += q * n
        if mag:
            unpaired += mag * n
            mag_known = True
        per_element.append((elem, n, q, mag, u))

    valence_known = not missing
    n_electrons = total_valence - charge
    parent_has_magnets = any(info.magnetization for info in kinds.values())
    notes: List[str] = []

    if mult_override is not None:
        multiplicity = int(mult_override)
        source = "命令行 --mult 指定"
    elif uks and mag_known:
        multiplicity = int(round(unpaired)) + 1
        source = f"Σ&KIND MAGNETIZATION = {unpaired:g} → MULT = Σ+1"
    elif uks and parent_has_magnets:
        # 母版里有磁性元素，但当前结构一个都不剩（例如梯度扣取把过渡金属扣光）
        multiplicity = 1
        source = "当前结构已无任何磁性元素 → 单重态"
        notes.append("母版中的磁性元素已被全部移除，自旋态回落为单重态；"
                     "如需保留高自旋请用 --mult 指定。")
    else:
        multiplicity = int(parent_mult)
        source = "继承母版 MULTIPLICITY"
        if uks and not mag_known:
            notes.append("母版未提供任何 MAGNETIZATION，无法按磁矩重算，沿用母版多重度。"
                         "如需指定请用 --mult N。")

    if not uks:
        multiplicity = 1
        if valence_known and n_electrons % 2 != 0:
            raise ChargeSpinError(
                f"闭壳层(RKS)要求偶数电子，但 [{label}] 当前为 {n_electrons} 个"
                f"（Σ价电子={total_valence}, CHARGE={charge}，元素 {','.join(sorted(counts))}）。\n"
                f"       请任选其一后重跑：\n"
                f"         · 允许自旋极化：去掉 --no-spin（或让母版 UKS=.TRUE.）\n"
                f"         · 显式指定净电荷：--charge {charge + 1} 或 --charge {charge - 1}"
            )
    elif not valence_known:
        notes.append("元素 " + ",".join(missing) + " 缺少价电子数 q（BASIS_SET/POTENTIAL 无 -qN 后缀），"
                     "已跳过奇偶校验；必要时请用 --mult/--charge 手工锁定。")
    elif (n_electrons + multiplicity) % 2 != 1:
        old = multiplicity
        multiplicity += 1
        notes.append(f"电子数 {n_electrons} 与多重度 {old} 奇偶冲突（CP2K 会 Abort），"
                     f"已自动 +1 调整为 {multiplicity}。")

    return ChargeSpinDecision(
        charge=charge,
        multiplicity=multiplicity,
        uks=uks,
        total_valence=total_valence,
        n_electrons=n_electrons,
        valence_known=valence_known,
        missing_elements=missing,
        unpaired=unpaired,
        source=source,
        notes=notes,
        per_element=per_element,
    )


def print_charge_spin_report(decision: ChargeSpinDecision, title="电子/自旋对账单"):
    print("\n" + "-" * 70)
    print(f" 📢 {title}")
    print("-" * 70)
    print(f"  {'元素':<6}{'原子数':>7}{'价电子 q':>10}{'MAG':>8}{'U[eV]':>9}")
    for elem, n, q, mag, u in decision.per_element:
        print(f"  {elem:<6}{n:>7}{('-' if q is None else q):>10}"
              f"{('-' if not mag else f'{mag:g}'):>8}{('-' if not u else f'{u:g}'):>9}")
    print(f"  -> Σ价电子数            : {decision.total_valence}"
          + ("" if decision.valence_known else f"  (缺少 {','.join(decision.missing_elements)})"))
    print(f"  -> CHARGE (净电荷)      : {decision.charge}")
    print(f"  -> N (实际电子数)       : {decision.n_electrons}")
    print(f"  -> UKS (自旋极化)       : {'开启' if decision.uks else '关闭'}")
    print(f"  -> MULTIPLICITY         : {decision.multiplicity}    [来源: {decision.source}]")
    for note in decision.notes:
        print(f"  ⚠️  {note}")
    print("-" * 70)


def cli_overrides(argv=None) -> Dict[str, Optional[object]]:
    """解析全局物理量覆盖开关：--spin / --no-spin / --charge N / --mult N。"""
    args = list(sys.argv[1:] if argv is None else argv)
    out: Dict[str, Optional[object]] = {"spin": None, "charge": None, "mult": None}
    i = 0
    while i < len(args):
        a = args[i]
        try:
            if a == "--spin":
                out["spin"] = True
            elif a == "--no-spin":
                out["spin"] = False
            elif a == "--charge" or a == "--mult":
                if i + 1 >= len(args):
                    raise ChargeSpinError(f"{a} 后面缺少数值")
                out[a[2:]] = int(args[i + 1])
                i += 1
            elif a.startswith("--charge=") or a.startswith("--mult="):
                key = a[2:].split("=", 1)[0]
                out[key] = int(a.split("=", 1)[1])
        except ValueError:
            raise ChargeSpinError(f"命令行参数 {a} 的数值无法解析为整数")
        i += 1
    return out


def write_job_params(path, payload):
    """把本次决策与来源落盘成 JSON，便于事后追责/复现。"""
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
        return path
    except OSError as exc:
        print(f"  ⚠️  作业参数记录写入失败: {exc}")
        return None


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