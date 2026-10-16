# 目录结构与模块职责

根目录只保留**入口文件**（`cp2kflow.py`）与两个 Level 1 共享层（`ui.py` / `slurmgen.py`，
`flows/` 也要 import 它们），CLI 专属的支撑模块全部收进 `cli/` 包，实现收进 `core/` 与 `flows/`：

```
cp2kflow-ui/
├── cp2kflow.py          # CLI 入口：只剩 main() + 路由查表（< 200 行，见分层规则第 5 条）
├── cli/                 # CLI 层：入口文件的全部支撑模块（依赖方向 cli/ → flows/ui/slurmgen/core）
│   ├── __init__.py      #   包说明：这一层拥有什么 + 单向依赖规则（谁都不许反过来 import cli）
│   ├── cli_args.py      #   命令行开关表面 + 已取消开关报错 + 已取消环境变量点名
│   ├── wizard.py        #   命令开始前的配置向导 + 执行过程中的编排提问
│   ├── handlers.py      #   需要专门编排的具名处理器（slurm/scf/recover/spec/restart/…）
│   ├── spec.py          #   非交互任务规格（读规格 → 解析注册表 workflow → 运行它）
│   └── clihelp.py       #   帮助层：菜单渲染（菜单那一行来自 core/registry.py，不手写清单）
├── ui.py                # 交互层 + **调度层**：提问 / 面板 / 任务提交的单一出口 / 作业层原语
│                        #   （submit / submit_many / job_state / query_job_state / job_check /
│                        #    wait_for / JobVerdict / WaitResult / 可注入的队列命令）
│                        #   Level 1 共享层：flows/ 也 import 它，故**不进** cli/
├── slurmgen.py          # 脚本层：唯一写作业脚本的地方（改写母版 + 内置 CPU/GPU profile 渲染）
│                        #   同样是 Level 1 共享层（flows/ 也 import），故留在根目录
├── core/                # 基础设施（不 import cli/flows/ase/ui/slurmgen，不在 import 期拉进 ASE）
│   ├── registry.py      #   命令注册表：名字/别名/菜单行/落点/提问/开关的**唯一真相源**
│   ├── config.py        #   CP2K data 目录探测、基组/势解析、TM 的 MAG/U 表、默认墙钟、运行时选项
│   ├── cp2kinp.py       #   CP2K 输入的结构化编辑（往返无损的段/关键字树）
│   └── fsutil.py        #   安全归档、文件选择、结构兜底优先级、参数落盘
├── flows/               # 工作流（需要 ASE/numpy/scipy）
│   ├── common.py        #   ASE 依赖 + 电荷/自旋裁决 + CP2K 输入解析
│   ├── scf_guard.py     #   CP2K 的 SCF 失败诊断 → &SCF 升级阶梯（领域知识，故在领域层）
│   ├── recovery.py      #   失败分类与自动恢复（依赖上面的阶梯，故同样在领域层）
│   ├── esc.py           #   dos：GW-DOS 建档（含 GW/PDOS 面板）
│   ├── conv.py          #   收敛/能带监控（neb_energy / neb_force / neb_traj）
│   ├── convert.py       #   PDB 逆向提取
│   ├── restart.py       #   断点接力 + 轨迹缝合
│   ├── opt/             #   cell / geo 几何优化
│   ├── aimd/            #   aimd_single / aimd_grad（共同用 aimd/utils.py 改写输入）
│   └── neb/             #   neb / neb3 能带寻径
├── docs/                # 文档（索引见 docs/README.md）
└── tests/               # 测试（跑法与覆盖清单见 docs/testing.md）
```

## 分层规则

1. **`core/` 不许 import `cli/`、`flows/`、`ase`、`ui`、`slurmgen`**——这样 `help` / `slurm` /
   `restart` / `scf` / `spec` 在没装 ASE 的机器上照样能跑（有测试钉住）。
   `core/` 里也**一个 `import_module` 都不许有**：动态加载 `flows.*` 的非交互编排
   （`cli/spec.py`）属于 CLI 层的编排，不属于基础设施层——它要是留在 `core/`，静态上
   干净的 `core/` 会在运行期照样依赖 `flows`，那条通路是静态守卫扫不到的。
   `core` 也不知道 Slurm 存在：队列命令（sbatch/squeue/sacct）一个字都不许出现，
   作业层原语只在 `ui.py` 里定义——两条红线由 `tests/test_layering.py` 常驻守着。
2. **`flows/` 之间不互相 import**：需要共用的逻辑下沉到 `flows/common.py`
   或 `core/`，避免工作流彼此耦合（`flows/recovery.py` 是**同层平铺**的共享模块，
   与 `flows/common.py` 同级，不是"包与包互引"）。
3. **只有一个地方能提交作业**：`ui.submit_task()`。dry-run、交互确认、
   非 tty 保护、Job ID 解析都在那里，新工作流不要自己拼 `sbatch`。
4. **只有一个地方能改 &SCF**：`flows/aimd/utils.py` 的 SCF 重建、
   `flows/scf_guard.py` 的升级阶梯——两边用的段体写法保持一致。
5. **入口文件保持极薄**：`cp2kflow.py` 只放 `main()`（扫出 `--no-submit` 并下推给 `ui`）
   与路由（`_dispatch` → 具名处理器 / 通用分派）。开关表面、按需提问、具名处理器分别在
   `cli/cli_args.py` / `cli/wizard.py` / `cli/handlers.py`——它们收在 `cli/` 包里是**故意的**：
   `handlers.py` 必须引用 `flows.*`、`wizard.py` 必须引用 `ui`，放进 `core/` 就把规则 1 的
   依赖方向倒过来了；而 `ui.py` / `slurmgen.py` **留在根目录**（Level 1 共享层）也是故意的：
   `flows/*` 也 import 它们，收进 `cli/` 会让 `flows → cli` 变成必需，单向依赖立刻破掉。
   依赖方向只有一条：`cli/ → flows/ · ui · slurmgen · core/`，反过来（`core` / `flows` /
   `ui` / `slurmgen` → `cli`）一步都不许走。路由**只许查表**
   （`registry.lookup`），不许出现 `if cmd in [...]` / `elif cmd == 'xxx'` 式的命令名
   清单——`tests/test_clihelp.py` 与 `tests/test_command_registry.py` 会扫源码守住这条。

## 新增一个工作流要动哪些文件

1. 在 `flows/` 下新建模块，函数签名统一为
   `run_xxx_workflow(target_dir="xxx", spin=None, charge=None, mult=None, dry_run=False, profile="cpu", **其他)`；
2. 交互提问走 `ui.ask*()`，提交走 `ui.submit_task()`；
3. 在 `core/registry.py` 的 `COMMANDS` 表里加**一行** `Command(...)`：名字/别名、菜单那一行、
   落点 `(模块, 函数)`、会问哪些问题、能不能提交。路由 / 菜单 / spec / 执行向导四边全部
   从这一行派生，`cp2kflow.py` / `cli/clihelp.py` / `cli/spec.py` **一行都不用改**；
4. 只有"位置参数规则 / 子命令 / 就地诊断升级 / 生成脚本 / 打印菜单"这类命令才需要在
   `cli/handlers.py` 里加一个具名处理器，并在那一行的 `handler=` 里点名它；
5. 在 `docs/commands.md` 里补一节（防漂移测试会检查"路由 / 菜单 / spec / 文档 / 向导"五边一致）；
6. 在 `tests/` 加回归测试（照抄同类工作流的测试骨架：`workdir` + `fake_multiwfn`
   + `patched_inputs`）。

## 运行时选项（已取消环境变量）

用户可见的 8 个环境变量已**取消**（设了只在命令开始时被逐条点名警告并忽略）：
`CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR`、`CP2KFLOW_MULTIWFN`、`CP2KFLOW_WALLTIME`、
`CP2KFLOW_TM_TABLE`、`CP2KFLOW_SLURM_PROFILES`、`CP2KFLOW_DEBUG`、`CP2KFLOW_LEGACY_POSCAR`、
`CP2KFLOW_CP2K_BIN`。

替代通道是 `core/config.py` 的**运行时选项**（模块级 `RuntimeOptions`，只在进程内生效）：

| 运行时选项 | 取代 | 读取方 |
|---|---|---|
| `data_dir` | `CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` | `config.data_dir_candidates()`（候选目录第一位） |
| `multiwfn` | `CP2KFLOW_MULTIWFN` | `config.multiwfn_command()` |
| `walltime` | `CP2KFLOW_WALLTIME` | `config.default_walltime()`（`slurmgen` 的默认值） |
| `tm_table` | `CP2KFLOW_TM_TABLE` | `config.transition_metal_table()` |
| `slurm_profiles` | `CP2KFLOW_SLURM_PROFILES` | `slurmgen._json_profiles()` |
| `cp2k_bin` | `CP2KFLOW_CP2K_BIN` | `slurmgen.resolve_cp2k_binary()` |

API：`set_runtime_option(name, value)`（返回原值）/ `runtime_option(name)` /
`clear_runtime_options()` / `runtime_options_snapshot()` / `restore_runtime_options(...)`。
交互提问在 `cli/wizard.py:_prepare_command()`（按需才问，回车 = 现状）；
非交互通道是 `spec` 的 `options`（同名键，`cli/spec.py` 负责写入与跑完恢复）与直接调用上面的 API。
`CP2KFLOW_DEBUG` 没有替代选项：未处理异常**总是**打印完整堆栈。

仍然生效的环境变量：`CP2KFLOW_KEEP_TMP`（测试跑完保留 `tests/_tmp` 现场）。
