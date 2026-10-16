"""📇 命令注册表：CLI 路由 / 帮助菜单 / spec 工作流 / 命令手册的**唯一真相源**。

为什么要它
----------
在它出现之前，"加一条命令"要在**四处**各写一遍同一条信息：

1. `cp2kflow._dispatch` 里 `cmd_arg == 'xxx'` 的 `elif` 分支链（路由）；
2. `clihelp.COMMANDS`（菜单里那一行：在哪个目录执行 + 一行作用）；
3. `core/spec.py` 的 `WORKFLOW_TARGETS` 与 `PROMPT_ORDERS`（非交互通道 + 提问顺序）；
4. `docs/commands.md`（人看的完整手册）。

四份平行清单必然漂移：改了三处忘一处，用户就会遇到"菜单里有、路由报错"或者
"能跑但不在帮助里"。本模块把这三件事收敛成**一张声明式表**，上面四个消费者全部
从它派生（`docs/commands.md` 靠防漂移测试守住覆盖）。

放在哪里、为什么
----------------
放在 `core/` 的最底层：本模块**只依赖标准库**，不 import 任何工程内模块，
因此谁都可以安全 import 它而没有循环：

* 入口层 `cp2kflow.py` / `clihelp.py` → `core.registry`（向下依赖，方向正确）；
* 同为基础设施层的 `core/spec.py` → `from . import registry`（同包内，无环）。

反过来把表放进 `clihelp`（帮助层，Level 2）会让 `core/spec.py`（Level 0/1）
反向 import 入口层，依赖方向就反了——这正是它没有留在 `clihelp.COMMANDS` 的原因。

怎么用（加一条命令）
--------------------
**一行表 + 一个新模块**：

1. 写好新模块，对外暴露 `run_<name>_workflow(...)`（与既有工作流同款签名约定）；
2. 在本文件 `COMMANDS` 里加一条 `Command(...)`：名字 / 别名 / 菜单那一行 /
   调用的点分路径 / 要不要提交控制 / 会问哪些问题 / spec 的提问顺序；
3. 其余四处（路由分支、菜单、spec 目标、防漂移测试）**一行都不用动**。

`tests/test_command_registry.py` 会逐条走这张表，验证上面这句话真的成立。

字段速查
--------
* `target`：`(模块点分路径, 函数名)`，`importlib` 用；通用分派直接调它，
  spec 里**同名的** workflow 也用它（避免同一条信息写两遍）。
* `handler`：需要专门编排（子命令 / 目录解析 / 就地升级 / 生成脚本 / 打印菜单）
  的命令填具名处理器，由 `cp2kflow._HANDLERS` 实现；留空 = 走通用分派。
* `wizard`：进入工作流**之前**"按需才问"的配置向导问题键（顺序固定为
  data_dir → multiwfn → tm_table → profiles → cp2k_bin）。
* `data_dir_requires_generated_script`：该命令只有在**现场生成提交脚本**时才消费
  data 目录（目前只有 `restart`：纯清洗 / 没断点都不生成脚本）。
* `prompts`：进入工作流之前的**编排提问**键（按顺序问；答案作为关键字参数下发）。
* `positional_default`：第一个位置参数（目录 / 帧号）的默认值；`None` = 不传位置参数。
* `passes_dry_run` / `passes_submit_flag`：把 `--no-submit` 下发成 `dry_run=True`
  / `submit=False`。
* `can_submit`：这条命令会不会真的提交作业（`--no-submit` 对它是否有实际影响）。
* `renders_submit_script`：会不会现场生成提交脚本（决定 data 目录 / 自定义 profile /
  自定义 CP2K 可执行文件路径要不要问）。
* `spec_workflows`：该命令在 `spec` 里的 workflow 名（可与命令名不同、可多个），
  各自携带 `_prompt_order` 文本与落点。
"""

from dataclasses import dataclass
from typing import Optional

# =========================================================================
# 🧩 键位常量：表里只写常量，消费者按常量取，避免字符串各写一份
# =========================================================================
#: 执行向导（进入工作流之前）"按需才问"的问题键，顺序即提问顺序。
WIZARD_ORDER = ("data_dir", "multiwfn", "tm_table", "profiles", "cp2k_bin")
WIZARD_DATA_DIR = "data_dir"
WIZARD_MULTIWFN = "multiwfn"
WIZARD_TM_TABLE = "tm_table"
WIZARD_PROFILES = "profiles"
WIZARD_CP2K_BIN = "cp2k_bin"

#: 编排提问键：键 → 由 `cp2kflow._ASKERS` 里同名条目回答。
PROMPT_PROFILE = "profile"
PROMPT_LEGACY_POSCAR = "legacy_poscar"
PROMPT_MAX_PARALLEL = "max_parallel"
PROMPT_NEB_SKIP_ENDPOINTS = "neb_skip_endpoints"
PROMPT_NEB_NO_WAIT = "neb_no_wait"
PROMPT_RECOVER_ATTEMPTS = "recover_attempts"

#: 菜单分组键（标题是展示层的事，放在 `clihelp._GROUP_TITLES`）。
GROUP_OPT = "opt"
GROUP_ESC = "esc"
GROUP_NEB = "neb"
GROUP_AIMD = "aimd"
GROUP_RESTART = "restart"
GROUP_CONVERT = "convert"
GROUP_CONV = "conv"
GROUP_TOOLS = "tools"
GROUP_MISC = "misc"


@dataclass(frozen=True)
class SpecWorkflow:
    """该命令在 `spec` 里暴露的一个 workflow。

    `target` 留空 = 用所属命令的 `target`（同名 workflow 的常见情形，
    这样 `neb` 的模块与函数只在表里写一次）。
    """

    name: str
    prompt_order: tuple = ()
    target: tuple = ()

    def resolve_target(self, command):
        return self.target or command.target


@dataclass(frozen=True)
class Command:
    """一条命令的**全部**声明式事实（路由 / 菜单 / 向导 / spec / 文档）。"""

    name: str
    aliases: tuple = ()
    group: str = GROUP_MISC
    directory: str = ""
    summary: str = ""
    target: tuple = ()                       # (模块, 函数)
    handler: str = ""                        # cp2kflow._HANDLERS 的键
    wizard: tuple = ()
    data_dir_requires_generated_script: bool = False
    prompts: tuple = ()
    positional_default: Optional[str] = None
    passes_dry_run: bool = False
    passes_submit_flag: bool = False
    can_submit: bool = False
    renders_submit_script: bool = False
    accepts_template: bool = False
    spec_workflows: tuple = ()

    def spec_workflow(self, name):
        """按 spec workflow 名取回本命令的声明（没有则 None）。"""
        for workflow in self.spec_workflows:
            if workflow.name == name:
                return workflow
        return None

    def dispatch_target(self):
        """通用分派要调用的 (模块, 函数)：显式 `target` 优先，否则取同名 spec workflow。"""
        if self.target:
            return self.target
        same_name = self.spec_workflow(self.name)
        return same_name.resolve_target(self) if same_name is not None else ()

    def asks_wizard(self, question):
        return question in self.wizard


# =========================================================================
# 📇 命令表（声明顺序 = 菜单未分组时的兜底顺序；字段含义见模块 docstring）
# =========================================================================
COMMANDS = (
    Command(
        name="cell",
        group=GROUP_OPT,
        directory="结构优化工作目录（需 POSCAR）",
        summary="全胞变胞晶格优化初始化（自旋/Hubbard U/MULTIPLICITY 锁死）",
        target=("flows.opt", "run_cell_opt_workflow"),
        # 自旋 / 电荷 / 多重度在工作流内部提问；下面这三项"按需才问"。
        wizard=(WIZARD_DATA_DIR, WIZARD_MULTIWFN, WIZARD_TM_TABLE),
        can_submit=False,
        spec_workflows=(SpecWorkflow(
            "cell",
            prompt_order=(
                "协议集 1/2",
                "自旋 UKS y/n（spec 可用 options.spin 跳过）",
                "净电荷 CHARGE（回车 = 继承母版 0；spec 可用 options.charge 点名）",
                "自旋多重度 MULTIPLICITY（回车 = 由母版/MAG 推导；spec 可用 options.mult 点名）",
                "沿用默认 MAG/U y/n",
                "MAX_ITER", "TRUST_RADIUS", "EPS_SCF (eV)", "MAX_SCF", "SCF 算法 1/2",
                "OT 加速器 1/2", "收敛力阈值 (eV/Å)",
            ),
        ),),
    ),
    Command(
        name="geo",
        group=GROUP_OPT,
        directory="同 cell（母版优先 cell_opt.inp）",
        summary="固定单胞高精度优化校准（缝合母版电子步，松弛写 POSCAR.relaxed）",
        target=("flows.opt", "run_geo_opt_workflow"),
        # 只从母版继承基组/势文件路径，既不解析也不生成提交脚本，所以不问 data 目录。
        wizard=(WIZARD_MULTIWFN,),
        prompts=(PROMPT_LEGACY_POSCAR,),
        can_submit=False,
        spec_workflows=(SpecWorkflow(
            "geo",
            prompt_order=(
                "无提问（options.legacy_poscar 控制是否覆盖 POSCAR；执行向导会先问一次）",
            ),
        ),),
    ),
    Command(
        name="dos",
        group=GROUP_ESC,
        directory="已优化超胞目录（产物落 dos/）",
        summary="纯 Gamma 点 GW-DOS 建档（Multiwfn 建档 + 基组缝合 + GW/PDOS 面板）",
        target=("flows.esc", "run_pdos_workflow"),
        wizard=(WIZARD_DATA_DIR, WIZARD_MULTIWFN, WIZARD_PROFILES, WIZARD_CP2K_BIN),
        prompts=(PROMPT_PROFILE,),
        renders_submit_script=True,
        can_submit=False,
        spec_workflows=(SpecWorkflow(
            "dos",
            prompt_order=(
                "GW 自洽层级 1/2/3 (G0W0/evGW0/evGW)", "QUADRATURE_POINTS",
                "CORR_MOS_OCC", "CORR_MOS_VIRT", "PDOS NLUMO", "PDOS COMPONENTS",
                "是否展开高级选项 y/N", "（高级）EV_GW_ITER", "（高级）ADDED_MOS",
                "（高级）WFC_GPW CUTOFF", "（高级）WFC_GPW REL_CUTOFF",
                "（高级）WFC_GPW EPS_FILTER",
            ),
        ),),
    ),
    Command(
        name="neb",
        group=GROUP_NEB,
        directory="任意目录（产物落 neb/）",
        summary="一体化 NEB 流水线（端点建模→递交→守护监控→插值提交）",
        target=("flows.neb.neb", "run_neb_workflow"),
        wizard=(WIZARD_DATA_DIR, WIZARD_MULTIWFN, WIZARD_PROFILES, WIZARD_CP2K_BIN),
        prompts=(PROMPT_NEB_SKIP_ENDPOINTS, PROMPT_NEB_NO_WAIT, PROMPT_PROFILE,
                 PROMPT_RECOVER_ATTEMPTS),
        positional_default="neb",
        passes_dry_run=True,
        renders_submit_script=True,
        can_submit=True,
        spec_workflows=(SpecWorkflow(
            "neb",
            prompt_order=(
                "目标元素", "起点序号", "终点序号",
                "自旋 y/n（spec 可用 options.spin 跳过）",
                "净电荷 CHARGE（回车 = 继承母版；spec 可用 options.charge 点名）",
                "自旋多重度 MULTIPLICITY（回车 = 由母版/MAG 推导；spec 可用 options.mult 点名）",
                "NUMBER_OF_REPLICA", "NSTEPS_IT", "K_SPRING", "插值 1/2", "优化算法 1/2",
                "（仅 DIIS）最大步数", "CI-NEB y/n（spec 可用 options.ci_neb 跳过）",
                "（仅启用 CI）NSTEPS_IT", "收敛力阈值", "Slurm 墙钟",
            ),
        ),),
    ),
    Command(
        name="neb3",
        group=GROUP_NEB,
        directory="能带工作目录（产物落 path_step_<帧>）",
        summary="能带接力重启（提取指定帧全部镜像续跑）",
        target=("flows.neb.neb3", "run_neb3_workflow"),
        wizard=(WIZARD_DATA_DIR, WIZARD_PROFILES, WIZARD_CP2K_BIN),
        prompts=(PROMPT_PROFILE,),
        positional_default="-1",
        renders_submit_script=True,
        can_submit=False,
        spec_workflows=(SpecWorkflow(
            "neb3",
            prompt_order=("优化算法 1/2", "最大步数", "BACKUP_COPIES"),
        ),),
    ),
    Command(
        name="aimd_single",
        group=GROUP_AIMD,
        directory="结构优化工作目录（产物落 md/）",
        summary="单点缺陷动力学造样（空位剔除 + ASPC 外推 + CSVR 控温 + 自动递交）",
        target=("flows.aimd", "run_aimd_single_workflow"),
        wizard=(WIZARD_DATA_DIR, WIZARD_PROFILES, WIZARD_CP2K_BIN),
        prompts=(PROMPT_PROFILE,),
        positional_default="md",
        passes_dry_run=True,
        renders_submit_script=True,
        can_submit=True,
        spec_workflows=(SpecWorkflow(
            "aimd_single",
            prompt_order=(
                "是否删原子 y/n", "（删）元素", "（删）个数", "（删）方式 1/2",
                "（随机）种子 或 （指定）序号",
                "净电荷 CHARGE（本命令不提问 UKS，UKS 继承母版；spec: options.charge）",
                "自旋多重度 MULTIPLICITY（回车 = 由母版/MAG 推导；spec: options.mult）",
                "（母版有 OT 时）SCF 策略 1/2",
                "STEPS", "TIMESTEP", "TEMPERATURE", "ENSEMBLE",
                "（定压系综）定向晶胞弛豫 VIRIAL 分量",
                "沿用母版显式初速度 y/n", "初速度随机种子 &GLOBAL/SEED",
                "打印频率", "重启频率", "BACKUP_COPIES", "CSVR TIMECON", "PRESSURE",
                "BAROSTAT TIMECON", "EPS_SCF", "输出受力 y/n", "Slurm 墙钟",
            ),
        ),),
    ),
    Command(
        name="aimd_grad",
        group=GROUP_AIMD,
        directory="结构优化工作目录（产物落 gradient_md/ 多个子目录）",
        summary="梯度累计扣取批量 AIMD（0/1 阶梯模式 + 随机种子死锁 + eV 门禁）",
        target=("flows.aimd", "run_aimd_grad_workflow"),
        wizard=(WIZARD_DATA_DIR, WIZARD_PROFILES, WIZARD_CP2K_BIN),
        prompts=(PROMPT_PROFILE, PROMPT_MAX_PARALLEL),
        positional_default="gradient_md",
        passes_dry_run=True,
        passes_submit_flag=True,
        renders_submit_script=True,
        can_submit=True,
        spec_workflows=(SpecWorkflow(
            "aimd_grad",
            prompt_order=(
                "目标元素", "每次扣取个数", "（>1 时）模式 0/1", "累计上限",
                "随机种子", "（母版有 OT 时）SCF 策略 1/2", "STEPS", "TIMESTEP",
                "TEMPERATURE", "ENSEMBLE",
                "（定压系综）定向晶胞弛豫 VIRIAL 分量",
                "沿用母版显式初速度 y/n",
                "初速度随机种子 &GLOBAL/SEED",
                "打印频率", "重启频率", "BACKUP_COPIES", "CSVR TIMECON", "PRESSURE",
                "BAROSTAT TIMECON", "EPS_SCF", "输出受力 y/n", "Slurm 墙钟",
                "净电荷 CHARGE（本命令不提问 UKS，UKS 继承母版；只在逐阶段循环之前问一次；"
                "spec: options.charge）",
                "自旋多重度 MULTIPLICITY（同上；显式值只锁基准（未扣取）阶段；spec: options.mult）",
            ),
        ),),
    ),
    Command(
        name="restart",
        group=GROUP_RESTART,
        directory="断点所在目录（默认当前目录）",
        summary="断点接力 + 轨迹/日志重叠清洗缝合（裸命令先清洗再接力）",
        target=("flows.restart", "run_restart_workflow"),
        # 统一入口 `restart [目录] [子命令]`：位置参数规则 + 只有真的接力时才问配方。
        handler="restart",
        wizard=(WIZARD_DATA_DIR, WIZARD_PROFILES, WIZARD_CP2K_BIN),
        data_dir_requires_generated_script=True,
        # 只衍生 cp2k_restart.sh 并打印 `👉 sbatch ...`，不代为提交。
        can_submit=False,
        spec_workflows=(SpecWorkflow(
            "restart",
            prompt_order=("无提问（多 PROJECT 时才要求选择断点）",),
        ),),
    ),
    Command(
        name="convert",
        group=GROUP_CONVERT,
        directory="含 *pos*.pdb 轨迹的目录",
        summary="PDB 轨迹逆向提取（CONTCAR / CELL+XYZ）",
        # 子命令 `convert pdb` / `convert pdb_xyz` 由具名处理器分派，故无统一 target。
        handler="convert",
        can_submit=False,
        spec_workflows=(
            SpecWorkflow("convert_pdb", ("（多个 PDB 时）选择文件序号",),
                         ("flows.convert", "run_pdb_to_contcar_workflow")),
            SpecWorkflow("convert_pdb_xyz", ("（多个 PDB 时）选择文件序号",),
                         ("flows.convert", "run_pdb_to_cell_xyz_workflow")),
        ),
    ),
    Command(
        name="conv",
        group=GROUP_CONV,
        directory="含 *.out 或 *-BAND*.out 的目录",
        summary="收敛与能带监控（含 ASE 平滑拟合势垒/TS 定位）",
        target=("flows.conv", "run_convergence_workflow"),
        # 子命令 `conv neb_energy|neb_force|neb_traj` 由具名处理器分派。
        handler="conv",
        can_submit=False,
        spec_workflows=(
            SpecWorkflow("conv", ("无提问",)),
            SpecWorkflow("conv_neb_energy", ("无提问",),
                         ("flows.conv", "run_neb_energy_workflow")),
            SpecWorkflow("conv_neb_force", ("无提问",),
                         ("flows.conv", "run_neb_force_workflow")),
        ),
    ),
    Command(
        name="slurm",
        group=GROUP_TOOLS,
        directory="目标目录（默认当前目录）",
        summary="生成/更新提交脚本 cp2k_slurm.sh（内置 cpu/gpu profile）",
        # 细项（配方 / 输入输出 / 作业名 / 只打印）在工作流里问，故走具名处理器。
        handler="slurm",
        wizard=(WIZARD_PROFILES, WIZARD_CP2K_BIN),
        renders_submit_script=True,
        can_submit=False,
    ),
    Command(
        name="scf",
        group=GROUP_TOOLS,
        directory="失败作业所在目录",
        summary="SCF 失败诊断与 &SCF 阶梯升级重投（原输入时间戳留档）",
        handler="scf",
        can_submit=True,
    ),
    Command(
        name="recover",
        group=GROUP_TOOLS,
        directory="失败作业所在目录",
        summary="失败分类与自动恢复（只有 SCF 才改输入）",
        handler="recover",
        can_submit=True,
    ),
    Command(
        name="spec",
        group=GROUP_TOOLS,
        directory="任意目录（按规格里的 workflow）",
        summary="非交互任务规格（脚本/CI 驱动）",
        handler="spec",
        # 唯一接受 `--template`（生成 spec 骨架）的命令。
        accepts_template=True,
        can_submit=True,
    ),
    Command(
        name="help",
        aliases=("h", "-h", "--help"),
        group=GROUP_TOOLS,
        directory="任意目录",
        summary="帮助菜单（本执行向导；完整手册见 docs/commands.md）",
        handler="help",
        can_submit=False,
    ),
)


# =========================================================================
# 🔎 派生视图：消费者只许通过下面这些函数读表（不要在别处再抄一份名字清单）
# =========================================================================
def entries():
    """表里的全部条目（声明顺序）。"""
    return COMMANDS


def lookup(name):
    """按名字或别名查条目（大小写不敏感）；未注册返回 None。"""
    key = (name or "").lower()
    for entry in COMMANDS:
        if key == entry.name or key in entry.aliases:
            return entry
    return None


def command_names():
    """全部**规范**命令名（不含别名）。"""
    return {entry.name for entry in COMMANDS}


def alias_names():
    """全部别名（不含规范名）。"""
    return tuple(alias for entry in COMMANDS for alias in entry.aliases)


def long_flags():
    """别名里以 `--` 开头的长开关（如 help 的 `--help`）：命令行必须放行它们。"""
    return tuple(sorted(a for a in alias_names() if a.startswith("--")))


def command_map():
    """`{命令: (在哪个目录执行, 一行作用)}`——菜单/文档用的薄视图。"""
    return {entry.name: (entry.directory, entry.summary) for entry in COMMANDS}


def groups():
    """`{分组键: (条目, ...)}`，保持表里的声明顺序。"""
    out = {}
    for entry in COMMANDS:
        out.setdefault(entry.group, []).append(entry)
    return {key: tuple(value) for key, value in out.items()}


def commands_with_wizard(question):
    """会问某个"按需才问"问题的命令集合（frozenset）。"""
    return frozenset(e.name for e in COMMANDS if question in e.wizard)


def commands_rendering_script():
    """会现场生成提交脚本的命令集合（决定 data 目录 / 自定义 profile 要不要问）。"""
    return frozenset(e.name for e in COMMANDS if e.renders_submit_script)


def commands_that_can_submit():
    """会真的提交作业的命令集合（`--no-submit` 对它们有实际影响）。"""
    return frozenset(e.name for e in COMMANDS if e.can_submit)


def spec_workflows():
    """全部 spec workflow 声明，按表里的顺序。"""
    return tuple(w for e in COMMANDS for w in e.spec_workflows)


def workflow_names():
    """全部 spec workflow 名。"""
    return tuple(w.name for w in spec_workflows())


def workflow_targets():
    """`{workflow 名: (模块, 函数)}`——`core.spec.WORKFLOW_TARGETS` 的来源。"""
    return {w.name: w.resolve_target(e)
            for e in COMMANDS for w in e.spec_workflows}


def prompt_orders():
    """`{workflow 名: [提问顺序说明]}`——`core.spec.PROMPT_ORDERS` 的来源。"""
    return {w.name: list(w.prompt_order)
            for e in COMMANDS for w in e.spec_workflows}


def workflow_of_command(command):
    """某个（规范）命令名对应的 spec workflow 声明（可按名字取回）。"""
    entry = lookup(command)
    return entry.spec_workflows if entry is not None else ()
