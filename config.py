"""⚙️ 运行环境配置：CP2K 数据目录、Multiwfn 启动方式、过渡金属默认 MAG/U。

设计原则
--------
1. **不再硬编码 `/home/user/conda3/cp2k-2025.1/data`**：按优先级自动探测，
   并把探测结果打印出来，换机器/换版本不需要改代码。
2. 顺序：显式参数 > `CP2KFLOW_DATA_DIR` > `CP2K_DATA_DIR`（CP2K 官方变量）
   > `$CONDA_PREFIX` 相关布局 > 常见安装路径 glob。
3. 找不到时抛 `ConfigError`，消息里直接给出"照做即可"的两种修法。

环境变量
--------
- CP2KFLOW_DATA_DIR : 直接指定 CP2K data 目录（最高优先级）
- CP2K_DATA_DIR     : CP2K 自带的 data 目录变量（安装脚本一般已设置）
- CP2KFLOW_MULTIWFN : Multiwfn 可执行名/路径（默认 Multiwfn）
- CP2KFLOW_TM_TABLE : 覆盖/补充过渡金属 MAG、U 的 JSON 文件路径
- CP2KFLOW_WALLTIME : Slurm 默认墙钟时间（默认 120:00:00）
"""

import glob
import json
import os

DATA_DIR_ENV = "CP2KFLOW_DATA_DIR"
CP2K_DATA_DIR_ENV = "CP2K_DATA_DIR"
MULTIWFN_ENV = "CP2KFLOW_MULTIWFN"
TM_TABLE_ENV = "CP2KFLOW_TM_TABLE"
WALLTIME_ENV = "CP2KFLOW_WALLTIME"

DEFAULT_MULTIWFN = "Multiwfn"
DEFAULT_WALLTIME = "120:00:00"

UZH_BASIS = "BASIS_MOLOPT_UZH"
UZH_POTENTIAL = "POTENTIAL_UZH"
GTH_BASIS = "BASIS_MOLOPT"
GTH_POTENTIAL = "POTENTIAL"

#: 过渡金属初始磁矩（≈未成对电子数）与 Hubbard U [eV] 的默认黄金值。
#: 可用 CP2KFLOW_TM_TABLE 指向 JSON 覆盖（只覆盖同名元素）。
DEFAULT_TM_TABLE = {
    "SC": {"MAG": 1.0, "U": 1.5}, "TI": {"MAG": 1.0, "U": 2.0}, "V":  {"MAG": 2.0, "U": 2.0},
    "CR": {"MAG": 4.0, "U": 2.5}, "MN": {"MAG": 5.0, "U": 3.0}, "FE": {"MAG": 4.0, "U": 3.0},
    "CO": {"MAG": 3.0, "U": 3.3}, "NI": {"MAG": 2.0, "U": 3.5}, "CU": {"MAG": 1.0, "U": 3.0},
    "ZN": {"MAG": 0.0, "U": 0.0}, "Y":  {"MAG": 1.0, "U": 1.5}, "ZR": {"MAG": 2.0, "U": 2.0},
    "NB": {"MAG": 3.0, "U": 1.5}, "MO": {"MAG": 3.0, "U": 0.0}, "TC": {"MAG": 5.0, "U": 1.0},
    "RU": {"MAG": 4.0, "U": 1.5}, "RH": {"MAG": 3.0, "U": 2.0}, "PD": {"MAG": 0.0, "U": 0.0},
    "AG": {"MAG": 1.0, "U": 1.0}, "CD": {"MAG": 0.0, "U": 0.0}, "LU": {"MAG": 0.0, "U": 0.0},
    "HF": {"MAG": 2.0, "U": 1.5}, "TA": {"MAG": 3.0, "U": 1.5}, "W":  {"MAG": 4.0, "U": 0.0},
    "RE": {"MAG": 5.0, "U": 1.0}, "OS": {"MAG": 4.0, "U": 1.5}, "IR": {"MAG": 3.0, "U": 2.0},
    "PT": {"MAG": 0.0, "U": 0.0}, "AU": {"MAG": 1.0, "U": 1.0}, "HG": {"MAG": 0.0, "U": 0.0},
}

_potential_cache = {}


class ConfigError(RuntimeError):
    """运行环境缺少必要配置（CP2K data 目录 / 基组势文件）。"""


# --------------------------------------------------------------------------
# CP2K data 目录
# --------------------------------------------------------------------------
def data_dir_candidates():
    """按优先级给出候选 data 目录（去重、去空）。"""
    cands = []
    for env in (DATA_DIR_ENV, CP2K_DATA_DIR_ENV):
        value = os.environ.get(env)
        if value:
            cands.append(value)
    conda = os.environ.get("CONDA_PREFIX")
    if conda:
        cands.extend([
            os.path.join(conda, "data"),
            os.path.join(conda, "share", "cp2k", "data"),
            os.path.join(conda, "share", "cp2k"),
        ])
    home = os.path.expanduser("~")
    patterns = [
        os.path.join(home, "conda3", "cp2k-*", "data"),
        os.path.join(home, "conda*", "cp2k-*", "data"),
        os.path.join(home, "software", "cp2k*", "data"),
        os.path.join(home, "cp2k*", "data"),
        "/opt/cp2k*/data",
        "/opt/cp2k*/share/cp2k/data",
        "/usr/local/share/cp2k/data",
        "/usr/share/cp2k/data",
    ]
    for pattern in patterns:
        cands.extend(sorted(glob.glob(pattern), reverse=True))
    seen = set()
    out = []
    for path in cands:
        if path and path not in seen:
            seen.add(path)
            out.append(path)
    return out


def find_cp2k_data_dir(candidates=None, required=GTH_BASIS):
    """返回包含 `required` 文件的 CP2K data 目录；找不到返回 None。"""
    for path in (data_dir_candidates() if candidates is None else candidates):
        if path and os.path.isfile(os.path.join(path, required)):
            return path
    return None


def resolve_basis_files(protocol="uzh", data_dir=None, candidates=None):
    """返回 (BASIS 文件绝对路径, POTENTIAL 文件绝对路径)。

    protocol: "uzh"（UZH 高精协议集）或 "gth"（传统 GTH 常规集）。
    """
    protocol = (protocol or "uzh").lower()
    if protocol in ("gth", "2", "traditional"):
        basis_name, potential_name = GTH_BASIS, GTH_POTENTIAL
    else:
        basis_name, potential_name = UZH_BASIS, UZH_POTENTIAL

    root = data_dir or find_cp2k_data_dir(candidates=candidates, required=basis_name)
    if root is None:
        raise ConfigError(
            "未能自动定位 CP2K data 目录（需要包含 "
            f"{basis_name} / {potential_name}）。\n"
            "       修法（任选其一）：\n"
            f"         · export {DATA_DIR_ENV}=/path/to/cp2k/data\n"
            f"         · source <cp2k>/tools/toolchain/install/setup  # 让 {CP2K_DATA_DIR_ENV} 生效\n"
            f"       （当前探测过的候选目录: {data_dir_candidates()[:6]} ...）"
        )

    basis_path = os.path.join(root, basis_name)
    potential_path = os.path.join(root, potential_name)
    missing = [p for p in (basis_path, potential_path) if not os.path.isfile(p)]
    if missing:
        raise ConfigError(
            f"data 目录 {root} 内缺少文件: {', '.join(os.path.basename(m) for m in missing)}\n"
            f"       UZH 协议集需要 BASIS_MOLOPT_UZH + POTENTIAL_UZH；"
            f"若你的 CP2K 未附带 UZH 集，请选择传统 GTH 协议集（选项 2）。"
        )
    return basis_path, potential_path


# --------------------------------------------------------------------------
# Multiwfn / 作业参数 / 过渡金属表
# --------------------------------------------------------------------------
def multiwfn_command():
    return os.environ.get(MULTIWFN_ENV) or DEFAULT_MULTIWFN


def default_walltime():
    return os.environ.get(WALLTIME_ENV) or DEFAULT_WALLTIME


def transition_metal_table():
    """返回一份可安全修改的过渡金属 {元素: {"MAG": .., "U": ..}} 拷贝。"""
    table = {elem: dict(values) for elem, values in DEFAULT_TM_TABLE.items()}
    override_path = os.environ.get(TM_TABLE_ENV)
    if not override_path:
        return table
    try:
        with open(override_path, "r", encoding="utf-8") as fh:
            override = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"  ⚠️  {TM_TABLE_ENV}={override_path} 读取失败（{exc}），沿用内置默认表。")
        return table
    if not isinstance(override, dict):
        print(f"  ⚠️  {TM_TABLE_ENV} 内容必须是 {{元素: {{'MAG':..,'U':..}}}} 形式，已忽略。")
        return table
    for elem, values in override.items():
        if isinstance(values, dict):
            table.setdefault(elem.upper(), {}).update(values)
    return table


# --------------------------------------------------------------------------
# 从 POTENTIAL 文件解析价电子数（补 BASIS_SET 缺 -qN 后缀的兜底）
# --------------------------------------------------------------------------
def parse_potential_valence(path):
    """解析 CP2K POTENTIAL 文件，返回 {元素: 价电子数}（带 mtime 缓存）。

    文件里每条形如 `Fe GTH-PBE-q16` / `Fe GTH-PBE-q16 GTH-PBE-q8`，
    取第一个 -qN 作为该元素默认价电子数。
    """
    if not path or not os.path.isfile(path):
        return {}
    try:
        stamp = os.path.getmtime(path)
    except OSError:
        return {}
    cached = _potential_cache.get(path)
    if cached and cached[0] == stamp:
        return cached[1]

    table = {}
    with open(path, "r", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            line = line.split("#")[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            elem = parts[0].upper()
            if elem in table:
                continue
            for token in parts[1:]:
                low = token.lower()
                if "-q" in low:
                    digits = low.rsplit("-q", 1)[1]
                    if digits.isdigit():
                        table[elem] = int(digits)
                        break
    _potential_cache[path] = (stamp, table)
    return table


def fill_missing_valence(kinds, potential_file):
    """用 POTENTIAL 文件补全 kinds 中缺失的价电子数；返回被补上的元素列表。"""
    missing = [name for name, info in kinds.items() if info.q is None]
    if not missing or not potential_file:
        return []
    table = parse_potential_valence(potential_file)
    if not table:
        return []
    filled = []
    for name in missing:
        q = table.get(name.upper())
        if q is not None:
            kinds[name].q = q
            filled.append(name)
    return filled
