"""📋 非交互任务规格（spec）：让整条流水线可以被脚本、CI 或批处理驱动。

为什么这样设计
--------------
各工作流的参数是靠交互提问收集的。与其把 8 个工作流全部改造成"参数对象"式接口
（改动面大、且会破坏现有的交互体验），这里采取**带校验的逐条应答**：

1. `workflow` 指定要跑哪个工作流；
2. `options` 直接作为关键字参数传给该工作流 —— **用真实函数签名校验**，
   写错名字立刻报错，不会静默失效；
3. `answers` 按顺序喂给 `input()`；回答不够时立刻抛错并**回显具体那条提问**，
   这样提示词改动后能一眼定位要补哪一项。

⚠️ 命令行只剩 `--no-submit` 一个开关（提交控制），其余控制全部改为"执行过程中提问"，
所以 **`options` 是非交互控制的唯一通道**：`profile` / `max_parallel` / `ci_neb` /
`ci_steps` / `barostat_virial` / `recover_attempts` / `spin` / `charge` / `mult` /
`legacy_poscar` … 都在这里传，写错名字会被函数签名校验立刻拒绝。

`options` 里还可以直接写**运行时选项**（取代已取消环境变量的那 6 个）：
`data_dir` / `multiwfn` / `walltime` / `tm_table` / `slurm_profiles` / `cp2k_bin`。
它们不是工作流参数，而是转发给 `core.config.set_runtime_option`，**只在本次运行内生效**
（跑完自动恢复原值），因此同一进程里连跑多份 spec 不会互相污染。已取消的环境变量
（`CP2KFLOW_DATA_DIR` / `CP2KFLOW_MULTIWFN` / `CP2KFLOW_WALLTIME` / `CP2KFLOW_TM_TABLE` /
`CP2KFLOW_SLURM_PROFILES` / `CP2KFLOW_DEBUG` / `CP2KFLOW_LEGACY_POSCAR` /
`CP2KFLOW_CP2K_BIN`）**一律不再被读取**。

规格文件用 JSON（标准库，零依赖）；装了 PyYAML 时也接受 YAML。

示例（cell）::

    {
      "workflow": "cell",
      "description": "Li2FeCl4 全胞优化，强制自旋 + 净电荷 -1",
      "options": {"spin": true, "charge": -1, "profile": "cpu", "data_dir": "/opt/cp2k/data"},
      "answers": ["1", "", "", "", "", "", "1", "1", ""]
    }

`options.charge` / `options.mult` 是"净电荷 / 自旋多重度"提问的**非交互等价**：
给了就跳过对应提问（`answers` 里因此少两项）。不给时按上面那条顺序提问，
回车 = 继承母版 / 由 MAG 推导，与本改动前逐字节一致。

生成骨架：`python cp2kflow.py spec --template neb`
"""

import builtins
import importlib
import inspect
import json
import os
import sys

from . import config

TOP_LEVEL_KEYS = {"workflow", "options", "answers", "_prompt_order", "description"}

#: 只在本次 spec 运行内生效的运行时选项（取代已取消的环境变量）。
RUNTIME_OPTION_KEYS = frozenset(config.RUNTIME_OPTION_NAMES)

#: 规范的 workflow 名 → (模块, 函数)
WORKFLOW_TARGETS = {
    "cell": ("flows.opt", "run_cell_opt_workflow"),
    "geo": ("flows.opt", "run_geo_opt_workflow"),
    "dos": ("flows.esc", "run_pdos_workflow"),
    "neb": ("flows.neb", "run_neb_workflow"),
    "neb3": ("flows.neb", "run_neb3_workflow"),
    "aimd_single": ("flows.aimd", "run_aimd_single_workflow"),
    "aimd_grad": ("flows.aimd", "run_aimd_grad_workflow"),
    "restart": ("flows.restart", "run_restart_workflow"),
    "convert_pdb": ("flows.convert", "run_pdb_to_contcar_workflow"),
    "convert_pdb_xyz": ("flows.convert", "run_pdb_to_cell_xyz_workflow"),
    "conv": ("flows.conv", "run_convergence_workflow"),
    "conv_neb_energy": ("flows.conv", "run_neb_energy_workflow"),
    "conv_neb_force": ("flows.conv", "run_neb_force_workflow"),
}

#: 文档用途：各工作流**内部**的提问顺序（与代码/测试一致；answers 不足时会报出具体提问）。
#:
#: ⚠️ 命令行只剩 `--no-submit` 一个开关，其余控制全部改为"执行过程中提问"：
#: 其中一类提问发生在**进入工作流之前**（执行向导层：提交脚本配方 profile、neb 的
#: 跳过端点/立即返回/恢复次数、aimd_grad 的并行上限、scf 的升级级别、recover 的
#: 恢复次数与 Slurm 状态、slurm 的细项、以及"按需才问"的运行时选项向导——
#: CP2K data 目录 / Multiwfn / 自定义 MAG-U 表 / 自定义 profile）。
#: 那些提问**不占 answers**——非交互时一律通过 `options` 传（见下表 options 列；
#: 运行时选项直接写同名键，如 `options.data_dir`），因此这里的顺序只覆盖工作流内部的提问。
PROMPT_ORDERS = {
    "cell": ["协议集 1/2", "自旋 UKS y/n（spec 可用 options.spin 跳过）",
             "净电荷 CHARGE（回车 = 继承母版 0；spec 可用 options.charge 点名）",
             "自旋多重度 MULTIPLICITY（回车 = 由母版/MAG 推导；spec 可用 options.mult 点名）",
             "沿用默认 MAG/U y/n",
             "MAX_ITER", "TRUST_RADIUS", "EPS_SCF (eV)", "MAX_SCF", "SCF 算法 1/2",
             "OT 加速器 1/2", "收敛力阈值 (eV/Å)"],
    "geo": ["无提问（options.legacy_poscar 控制是否覆盖 POSCAR；执行向导会先问一次）"],
    "dos": ["GW 自洽层级 1/2/3 (G0W0/evGW0/evGW)", "QUADRATURE_POINTS",
            "CORR_MOS_OCC", "CORR_MOS_VIRT", "PDOS NLUMO", "PDOS COMPONENTS",
            "是否展开高级选项 y/N", "（高级）EV_GW_ITER", "（高级）ADDED_MOS",
            "（高级）WFC_GPW CUTOFF", "（高级）WFC_GPW REL_CUTOFF",
            "（高级）WFC_GPW EPS_FILTER"],
    "neb": ["目标元素", "起点序号", "终点序号", "自旋 y/n（spec 可用 options.spin 跳过）",
            "净电荷 CHARGE（回车 = 继承母版；spec 可用 options.charge 点名）",
            "自旋多重度 MULTIPLICITY（回车 = 由母版/MAG 推导；spec 可用 options.mult 点名）",
            "NUMBER_OF_REPLICA", "NSTEPS_IT", "K_SPRING", "插值 1/2", "优化算法 1/2",
            "（仅 DIIS）最大步数", "CI-NEB y/n（spec 可用 options.ci_neb 跳过）",
            "（仅启用 CI）NSTEPS_IT", "收敛力阈值", "Slurm 墙钟"],
    "neb3": ["优化算法 1/2", "最大步数", "BACKUP_COPIES"],
    "aimd_single": ["是否删原子 y/n", "（删）元素", "（删）个数", "（删）方式 1/2",
                    "（随机）种子 或 （指定）序号",
                    "净电荷 CHARGE（本命令不提问 UKS，UKS 继承母版；spec: options.charge）",
                    "自旋多重度 MULTIPLICITY（回车 = 由母版/MAG 推导；spec: options.mult）",
                    "（母版有 OT 时）SCF 策略 1/2",
                    "STEPS", "TIMESTEP", "TEMPERATURE", "ENSEMBLE",
                    "（定压系综）定向晶胞弛豫 VIRIAL 分量",
                    "沿用母版显式初速度 y/n", "初速度随机种子 &GLOBAL/SEED",
                    "打印频率", "重启频率", "BACKUP_COPIES", "CSVR TIMECON", "PRESSURE",
                    "BAROSTAT TIMECON", "EPS_SCF", "输出受力 y/n", "Slurm 墙钟"],
    "aimd_grad": ["目标元素", "每次扣取个数", "（>1 时）模式 0/1", "累计上限",
                  "随机种子", "（母版有 OT 时）SCF 策略 1/2", "STEPS", "TIMESTEP",
                  "TEMPERATURE", "ENSEMBLE",
                  "（定压系综）定向晶胞弛豫 VIRIAL 分量",
                  "沿用母版显式初速度 y/n",
                  "初速度随机种子 &GLOBAL/SEED",
                  "打印频率", "重启频率", "BACKUP_COPIES", "CSVR TIMECON", "PRESSURE",
                  "BAROSTAT TIMECON", "EPS_SCF", "输出受力 y/n", "Slurm 墙钟",
                  "净电荷 CHARGE（本命令不提问 UKS，UKS 继承母版；只在逐阶段循环之前问一次；"
                  "spec: options.charge）",
                  "自旋多重度 MULTIPLICITY（同上；显式值只锁基准（未扣取）阶段；spec: options.mult）"],
    "restart": ["无提问（多 PROJECT 时才要求选择断点）"],
    "convert_pdb": ["（多个 PDB 时）选择文件序号"],
    "convert_pdb_xyz": ["（多个 PDB 时）选择文件序号"],
    "conv": ["无提问"],
    "conv_neb_energy": ["无提问"],
    "conv_neb_force": ["无提问"],
}


class SpecError(RuntimeError):
    """spec 内容不合法或回答不足。"""


class ScriptedInput:
    """把交互提问替换成预先写好的答案序列，并在答案不足时给出可定位的错误。"""

    def __init__(self, answers, echo=True):
        self.answers = [str(a) for a in answers]
        self.index = 0
        self.echo = echo
        self.prompts = []

    def __call__(self, prompt=""):
        text = (prompt or "").strip().splitlines()
        label = text[-1] if text else ""
        if self.index >= len(self.answers):
            raise SpecError(
                f"spec 的 answers 不足：第 {self.index + 1} 个提问无法回答\n"
                f"       提问内容: {label!r}\n"
                f"       已用答案: {self.answers}"
            )
        value = self.answers[self.index]
        self.index += 1
        self.prompts.append(label)
        if self.echo:
            print(f"    [spec] {label} -> {value!r}")
        return value


def load_spec(path):
    """读取 spec 文件；JSON 恒可用，YAML 需要环境里有 PyYAML。"""
    if not os.path.exists(path):
        raise SpecError(f"找不到 spec 文件: {path}")
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    if path.lower().endswith((".yaml", ".yml")):
        try:
            import yaml
        except ImportError:
            raise SpecError("读取 YAML 需要 PyYAML；可以把 spec 改写成 JSON（功能等价）")
        try:
            return yaml.safe_load(text)
        except Exception as exc:
            raise SpecError(f"YAML 解析失败: {exc}")
    try:
        return json.loads(text)
    except ValueError as exc:
        raise SpecError(f"JSON 解析失败: {exc}")


def resolve_workflow(workflow):
    """返回 (函数, 可接受的参数名集合)。"""
    if workflow not in WORKFLOW_TARGETS:
        raise SpecError(f"未支持的 workflow: {workflow!r}\n"
                        f"       可用: {', '.join(sorted(WORKFLOW_TARGETS))}")
    module_name, func_name = WORKFLOW_TARGETS[workflow]
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise SpecError(f"加载工作流 {workflow} 失败（{exc}）")
    if not hasattr(module, func_name):
        raise SpecError(f"模块 {module_name} 里没有 {func_name}（实现改动后请同步 spec.py）")
    func = getattr(module, func_name)
    accepted = set(inspect.signature(func).parameters)
    return func, accepted


def build_template(workflow):
    """生成该工作流的 spec 骨架（含全部可传参数与提问顺序说明）。

    除工作流自己的关键字参数外，还列出 6 个运行时选项（`data_dir` / `multiwfn` /
    `walltime` / `tm_table` / `slurm_profiles` / `cp2k_bin`，默认 null = 不设置），
    它们是已取消环境变量的替代通道。
    """
    func, accepted = resolve_workflow(workflow)
    options = {}
    for name, param in inspect.signature(func).parameters.items():
        default = param.default
        options[name] = default if default is not inspect.Parameter.empty else None
    for name in config.RUNTIME_OPTION_NAMES:
        options.setdefault(name, None)
    return {
        "workflow": workflow,
        "description": f"{workflow} 非交互任务规格；options 里不需要的键可以删掉"
                       f"（data_dir/multiwfn/walltime/tm_table/slurm_profiles/cp2k_bin 是"
                       f"运行时选项，取代已取消的环境变量）",
        "_prompt_order": PROMPT_ORDERS.get(workflow, ["未收录，answers 不足时会报出具体提问"]),
        "options": options,
        "answers": [],
    }


def _split_runtime_options(options, accepted, workflow):
    """把 `options` 里的运行时选项拆出来（返回 (工作流参数, 运行时选项)）。

    名字同时出现在函数签名与运行时选项表里时，**函数签名优先**（工作流参数语义更具体）；
    其余不认识的名字照旧报错，绝不静默吞掉。
    """
    runtime = {}
    for key in list(options):
        if key in RUNTIME_OPTION_KEYS and key not in accepted:
            runtime[key] = options.pop(key)
    bad = set(options) - accepted
    if bad:
        raise SpecError(f"workflow [{workflow}] 不接受这些参数: {', '.join(sorted(bad))}\n"
                        f"       可用: {', '.join(sorted(accepted))}\n"
                        f"       运行时选项（已取消环境变量的替代通道）: "
                        f"{', '.join(sorted(RUNTIME_OPTION_KEYS))}")
    for key, value in runtime.items():
        if value is not None and not isinstance(value, str):
            raise SpecError(f"运行时选项 {key} 必须是字符串或 null，收到 {value!r}")
    return options, runtime


def run_spec(spec, echo=True, dry_run=None):
    """按 spec 执行工作流；返回 0。异常一律是 SpecError 或工作流自身抛出的异常。

    `dry_run=True` 时（命令行 `spec <规格> --no-submit`）向**接受 `dry_run` 的工作流**
    注入 `dry_run=True`，让"只生成不提交"对 spec 驱动同样生效；接受不了的 workflow
    （如 `cell`，本来就不提交作业）不受影响。规格文件里显式写了的 `dry_run` 优先。

    `options` 里的运行时选项（`data_dir` / `multiwfn` / `walltime` / `tm_table` /
    `slurm_profiles` / `cp2k_bin`）会在运行前写进 `core.config`，**运行结束（含异常）后恢复原值**。
    """
    if not isinstance(spec, dict):
        raise SpecError("spec 顶层必须是 JSON 对象")
    unknown = set(spec) - TOP_LEVEL_KEYS
    if unknown:
        raise SpecError(f"spec 顶层出现未知字段: {', '.join(sorted(unknown))}\n"
                        f"       可用: {', '.join(sorted(TOP_LEVEL_KEYS))}")

    workflow = spec.get("workflow")
    options = dict(spec.get("options") or {})
    if not isinstance(options, dict):
        raise SpecError("options 必须是对象")

    func, accepted = resolve_workflow(workflow)
    options, runtime_options = _split_runtime_options(options, accepted, workflow)

    if dry_run and "dry_run" in accepted and "dry_run" not in options:
        options["dry_run"] = True
        print("   [--no-submit] 已向该 workflow 注入 dry_run=True（只生成不提交）")

    answers = spec.get("answers") or []
    if not isinstance(answers, list):
        raise SpecError("answers 必须是列表")

    print(f"\n📋 [spec] workflow = {workflow} | options = {options or '{}'} | "
          f"answers = {len(answers)} 条")
    if runtime_options:
        print(f"   [spec] 运行时选项 = {runtime_options}（本次运行内生效；"
              f"取代已取消的环境变量）")
    restored = {key: config.set_runtime_option(key, value)
                for key, value in runtime_options.items()}
    scripted = ScriptedInput(answers, echo=echo)
    original = builtins.input
    builtins.input = scripted
    try:
        func(**options)
    finally:
        builtins.input = original
        config.restore_runtime_options(restored)
    return 0


def run_spec_file(path, echo=True, dry_run=None):
    return run_spec(load_spec(path), echo=echo, dry_run=dry_run)


def print_template(workflow):
    print(json.dumps(build_template(workflow), ensure_ascii=False, indent=2, default=str))
    return 0
