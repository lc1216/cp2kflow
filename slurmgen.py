"""🖥 脚本层：提交脚本的**生成**与**改写**（唯一写作业脚本的地方）。

本模块是原 `core/slurmgen.py`（内置 profile 的生成器）与原 `core/slurm.py` 的**改写层**
合并后的产物：两者都是"脚本层"的机械动作——读母版/配方 → 产出一份给人看也能手工改的
bash 文件——与"调度层"（提交、查状态、等待）无关。调度层已并入 `ui.py`，
因此 `core/` 里不再有任何 Slurm 知识（见 `tests/test_layering.py`）。

它**不提交作业**（提交是 `ui` 的事），只产出脚本。

为什么要有这个模块
-----------------
原先所有工作流都要求当前目录**已存在** `cp2k_slurm.sh`：不存在就静默跳过提交，
换机器/换队列时还得手工准备母版。本模块把"经过实战验证的提交脚本"内置成
profile（CPU / GPU），按需就地生成，同时保留"已有母版就改写、保留你的自定义"的行为。

改写层（Phase 3）此前同一件事在 5 处各写了一遍，行为还互不一致：
  - restart.py  : 漏 append，INPUT_FILE 整行被吃掉
  - esc.py      : 正则强制要求引号，`INPUT_FILE=aimd.inp` 静默不替换
  - neb.py / aimd_single.py / aimd_grad.py: 缺 -t 时插到第 1 行后面

profile 覆盖
-----------
**本地 profile 文件（自动读取，无需任何开关）**，优先级由低到高：

1. 内置默认（`DEFAULT_PROFILES`）；
2. 用户级 `<配置目录>/cp2kflow/profiles.json`
   （配置目录 = `$XDG_CONFIG_HOME`，未设置时 Windows 用 `%APPDATA%`，其余用 `~/.config`）；
3. 目录级 `<目标目录>/cp2kflow.profiles.json`（`slurm` 的位置参数，未给时为 `.`）；
4. 运行时选项 `slurm_profiles` 指向的显式 JSON
   （交互运行时由执行向导在"会生成提交脚本"的命令里以 y/N 询问；已取消的环境变量
   `CP2KFLOW_SLURM_PROFILES` 不再被读取）。

合并是**按 profile、按字段**的：文件可以只覆盖 `mem`，其余字段继承内置值；也可以
新增 profile 名。未知字段、未知结构、坏 JSON 一律**报错**（消息里列出合法字段与文件路径），
绝不静默忽略。例如::

    {
      "cpu": {"partition": "normal", "account": "myproj", "ntasks_per_node": 32},
      "gpu": {"partition": "gpu", "gres": "gpu:2", "cpus_per_task": 32},
      "test": {"partition": "debug", "walltime": "00:30:00", "ntasks_per_node": 8}
    }

其余可覆盖项见 `SlurmProfile`；路径类（CP2K_BIN / data 目录 / source 行）默认由
`core/config.py` 的自动探测结果推导，其中 CP2K 可执行文件路径由运行时选项 `cp2k_bin` 覆盖
（交互运行时由执行向导在"会生成提交脚本"的命令里以 y/N 询问；已取消的环境变量
`CP2KFLOW_CP2K_BIN` 不再被读取）。

用法::

    slurmgen.write_slurm_script("cp2k_slurm.sh", "sub/cp2k_slurm.sh",
                                input_file="aimd.inp", output_file="aimd.out",
                                walltime="48:00:00", job_name="cp2k_md")
    target, action = slurmgen.ensure_script("sub", input_file="aimd.inp",
                                            output_file="aimd.out", profile="gpu")
"""

import json
import os
import re
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Sequence, Tuple

from core import config
from core.config import default_walltime

#: 默认作业脚本名（唯一一处定义；`ui.plan_submission` 也引用它作为默认值）。
DEFAULT_SCRIPT = "cp2k_slurm.sh"

#: 已取消的环境变量名（保留常量只为兼容与报错措辞；读取走运行时选项 slurm_profiles）。
PROFILES_ENV = config.SLURM_PROFILES_ENV
#: 已取消的环境变量名（保留常量只为兼容与报错措辞；读取走运行时选项 cp2k_bin）。
BIN_ENV = config.CP2K_BIN_ENV

_COMMENT_COLUMN = 33

_TIME_RE = re.compile(r'^\s*#SBATCH\s+(?:-t|--time=)\s*(\S+)')
_JOB_RE = re.compile(r'^\s*#SBATCH\s+(?:-J|--job-name=)\s*(\S+)')
_SBATCH_RE = re.compile(r'^\s*#SBATCH\b')


# =========================================================================
# 📝 改写层：母版脚本 → 目标脚本（唯一的实现）
# =========================================================================
def read_walltime(lines, default=None):
    """从脚本行里读出 #SBATCH -t/--time= 的值。"""
    for line in lines:
        m = _TIME_RE.match(line)
        if m:
            return m.group(1)
    return default if default is not None else default_walltime()


def read_task_count(lines, default=1):
    """推断提交脚本申请的 MPI 进程总数。

    优先 `--ntasks`/`-n`；否则 `--ntasks-per-node × (--nodes 或 -N)`；都没有则用 default。
    （旧实现只看 --ntasks-per-node，多节点或 --ntasks 写法会把 NPROC_REP 算错。）
    """
    text = "".join(lines)
    m = re.search(r'^\s*#SBATCH\s+(?:--ntasks=|--ntasks\s+|-n\s+)(\d+)', text, re.M)
    if m:
        return int(m.group(1))
    per_node = re.search(r'^\s*#SBATCH\s+--ntasks-per-node=(\d+)', text, re.M)
    if per_node:
        nodes = re.search(r'^\s*#SBATCH\s+(?:--nodes=|-N\s+)(\d+)', text, re.M)
        return int(per_node.group(1)) * (int(nodes.group(1)) if nodes else 1)
    return default


def normalize_walltime(raw, default=None):
    """'48' → '48:00:00'；空串 → 默认值；其它原样返回（如 '2-00:00:00'）。"""
    default = default or default_walltime()
    raw = (raw or "").strip()
    if not raw:
        return default
    if raw.isdigit():
        return f"{raw}:00:00"
    return raw


def _indent_of(line):
    return " " * (len(line) - len(line.lstrip()))


def rewrite_slurm_script(lines, input_file=None, output_file=None, walltime=None,
                         job_name=None):
    """改写提交脚本行，返回新行列表。

    - INPUT_FILE / OUTPUT_FILE：命中 `VAR=` 则整行替换（保留缩进），否则补插。
    - walltime / job_name：命中 `#SBATCH -t|--time=` / `#SBATCH -J|--job-name=` 则替换，否则补插。
    - walltime 会先经 normalize_walltime（"48" → "48:00:00"），避免写出 Slurm 解释成 48 分钟的值。
    - 补插位置：
        · #SBATCH 指令 → 追加在 #SBATCH 段末尾（Slurm 要求指令在首个命令之前）
        · 变量声明     → 紧贴模板中已有的 INPUT_FILE/OUTPUT_FILE（保持两者相邻且 INPUT 在前）；
                         模板里一个都没有时才跟在 #SBATCH 段之后
    """
    if walltime is not None:
        walltime = normalize_walltime(walltime)

    new_lines = []
    seen = {"input": False, "output": False, "time": False, "job": False}

    for line in lines:
        if input_file is not None and re.match(r'^\s*INPUT_FILE\s*=', line):
            new_lines.append(f'{_indent_of(line)}INPUT_FILE="{input_file}"\n')
            seen["input"] = True
            continue
        if output_file is not None and re.match(r'^\s*OUTPUT_FILE\s*=', line):
            new_lines.append(f'{_indent_of(line)}OUTPUT_FILE="{output_file}"\n')
            seen["output"] = True
            continue
        if walltime is not None and _TIME_RE.match(line):
            new_lines.append(f'#SBATCH -t {walltime}\n')
            seen["time"] = True
            continue
        if job_name is not None and _JOB_RE.match(line):
            new_lines.append(f'#SBATCH -J {job_name}\n')
            seen["job"] = True
            continue
        new_lines.append(line)

    def _after_sbatch(rows):
        pos = 0
        for i, row in enumerate(rows):
            if row.startswith("#!") or _SBATCH_RE.match(row):
                pos = i + 1
        return pos

    batch_inject = []
    if walltime is not None and not seen["time"]:
        batch_inject.append(f'#SBATCH -t {walltime}\n')
    if job_name is not None and not seen["job"]:
        batch_inject.append(f'#SBATCH -J {job_name}\n')
    if batch_inject:
        pos = _after_sbatch(new_lines)
        new_lines[pos:pos] = batch_inject

    var_inject = []
    if input_file is not None and not seen["input"]:
        var_inject.append(f'INPUT_FILE="{input_file}"\n')
    if output_file is not None and not seen["output"]:
        var_inject.append(f'OUTPUT_FILE="{output_file}"\n')
    if var_inject:
        var_index = [i for i, row in enumerate(new_lines)
                     if re.match(r'^\s*(INPUT_FILE|OUTPUT_FILE)\s*=', row)]
        if var_index:
            # 只缺一个时：缺 INPUT 就插到已有 OUTPUT 之前，缺 OUTPUT 就插到已有 INPUT 之后
            pos = var_index[0] if not seen["input"] else var_index[-1] + 1
        else:
            pos = _after_sbatch(new_lines)
        new_lines[pos:pos] = var_inject

    return new_lines


def write_slurm_script(src_path, dst_path, *, input_file=None, output_file=None,
                       walltime=None, job_name=None, dry_run=False):
    """读 src_path → 改写 → 写 dst_path；返回 (dst_path, lines)。"""
    with open(src_path, "r", encoding="utf-8", errors="ignore") as fh:
        lines = fh.readlines()
    new_lines = rewrite_slurm_script(lines, input_file=input_file, output_file=output_file,
                                     walltime=walltime, job_name=job_name)
    if not dry_run:
        with open(dst_path, "w", encoding="utf-8") as fh:
            fh.writelines(new_lines)
    return dst_path, new_lines


# =========================================================================
# 🧪 profile：内置 CPU/GPU 配方 + JSON 覆盖
# =========================================================================
@dataclass
class SlurmProfile:
    """一个提交脚本配方。None 表示"按 config 自动推导"。"""
    name: str = "cpu"
    partition: str = "debug"
    account: str = "admin"
    nodes: int = 1
    ntasks_per_node: int = 64
    cpus_per_task: int = 2
    mem: str = "440G"
    walltime: str = "120:00:00"
    job_name: str = "cp2k"
    gres: Optional[str] = None                  # 例如 "gpu:1"
    launcher: str = "mpirun"                    # mpirun | srun
    output_pattern: str = "%j.out"
    error_pattern: str = "%j.err"
    cp2k_bin: Optional[str] = None
    cp2k_data_dir: Optional[str] = None
    env_sources: Optional[Tuple[str, ...]] = None   # None → 自动推导
    extra_exports: Tuple[str, ...] = ()             # 额外的 export 行
    omp_stacksize: str = "512M"
    header_comment: str = ""


DEFAULT_PROFILES: Dict[str, SlurmProfile] = {
    "cpu": SlurmProfile(
        name="cpu",
        gres=None,
        header_comment="MPI+OpenMP 混合并行（.psmp）",
    ),
    "gpu": SlurmProfile(
        name="gpu",
        ntasks_per_node=1,
        cpus_per_task=16,
        gres="gpu:1",
        header_comment="CP2K-GPU 异构（1 MPI 进程 + 16 OpenMP 线程喂满显卡）",
    ),
}


# --------------------------------------------------------------------------
# 本地 profile 文件（自动读取）
# --------------------------------------------------------------------------
#: 目录级 profile 文件名（放在命令操作的目标目录里，自动读取）。
LOCAL_PROFILES_NAME = "cp2kflow.profiles.json"
#: 用户级 profile 文件相对配置目录的位置。
USER_PROFILES_SUBPATH = os.path.join("cp2kflow", "profiles.json")


class ProfileError(ValueError):
    """profile JSON 结构错误（未知字段 / 未知结构 / 坏 JSON）。

    刻意**不**静默忽略：profile 直接决定提交脚本里的 `#SBATCH` 资源，写错一个字段
    却悄悄回退到内置值，用户会在错误的队列/内存上排队。消息里必须给出文件路径与合法字段。
    """


def user_config_dir():
    """用户级配置目录（一条规则，三档回退，便于文档只写一句）。

    1. `$XDG_CONFIG_HOME` 已设置 → 用它；
    2. 否则 Windows 上 `%APPDATA%` 已设置 → 用它；
    3. 否则 `~/.config`。
    """
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return os.path.abspath(os.path.expanduser(xdg))
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return os.path.abspath(os.path.expanduser(appdata))
    return os.path.abspath(os.path.join(os.path.expanduser("~"), ".config"))


def user_profiles_path():
    """用户级 profile 文件的绝对路径（**不检查是否存在**，便于测试注入）。"""
    return os.path.join(user_config_dir(), USER_PROFILES_SUBPATH)


def local_profiles_path(target_dir="."):
    """目录级 profile 文件的绝对路径（**不检查是否存在**）。"""
    return os.path.abspath(os.path.join(target_dir, LOCAL_PROFILES_NAME))


def _legal_fields():
    return ", ".join(sorted(SlurmProfile.__dataclass_fields__))


def _validated_entries(path, data):
    """校验一份 JSON 的**结构**（顶层、profile 形状、未知字段），返回原字典。"""
    legal = _legal_fields()
    if not isinstance(data, dict):
        raise ProfileError(
            f"profile 文件 {path} 的内容必须是 {{profile名: {{字段: 值}}}} 形式的 JSON 对象；"
            f"合法字段: {legal}")
    for name, values in data.items():
        if not isinstance(values, dict):
            raise ProfileError(
                f"profile 文件 {path} 中 [{name}] 的值必须是 {{字段: 值}} 对象，"
                f"实际是 {type(values).__name__}；合法字段: {legal}")
        unknown = sorted(set(values) - set(SlurmProfile.__dataclass_fields__))
        if unknown:
            raise ProfileError(
                f"profile 文件 {path} 中 [{name}] 含无法识别的字段: {', '.join(unknown)}；"
                f"合法字段: {legal}")
    return data


def _read_profile_file(path):
    """读并校验一个 profile JSON；任何错误都抛 ProfileError（消息里带路径）。"""
    try:
        # utf-8-sig：Windows 记事本 / PowerShell 5.1 写出的 BOM 不该让配置文件失效。
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ProfileError(
            f"profile 文件 {path} 读取失败（{exc}）；合法字段: {_legal_fields()}") from exc
    return _validated_entries(path, data)


def profile_files(target_dir="."):
    """本次会自动读取的本地 profile 文件（用户级 → 目录级，已去重，绝对路径）。"""
    found = []
    user = os.path.abspath(user_profiles_path())
    if os.path.isfile(user):
        found.append(user)
    local = local_profiles_path(target_dir)
    if os.path.isfile(local) and local != user:
        found.append(local)
    return found


def _local_profile_layers(target_dir="."):
    """[(path, 已校验的 {profile: {字段: 值}})]，低 → 高优先级。"""
    return [(path, _read_profile_file(path)) for path in profile_files(target_dir)]


def _apply_entries(table, entries):
    """把一份已校验的条目按字段合并进 table，返回 (被覆盖的名字, 新增的名字)。"""
    overridden, added = [], []
    for name, values in entries.items():
        base = table.get(name)
        if base is None:
            base = SlurmProfile(name=name)
            added.append(name)
        else:
            overridden.append(name)
        # `name` 由 profile 的键决定，文件里写同名字段也不允许把它改掉。
        fields = {k: v for k, v in values.items() if k != "name"}
        if "env_sources" in fields and fields["env_sources"] is not None:
            fields["env_sources"] = tuple(fields["env_sources"])
        if "extra_exports" in fields and fields["extra_exports"] is not None:
            fields["extra_exports"] = tuple(fields["extra_exports"])
        table[name] = replace(base, name=name, **fields)
    return overridden, added


def announce_profile_sources(target_dir=".") -> None:
    """打印本次自动加载的本地 profile 文件（**没有文件就零输出**）。

    每个文件一行，写明绝对路径与实际影响（覆盖了哪些 profile / 新增了哪些）。
    这是"来源可见"而不是魔法：用户能一眼看出 `/path/cp2kflow.profiles.json`
    正在悄悄改提交脚本。
    """
    table = {name: replace(profile) for name, profile in DEFAULT_PROFILES.items()}
    for path, entries in _local_profile_layers(target_dir):
        overridden, added = _apply_entries(table, entries)
        parts = []
        if overridden:
            parts.append("覆盖: " + "、".join(overridden))
        if added:
            parts.append("新增: " + "、".join(added))
        detail = "；".join(parts) if parts else "未定义任何 profile"
        print(f"  ➔ [profile] 已加载 {path}（{detail}）")


def _json_profiles():
    """显式运行时选项 `slurm_profiles` 指向的 JSON（已校验；未设置时返回 {}）。"""
    path = config.runtime_option("slurm_profiles")
    if not path:
        return {}
    return _read_profile_file(os.path.abspath(os.path.expanduser(path)))


def profiles(target_dir=".") -> Dict[str, SlurmProfile]:
    """内置 profile + 本地文件 + 显式 JSON 覆盖（返回副本，可安全修改）。

    优先级（低 → 高）：内置默认 < 用户级文件 < 目录级文件 < 运行时选项 `slurm_profiles`。
    合并按 profile、按字段进行：没写的字段继承下一层。
    """
    table = {name: replace(profile) for name, profile in DEFAULT_PROFILES.items()}
    for path, entries in _local_profile_layers(target_dir):
        _apply_entries(table, entries)
    _apply_entries(table, _json_profiles())
    return table


def get_profile(name="cpu", target_dir=".", **overrides) -> SlurmProfile:
    table = profiles(target_dir)
    base = table.get(name)
    if base is None:
        print(f"  ⚠️  未定义 profile [{name}]，可用: {', '.join(sorted(table))}；已回退到 cpu。")
        base = table.get("cpu", SlurmProfile())
    fields = {k: v for k, v in overrides.items() if v is not None and k in SlurmProfile.__dataclass_fields__}
    return replace(base, **fields)


# --------------------------------------------------------------------------
# 路径推导
# --------------------------------------------------------------------------
def cp2k_root(data_dir=None):
    """由 data 目录反推 CP2K 安装根目录（<root>/data）。"""
    root = data_dir if data_dir is not None else config.find_cp2k_data_dir()
    if not root:
        return None
    return os.path.dirname(os.path.abspath(root))


def resolve_cp2k_binary(profile, data_dir=None):
    """按 运行时选项 `cp2k_bin` → profile → 常见布局 → PATH 的顺序定位 cp2k 可执行文件。

    已取消的环境变量 `CP2KFLOW_CP2K_BIN` **不再被读取**（设了只会在命令开始时被点名警告）。
    """
    override = config.runtime_option("cp2k_bin") or profile.cp2k_bin
    if override:
        return override
    root = cp2k_root(data_dir or profile.cp2k_data_dir)
    local = [os.path.join(root, "exe", "local", "cp2k.psmp"),
             os.path.join(root, "exe", "local", "cp2k.popt")] if root else []
    cuda = [os.path.join(root, "build", "bin", "cp2k.psmp")] if root else []
    # GPU 构建通常落在 build/bin（CUDA 版），CPU 构建落在 exe/local
    candidates = (cuda + local) if profile.name == "gpu" else (local + cuda)
    for path in candidates:
        if os.path.isfile(path):
            return path
    if candidates:
        return candidates[0]
    return "cp2k.psmp"


def resolve_env_sources(profile, data_dir=None):
    """推导 `source ...` 环境加载行。"""
    if profile.env_sources is not None:
        return list(profile.env_sources)
    root = cp2k_root(data_dir or profile.cp2k_data_dir)
    lines = []
    if profile.name == "gpu":
        lines.append("$HOME/switch_mpi.sh 5.0")
    if root:
        lines.append(os.path.join(root, "tools", "toolchain", "install", "setup"))
    return lines


# --------------------------------------------------------------------------
# 渲染
# --------------------------------------------------------------------------
def _sbatch(directive, value=None, comment=""):
    """渲染一行 #SBATCH；注释对齐到第 33 列（与原脚本格式一致）。"""
    text = directive if value in (None, "") else f"{directive} {value}"
    line = f"#SBATCH {text}"
    if comment:
        line = f"{line:<{_COMMENT_COLUMN}}# {comment}"
    return line + "\n"


def render(profile, input_file="cp2k.inp", output_file="cp2k.out", job_name=None):
    """按 profile 渲染一份完整的提交脚本（返回文本）。"""
    if job_name:
        profile = replace(profile, job_name=job_name)
    data_dir = profile.cp2k_data_dir or config.find_cp2k_data_dir()
    binary = resolve_cp2k_binary(profile, data_dir)
    sources = resolve_env_sources(profile, data_dir)
    walltime = normalize_walltime(profile.walltime)

    out = ["#!/bin/bash\n"]
    if profile.header_comment:
        out.append(f"# {profile.header_comment}\n")
    out.append(_sbatch("-p", profile.partition, "分区（队列）"))
    out.append(_sbatch("-A", profile.account, "账户/项目名"))
    out.append(_sbatch("-N", profile.nodes, "节点数"))
    out.append(_sbatch(f"--ntasks-per-node={profile.ntasks_per_node}", None,
                       f"MPI 进程数（{profile.ntasks_per_node} 个独立计算块）"))
    out.append(_sbatch(f"--cpus-per-task={profile.cpus_per_task}", None,
                       f"每个 MPI 进程的 OpenMP 线程数"
                       f"（共 {profile.ntasks_per_node * profile.cpus_per_task} 线程）"))
    if profile.gres:
        out.append(_sbatch(f"--gres={profile.gres}", None, "GPU 资源"))
    out.append(_sbatch(f"--mem={profile.mem}", None, "内存申请"))
    out.append(_sbatch("-t", walltime, "时间限制"))
    out.append(_sbatch("-J", profile.job_name, "作业名称"))
    out.append(_sbatch("-o", profile.output_pattern))
    out.append(_sbatch("-e", profile.error_pattern))
    out.append("\n")

    out.append("# ==========================================\n")
    out.append("# 1. 安全清理机制：防僵尸进程与内存泄漏\n")
    out.append("# ==========================================\n")
    out.append("""CP2KFLOW_CLEANED=0
cleanup() {
    local exit_code=$?
    if [ "$CP2KFLOW_CLEANED" = "1" ]; then
        return "$exit_code"
    fi
    CP2KFLOW_CLEANED=1
    trap - EXIT SIGINT SIGTERM
    echo "========================================"
    echo "作业于 $(date) 捕获到结束/中断信号"
    echo "正在清理底层 CP2K 子进程，释放节点内存..."
    pkill -P $$
    echo "清理完毕。退出码: $exit_code"
    echo "========================================"
    exit "$exit_code"
}
trap cleanup EXIT
trap 'exit 130' SIGINT
trap 'exit 143' SIGTERM

""")
    out.append("# ==========================================\n")
    out.append("# 2. 核心环境与内存解锁\n")
    out.append("# ==========================================\n")
    out.append("# 无限制释放栈内存，防止波函数计算时段错误崩溃\n")
    out.append("ulimit -s unlimited\n")
    for src in sources:
        out.append(f"source {src}\n")
    out.append("\n")

    out.append("# ==========================================\n")
    out.append("# 3. 混合并行 (MPI+OpenMP) 满载优化策略\n")
    out.append("# ==========================================\n")
    out.append("export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK\n")
    out.append("export OMP_PLACES=cores\n")
    out.append("export OMP_PROC_BIND=close\n")
    out.append(f"export OMP_STACKSIZE={profile.omp_stacksize}          # 给多线程分配充足的栈空间\n")
    out.append("export MKL_NUM_THREADS=1          # 压制底层数学库的抢核行为\n")
    out.append("export OPENBLAS_NUM_THREADS=1\n")
    if profile.name == "gpu":
        out.append('export LDFLAGS="-Wl,-rpath,/opt/rh/gcc-toolset-13/root/usr/lib64'
                   ' -L/opt/rh/gcc-toolset-13/root/usr/lib64"\n')
    if data_dir:
        out.append(f'export CP2K_DATA_DIR="{data_dir}"\n')
    else:
        out.append('# export CP2K_DATA_DIR="/path/to/cp2k/data"   # 未能自动探测，按需取消注释\n')
    for line in profile.extra_exports:
        out.append(f"export {line}\n")
    out.append("\n")

    out.append("# ==========================================\n")
    out.append("# 4. 任务调度与执行\n")
    out.append("# ==========================================\n")
    out.append(f'CP2K_BIN="{binary}"\n')
    out.append("\n")
    out.append(f'INPUT_FILE="{input_file}"\n')
    out.append(f'OUTPUT_FILE="{output_file}"\n')
    out.append("\n")
    out.append("""# 运行前文件存在性检查 (防呆设计)
if [ ! -f "$INPUT_FILE" ]; then
    echo "❌ 严重错误: 找不到输入文件 $INPUT_FILE ！！！"
    exit 1
fi

echo "🚀 开始执行 CP2K 任务..."
echo "节点: $SLURM_NODELIST | 调度模式: $SLURM_NTASKS MPI x $OMP_NUM_THREADS OpenMP"
""")
    if profile.launcher == "srun":
        out.append('srun "$CP2K_BIN" -i "$INPUT_FILE" -o "$OUTPUT_FILE"\n')
    else:
        out.append('mpirun -np $SLURM_NTASKS "$CP2K_BIN" -i "$INPUT_FILE" -o "$OUTPUT_FILE"\n')
    out.append('\necho "✅ 任务顺利结束于: $(date)"\n')
    return "".join(out)


def describe_resources(profile):
    """一行"生效资源"摘要：生成提交脚本后给用户肉眼核对（字段名即 `SlurmProfile` 的字段）。"""
    text = (f"   资源       = 分区 {profile.partition} | 账户 {profile.account}"
            f" | {profile.nodes} 节点 × {profile.ntasks_per_node} MPI × {profile.cpus_per_task} 线程"
            f" | {profile.mem} | {normalize_walltime(profile.walltime)}")
    if profile.gres:
        text += f" | GPU {profile.gres}"
    return text


def write_script(path, profile, input_file="cp2k.inp", output_file="cp2k.out",
                 job_name=None, dry_run=False):
    """渲染并写盘；返回 (path, rendered_text)。"""
    text = render(profile, input_file=input_file, output_file=output_file, job_name=job_name)
    if not dry_run:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(path, 0o755)
    return path, text


# --------------------------------------------------------------------------
# 工作流统一入口
# --------------------------------------------------------------------------
def ensure_script(work_dir=".", input_file="cp2k.inp", output_file="cp2k.out", *,
                  profile="cpu", walltime=None, job_name=None, prefer_existing=True,
                  dry_run=False, source_dir=None):
    """保证 work_dir 下有一份可用的提交脚本；返回 (脚本路径, 动作)。

    动作: "reused"（已存在且原样可用）/ "rewritten"（在已有母版上改写，保留自定义）/
          "generated"（内置 profile 现场生成）。
    """
    target = os.path.join(work_dir, DEFAULT_SCRIPT)
    source = os.path.join(source_dir, DEFAULT_SCRIPT) if source_dir else target

    if prefer_existing and os.path.exists(source):
        write_slurm_script(source, target, input_file=input_file, output_file=output_file,
                           walltime=walltime, job_name=job_name, dry_run=dry_run)
        return target, "rewritten"

    # 只有"真的要用 profile 现场生成"时才报告来源：改写既有母版时 profile 不参与，
    # 打印它会变成噪声。
    announce_profile_sources(work_dir)
    prof = get_profile(profile, target_dir=work_dir)
    if walltime:
        prof = replace(prof, walltime=walltime)
    if job_name:
        prof = replace(prof, job_name=job_name)
    write_script(target, prof, input_file=input_file, output_file=output_file, dry_run=dry_run)
    print(describe_resources(prof))
    return target, "generated"
