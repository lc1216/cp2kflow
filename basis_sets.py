"""基组 / 赝势协议解析：把「元素 + 自旋 + GTH/UZH」映射到具体的 CP2K 数据文件。

规则：
- GTH（默认）：主族/过渡金属用 BASIS_MOLOPT + POTENTIAL；
  有镧系且不考虑自旋时追加 BASIS_MOLOPT_LnPP2 + LnPP2_POTENTIALS；
  有镧系且考虑自旋时改用 BASIS_MOLOPT_LnPP1 + LnPP1_POTENTIALS。
- UZH：BASIS_MOLOPT_UZH + POTENTIAL_UZH。

CP2K 的 POTENTIAL_FILE_NAME 只能写一个文件，因此需要多库时会把它们合并成
工作目录下的 POTENTIAL（若已存在则 POTENTIAL_local），并把该路径写入输入；
也可用环境变量 CP2KFLOW_POTENTIAL_FILE 直接指定一个现成的全集赝势文件。
"""

import os
import re
from dataclasses import dataclass, field

# 数据目录：优先环境变量，方便在其他机器/测试中覆盖
DATA_DIR = os.environ.get("CP2K_DATA_DIR", "/home/user/conda3/cp2k-2025.1/data")

LANTHANIDES = ("LA", "CE", "PR", "ND", "PM", "SM", "EU", "GD",
               "TB", "DY", "HO", "ER", "TM", "YB", "LU")

ACTINIDES = ("AC", "TH", "PA", "U", "NP", "PU", "AM", "CM",
             "BK", "CF", "ES", "FM", "MD", "NO", "LR")

# 三价镧系离子的 Hund 规则未成对 4f 电子数（La/Lu 为 0）
LANTHANIDE_MAGNETIZATION = {
    "LA": 0.0, "CE": 1.0, "PR": 2.0, "ND": 3.0, "PM": 4.0,
    "SM": 5.0, "EU": 6.0, "GD": 7.0, "TB": 6.0, "DY": 5.0,
    "HO": 4.0, "ER": 3.0, "TM": 2.0, "YB": 1.0, "LU": 0.0,
}

ENTRY_RE = re.compile(r"^([A-Za-z]{1,2})\s+(\S+)")
Q_RE = re.compile(r"-q(\d+)\s*$", re.IGNORECASE)


@dataclass
class Protocol:
    """一次输入生成所使用的基组/赝势方案。"""

    name: str
    basis_files: list = field(default_factory=list)
    potential_file: str = ""
    lanthanide_basis: dict = field(default_factory=dict)
    lanthanide_potential: dict = field(default_factory=dict)
    actinide_basis: dict = field(default_factory=dict)
    actinide_potential: dict = field(default_factory=dict)
    potential_sources: list = field(default_factory=list)
    potential_merged: bool = False

    def summary(self):
        lines = [f"协议: {self.name}"]
        lines.append("基组文件:")
        lines.extend(f"  - {p}" for p in self.basis_files)
        lines.append(f"赝势文件: {self.potential_file}")
        if self.potential_merged:
            lines.append("  （CP2K 只支持单个 POTENTIAL_FILE_NAME，以下文件已合并到上面这个）")
            lines.extend(f"    + {p}" for p in self.potential_sources)
        for label, basis_map, pot_map in (("镧系", self.lanthanide_basis, self.lanthanide_potential),
                                          ("锕系", self.actinide_basis, self.actinide_potential)):
            if basis_map:
                lines.append(f"{label}映射:")
                for elem in sorted(basis_map):
                    lines.append(f"  - {elem}: BASIS_SET {basis_map[elem]} | "
                                 f"POTENTIAL {pot_map.get(elem, '?')}")
        return "\n".join(lines)


def parse_entries(path):
    """解析 CP2K 基组/赝势文件，返回 {元素: [条目名, ...]}。

    条目首行形如 ``Gd DZV-MOLOPT-GTH`` 或 ``Gd GTH-PBE-q18``；
    注释、空行、以数字开头的系数行全部跳过。
    """
    entries = {}
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("&"):
                continue
            m = ENTRY_RE.match(s)
            if not m:
                continue
            name = m.group(2)
            if name[0].isdigit():
                continue
            entries.setdefault(m.group(1).upper(), []).append(name)
    return entries


def q_of(name):
    """从 GTH 名字里取 q 数（如 GTH-PBE-q18 -> 18）；取不到返回 None。"""
    m = Q_RE.search(name.strip())
    return int(m.group(1)) if m else None


def filter_potential_text(text, exclude_elements):
    """从赝势文本里删掉指定元素的整块（避免基础库与 LnPP/AcPP 重复定义同一元素）。"""
    exclude = {str(e).upper() for e in exclude_elements}
    if not exclude:
        return text
    out = []
    skipping = False
    for line in text.splitlines():
        m = ENTRY_RE.match(line.strip())
        if m and not line.startswith((" ", "\t")) and not line.lstrip().startswith("#"):
            skipping = m.group(1).upper() in exclude
        if not skipping:
            out.append(line)
    return "\n".join(out) + "\n"


def merge_potentials(paths, target_path, exclude_elements=(), keep_paths=()):
    """把多个赝势文件拼成一个（CP2K 只接受单个 POTENTIAL_FILE_NAME）。

    ``keep_paths`` 里的文件（LnPP/AcPP）原样保留；其余基础库会过滤掉
    ``exclude_elements`` 的条目，防止同一元素（如 Gd）出现两套赝势。
    """
    keep_paths = {os.path.abspath(p) for p in keep_paths}
    with open(target_path, "w", encoding="utf-8", newline="\n") as out:
        for path in paths:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
            if os.path.abspath(path) not in keep_paths:
                text = filter_potential_text(text, exclude_elements)
            out.write(text)
            if not text.endswith("\n"):
                out.write("\n")
            out.write("\n")
    return os.path.abspath(target_path)


def _first(entries, elem):
    names = entries.get(elem)
    return names[0] if names else None


def resolve_protocol(ln_elements, use_uzh=False, consider_spin=True,
                     work_dir=".", data_dir=None, ac_elements=()):
    """按元素与自旋选择 GTH/UZH 文件，并解析镧系的基组/赝势名。

    - ``ln_elements``：结构里出现的镧系元素符号（大写）；
    - ``use_uzh``：True 走 UZH 协议，False 走 GTH；
    - ``consider_spin``：GTH 下决定镧系用 LnPP1（4f 价层）还是 LnPP2（4f 芯里）。
    """
    data_dir = os.path.abspath(data_dir or DATA_DIR)
    ln_elements = sorted({str(e).upper() for e in ln_elements})
    ac_elements = sorted({str(e).upper() for e in ac_elements})

    if use_uzh:
        basis_files = [os.path.join(data_dir, "BASIS_MOLOPT_UZH")]
        potential_files = [os.path.join(data_dir, "POTENTIAL_UZH")]
        family = "UZH"
        ln_basis_source = basis_files[0] if ln_elements else None
        ln_potential_source = potential_files[0] if ln_elements else None
        ac_basis_source = None
        ac_potential_source = None
    else:
        basis_files = [os.path.join(data_dir, "BASIS_MOLOPT")]
        potential_files = [os.path.join(data_dir, "POTENTIAL")]
        family = "GTH"
        ln_basis_source = None
        ln_potential_source = None
        ac_basis_source = None
        ac_potential_source = None
        if ln_elements:
            ln_family = "LnPP1" if consider_spin else "LnPP2"
            ln_basis_source = os.path.join(data_dir, f"BASIS_MOLOPT_{ln_family}")
            ln_potential_source = os.path.join(data_dir, f"{ln_family}_POTENTIALS")
            basis_files.append(ln_basis_source)
            potential_files.append(ln_potential_source)
            family = f"GTH+{ln_family}"

    if ac_elements:
        ac_basis_source = os.path.join(data_dir, "BASIS_MOLOPT_AcPP1")
        ac_potential_source = os.path.join(data_dir, "AcPP1_POTENTIALS")
        basis_files.append(ac_basis_source)
        potential_files.append(ac_potential_source)
        family = f"{family}+AcPP1"

    for path in basis_files + potential_files:
        if not os.path.exists(path):
            raise FileNotFoundError(f"找不到 CP2K 数据文件: {path}")

    potential_merged = False
    if len(potential_files) > 1:
        # 允许用户直接指定一个自己准备的“全集”赝势文件，避免生成合并文件
        override = os.environ.get("CP2KFLOW_POTENTIAL_FILE", "").strip()
        if override:
            override = os.path.abspath(override)
            if not os.path.exists(override):
                raise FileNotFoundError(f"CP2KFLOW_POTENTIAL_FILE 指向的文件不存在: {override}")
            potential_file = override
        else:
            os.makedirs(work_dir, exist_ok=True)
            target = os.path.join(work_dir, "POTENTIAL")
            if os.path.exists(target):
                target = os.path.join(work_dir, "POTENTIAL_local")
            keep_paths = [p for p in (ln_potential_source, ac_potential_source) if p]
            exclude = set(ln_elements) | set(ac_elements)
            potential_file = merge_potentials(potential_files, target,
                                              exclude_elements=exclude,
                                              keep_paths=keep_paths)
            potential_merged = True
    else:
        potential_file = potential_files[0]

    protocol = Protocol(name=family, basis_files=basis_files, potential_file=potential_file,
                        potential_sources=list(potential_files), potential_merged=potential_merged)

    if ln_elements:
        ln_basis_entries = parse_entries(ln_basis_source)
        ln_potential_entries = parse_entries(ln_potential_source)
        for elem in ln_elements:
            basis_name = _first(ln_basis_entries, elem)
            potential_name = _first(ln_potential_entries, elem)
            if basis_name is None or potential_name is None:
                raise ValueError(
                    f"{family} 库中没有元素 {elem} 的"
                    f"{'基组' if basis_name is None else '赝势'}条目："
                    f"{ln_basis_source} / {ln_potential_source}。"
                    "请改用其他协议或补充数据文件。"
                )
            protocol.lanthanide_basis[elem] = basis_name
            protocol.lanthanide_potential[elem] = potential_name

    if ac_elements:
        ac_basis_entries = parse_entries(ac_basis_source)
        ac_potential_entries = parse_entries(ac_potential_source)
        for elem in ac_elements:
            basis_name = _first(ac_basis_entries, elem)
            potential_name = _first(ac_potential_entries, elem)
            if basis_name is None or potential_name is None:
                raise ValueError(
                    f"AcPP1 库中没有元素 {elem} 的"
                    f"{'基组' if basis_name is None else '赝势'}条目："
                    f"{ac_basis_source} / {ac_potential_source}。"
                    "请检查 CP2K 数据文件或换用其他赝势。"
                )
            protocol.actinide_basis[elem] = basis_name
            protocol.actinide_potential[elem] = potential_name

    return protocol


def describe_protocol_from_lines(lines):
    """从已有 .inp 的 BASIS_SET_FILE_NAME / POTENTIAL_FILE_NAME 推断协议名。"""
    basis = [t for l in lines for t in l.replace("=", " ").split()
             if "BASIS" in t.upper() and ("MOLOPT" in t.upper() or "GTH" in t.upper())]
    joined = " ".join(basis).upper()
    if "UZH" in joined:
        return "UZH+AcPP1" if "ACPP1" in joined else "UZH"
    name = "GTH"
    if "LNPP1" in joined:
        name += "+LnPP1（4f 价层）"
    elif "LNPP2" in joined:
        name += "+LnPP2（4f 芯里）"
    if "ACPP1" in joined:
        name += "+AcPP1"
    return name
