"""⚙️ 命令开始前的配置向导 + 执行过程中的编排提问（回车 = 保持现状）。

为什么单独成模块
----------------
提问与路由是两件互不相干的事：路由要短、要能一眼看全；提问天然冗长
（每条都要打印可接受取值与默认值）。分开之后"加一条命令 = 注册表一行 +
一个新模块"这条判据不变，而**提问的落点**（键来自注册表）在这里一目了然。

问什么完全由 `core/registry.py` 的 `wizard` / `prompts` 字段决定：本模块只提供
"某个问题怎么问"的实现，不决定"哪条命令问哪些"。下面四张集合是表的读回视图，
不是第二份手写清单。

依赖 `ui`（提问）与 `core.registry` / `core.config`，都不带 ASE——`help` /
`restart` / `slurm` / `scf` / `spec` 在没有 ASE 的机器上照样能用。

落在 `cli/` 包内，与同包的 `clihelp.py` 并列：依赖方向因此仍是**向下**的
（`cli/` → `ui` → `core`）。**刻意不放进 `core/`**：`core/` 在 docs/architecture.md
里的硬约束是"不 import flows/"，而入口层的提问一旦进去，那条约束就得跟着放宽。
"""

import os
import shutil

import ui
from core import config
from core import registry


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
#:     `aimd_grad`/`restart`（提交脚本由 `slurmgen.render()` 写这条 export）。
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
#: 会现场生成提交脚本的命令（真实消费者：`slurmgen.render()`）：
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
    """自定义提交脚本 profile（JSON）：opt-in y/N，默认 N（回车 = 内置 cpu/gpu + 本地文件）。

    提示语必须点名"本地 profile 文件会自动读取"：否则用户会以为不在这里答 y
    就没有任何自定义途径，从而错过 `cp2kflow.profiles.json`（本功能的入口）。
    """
    if not ui.ask_yes_no(
            "  -> 是否使用自定义的提交脚本 profile（JSON 文件；"
            "本地 cp2kflow.profiles.json 会自动读取，回车 = 跳过）", default=False):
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
def _ask_profile(target_dir="."):
    """用哪个提交脚本配方；可用 profile 由 slurmgen 决定（内置 + 本地文件 + 显式 JSON）。

    `target_dir` 是命令操作的目标目录：目录级 `cp2kflow.profiles.json` 里新增的 profile
    会出现在下面的可选列表里。序号与名字都接受：`[1] cpu` / `[2] gpu`，也可以直接敲
    `gpu`（自定义 profile 只能敲名字）。
    """
    import slurmgen

    table = slurmgen.profiles(target_dir)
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
    from cli import spec as spec_module

    names = sorted(spec_module.WORKFLOW_TARGETS)
    print("  可用 workflow: " + " / ".join(names))
    while True:
        raw = ui.ask("  -> 用哪个 workflow 生成骨架", default="cell").strip()
        if raw in spec_module.WORKFLOW_TARGETS:
            return raw
        print(f"     ⚠️  没有这个 workflow: {raw!r}")
