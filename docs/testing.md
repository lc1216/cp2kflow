# CP2KFLOW 测试

## 运行

```bash
# 方式一：pytest（推荐；ml 环境已装）
pytest -q                     # 期望 70 passed
pytest -q -k charge_spin      # 只跑某个专题
pytest -q --lf                # 只重跑上次失败的

# 方式二：零依赖（没装 pytest 的机器也能跑）
python tests/run_tests.py -v

# 排查失败时保留临时工作区（默认跑完即删）
CP2KFLOW_KEEP_TMP=1 python tests/run_tests.py -v

# 受限环境（只读文件系统 / Windows 沙箱）里 pytest 无法建缓存目录时，
# 用 -p no:cacheprovider 关掉缓存插件，避免每次运行留下临时目录
python -m pytest -q -p no:cacheprovider
```

临时工作区建在 `tests/_tmp/`，**跑之前清一次、跑完再清一次**（`conftest.py` 与
`run_tests.py` 各自负责），所以正常跑完仓库里不会留下夹具目录；
`CP2KFLOW_KEEP_TMP=1` 时两处都跳过，保留现场排查。该目录已在 `pyproject.toml` 的
`norecursedirs` 中排除，不会被 pytest 当测试包扫描。

人工核对修复效果（打印真实的生成物，不做断言）：

```bash
python tests/_demo_fix_evidence.py
```

## 设计要点

这层测试**不需要 Linux / CP2K / Multiwfn / Slurm**：所有"生成 CP2K 输入文件"的路径都通过两个桩驱动。

| 设施 | 作用 |
|---|---|
| `helpers.workdir()` | 建独立工作目录并 chdir，隔离文件读写 |
| `helpers.patched_inputs()` | 把交互式 `input()` 换成注入序列，未预期的提问会直接报错 |
| `helpers.fake_cp2k_data()` | 造一份假 CP2K data 目录，并把它写进**运行时选项** `data_dir`（旧的 `CP2KFLOW_DATA_DIR` 环境变量已取消），退出时恢复原值 |
| `helpers.RuntimeOptionIsolationMixin` | 混入测试类即可：每个用例前后自动快照/恢复 `core.config` 的运行时选项（模块级全局状态，绝不许跨用例泄漏） |
| `helpers.fake_multiwfn()` | 替换 `subprocess.run`，按 Multiwfn 的命令行约定把模板写到目标 `.inp`；也可以"故意不写"来验证失败分支 |
| `helpers.MULTIWFN_CP2K_TEMPLATE` | 复刻 Multiwfn 真实产物（`BASIS_SET ...-q16` + `POTENTIAL GTH-PBE-q16`），用于锁死解析回归 |
| `helpers.write_cp2k_trajectory()` | 生成 CP2K 风格 `*-1.cell` / `*-pos-1.xyz` |
| `helpers.write_pdb()` | 生成列宽严格正确的多帧 PDB 轨迹 |

## 覆盖清单

- `test_cli.py`：命令路由、**已取消开关的大声报错**（含"取值不许被当成目录名"）、异常兜底
  （未处理异常**总是**打印完整堆栈）、已取消的 `CP2KFLOW_DEBUG` 只在大声点名里出现
- `test_runtime_options.py`：**已取消环境变量 → 运行时选项**这条主线的回归——
  逐条大声点名并忽略、配置向导"按需才问"（data 目录只在探测失败时 / Multiwfn 只在不在 PATH 上时 /
  三个自定义项——MAG/U 表、提交脚本 profile、CP2K 可执行文件路径——先问 `y/N` 默认 N /
  `restart` 只在真的会接力时）、提问集合与真实消费者一致（`geo` 不问 data 目录、
  `dos` 不问 MAG/U 表、`neb3`/`restart` 在探测失败时问 data 目录）、
  `spec` 的 `options` 驱动全部运行时选项且跑完（含异常）恢复原值
- `test_cli_entrypoint.py`：真实 `python cp2kflow.py <cmd>` 子进程——退出码、任意工作目录下可用、缺 POSCAR 时的干净失败
- `test_dependencies.py`：屏蔽 ASE 后的依赖边界——`help`/`restart`/`convert` 仍可用，`cell` 报错干净（不吐堆栈）
- `test_slurm.py`：提交脚本**改写层**（现居 `slurmgen.py`）：有/无引号、长选项
  `--time=`/`--job-name=`、缺行补插、缩进保留、无关行不动、墙钟规范化
- `test_layering.py`：**两条分层红线**的常驻守卫（扫源码，不依赖运行时状态）——
  `core/` 里不出现 sbatch/squeue/sacct、作业层函数只在 `ui.py` 里定义且各仅一处、
  `core/` 不 import `flows`/`ase`/`ui`/`slurmgen`（也不把移出去的模块 import 回来），
  也不 import 入口层 `cli/`；
  `core/` 里**一个 `import_module` 都没有**（动态加载 workflow 的落点在入口层 `cli/spec.py`）、
  `core/` 里剩下的 `flows` 字样只能是注册表的数据字符串、
  `ui.py` 里不出现 CP2K/VASP 领域词、除 `ui.py` 外没有模块持有队列命令字符串、
  脚本层不提交作业
- `test_cp2kinp.py`：往返无损（含 CRLF/无末尾换行）、路径查找、关键字改/删、段改名、
  缺段自动创建、段体替换、结构异常报错
- `test_phase6_features.py`：NEB 能量监控（按 STEP 号对齐、平滑拟合势垒/TS、JSON 导出、
  主日志回退选择）、CELL_OPT 内压列、AIMD `&CONSTRAINT` 继承、`--ntasks` 核数推断、
  restart 备份轮转
- `test_slurmgen.py`：CPU/GPU profile 渲染与字段、路径推导、binary/env 覆盖、
  profile JSON 覆盖、就地生成 vs 改写、只生成不提交（内部 `dry_run`）、脚本结构自检（Linux 上另有 `bash -n`）
- `test_slurm_jobs.py`：作业层（现居 `ui.py`）——提交解析 Job ID、`squeue`→`sacct` 状态回退、
  连续 UNKNOWN 的宽限、超时、失败作业清单、`max_parallel` 分波、只生成不提交（内部 `dry_run`）
- `test_config.py`：CP2K data 目录探测优先级、UZH/GTH 基组解析、TM 表 JSON 覆盖、POTENTIAL 价电子补全
- `test_restart.py`：`cp2k_restart.sh` 的 INPUT_FILE / OUTPUT_FILE 改写、最新断点选择、Slurm 日志不被误当主日志
- `test_cell_opt.py`：`POTENTIAL`/`BASIS_SET` 后缀不被重复追加、`RUN_TYPE` 强制、磁性/Hubbard 注入、陈旧产物的备份与失败退出、电荷/自旋裁决与开关
- `test_geo_opt.py`：原始 `POSCAR` 不被覆盖、母版缝合结果正确、job 参数落盘
- `test_convert.py`：原生 `*-pos-1.xyz` 与既有 `CONTCAR` 不被覆盖、输出自动备份
- `test_esc.py`：`dos` 的结构底相优先级（CONTCAR > POSCAR.relaxed > POSCAR）
- `test_aimd_utils.py`：AIMD 输入改写正常路径 + 模板缺段时给出明确错误
- `test_charge_spin.py`：`&KIND` 账本解析、多重度规则（含删磁性原子、奇偶修正、闭壳层拒收）、命令行覆盖
- `test_charge_mult_prompts.py`：净电荷 / 自旋多重度**交互提问**——消费者集合（只有 `cell`/`neb`/
  `aimd_single`/`aimd_grad`，`geo`/`dos` 签名里没有这两个参数）、回车 = 与改动前逐字节一致、
  点名值落地（`CHARGE 2` / `MULTIPLICITY 6` + `[自旋锁定]`）、奇偶冲突抛 `ChargeSpinError`、
  非法输入重问、`spec` 的 `options.charge`/`options.mult` 跳过提问
- `test_aimd_workflows.py`：`aimd_single` / `aimd_grad` 端到端——删原子后多重度随剩余磁矩下降
- `test_neb_workflow.py`：`neb` 端到端——端点缺陷态自旋 + 能带输入缝合 + 提交顺序
- `test_neb3_workflow.py`：`neb3` 接力重启——镜像帧提取（`frame_idx` 生效）、
  `&BAND` 控制流重组（MD/DIIS 两策略）、旧链/旧收敛段清除、提交脚本生成
- `test_conv.py`：缺 `neb.inp` 时明确报错而非 IndexError

## 模块职责（改动前先看这里）

| 模块 | 职责 | 依赖 |
|---|---|---|
| `cp2kinp.py` | CP2K 输入的结构化编辑（往返无损的段/关键字树），Phase 5 起取代逐行状态机 | 标准库 |
| `slurmgen.py`（**根目录**，脚本层） | 唯一写作业脚本的地方：母版改写 + 内置 CPU/GPU profile 渲染；不提交作业 | 标准库 |
| `config.py` | CP2K data 目录探测、基组/势解析、TM 的 MAG/U 表、Multiwfn 命令、默认墙钟、**运行时选项 API**（取代已取消的环境变量） | 标准库 |
| `ui.py`（**根目录**，调度层） | 提问助手 + **唯一的提交出口** `submit_task()` + 作业层原语（`submit` / `submit_many` / `job_state` / `query_job_state` / `job_check` / `wait_for` / `JobVerdict` / `WaitResult` / 可注入的队列命令）；`core/` 里不许出现这些 | 标准库 |
| `flows/scf_guard.py` | CP2K 的 SCF 失败诊断 → `&SCF` 升级阶梯（领域知识，故在领域层） | 标准库（`core.cp2kinp` / `core.fsutil`） |
| `flows/recovery.py` | 失败分类与自动恢复：只有 SCF 改输入、瞬时故障原样重投、其余只给建议 | 标准库（`flows.scf_guard` / `ui`） |
| `fsutil.py` | 安全归档、文件选择、结构兜底优先级、job 参数落盘 | 标准库 |
| `common.py` | ASE 依赖 + 电荷/自旋裁决 + CP2K 输入解析 | numpy/scipy/ase |
| `cp2kflow.py` | **只管入口 + 路由查表**（`main()` → `_dispatch` → 具名处理器 / 通用分派），**惰性导入**各工作流（`help`/`restart`/`convert` 不需要 ASE） | 标准库 |
| `cli/cli_args.py` | 命令行开关表面：放行清单、已取消开关的响亮报错、已取消环境变量点名 | 标准库（`core`） |
| `cli/wizard.py` | 配置向导 + 执行过程中的编排提问（按需才问，回车 = 现状）；四张派生集合是注册表的读回视图 | 标准库（`ui` / `core`） |
| `cli/handlers.py` | 具名处理器（`slurm`/`scf`/`recover`/`spec`/`restart`/`convert`/`conv`/`help`）；`flows.*` 只在函数内惰性导入 | 标准库（`ui` / `cli.clihelp` / `cli.wizard`；`slurmgen` / `flows` 仅惰性） |
| `cli/spec.py`（**cli 包**，CLI 层） | 非交互任务规格：读规格文件 → 从注册表解析 workflow → 运行它；`importlib` 动态加载 `flows.*` 只在这里 | 标准库（`core.config` / `core.registry`；`flows.*` 仅动态） |
| `cli/clihelp.py`（**cli 包**，帮助层） | 菜单渲染：菜单那一行与分组顺序都来自 `core/registry.py`，不手写清单 | 标准库（`core`） |

**已取消的用户可见环境变量**（设了只会被逐条点名警告并忽略）：`CP2KFLOW_DATA_DIR`、
`CP2K_DATA_DIR`、`CP2KFLOW_MULTIWFN`、`CP2KFLOW_WALLTIME`、`CP2KFLOW_TM_TABLE`、
`CP2KFLOW_SLURM_PROFILES`、`CP2KFLOW_DEBUG`、`CP2KFLOW_LEGACY_POSCAR`、`CP2KFLOW_CP2K_BIN` ——
替代通道是执行过程中的按需提问与 `spec` 的 `options`（运行时选项键 `data_dir` /
`multiwfn` / `walltime` / `tm_table` / `slurm_profiles` / `cp2k_bin`，
或 `core.config.set_runtime_option`），
对照表见 [`commands.md`](commands.md#运行时选项已取消环境变量)。

仍然生效的环境变量：`CP2KFLOW_KEEP_TMP`（测试脚手架：跑完保留 `tests/_tmp` 现场）。

## Phase 6 新增能力

| 位置 | 变化 |
|---|---|
| `conv.py:neb_barrier` | 势垒改用 ASE 平滑拟合（`ase.utils.forcecurve.fit_images`）：给前向势垒、反应能 ΔE、TS 路径位置与镜像序号；镜像不足/拟合退化时退回极差并标记 `fitted=False` |
| `conv.py:collect_neb_steps` | `*-BAND*.out` 回退**按 STEP NUMBER 对齐**（旧实现按行号，某个镜像多跑一步就整体错位）；主日志选择改为"第一个真正含 STEP 块的 .out" |
| `conv.py:run_neb_energy_workflow` | 报告与推荐逻辑统一用平滑拟合势垒；额外导出 `neb_energy.json`（每步势垒/ΔE/TS/拓扑 + 推荐帧） |
| `conv.py:run_convergence_workflow` | CELL_OPT 增补 `Internal pressure [bar] [conv]` 列（GEO_OPT 显示 N/A） |
| `aimd/utils.py` | `&MOTION/&CONSTRAINT`（冻结原子）不再被静默丢弃，改为保留并提示 |
| `slurmgen.read_task_count` | `NPROC_REP` 按脚本真实核数推断：优先 `--ntasks`/`-n`，其次 `--nodes × --ntasks-per-node` |
| `restart.py` | 固定名 `.bak` 仍是缝合锚点，但上一份备份轮转为时间戳文件而不是被删掉 |
| `restart.py` | 按 PROJECT 前缀分组断点文件：多项目时让用户选（避免误接力别人的计算）；同项目内优先 `-1.restart`（CP2K 语义上恒为最新）；并提示 `*RESTART.wfn` 与已含 `&EXT_RESTART` 的输入 |
| `neb/neb.py` | 爬坡像 CI-NEB：`&CI_NEB` 段（存在即启用）+ `NSTEPS_IT`；交互提问（`spec` 用 `options.ci_neb` / `options.ci_steps` 跳过） |
| `cli/spec.py`（**cli 包**） | 非交互任务规格：`workflow` + `options` + `answers`；参数用真实函数签名校验，回答不足时报出具体提问。CLI：`spec <file.json>` / `spec --template [workflow]`（省略 workflow 时提问；YAML 需 PyYAML） |
| `aimd/utils.py` | 初速度语义修正（**手册核对后才动手**）：`&VELOCITY` 属于 `FORCE_EVAL/SUBSYS`（显式速度数据、无温度关键字），母版继承来的显式初速度默认**丢弃**，改由 `&MD TEMPERATURE` 重新随机生成；需要时可显式保留。另可写 `&GLOBAL/SEED` 让随机初速度可复现 |
| `aimd/utils.py` | 定压系综判定修正：`NPT_I/NPT_F/NPT_IA/NPE_F/NPE_I` 都给 `&BAROSTAT`；`NPE_*`（恒压不控温）不再被塞进 `&THERMOSTAT`。`&BAROSTAT` 不写 `TYPE`（该段没有此关键字） |
| `esc.py` | GW/PDOS 参数面板（自洽层级 / 修正轨道数 / 频率积分点数 / PDOS 展开），并修正三处与官方做法不一致的地方，见下 |
| CP2K 关键字事实备忘（GW，核对过手册 + 官方 19 份 GW 回归输入） | ① `&RI_RPA` 与 `&GW` 是**段行 lone keyword** 开关（默认 F），裸段等于**没启用**，必须 `&RI_RPA .TRUE.` / `&GW .TRUE.`；② `SELF_CONSISTENCY` 只有 `G0W0`/`evGW0`/`evGW`；③ `QUADRATURE_POINTS` 在 `&RI_RPA`，`CORR_MOS_OCC/VIRT`、`EV_GW_ITER` 在 `&GW`，`CUTOFF/REL_CUTOFF/EPS_FILTER` 在 `&WF_CORRELATION/&INTEGRALS/&WFC_GPW`；④ 官方输入都写 `&RI_RPA/&HF FRACTION 1.0` + `&SCREENING`；⑤ 官方输入**都不指定** SCF 算法（不写 `&OT`/`&DIAGONALIZATION`），也**都不写** `ADDED_MOS`（这点仍是未解之谜，已做成可选旋钮）；⑥ 每类元素都要 `BASIS_SET RI_AUX RI_DZVP-GTH`，缺了 RI-RPA/GW 会失败；⑦ 官方 EPS_SCF 1.0E-7 / EPS_DEFAULT 1.0E-15，比默认收紧 |
| `&PRINT/&PDOS` 版本差异 | ≤ **2026.1**：`&PRINT/&PDOS` 是直接子段（关键词 APPEND/COMPONENTS/NLUMO 已逐条核实，本工具生成的就是这种）；**2026.2/trunk 起**：PDOS 迁到 `&PRINT/&DOS/&PDOS` 之下。工具会从提交脚本里嗅探 `cp2k-YYYY.N` 并在 2026.2+ 时提示需自行调整 |

新增测试：`test_phase6_features.py`、`test_restart_projects.py`、`test_spec.py`、
`test_aimd_velocity.py`、`test_esc_gw.py`。

尚未做的 Phase 6 候选：无（Phase 6 已收口）。下一步可考虑 Phase 7（打包/控制台入口、
帮助菜单注册表化、删除 `aimd/aimd2.py` 死代码、README 拆分、CI）。

## SCF 失败自动降级（`flows/scf_guard.py` + `scf` 命令）

SCF 是否收敛取决于集群上真实跑出的结果，生成器无法预判，因此做成**事后闭环**：

```
python cp2kflow.py scf [目录] [--no-submit]
```

`detect_scf_failure(日志)` → `plan_recovery()` → `apply_level(&SCF, 下一级)` → 时间戳备份 → （可选）重投。

阶梯（每一级的写法都取自本仓库已在用的组合，不引入未核对的关键字）：

| 级别 | 策略 | 适用 |
|---|---|---|
| 0 | 原样 | 基线；输入里没写 `&OT` 时一律视为 0 级，保证阶梯从 1 开始 |
| 1 | OT + DIIS + FULL_SINGLE_INVERSE + `&OUTER_SCF` | 绝缘体/分子首选 |
| 2 | OT + CG + `LINE_SEARCH 2PNT` + `&OUTER_SCF` | OT 可用但 DIIS 震荡 |
| 3 | `&OT OFF` + `ADDED_MOS -1` + FERMI_DIRAC `&SMEAR` + Broyden `&MIXING` | 金属/近简并兜底 |

要点：
- **只认明确的失败签名**（`SCF run NOT converged` 等）才升级；日志"没正常收尾"只是
  `completed=False`，会提示"先查 slurm 退出原因，不要盲目升级 SCF"（超时被杀也会这样）；
- 升级保留原 `EPS_SCF`，原输入按**时间戳**备份（不覆盖历史备份）；
- `detect_current_level()` 让反复运行能一级一级往上走，到顶后提示人工介入。

**CP2K 关键字事实备忘（核对过手册，改动前先看这里）**：
- `&VELOCITY` 在 `FORCE_EVAL > SUBSYS` 下，是显式速度数据（vx vy vz），**没有温度关键字**；
  `&MOTION` 下没有 `VELOCITY`。按温度赋初速度靠 `&MD/TEMPERATURE`；可复现靠 `&GLOBAL/SEED`。
- `&MD/ENSEMBLE` 合法值：NVE / NVT / NPT_I / NPT_F / NPT_IA / NPE_F / NPE_I / MSST /
  MSST_DAMPED / HYDROSTATICSHOCK / ISOKIN / REFTRAJ / LANGEVIN / NVT_ADIABATIC。
- `&MD/BAROSTAT` 关键字只有 PRESSURE / TEMPERATURE / TEMP_TOL / TIMECON / VIRIAL，**无 TYPE**；
  它自己带一个 `&BAROSTAT/THERMOSTAT`（TYPE 默认 SAME_AS_PARTICLE）。
- `&MD/THERMOSTAT`：TYPE ∈ {NOSE, CSVR, GLE, AD_LANGEVIN}，REGION 默认 GLOBAL；
  CSVR 的时间常数是 `&THERMOSTAT/CSVR/TIMECON`（默认 1000 fs）。
- `&MOTION/&BAND/&CI_NEB`：只有 `NSTEPS_IT`（默认 5），**段存在即启用**爬坡像。

## 输入文件结构化（Phase 5）

`cp2kinp.parse(text)` → `InpDoc`：对**未修改**的输入 `dump()` 与原文本逐字节一致
（注释/空行/缩进/末尾换行/CRLF 全保留），因此 diff 只体现真实改动。

```python
doc = cp2kinp.parse(lines)
doc.set_path("GLOBAL/RUN_TYPE", "MD")          # 改关键字（保留原分隔宽度）
doc.drop_path("FORCE_EVAL/DFT/KPOINTS")        # 删段
doc.rename_path("MOTION/CELL_OPT", "GEO_OPT")  # 改段名（含 &END）
doc.ensure("MOTION/MD/THERMOSTAT").set("TYPE", "CSVR")   # 缺段自动创建
doc.find("FORCE_EVAL/SUBSYS/COORD").replace_body([...])  # 替换段体
```

段缺 `&END`、多余的 `&END` 都抛 `InpParseError`（带段名与起始行），不再静默截断。

**迁移状态（已完成）**：`aimd/utils.py`、`opt/geo_opt.py`、`opt/cell_opt.py`、
`neb/neb.py`、`neb/neb3.py`、`esc.py` 全部迁移到 cp2kinp，仓库里不再有
"逐行状态机 + 正则手术"式的输入改写；行为由既有测试 + 新增内容断言锁定。

## 提交与编排（Phase 4）

命令行只剩 `--no-submit` 一个开关；编排类控制（`neb` 的跳过端点/立即返回、
`aimd_grad` 的并行上限、`recover` 的恢复次数等）一律在执行过程中提问：

| 控制 | 作用 |
|---|---|
| `--no-submit` | **唯一的提交控制开关**：只生成输入/脚本，回显将执行的 sbatch 命令，不提交（默认提交） |
| 提问：提交端点后立即返回 | `neb` 提交端点后立即返回，并打印接力提示 |
| 提问：跳过端点建档/提交/等待 | `neb` 直接用既有 IS/FS 收敛轨迹插值 |
| 提问：每波并行上限 | `aimd_grad` 批量提交时每波并行上限；N>0 时分波提交（队列友好） |

等待语义（`ui.wait_for`，替换了原先 neb 的守护循环）：

1. 状态取自 `squeue -h -j ID -o %T`，不在队列时用 `sacct` 复核；
2. **连续 `grace_cycles` 次既不在队列也无 sacct 记录**才判定结束——避免"刚提交、Slurm 尚未登记"被误判为已完成；
3. `timeout` 默认 None（排队拥堵属正常），超时返回 `timed_out=True` 而不是死循环；
4. 结束状态不是 `COMPLETED` 的作业会被列出并用 `sacct` 打印 `State/ExitCode/Elapsed`。

## 电荷/自旋的唯一裁决点

`common.compute_charge_multiplicity()` 是全工具**唯一**允许决定 `CHARGE / MULTIPLICITY / UKS` 的地方，
`cell / aimd_single / aimd_grad / aimd2 / neb` 都必须经它出面（`dos`/`geo` 原样继承母版）。
修改自旋逻辑时只改这一处，并同步 `test_charge_spin.py`。规则见函数 docstring，核心是：

1. `N = Σq - CHARGE`；任一元缺 `-qN` 后缀则跳过奇偶校验并告警（不再猜）。
2. UKS 关闭时 `N` 必须为偶数，否则报错并给出"在自旋极化提问处回答 y" /
   "把净电荷 CHARGE 填成 N±1"（`spec`: `options.spin` / `options.charge`）的具体建议（不再偷偷加电荷）。
3. UKS 开启时多重度优先由 `Σ(&KIND MAGNETIZATION) + 1` 推导（删原子后自动下降）；
   磁性原子被删光则回落单重态；母版没有磁矩信息时才沿用母版多重度。
4. 显式点名的多重度（提问处的值，或 `spec` 的 `options.mult`）优先级最高：
   与 `N` 奇偶冲突时**报错**（不再静默改数），相容时原样写入并打印 `[自旋锁定]` 提示；
   只有**派生**路径（`ΣMAG + 1`，没有显式指定）保留 ±1 奇偶微调。


## 新增回归的做法

1. 先在 `helpers.py` 里补夹具（真实格式片段优先，例如从 CP2K 日志里拷一段 `OPT|` 块）。
2. 写测试断言**期望行为**，确认它是红的（真的能复现问题）。
3. 再改产品代码，直到绿。
