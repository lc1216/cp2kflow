import os
import glob
import re
import subprocess
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import ui

from core import config
from core.fsutil import (DEFAULT_STRUCTURE_ORDER, backup_file, find_structure_file,
                         select_file, write_job_params)


class MissingDependency(RuntimeError):
    """运行环境缺少必需依赖（ASE / numpy / scipy）。"""


# =========================================================================
# 🛠 基础依赖环境检测与自适应对齐防线
# =========================================================================
try:
    import numpy as np

    import scipy.integrate
    if hasattr(scipy.integrate, 'cumulative_trapezoid') and not hasattr(scipy.integrate, 'cumtrapz'):
        scipy.integrate.cumtrapz = scipy.integrate.cumulative_trapezoid
    elif hasattr(scipy.integrate, 'cumtrapz') and not hasattr(scipy.integrate, 'cumulative_trapezoid'):
        scipy.integrate.cumulative_trapezoid = scipy.integrate.cumtrapz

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
    # 不再在 import 期 sys.exit：交给上层（cp2kflow.main）统一打印，且只有真正
    # 需要 ASE 的命令才会触发（help / restart / convert 已做到零依赖）。
    raise MissingDependency(
        f"缺少必需依赖（ASE / numpy / scipy）: {e}\n"
        f"       请安装：pip install -r requirements.txt"
    ) from e

# =========================================================================
# 🛡 通用安全文件工具见 fsutil.py（纯标准库，restart/convert 也用它）
#    backup_file / select_file / find_structure_file / write_job_params
# =========================================================================
def build_with_multiwfn(commands, expect_path, label=None, cwd=None):
    """调用 Multiwfn 生成 CP2K 输入文件，返回是否成功。

    与旧实现的关键差别：
      1. 先把旧的 expect_path 归档成 .bak，杜绝"Multiwfn 失败后拿陈旧文件继续做手术"；
      2. 检查返回码，并在产物缺失时给出明确原因（而不是静默继续）；
      3. Multiwfn 可执行名由 config.multiwfn_command() 决定（运行时选项 `multiwfn`，
         已取消的环境变量 CP2KFLOW_MULTIWFN 不再被读取）。
    """
    label = label or config.multiwfn_command()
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

    # BASIS_SET/POTENTIAL 都没写 -qN 时，回落到 CP2K POTENTIAL 文件查该元素的价电子数
    filled = config.fill_missing_valence(cfg.kinds, cfg.potential_file)
    if filled:
        print(f"  -> [价电子补全] 以下元素由 POTENTIAL 文件解析得到 q: {', '.join(sorted(filled))}")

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
      2. UKS 关闭（RKS）：N 必须为偶数，否则报错并给出自旋/净电荷的具体建议，
         绝不再"偷偷加电荷"或写一个被 RKS 忽略的 MULTIPLICITY。
      3. UKS 开启：多重度优先由 Σ(&KIND MAGNETIZATION) + 1 得到（支持删原子后自动
         重算），无任何 MAGNETIZATION 时才沿用母版多重度；
         若与 N 奇偶冲突则 ±1 微调（沿用 +1）——派生值是**估计**，微调属于容差。
      4. 显式点名（执行向导的提问，或 spec 的 options.spin/charge/mult）优先级最高。
      5. 显式 mult 与 N 的奇偶冲突时**报错**而不是静默改数：用户点名的值无法满足
         就必须大声失败，否则这个控制看起来是坏的（与"RKS+奇数电子报错"同一先例）。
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
        source = "显式指定（提问 / spec options.mult）"
    elif uks and mag_known:
        multiplicity = int(round(unpaired)) + 1
        source = f"Σ&KIND MAGNETIZATION = {unpaired:g} → MULT = Σ+1"
    elif uks and parent_has_magnets:
        # 母版里有磁性元素，但当前结构一个都不剩（例如梯度扣取把过渡金属扣光）
        multiplicity = 1
        source = "当前结构已无任何磁性元素 → 单重态"
        notes.append("母版中的磁性元素已被全部移除，自旋态回落为单重态；"
                     "如需保留高自旋，请在“自旋多重度 MULTIPLICITY”提问处指定"
                     "（spec: options.mult）。")
    else:
        multiplicity = int(parent_mult)
        source = "继承母版 MULTIPLICITY"
        if uks and not mag_known:
            notes.append("母版未提供任何 MAGNETIZATION，无法按磁矩重算，沿用母版多重度。"
                         "如需指定，请在“自旋多重度 MULTIPLICITY”提问处填 N"
                         "（spec: options.mult）。")

    if not uks:
        multiplicity = 1
        if valence_known and n_electrons % 2 != 0:
            raise ChargeSpinError(
                f"闭壳层(RKS)要求偶数电子，但 [{label}] 当前为 {n_electrons} 个"
                f"（Σ价电子={total_valence}, CHARGE={charge}，元素 {','.join(sorted(counts))}）。\n"
                f"       请任选其一后重跑：\n"
                f"         · 允许自旋极化：在“是否考虑自旋极化 UKS”提问处回答 y"
                f"（spec: options.spin=true）\n"
                f"         · 显式指定净电荷：在“净电荷 CHARGE”提问处填 {charge + 1} 或 {charge - 1}"
                f"（spec: options.charge）"
            )
    elif not valence_known:
        notes.append("元素 " + ",".join(missing) + " 缺少价电子数 q（BASIS_SET/POTENTIAL 无 -qN 后缀），"
                     "已跳过奇偶校验；必要时请在“自旋多重度 MULTIPLICITY”/“净电荷 CHARGE”"
                     "提问处手工锁定（spec: options.mult / options.charge）。")
    elif (n_electrons + multiplicity) % 2 != 1:
        # 显式多重度是**用户请求**：无法满足时必须报错，绝不能静默改数
        # （静默把 5 写成 6 会让"指定多重度"看起来是坏的）。派生路径（ΣMAG + 1）只是
        # 估计，同一奇偶规则下的 ±1 微调属于容差，继续自动修正。
        if mult_override is not None:
            parity = "奇数" if n_electrons % 2 else "偶数"
            need = "偶数" if n_electrons % 2 else "奇数"
            legal = [m for m in range(multiplicity + 1, 1, -1)
                     if (n_electrons + m) % 2 == 1][:3]
            raise ChargeSpinError(
                f"请求 MULTIPLICITY {multiplicity}，但 [{label}] CHARGE {charge} → "
                f"{n_electrons} 个电子（{parity}），多重度必须为{need}；"
                f"请改用 {'/'.join(str(m) for m in legal)}，或调整“净电荷 CHARGE”"
                f"（spec: options.charge）。"
            )
        old = multiplicity
        multiplicity += 1
        notes.append(f"电子数 {n_electrons} 与多重度 {old} 奇偶冲突（CP2K 会 Abort），"
                     f"已自动 +1 调整为 {multiplicity}。")

    if mult_override is not None and multiplicity == int(mult_override):
        print(f"  [自旋锁定] MULTIPLICITY 已按指定值锁定为 {multiplicity}"
              f"（提问 / spec options.mult）")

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


# -------------------------------------------------------------------------
# ❓ 执行向导：CHARGE / MULTIPLICITY 提问（compute_charge_multiplicity 的交互前端）
#
# 这两个控制的 CLI 开关（`--charge` / `--mult`）已随其余开关一起取消，但控制本身
# **必须继续可用**——带电/缺陷单胞（Li/Na 脱嵌）除了改母版 `.inp` 或走 `spec` 的
# `options` 之外，没有别的入口。因此提问放在工作流内部、紧跟"是否考虑自旋极化 UKS"
# 之后（aimd_* 没有 UKS 提问，放在电荷/自旋裁决之前）。
#
# 关键约定：**回车 = 不点名**（返回 None），而不是把提示里那个继承值当成显式请求。
# 于是"一路回车"与"没有这条提问"逐字节一致：`compute_charge_multiplicity` 走的是
# 继承/推导分支，不会凭空出现显式锁定提示，也不会把派生值推进"显式点名"的报错路径。
# 显式点多重的奇偶校验仍由 `compute_charge_multiplicity` 独占：提问只做整数解析，
# 绝不预判奇偶（冲突要由那一声 `ChargeSpinError` 说出合法邻近值）。
# -------------------------------------------------------------------------
def ask_charge_override(parent_charge: int = 0) -> Optional[int]:
    """净电荷 CHARGE 提问；返回点名值，回车返回 None（= 沿用继承值）。

    提示文本里回显**会被继承的值**（母版 `CHARGE`，没有母版时是 0），回车不是
    把它变成显式请求，因此零摩擦路径不变。
    """
    while True:
        raw = ui.ask(f"净电荷 CHARGE [回车默认继承母版 {parent_charge}]", echo=False).strip()
        if not raw:
            print(f"     -> [电荷] 未点名：沿用母版 CHARGE = {parent_charge}"
                  "（spec: options.charge）")
            return None
        try:
            value = int(raw)
        except (TypeError, ValueError):
            print(f"     ⚠️  净电荷需要整数，收到 {raw!r}，请重新输入"
                  f"（回车 = 沿用母版 {parent_charge}）")
            continue
        print(f"     -> [电荷] 已点名 CHARGE = {value}（奇偶冲突会在裁决时报错）")
        return value


def ask_mult_override() -> Optional[int]:
    """自旋多重度 MULTIPLICITY 提问；返回点名值，回车返回 None（= 由母版/MAG 推导）。

    只做整数与下界校验，**不预判奇偶**：与电子数冲突时由
    `compute_charge_multiplicity` 抛 `ChargeSpinError`（列出合法邻近值并拒绝落地），
    绝不在这里静默改成"就近的合法值"。
    """
    while True:
        raw = ui.ask("自旋多重度 MULTIPLICITY [回车默认由母版/MAG 推导]", echo=False).strip()
        if not raw:
            print("     -> [多重度] 未点名：按母版 MULTIPLICITY / ΣMAG 推导"
                  "（spec: options.mult）")
            return None
        try:
            value = int(raw)
        except (TypeError, ValueError):
            print(f"     ⚠️  自旋多重度需要整数，收到 {raw!r}，请重新输入"
                  "（回车 = 由母版/MAG 推导）")
            continue
        if value < 1:
            print(f"     ⚠️  自旋多重度是 2S+1，必须 ≥ 1，收到 {value}，请重新输入"
                  "（回车 = 由母版/MAG 推导）")
            continue
        print(f"     -> [多重度] 已点名 MULTIPLICITY = {value}（奇偶冲突会在裁决时报错）")
        return value


def ask_charge_multiplicity(charge=None, mult=None, *, parent_charge: int = 0):
    """执行向导：补齐**没人点名**的 CHARGE / MULTIPLICITY，返回 `(charge, mult)`。

    - 参数为 None（交互路径没点名）→ 提问；回车仍是 None（零摩擦）；
    - 参数已给（`spec` 的 options / 程序化调用）→ 只回显一行"已按点名值锁定"，
      **绝不提问**：非交互通道不受影响，答案序列也不会凭空多两项。

    返回值交给 `compute_charge_multiplicity(charge_override=..., mult_override=...)`，
    它是唯一裁决 CHARGE / MULTIPLICITY / UKS 的地方。
    """
    if charge is None:
        charge = ask_charge_override(parent_charge)
    else:
        print(f"  -> 净电荷 CHARGE 已按点名值锁定为 {charge}（提问 / spec options.charge）")
    if mult is None:
        mult = ask_mult_override()
    else:
        print(f"  -> 自旋多重度 MULTIPLICITY 已按点名值锁定为 {mult}"
              "（提问 / spec options.mult；奇偶冲突会在裁决时报错）")
    return charge, mult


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