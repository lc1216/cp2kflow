"""🟢 CP2KFLOW 命令行入口：命令行只剩**一个**开关。

    python cp2kflow.py <命令> [目录] [--no-submit]

其余控制（提交脚本配方 profile / 每波并行上限 / CI-NEB / NPT 定向 VIRIAL /
恢复次数 / 升级级别 / Slurm 状态 / 自旋·电荷·多重度 / CP2K data 目录 / Multiwfn /
自定义 MAG-U 表 / 自定义 profile …）一律**在执行过程中提问**：
每次都打印可接受的取值并给出默认值，回车即默认，因此"一路回车"与旧版默认行为一致。

用户可见的 8 个环境变量已**取消**（`CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` /
`CP2KFLOW_MULTIWFN` / `CP2KFLOW_WALLTIME` / `CP2KFLOW_TM_TABLE` /
`CP2KFLOW_SLURM_PROFILES` / `CP2KFLOW_DEBUG` / `CP2KFLOW_LEGACY_POSCAR` /
`CP2KFLOW_CP2K_BIN`）：
设了就在命令开始时逐个**大声点名并忽略**，代替它们的是下面的按需提问。
脚本/CI 请走 `spec` 的 options（含同名运行时选项），那是唯一的非交互通道。

哪些提问"按需才问"（回车 = 保持现状）：
- **CP2K data 目录**：只在自动探测失败、且这条命令真的会用到它时才问——即自己解析基组/势文件的
  `cell`/`dos`，或会生成提交脚本、脚本里要 `export CP2K_DATA_DIR` 的 `neb`/`neb3`/`aimd_*`/
  `restart` 接力分支；回车 = 跳过（脚本里仍写路径占位）；
- **Multiwfn**：只在默认 `Multiwfn` 不在 PATH 上、且这条命令真的会调 Multiwfn 时才问；
- **自定义 MAG/U 表（JSON）**：只在真的会消费这张表的 `cell` 里问（`geo`/`dos` 都从母版继承）；
- **自定义 profile（JSON）/ 自定义 CP2K 可执行文件路径**：会生成提交脚本的命令里先问 y/N
  （默认 N），答 y 才问路径；
- **墙钟**：沿用 `neb`/`aimd_*` 里既有的提问，回车 = 默认值。
未处理异常现在**总是**打印完整堆栈（`CP2KFLOW_DEBUG` 已彻底取消）。

结构：命令的**全部事实**（名字/别名、菜单那一行、调用的点分路径、会问哪些问题、
spec 的 workflow 与提问顺序、能不能提交）都声明在 `core/registry.py` 一张表里；
本文件只做"查表 → 分派"，`clihelp` 只做"查表 → 渲染"，`core.spec` 只做"查表 → 派生"。
加一条命令 = 注册表加一行 + 新写一个工作流模块，本文件一行都不用改。
"""

import importlib
import os
import shutil
import sys

# 确保脚本根目录加入 Python 搜索路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import config
from core import registry
from clihelp import print_help_menu
import ui


# =========================================================================
# 🚦 命令行表面：只剩一个开关
# =========================================================================
#: 允许出现的长开关。`--no-submit` 是唯一保留的控制开关；
#: `--template` 只是 `spec` 的区分符（`spec --template [workflow]`，
#: 是否接受由注册表条目的 `accepts_template` 决定），
#: 其余长别名（目前只有 `--help`）由注册表派生——加别名不必回来改这里。
ALLOWED_FLAGS = ("--no-submit", "--template") + registry.long_flags()

_SPEC_HINT = "。脚本/CI 请改用 spec 的 options（docs/commands.md）"
_LOCAL_HINT = "。该命令没有 spec 驱动路径，非交互场景请勿使用（docs/commands.md）"

#: ⚠️ 已取消的开关一律**大声报错**，绝不静默忽略。
#: 位置参数解析不再吞掉未知的 `--xxx`：若放任不管，`neb --profile gpu` 里的 `gpu`
#: 会被当成目录名（危险的静默误解析）。每条消息都点名"改成在执行过程中问什么"，
#: 并在末尾给出脚本/CI 的替代通道。带取值的开关（--profile/--input/--state …）的
#: 取值 token 会被整条消息挡在门外，因此错误信息就是唯一的输出。
REMOVED_FLAGS = {
    "--profile": ('现在在执行过程中会询问"用哪个提交脚本配方"（cpu / gpu，默认 cpu）'
                  + _SPEC_HINT),
    "--max-parallel": ('现在在执行过程中会询问"每波并行提交的作业数上限"（默认 0 = 一次全投）'
                       + _SPEC_HINT),
    "--ci-neb": '现在在执行过程中会询问"是否启用爬坡像 CI-NEB"（默认否）' + _SPEC_HINT,
    "--no-ci-neb": '现在在执行过程中会询问"是否启用爬坡像 CI-NEB"（默认否）' + _SPEC_HINT,
    "--ci-steps": '启用 CI-NEB 后会接着询问"先做多少步 IT-NEB"（默认 5）' + _SPEC_HINT,
    "--npt-virial": ('定压系综下会询问"定向晶胞弛豫 VIRIAL 分量"（默认 XYZ = 各向同性）'
                     + _SPEC_HINT),
    "--scf-fallback": '现在 neb 会询问"端点失败自动恢复次数"（默认 0 = 不自动恢复）' + _SPEC_HINT,
    "--level": '现在 scf 会询问"是否强制指定 &SCF 升级级别"（默认按阶梯自动推导）' + _LOCAL_HINT,
    "--attempts": '现在 recover 会询问"允许的自动恢复次数"（默认 1）' + _LOCAL_HINT,
    "--state": '现在 recover 会询问"是否直接按 Slurm 状态判定"（默认否 = 读日志）' + _LOCAL_HINT,
    "--spin": '现在 cell / neb / aimd_* 会询问"是否考虑自旋极化 UKS"' + _SPEC_HINT,
    "--no-spin": '现在 cell / neb / aimd_* 会询问"是否考虑自旋极化 UKS"' + _SPEC_HINT,
    "--charge": '现在会询问"净电荷 CHARGE"（默认继承母版）' + _SPEC_HINT,
    "--mult": '现在会询问"自旋多重度 MULTIPLICITY"（默认由磁矩/母版推导）' + _SPEC_HINT,
    "--poll": '轮询间隔不可配置（端点守护固定每 30 秒轮询一次）' + _LOCAL_HINT,
    "--print": '现在 slurm 会询问"是否只打印脚本内容、不落盘"' + _LOCAL_HINT,
    "--input": '现在 slurm 会询问"输入文件名"（默认 cp2k.inp）' + _LOCAL_HINT,
    "--output": '现在 slurm 会询问"输出文件名"（默认与输入同名的 .out）' + _LOCAL_HINT,
    "--job-name": '现在 slurm 会询问"作业名"（默认取 profile 的 job_name）' + _LOCAL_HINT,
    "--no-wait": '现在 neb 会询问"提交端点后是否立即返回、不等待收敛"' + _SPEC_HINT,
    "--skip-endpoints": '现在 neb 会询问"是否跳过端点建档/提交/等待"' + _SPEC_HINT,
    "--legacy-poscar": ('现在 geo 会询问"是否让松弛结构覆盖 POSCAR"；非交互请用 spec 的 '
                        'options.legacy_poscar（docs/commands.md）'),
    "--dry-run": "请改用 --no-submit（效果完全相同，它是唯一保留的开关）",
    "--submit": "提交本来就是默认行为，现在不需要任何开关",
}


def _reject_removed_flags(args):
    """扫出已取消/未知的长开关，返回一条响亮的错误文本（没问题是 None）。

    必须在任何位置参数解析之前调用：`neb --profile gpu` 若只跳过 `--profile`，
    `gpu` 就会被当成目录名。带取值的开关连同取值一起被整条消息挡下，
    因此这里不需要区分它是否带取值——错误信息永远是唯一的输出。
    """
    for token in args:
        if not token.startswith("--"):
            continue
        key = token.split("=", 1)[0]
        if key in ALLOWED_FLAGS:
            continue
        hint = REMOVED_FLAGS.get(key)
        if hint is not None:
            return f"[错误] {key} 已取消：{hint}"
        return (f"[错误] 未知开关 {key}：命令行只保留 --no-submit（提交控制），"
                f"其余控制都在执行过程中询问（docs/commands.md）")
    return None


def _positionals(args):
    """命令之后的位置参数（目录 / 帧号 / 子命令）。

    走到这里时非法开关已经被 `_reject_removed_flags` 挡下，所以只需过滤
    剩下的合法开关（`--no-submit` / `--template`）。注意单短横线 token
    （如 `neb3 -1` 的帧号）是位置参数，不能被当成开关吃掉。
    """
    return [token for token in args[1:] if not token.startswith("--")]


def _kept_flags(args):
    """解析唯一保留的开关。返回 (no_submit, template)。"""
    no_submit = False
    template = False
    for token in args[1:]:
        if token == "--no-submit":
            no_submit = True
        elif token == "--template":
            template = True
    return no_submit, template


# =========================================================================
# ⚠️ 已取消的环境变量：设了就大声点名并忽略（绝不静默吞掉）
# =========================================================================
def _announce_cancelled_env_vars():
    """逐个点名已取消的用户可见环境变量；打印后**忽略**它们（不读取、不生效）。"""
    for name, hint in config.CANCELLED_ENV_VARS.items():
        if os.environ.get(name):
            print(f"  ⚠️ 已取消的环境变量 {name}：{hint}")


# =========================================================================
# ⚙️ 命令开始前的配置向导：按需提问（回车 = 保持现状）
# =========================================================================
# 下面四张集合**不是手写的**：它们全部由 `core/registry.py` 的 `wizard` /
# `renders_submit_script` 声明派生。"某条命令会问什么"因此只有一个地方可改，
# 多问一项就是无谓的摩擦（用户被问了却没人用），少问一项就是功能缺口。
#
#: 真的会消费 CP2K data 目录的命令。两条判据，满足其一即入列：
#: (a) 工作流自己要解析 BASIS/POTENTIAL 文件 —— `cell`（`flows.opt.cell_opt`）、
#:     `dos`（`flows.esc`）走 `config.resolve_basis_files()`；
#: (b) 会现场生成提交脚本、脚本里要 `export CP2K_DATA_DIR` —— `neb`/`neb3`/`aimd_single`/
#:     `aimd_grad`/`restart`（提交脚本由 `core.slurmgen.render()` 写这条 export）。
#: `geo` 不在其中：它只从 `cell_opt.inp` 母版继承路径，既不解析基组/势文件也不生成提交脚本。
#: 独立的 `slurm` 命令也不在其中：它就是**手动**生成脚本本身，data 目录只影响脚本里那行
#: export，探不到时该命令会当场打印"未探测到（脚本中已给出注释占位）"，用户在脚本里直接改。
DATA_DIR_COMMANDS = registry.commands_with_wizard(registry.WIZARD_DATA_DIR)
#: 会调用 Multiwfn 的命令（真实消费者：`flows.common.build_with_multiwfn`）：
#: `cell`/`geo`/`dos`/`neb`；默认 Multiwfn 不在 PATH 上时才问。
MULTIWFN_COMMANDS = registry.commands_with_wizard(registry.WIZARD_MULTIWFN)
#: 真的会消费过渡金属 MAG/U 表的命令：只有结构优化路径
#: （`flows.opt.cell_opt` 调 `config.transition_metal_table()`）。
#: `dos` 不在其中：它从母版 `&KIND`/`&DFT_PLUS_U` 原样继承，不查这张表。
TM_TABLE_COMMANDS = registry.commands_with_wizard(registry.WIZARD_TM_TABLE)
#: 会现场生成提交脚本的命令（真实消费者：`core.slurmgen.render()`）：
#: `dos`/`neb`/`neb3`/`aimd_single`/`aimd_grad`/`slurm`；`restart` 只有真的会接力时才生成。
SUBMIT_SCRIPT_COMMANDS = registry.commands_rendering_script()


def _multiwfn_found(value=None):
    """给定的 Multiwfn 名字/路径是否可用（PATH 上找得到，或本身是已存在的文件）。"""
    value = value or config.multiwfn_command()
    return bool(value) and (os.path.isfile(value) or shutil.which(value) is not None)


def _ask_data_dir():
    """CP2K data 目录：只在自动探测失败时问；回车 = 跳过（保持未探测到的现状）。"""
    print("  ⚠️  未能自动探测到 CP2K data 目录（基组/势文件）")
    print("      💡 回车 = 跳过（保持未探测到的现状，脚本里仍写路径占位）")
    while True:
        raw = ui.ask("  -> CP2K data 目录（含 BASIS_MOLOPT / POTENTIAL 的目录）").strip()
        if not raw:
            print("     -> 跳过：未设置 data 目录（后续按未探测到的现状继续）")
            return None
        path = os.path.abspath(os.path.expanduser(raw))
        if os.path.isdir(path):
            break
        print(f"     ⚠️  目录不存在: {path}（直接回车可跳过）")
    config.set_runtime_option("data_dir", path)
    known = ("BASIS_MOLOPT", "POTENTIAL", "BASIS_MOLOPT_UZH", "POTENTIAL_UZH")
    if not any(os.path.isfile(os.path.join(path, name)) for name in known):
        print(f"     ⚠️  {path} 里没看到 {' / '.join(known)}；若后续定位基组失败请换一个目录")
    print(f"     -> 已锁定 data 目录: {path}")
    return path


def _ask_multiwfn():
    """Multiwfn 可执行名/路径：默认 `Multiwfn` 不在 PATH 上时才问；回车 = 保持默认。"""
    default = config.DEFAULT_MULTIWFN
    print(f"  ⚠️  未在 PATH 上找到 Multiwfn 可执行文件（默认名 {default}）")
    value = ui.ask(f"  -> Multiwfn 可执行名或绝对路径（回车 = 保持 {default}）", default).strip() \
        or default
    if value != default:
        config.set_runtime_option("multiwfn", value)
        print(f"     -> 已锁定 Multiwfn: {value}")
        if not _multiwfn_found(value):
            print(f"     ⚠️  {value} 既不在 PATH 上也不是已存在的文件；调用 Multiwfn 时仍会失败")
    return value


def _ask_json_path(prompt, option, label):
    """问一个必须存在的 JSON 路径并记进运行时选项；回车 = 跳过（不设置）。"""
    while True:
        raw = ui.ask(prompt).strip()
        if not raw:
            print(f"     -> 跳过：未设置自定义{label}")
            return None
        path = os.path.abspath(os.path.expanduser(raw))
        if os.path.isfile(path):
            break
        print(f"     ⚠️  文件不存在: {path}（直接回车可跳过）")
    config.set_runtime_option(option, path)
    print(f"     -> 已锁定自定义{label}: {path}")
    return path


def _ask_tm_table():
    """自定义过渡金属 MAG/U 表（JSON）：opt-in y/N，默认 N（回车 = 内置默认表）。"""
    if not ui.ask_yes_no("  -> 是否使用自定义的过渡金属 MAG/U 表（JSON 文件）", default=False):
        return None
    return _ask_json_path("     -> 自定义 MAG/U 表 JSON 路径", "tm_table", "MAG/U 表")


def _ask_slurm_profiles():
    """自定义提交脚本 profile（JSON）：opt-in y/N，默认 N（回车 = 内置 cpu/gpu）。"""
    if not ui.ask_yes_no("  -> 是否使用自定义的提交脚本 profile（JSON 文件）", default=False):
        return None
    return _ask_json_path("     -> 自定义 profile JSON 路径", "slurm_profiles", "提交脚本 profile")


def _looks_like_binary_path(value):
    """像不像一个 CP2K 可执行文件路径/命令名（只做**语法**检查）。

    判据：非空且不含空白字符。**刻意不检查本机是否存在**——CP2K 二进制在集群上，
    在当前机器上探测它毫无意义（本地有文件也可能不是集群上要用的那个）。
    """
    return bool(value) and not any(ch.isspace() for ch in value)


def _ask_cp2k_bin():
    """CP2K 可执行文件路径（运行时选项 `cp2k_bin`）：opt-in y/N，默认 N。

    回车（默认 N）= 沿用 profile / 自动探测的现状，零摩擦。答 y 才问路径：
    只校验"像个路径"（非空、无空白），不校验本机存在性（二进制在集群上）。
    已取消的环境变量 `CP2KFLOW_CP2K_BIN` 不再被读取（设了会在命令开始时被点名警告）。
    """
    if not ui.ask_yes_no("  -> 是否自定义 CP2K 可执行文件路径", default=False):
        return None
    while True:
        raw = ui.ask("     -> CP2K 可执行文件路径（集群上的路径或命令名，"
                     "如 /opt/cp2k/exe/local/cp2k.psmp）").strip()
        if not raw:
            print("     -> 跳过：未自定义 CP2K 可执行文件路径（沿用 profile / 自动探测）")
            return None
        if _looks_like_binary_path(raw):
            break
        print(f"     ⚠️  这不像一个可执行文件路径: {raw!r}（不能含空白字符；直接回车可跳过）")
    config.set_runtime_option("cp2k_bin", raw)
    print(f"     -> 已锁定 CP2K 可执行文件: {raw}（不在本机校验存在性：二进制在集群上）")
    return raw


def _prepare_command(cmd, generates_script=None):
    """命令开始前的配置向导：只问这条命令真的会用到、而且真的需要的东西。

    问什么**完全由注册表的 `wizard` 字段决定**，顺序固定：
    CP2K data 目录 → Multiwfn → 自定义 MAG/U 表 → 自定义 profile →
    自定义 CP2K 可执行文件路径。
    每项的默认答案都是"保持现状"，所以"一路回车"与旧版不设环境变量时完全一致。
    """
    entry = registry.lookup(cmd)
    if entry is None:
        return
    if generates_script is None:
        generates_script = entry.renders_submit_script
    if (entry.asks_wizard(registry.WIZARD_DATA_DIR)
            and (generates_script or not entry.data_dir_requires_generated_script)
            and config.find_cp2k_data_dir() is None):
        # `restart` 只有真的会接力（现场生成 cp2k_restart.sh）时才用得到 data 目录；
        # 纯清洗 / 没断点时不生成脚本，问了也没人用。放在最后短路：不需要的命令连探测都不做。
        _ask_data_dir()
    if entry.asks_wizard(registry.WIZARD_MULTIWFN) and not _multiwfn_found():
        _ask_multiwfn()
    if entry.asks_wizard(registry.WIZARD_TM_TABLE):
        _ask_tm_table()
    # 脚本相关的两项同样由表声明：`generates_script` 只决定"现在要不要问"
    # （`restart` 没有断点时整块跳过，因为不生成脚本就没有消费者）。
    if generates_script and entry.asks_wizard(registry.WIZARD_PROFILES):
        _ask_slurm_profiles()
    if generates_script and entry.asks_wizard(registry.WIZARD_CP2K_BIN):
        _ask_cp2k_bin()


# =========================================================================
# ❓ 执行过程中的提问（回车 = 默认值，等于旧版不加开关的行为）
# =========================================================================
def _ask_profile():
    """用哪个提交脚本配方；可用 profile 由 slurmgen 决定（内置 cpu/gpu + 环境变量扩展）。

    序号与名字都接受：`[1] cpu` / `[2] gpu`，也可以直接敲 `gpu`（自定义 profile 只能敲名字）。
    """
    from core import slurmgen

    table = slurmgen.profiles()
    names = sorted(table)
    by_index = {str(index): name for index, name in enumerate(names, 1)}
    for index, name in enumerate(names, 1):
        print(f"     [{index}] {name}：{table[name].header_comment or '自定义 profile'}")
    default = "cpu" if "cpu" in table else names[0]
    while True:
        raw = ui.ask("  -> 用哪个提交脚本配方 profile（序号或名字）", default).strip().lower()
        if raw in table:
            return raw
        if raw in by_index:
            return by_index[raw]
        print(f"     ⚠️  没有这个 profile: {raw!r}（可用: {' / '.join(names)}）")


def _ask_max_parallel():
    """aimd_grad 每波并行提交上限（0 = 一次全投）。"""
    return ui.ask_int("  -> aimd_grad 每波并行提交的作业数上限（0 = 一次全投）", 0, minimum=0)


def _ask_recover_attempts():
    """neb 端点失败后的自动恢复次数（0 = 不自动恢复）。"""
    return ui.ask_int("  -> neb 端点失败后的自动恢复次数（0 = 不自动恢复）", 0, minimum=0)


def _ask_scf_level():
    """scf 是否强制指定升级级别；返回级别（1/2/3）或 None（按阶梯自动推导）。"""
    if not ui.ask_yes_no("  -> 是否强制指定 &SCF 升级级别（否 = 按阶梯自动推导）", default=False):
        return None
    return ui.ask_int("     -> 升级级别（1 = OT+DIIS，2 = OT+CG，3 = 关闭 OT + Smear）",
                      1, minimum=1, maximum=3)


def _ask_recover_options():
    """recover 的自动恢复次数与失败判定来源；返回 (attempts, state 或 None)。"""
    attempts = ui.ask_int("  -> 允许的自动恢复次数（0 = 只诊断不重投）", 1, minimum=0)
    state = None
    if ui.ask_yes_no("  -> 是否直接按 Slurm 状态判定（否 = 读日志特征）", default=False):
        state = ui.ask("     -> 请输入 Slurm 状态（如 OUT_OF_MEMORY / TIMEOUT / NODE_FAIL / "
                       "CANCELLED）", default="OUT_OF_MEMORY").strip().upper() or None
    return attempts, state


def _ask_legacy_poscar():
    """geo：是否沿用旧行为（松弛结构覆盖 POSCAR）。

    已取消的环境变量 `CP2KFLOW_LEGACY_POSCAR` 不再被读取（设了会在命令开始时被点名警告），
    脚本/CI 走 `spec` 的 `options.legacy_poscar`。
    """
    return ui.ask_yes_no("  -> 是否沿用旧行为：松弛结构覆盖 POSCAR（原结构归档为 POSCAR.orig）",
                         default=False)


# -------------------------------------------------------------------------
# 🧩 编排提问：注册表 `prompts` 字段里每个键对应下面一个实现
# -------------------------------------------------------------------------
# 每个实现都收下"已经问出来的答案"（`collected`），返回 (关键字参数名, 值)。
# 这样"问什么、按什么顺序问、答案叫什么名字"全部由表声明，
# 连带条件的提问（`neb` 跳过端点后不再问"立即返回"）也能表达。
def _ask_profile_kwarg(collected):
    """用哪个提交脚本配方（`profile=`）。"""
    return "profile", _ask_profile()


def _ask_legacy_poscar_kwarg(collected):
    """geo 是否让松弛结构覆盖 POSCAR（`legacy_poscar=`）。"""
    return "legacy_poscar", _ask_legacy_poscar()


def _ask_max_parallel_kwarg(collected):
    """aimd_grad 每波并行上限（`max_parallel=`）。"""
    return "max_parallel", _ask_max_parallel()


def _ask_neb_skip_endpoints_kwarg(collected):
    """neb 是否跳过端点建档/提交/等待（`skip_endpoints=`）。"""
    return "skip_endpoints", ui.ask_yes_no(
        "  -> 是否跳过端点建档/提交/等待，直接用既有 IS/FS 收敛轨迹插值", default=False)


def _ask_neb_no_wait_kwarg(collected):
    """neb 提交端点后是否立即返回（`no_wait=`）。

    上一条回答"跳过端点"时**不再问**：跳过等于不等待，答案固定为否。
    """
    if collected.get("skip_endpoints"):
        return "no_wait", False
    return "no_wait", ui.ask_yes_no("  -> 提交端点后是否立即返回（不等收敛，事后再接力）",
                                    default=False)


def _ask_recover_attempts_kwarg(collected):
    """neb 端点失败自动恢复次数（`recover_attempts=`）。"""
    return "recover_attempts", _ask_recover_attempts()


#: 编排提问键（注册表 `prompts` 字段）→ 提问实现。
#: 表里声明了却没有实现的键会在分派时立刻报错（防漂移测试也守着这条）。
_ASKERS = {
    registry.PROMPT_PROFILE: _ask_profile_kwarg,
    registry.PROMPT_LEGACY_POSCAR: _ask_legacy_poscar_kwarg,
    registry.PROMPT_MAX_PARALLEL: _ask_max_parallel_kwarg,
    registry.PROMPT_NEB_SKIP_ENDPOINTS: _ask_neb_skip_endpoints_kwarg,
    registry.PROMPT_NEB_NO_WAIT: _ask_neb_no_wait_kwarg,
    registry.PROMPT_RECOVER_ATTEMPTS: _ask_recover_attempts_kwarg,
}


def _restart_generates_script(sub_command, target_dir):
    """`restart` 只有接力（断点续跑）才会现场生成 cp2k_restart.sh，纯清洗不需要问 profile。"""
    if sub_command not in (None, "continue"):
        return False
    from flows import restart as restart_module

    previous = os.getcwd()
    os.chdir(target_dir)
    try:
        return bool(restart_module.detect_restart_targets()["restarts"])
    finally:
        os.chdir(previous)


def _ask_workflow_name():
    """`spec --template` 没给 workflow 时，列出可选项并询问（回车 = cell）。"""
    from core import spec as spec_module

    names = sorted(spec_module.WORKFLOW_TARGETS)
    print("  可用 workflow: " + " / ".join(names))
    while True:
        raw = ui.ask("  -> 用哪个 workflow 生成骨架", default="cell").strip()
        if raw in spec_module.WORKFLOW_TARGETS:
            return raw
        print(f"     ⚠️  没有这个 workflow: {raw!r}")


# =========================================================================
# 🖥 slurm：提交脚本生成器（细项也改为提问）
# =========================================================================
def _generate_slurm_script(positionals):
    """`cp2kflow slurm [目录]`：按提问收集的细项生成提交脚本（不再需要外源 .sh 母版）。"""
    from core import slurmgen
    from core.fsutil import backup_file
    from core import slurm

    target_dir = positionals[0] if positionals else "."
    _prepare_command("slurm")
    profile_name = _ask_profile()
    input_file = ui.ask("  -> 输入文件名 INPUT_FILE", default="cp2k.inp").strip() or "cp2k.inp"
    output_default = os.path.splitext(input_file)[0] + ".out"
    output_file = ui.ask("  -> 输出文件名 OUTPUT_FILE", default=output_default).strip() \
        or output_default
    profile = slurmgen.get_profile(profile_name)
    job_name = ui.ask("  -> 作业名（#SBATCH -J）", default=profile.job_name).strip() \
        or profile.job_name
    profile = slurmgen.get_profile(profile_name, job_name=job_name)
    print_only = ui.ask_yes_no("  -> 是否只打印脚本内容、不落盘", default=False)

    text = slurmgen.render(profile, input_file=input_file, output_file=output_file)
    if print_only:
        print(text, end="")
        return 0

    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, slurm.DEFAULT_SCRIPT)
    archived = backup_file(target)
    if archived:
        print(f"  -> 原有 {os.path.basename(target)} 已归档为 {os.path.basename(archived)}")
    slurmgen.write_script(target, profile, input_file=input_file, output_file=output_file)
    print(f"🎉 已生成提交脚本: {target}")
    print(f"   配方 profile = {profile_name} | 输入 = {input_file} | 输出 = {output_file}"
          f" | 作业名 = {job_name}")
    print(f"   CP2K_BIN   = {slurmgen.resolve_cp2k_binary(profile)}")
    data_dir = profile.cp2k_data_dir or config.find_cp2k_data_dir()
    print(f"   data 目录   = {data_dir or '未探测到（脚本中已给出注释占位）'}")
    print(f"   提交方式   : cd {target_dir} && sbatch {slurm.DEFAULT_SCRIPT}")
    return 0


# =========================================================================
# 🧭 具名处理器：需要专门编排的命令（注册表里 `handler=` 指向它们）
# =========================================================================
# 只有"位置参数规则 / 子命令 / 就地诊断升级 / 生成脚本 / 打印菜单"这类命令才需要
# 一个处理器；普通计算类型走下面的通用分派，加一条命令不必在这里加任何东西。
def _cmd_slurm(entry, positionals, generate_only, template):
    """`slurm [目录]`：按提问收集的细项生成提交脚本。"""
    return _generate_slurm_script(positionals)


def _cmd_scf(entry, positionals, generate_only, template):
    """`scf [目录]`：诊断 → 升级 &SCF → （默认）重投。"""
    from core import scf_guard
    from core import slurm
    target_dir = positionals[0] if positionals else "."
    if not os.path.isdir(target_dir):
        print(f"[错误] 目录不存在: {target_dir}")
        return 1
    log_path = scf_guard.find_log(target_dir)
    if log_path is None:
        print(f"[错误] {target_dir} 里没找到日志文件（*.out / *.log）")
        return 1
    inp_path = scf_guard.find_input(target_dir, log_path)
    if inp_path is None:
        print(f"[错误] {target_dir} 里没找到输入文件（*.inp）")
        return 1
    with open(inp_path, "r", encoding="utf-8") as fh:
        current_level = scf_guard.detect_current_level(fh.readlines())
    plan = scf_guard.plan_recovery(scf_guard.read_log(log_path), current_level)
    print(f"  ➔ 日志 : {log_path}")
    print(f"  ➔ 输入 : {inp_path}（当前 SCF 级别 {current_level}）")
    print(f"  ➔ 诊断 : {plan['reason']}")
    if plan["evidence"]:
        print(f"     证据: ...{plan['evidence']}...")
    print(f"  ➔ 处置 : {plan['action_text']}")
    # --no-submit 只压住提交，不压住流程本身：照样升级 &SCF 并留档，
    # 只是最后的 ui.submit_task 只回显手动 sbatch（与 recover 的语义一致）。
    if plan["action"] != "escalate":
        return 0 if plan["action"] != "investigate" else 1
    # 需要在提问时同时打印可接受取值；回车 = 按阶梯自动推导（旧默认行为）
    level = _ask_scf_level()
    if level is not None:
        plan["next_level"] = level
    applied = scf_guard.apply_level(inp_path, plan["next_level"])
    print(f"  ➔ 已升级 : 级别 {applied['level']}（{applied['label']}）| EPS_SCF={applied['eps_scf']}")
    if applied["backup"]:
        print(f"  ➔ 原输入已备份: {os.path.basename(applied['backup'])}")
    # 升级后默认直接重投；--no-submit 时只回显手动 sbatch（submit_task 内部处理）
    ui.submit_task(target_dir, dry_run=generate_only)
    return 0


def _cmd_recover(entry, positionals, generate_only, template):
    """`recover [目录]`：失败分类 → 自动恢复（只有 SCF 才改输入）。"""
    from core import recovery
    from core import slurm
    target_dir = positionals[0] if positionals else "."
    if not os.path.isdir(target_dir):
        print(f"[错误] 目录不存在: {target_dir}")
        return 1
    attempts, state = _ask_recover_options()
    if recovery.scf_guard.find_log(target_dir) is None and not state:
        print(f"[错误] {target_dir} 里没找到日志文件（*.out / *.log）。")
        print("       若只想按 Slurm 状态恢复，请在提问处回答 y 并给出状态码"
              "（如 OUT_OF_MEMORY / TIMEOUT / NODE_FAIL）。")
        return 1
    result = recovery.recover_directory(target_dir, state=state,
                                        attempts_left=attempts,
                                        submit=not generate_only)
    print(f"  ➔ 分类 : {result['category']}（{result['reason']}）")
    if result.get("evidence"):
        print(f"     证据: ...{result['evidence']}...")
    print(f"  ➔ 处置 : {result['message']}")
    if result.get("advice"):
        print(f"     建议: {result['advice']}")
    if result["action"] in ("escalate_resubmit", "resubmit_same") and not result["job_id"]:
        print(f"     手动提交: cd {target_dir} && sbatch {slurm.DEFAULT_SCRIPT}")
    return 0 if result["category"] != "unknown" else 1


def _cmd_spec(entry, positionals, generate_only, template):
    """`spec <规格.json>` / `spec --template [workflow]`：非交互通道。"""
    from core import spec as spec_module
    if template:
        workflow = positionals[0] if positionals else _ask_workflow_name()
        return spec_module.print_template(workflow)
    if not positionals:
        print("用法: python cp2kflow.py spec <规格文件.json>")
        print("      python cp2kflow.py spec --template [workflow]"
              "（不给 workflow 会列出可选项并询问）")
        return 1
    return spec_module.run_spec_file(positionals[0],
                                     dry_run=True if generate_only else None)


def _cmd_restart(entry, positionals, generate_only, template):
    """`restart [目录] [子命令]`：统一入口。"""
    # 规则：第一个位置参数**只有恰好是已知子命令名**才当子命令，否则当目录；
    # 于是裸 `restart` / `restart ./somewhere` 走自动识别，
    # `restart md` / `restart ./somewhere md` 走显式覆盖。
    from flows import restart
    try:
        sub_command, target_dir = restart.resolve_restart_args(positionals)
    except ValueError as exc:
        print(f"[错误] {exc}")
        print_help_menu()
        return 1
    if not os.path.isdir(target_dir):
        print(f"[错误] 目录不存在: {target_dir}")
        return 1
    # 只有真的会生成/改写接力脚本时才问配方与自定义 profile（纯清洗、没断点都不问）
    generates_script = _restart_generates_script(sub_command, target_dir)
    _prepare_command(entry.name, generates_script=generates_script)
    profile = _ask_profile() if generates_script else "cpu"
    return restart.run_restart_command(sub_command, target_dir, profile=profile)


def _cmd_convert(entry, positionals, generate_only, template):
    """`convert pdb|pdb_xyz`：PDB 轨迹逆向提取。"""
    from flows import convert
    if positionals and positionals[0].lower() == 'pdb':
        convert.run_pdb_to_contcar_workflow()
    elif positionals and positionals[0].lower() == 'pdb_xyz':
        convert.run_pdb_to_cell_xyz_workflow()
    else:
        print_help_menu()
        return 1
    return 0


def _cmd_conv(entry, positionals, generate_only, template):
    """`conv [neb_energy|neb_force|neb_traj] [步数/帧号]`：收敛与能带监控。"""
    from flows import conv
    sub_arg = positionals[0].lower() if positionals else None
    if sub_arg in ['neb_energy', 'e']:
        conv.run_neb_energy_workflow()
    elif sub_arg in ['neb_force', 'f']:
        conv.run_neb_force_workflow()
    elif sub_arg in ['neb_traj', 't']:
        conv.run_neb_traj_workflow(positionals[1] if len(positionals) > 1 else "-1")
    elif sub_arg is None:
        conv.run_convergence_workflow()
    else:
        print_help_menu()
        return 1
    return 0


def _cmd_help(entry, positionals, generate_only, template):
    """`help` 及其别名：打印执行向导。"""
    print_help_menu()
    return 0


#: 注册表 `handler` 字段 → 具名处理器实现。
#: 表里声明了却没有实现的处理器会在分派时立刻报错（防漂移测试也守着这条）。
_HANDLERS = {
    "slurm": _cmd_slurm,
    "scf": _cmd_scf,
    "recover": _cmd_recover,
    "spec": _cmd_spec,
    "restart": _cmd_restart,
    "convert": _cmd_convert,
    "conv": _cmd_conv,
    "help": _cmd_help,
}


# =========================================================================
# 🟢 分派：查注册表 → 通用工作流 / 具名处理器
# =========================================================================
def resolve_command(name):
    """按名字或别名取回注册表条目（大小写不敏感）；未注册返回 None。"""
    return registry.lookup(name)


def _resolve_target(target):
    """把表里的 `(模块点分路径, 函数名)` 解析成可调用对象（**惰性导入**）。

    通用分派因此不必为每条命令写 `from ... import ...`：
    缺少依赖（如没装 ASE）也只影响真正需要它的那条命令。
    """
    module_name, func_name = target
    module = importlib.import_module(module_name)
    return getattr(module, func_name)


def _run_registered_workflow(entry, positionals, generate_only):
    """通用分派：按表里的声明问问题、组装参数、调用工作流。

    提问顺序 = 注册表 `prompts` 的顺序；答案以关键字参数下发；
    `--no-submit` 由 `passes_dry_run` / `passes_submit_flag` 决定怎么下推；
    第一个位置参数（目录/帧号）由 `positional_default` 决定要不要传、默认传什么。
    """
    _prepare_command(entry.name)
    kwargs = {}
    for key in entry.prompts:
        asker = _ASKERS.get(key)
        if asker is None:
            raise KeyError(
                f"命令 {entry.name} 声明的提问 {key!r} 没有实现"
                f"（core/registry.py ↔ cp2kflow._ASKERS 不一致）")
        kwarg, value = asker(kwargs)
        kwargs[kwarg] = value
    if entry.passes_dry_run:
        kwargs["dry_run"] = generate_only
    if entry.passes_submit_flag:
        kwargs["submit"] = not generate_only
    target = entry.dispatch_target()
    if not target:
        raise RuntimeError(f"命令 {entry.name} 既没有声明 handler 也没有可用的 target"
                           f"（core/registry.py）")
    args = ()
    if entry.positional_default is not None:
        args = (positionals[0] if positionals else entry.positional_default,)
    _resolve_target(target)(*args, **kwargs)
    return 0


def _run_entry(entry, positionals, generate_only, template):
    """按条目声明分派：有 `handler` 走具名处理器，否则走通用分派。"""
    if entry.handler:
        return _HANDLERS[entry.handler](entry, positionals, generate_only, template)
    return _run_registered_workflow(entry, positionals, generate_only)


def _dispatch(args):
    """🟢 核心命令路由控制枢纽：返回进程退出码（0 成功 / 1 参数或路由错误）。

    路由是**纯查表**：命令名/别名、要调哪个模块、要问什么，全部来自
    `core/registry.py`。本函数只负责参数校验与两条分派路径的取舍。
    所有工作流模块都在分派时**惰性导入**：`help` / `restart` / `convert` 因此
    在没装 ASE 的机器上也能用，缺少依赖时只影响真正需要它的命令。
    """
    if not args:
        print_help_menu()
        return 1

    # 已取消/未知开关先于一切解析：绝不让它的取值被当成目录名
    problem = _reject_removed_flags(args)
    if problem is not None:
        print(problem)
        return 1

    cmd_arg = args[0].lower()
    positionals = _positionals(args)
    no_submit, template = _kept_flags(args)
    # 已取消的环境变量：放在开关校验之后（错误信息要保持"唯一输出"），
    # 但在任何业务逻辑之前——设了就一条一行点名，绝不静默忽略。
    _announce_cancelled_env_vars()
    entry = resolve_command(cmd_arg)
    # `--template` 只是 spec 的区分符：哪条命令接受它由注册表声明。
    # 放在未知命令判断之前，错误信息与旧版逐字节一致（取值绝不被当成目录名）。
    if template and (entry is None or not entry.accepts_template):
        print("[错误] --template 只对 spec 有效：python cp2kflow.py spec --template [workflow]")
        return 1
    if entry is None:
        print_help_menu()
        return 1
    # 唯一的提交控制决策：--no-submit → 只生成不提交。
    # 各工作流的 "只生成" 参数仍叫 dry_run，语义未变，故无需改签名。
    return _run_entry(entry, positionals, no_submit, template)


def main(argv=None):
    """CLI 入口：统一兜底异常，避免把原始堆栈混进正常输出。

    未处理异常**总是**打印完整堆栈（`CP2KFLOW_DEBUG` 已彻底取消：一个隐藏的环境变量
    比直接显示栈更糟——栈走 stderr，正常输出仍留在 stdout）。
    """
    args = list(sys.argv[1:] if argv is None else argv)
    # 全局提交开关：--no-submit 也必须在启动处下推给 ui —— daemonize 同样吃这个开关，
    # 否则演练模式下依旧会起后台守护（只挡 sbatch 是不够的）。
    if any(a.lower().startswith("--no-submit") for a in args):
        ui.set_submit_enabled(False)
    try:
        return _dispatch(args)
    except KeyboardInterrupt:
        print("\n[中断] 已取消当前工作流（请检查工作目录内是否有生成的半成品文件）。")
        return 130
    except Exception as exc:
        import traceback
        print(f"\n[错误] 工作流执行失败: {type(exc).__name__}: {exc}")
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
