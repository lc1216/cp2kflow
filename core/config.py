"""⚙️ 运行环境配置：CP2K 数据目录、Multiwfn 启动方式、过渡金属默认 MAG/U。

设计原则
--------
1. **不再硬编码 `/home/user/conda3/cp2k-2025.1/data`**：按优先级自动探测，
   并把探测结果打印出来，换机器/换版本不需要改代码。
2. 顺序：显式参数 > 运行时选项 `data_dir` > `$CONDA_PREFIX` 相关布局
   > 常见安装路径 glob。
3. 找不到时抛 `ConfigError`，消息里直接给出"照做即可"的修法。

运行时选项（取代已取消的环境变量）
----------------------------------
用户可见的 8 个环境变量已**取消**：CLI 在每条命令开始时逐个点名警告并**忽略**它们
（`CANCELLED_ENV_VARS` 是那张对照表，绝不允许静默吞掉）。逐条对照（权威版见
`docs/commands.md` 的「运行时选项（已取消环境变量）」）：

- `CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` → CLI 在真的会消费 data 目录的命令里
  （自己解析基组/势文件的 `cell`/`dos`，以及会生成提交脚本、脚本里要
  `export CP2K_DATA_DIR` 的 `neb`/`neb3`/`aimd_*`/`restart` 接力分支）
  **自动探测失败时**才问，回车 = 跳过（生成的提交脚本里仍写路径占位）；
  运行时选项 `data_dir`。
- `CP2KFLOW_MULTIWFN` → CLI 在 `cell`/`geo`/`dos`/`neb` 里**默认 Multiwfn 不在 PATH 上时**
  才问；运行时选项 `multiwfn`。
- `CP2KFLOW_WALLTIME` → 改用 `neb`/`aimd_*` 里既有的 Slurm 墙钟提问（回车 = 默认值）；
  运行时选项 `walltime`。
- `CP2KFLOW_TM_TABLE` → CLI 在 `cell`/`dos` 里以 y/N 询问是否用自定义表（默认 N）；
  运行时选项 `tm_table`。
- `CP2KFLOW_SLURM_PROFILES` → CLI 在会生成提交脚本的命令（`dos`/`neb`/`neb3`/`aimd_*`/
  `restart`/`slurm`）里以 y/N 询问（默认 N）；运行时选项 `slurm_profiles`。
- `CP2KFLOW_DEBUG` → 彻底取消：未处理异常**总是**打印完整堆栈，不需要任何开关。
- `CP2KFLOW_LEGACY_POSCAR` → 改用 `geo` 里既有的"是否让松弛结构覆盖 POSCAR"提问（默认否），
  脚本/CI 走 `spec` 的 `options.legacy_poscar`。
- `CP2KFLOW_CP2K_BIN` → CLI 在会生成提交脚本的命令里以 y/N 询问（默认 N，回车 = 沿用
  profile / 自动探测）；运行时选项 `cp2k_bin`。

`spec` 的 `options` 里直接写运行时选项名即可（`cli/spec.py` 会把它们路由到这里，
只在本次运行内生效）；脚本里也可以直接调用 `set_runtime_option(name, value)`。
**本模块一律不读这些环境变量**，因此选项未设置时的行为与旧版"变量没设"时完全一致。
"""

import glob
import json
import os
from dataclasses import dataclass, fields
from typing import Optional

#: 已取消的用户可见环境变量名（仅用于"大声点名"的迁移提示与报错措辞）。
DATA_DIR_ENV = "CP2KFLOW_DATA_DIR"
CP2K_DATA_DIR_ENV = "CP2K_DATA_DIR"
MULTIWFN_ENV = "CP2KFLOW_MULTIWFN"
TM_TABLE_ENV = "CP2KFLOW_TM_TABLE"
WALLTIME_ENV = "CP2KFLOW_WALLTIME"
SLURM_PROFILES_ENV = "CP2KFLOW_SLURM_PROFILES"
DEBUG_ENV = "CP2KFLOW_DEBUG"
LEGACY_POSCAR_ENV = "CP2KFLOW_LEGACY_POSCAR"
CP2K_BIN_ENV = "CP2KFLOW_CP2K_BIN"

#: 已取消的环境变量 → 一句"现在去哪设置"的迁移提示。
#: CLI 每条命令开始时逐个检查 os.environ：设了就打印一行并**忽略**（绝不静默）。
CANCELLED_ENV_VARS = {
    DATA_DIR_ENV: "现在按需在执行过程中询问（自动探测失败时才问，回车 = 跳过，"
                  "脚本里仍写路径占位）；脚本/CI 请用 spec 的 options.data_dir，"
                  "或 config.set_runtime_option('data_dir', ...)",
    CP2K_DATA_DIR_ENV: "本工具不再读取它：CP2K data 目录改由运行时选项 data_dir 提供"
                       "（spec 的 options.data_dir，或 config.set_runtime_option('data_dir', ...)）",
    MULTIWFN_ENV: "现在按需在执行过程中询问（默认 Multiwfn 不在 PATH 上时才问）；"
                  "脚本/CI 请用 spec 的 options.multiwfn，"
                  "或 config.set_runtime_option('multiwfn', ...)",
    WALLTIME_ENV: "现在改用各工作流里既有的 Slurm 墙钟提问（回车 = 默认 120:00:00）；"
                  "脚本/CI 请用 spec 的 options.walltime，"
                  "或 config.set_runtime_option('walltime', ...)",
    TM_TABLE_ENV: "现在按需在执行过程中询问（cell/dos 里 y/N 选择自定义表，默认 N）；"
                  "脚本/CI 请用 spec 的 options.tm_table，"
                  "或 config.set_runtime_option('tm_table', ...)",
    SLURM_PROFILES_ENV: "现在按需在执行过程中询问（会生成提交脚本的命令里 y/N 选择，默认 N）；"
                        "脚本/CI 请用 spec 的 options.slurm_profiles，"
                        "或 config.set_runtime_option('slurm_profiles', ...)",
    DEBUG_ENV: "已彻底取消：未处理异常现在**总是**打印完整堆栈，不需要任何开关",
    LEGACY_POSCAR_ENV: "现在按需在执行过程中询问（geo 的“是否让松弛结构覆盖 POSCAR”，默认否）；"
                       "脚本/CI 请用 spec 的 options.legacy_poscar",
    CP2K_BIN_ENV: "以前覆盖提交脚本里的 CP2K 可执行文件路径；现在按需在执行过程中询问"
                  "（会生成提交脚本的命令里先问 y/N，默认 N，答 y 再问路径）；"
                  "脚本/CI 请用 spec 的 options.cp2k_bin，"
                  "或 config.set_runtime_option('cp2k_bin', ...)",
}

DEFAULT_MULTIWFN = "Multiwfn"
DEFAULT_WALLTIME = "120:00:00"


# --------------------------------------------------------------------------
# 运行时选项（取代已取消的环境变量）
# --------------------------------------------------------------------------
@dataclass
class RuntimeOptions:
    """取代已取消环境变量的运行时选项；None = 未设置（行为与旧版一致）。"""
    data_dir: Optional[str] = None
    multiwfn: Optional[str] = None
    walltime: Optional[str] = None
    tm_table: Optional[str] = None
    slurm_profiles: Optional[str] = None
    cp2k_bin: Optional[str] = None


_RUNTIME_OPTIONS = RuntimeOptions()

#: 允许的运行时选项名（`spec` 的 options 与 `set_runtime_option` 共用同一张表）。
RUNTIME_OPTION_NAMES = tuple(field.name for field in fields(RuntimeOptions))


def _check_runtime_option_name(name):
    if name not in RUNTIME_OPTION_NAMES:
        raise ValueError(f"未知的运行时选项 {name!r}；可用: {', '.join(RUNTIME_OPTION_NAMES)}")


def set_runtime_option(name, value):
    """设置一个运行时选项，返回它**原来的值**（便于调用方用完恢复）。

    value=None 表示清除该选项；名字写错立刻抛 ValueError（绝不静默忽略）。
    """
    _check_runtime_option_name(name)
    previous = getattr(_RUNTIME_OPTIONS, name)
    setattr(_RUNTIME_OPTIONS, name, value)
    return previous


def runtime_option(name):
    """读取一个运行时选项（未设置时返回 None）。"""
    _check_runtime_option_name(name)
    return getattr(_RUNTIME_OPTIONS, name)


def clear_runtime_options():
    """清空全部运行时选项（测试与长驻进程用）。"""
    for name in RUNTIME_OPTION_NAMES:
        setattr(_RUNTIME_OPTIONS, name, None)


def runtime_options_snapshot():
    """返回当前全部运行时选项的字典拷贝（配合 `restore_runtime_options` 恢复现场）。"""
    return {name: getattr(_RUNTIME_OPTIONS, name) for name in RUNTIME_OPTION_NAMES}


def restore_runtime_options(snapshot):
    """按 `runtime_options_snapshot()` 的结果整体恢复。"""
    for name, value in dict(snapshot or {}).items():
        set_runtime_option(name, value)

UZH_BASIS = "BASIS_MOLOPT_UZH"
UZH_POTENTIAL = "POTENTIAL_UZH"
GTH_BASIS = "BASIS_MOLOPT"
GTH_POTENTIAL = "POTENTIAL"

#: 过渡金属初始磁矩（≈未成对电子数）与 Hubbard U [eV] 的默认黄金值。
#: 可用运行时选项 `tm_table` 指向 JSON 覆盖（只覆盖同名元素）。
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
    """按优先级给出候选 data 目录（去重、去空）。

    最高优先级是运行时选项 `data_dir`（交互提问或 `spec` 的 `options.data_dir` 设置）；
    已取消的环境变量 `CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` **不再被读取**。
    """
    cands = []
    explicit = runtime_option("data_dir")
    if explicit:
        cands.append(explicit)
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
            "         · 交互运行时在「CP2K data 目录」提问处填 /path/to/cp2k/data\n"
            "         · 脚本/CI：spec 的 options.data_dir，"
            "或 config.set_runtime_option(\"data_dir\", \"/path/to/cp2k/data\")\n"
            "         · 让 CP2K 的安装脚本生效（<cp2k>/tools/toolchain/install/setup）\n"
            f"       （已取消的环境变量 {DATA_DIR_ENV} / {CP2K_DATA_DIR_ENV} 不再被读取；\n"
            f"        当前探测过的候选目录: {data_dir_candidates()[:6]} ...）"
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
# Multiwfn / 作业参数 / 过渡金属表（一律走运行时选项，不读已取消的环境变量）
# --------------------------------------------------------------------------
def multiwfn_command():
    """Multiwfn 可执行名/路径（运行时选项 `multiwfn`，未设置时用默认名）。"""
    return runtime_option("multiwfn") or DEFAULT_MULTIWFN


def default_walltime():
    """Slurm 默认墙钟时间（运行时选项 `walltime`，未设置时 120:00:00）。"""
    return runtime_option("walltime") or DEFAULT_WALLTIME


def transition_metal_table():
    """返回一份可安全修改的过渡金属 {元素: {"MAG": .., "U": ..}} 拷贝。

    自定义表由运行时选项 `tm_table` 指向的 JSON 覆盖（只覆盖同名元素）。
    """
    table = {elem: dict(values) for elem, values in DEFAULT_TM_TABLE.items()}
    override_path = runtime_option("tm_table")
    if not override_path:
        return table
    try:
        with open(override_path, "r", encoding="utf-8") as fh:
            override = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"  ⚠️  自定义 MAG/U 表 {override_path} 读取失败（{exc}），沿用内置默认表。")
        return table
    if not isinstance(override, dict):
        print(f"  ⚠️  自定义 MAG/U 表内容必须是 {{元素: {{'MAG':..,'U':..}}}} 形式，已忽略。")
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
