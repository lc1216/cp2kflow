# 命令参考手册（执行向导的完整版）

`python cp2kflow.py help` 只回答三件事：**敲什么命令、在哪个目录敲、这条命令干什么**。
本篇是那份短菜单的完整版：每条命令都写清
**一句话作用 / 执行目录 / 前置条件 / 执行过程中会问什么（按顺序） / 非交互等价（spec 的 options） /
产物 / 常见坑 / 相关测试**。

入口统一为 `python cp2kflow.py <命令> [目录] [--no-submit]`（`pip install -e .` 之后也可以直接 `cp2kflow <命令>`）。

## 开关已取消：改成"执行过程中提问"（迁移必读）

命令行**只剩一个开关** `--no-submit`（提交控制）。旧脚本里的其它开关**全部取消**，
并且**一律大声报错退出 1**（绝不静默忽略——否则 `neb --profile gpu` 里的 `gpu`
会被当成目录名）：

```
[错误] --profile 已取消：现在在执行过程中会询问"用哪个提交脚本配方"（cpu / gpu，默认 cpu）。脚本/CI 请改用 spec 的 options（docs/commands.md）
```

迁移方式二选一：

- **手工跑**：直接敲 `python cp2kflow.py <命令> [目录]`，按提示回答。
  每条提问都打印可接受取值并给默认值，**一路回车 = 旧版不加开关的默认行为**；
- **脚本 / CI**：走 `spec` 的 `options`（唯一的非交互通道），例如
  `{"workflow": "neb", "options": {"profile": "gpu", "ci_neb": true, "recover_attempts": 2}}`。

已取消的开关与其替代提问的完整对照见文末
[「已取消的开关 → 替代提问」](#已取消的开关--替代提问)。

## 提交控制（--no-submit）

提交控制只有一个开关：**默认执行到底并提交作业**——不再逐条确认，也不需要任何"确认提交"开关。

- `python cp2kflow.py <命令> [目录]` → 建档完成后**直接提交**（调用 `sbatch`），成功时打印 Job ID；
- `python cp2kflow.py <命令> [目录] --no-submit` → **只生成输入文件与提交脚本**，
  并打印手动 `sbatch` 命令，全程不调用 `sbatch`；
- `--no-submit` 对**每一条会提交作业的命令**都生效：`neb`、`aimd_single`、`aimd_grad`、`scf`、`recover`，
  以及 `spec` 驱动的那几个 workflow（`spec` 会把 `dry_run=True` 注入接受它的 workflow）；
- 不提交作业的命令（`cell`、`geo`、`dos`、`neb3`、`restart`、`convert`、`conv`、`slurm`、`help`）
  本来就只生成产物/只打印，`--no-submit` 对它们无副作用；
- 旧脚本里的 `--dry-run` / `--submit` 也**已取消**并大声报错：
  `--dry-run` 请改用 `--no-submit`（效果完全相同），`--submit` 则直接删掉（提交本就是默认行为）。

## 权威「执行目录」表

| 命令 | 执行目录 |
|---|---|
| `cell` | 结构优化工作目录（需有 `POSCAR`；会读 `cell_opt.inp` 或 `geo_opt.inp` 作母版，没有则由 Multiwfn 生成） |
| `geo` | 同上；母版优先 `cell_opt.inp` |
| `dos` | 已优化完成的超胞目录（需 `CONTCAR`/`POSCAR.relaxed`/`POSCAR` 之一 + 母版 inp）；产物落在子目录 `dos/` |
| `neb` | 任意目录（`POSCAR` 所在处）；端点与能带产物落在 `neb/`（`neb/IS`、`neb/FS`、`neb/path`） |
| `neb3` | 能带工作目录（需 `neb.inp` 与 `*-pos-Replica_nr_*.xyz`）；产物落在 `path_step_<帧>` |
| `aimd_single` | 已完成结构优化的工作目录（需 `geo_opt.inp`，并会找 `geo_opt-1.restart`）；产物落在目标文件夹（默认 `md/`） |
| `aimd_grad` | 同上；产物落在目标文件夹（默认 `gradient_md/`）的多个子目录 |
| `restart` | 断点所在目录（默认当前目录） |
| `convert` | 含 `*pos*.pdb` 轨迹的目录 |
| `conv` / `conv neb_energy` / `conv neb_force` / `conv neb_traj` | 含 `*.out`（主日志）或 `*-BAND*.out` 的目录；`conv` 也用于 cell/geo 的 `*.out` |
| `slurm` | 目标目录（默认当前目录），用内置 profile 生成/更新 `cp2k_slurm.sh` |
| `scf` / `recover` | 失败作业所在目录（需 `*.out` 日志与配套 `*.inp`） |
| `spec` | 任意目录；按规格文件里的 workflow 决定实际工作目录 |
| `help` | 任意目录 |

## 命令速查

| 命令 | 在哪个目录执行 | 一句话作用 |
|---|---|---|
| `cell` | 结构优化工作目录（需 `POSCAR`） | 全胞变胞晶格优化初始化 |
| `geo` | 同 `cell`（母版优先 `cell_opt.inp`） | 固定单胞高精度优化校准 |
| `dos` | 已优化完成的超胞目录（产物落 `dos/`） | 纯 Gamma 点 GW-DOS 建档（含 GW/PDOS 面板） |
| `neb` | 任意目录（`POSCAR` 所在处，产物落 `neb/`） | 一体化 NEB 流水线（端点→递交→监控→插值） |
| `neb3` | 能带工作目录（产物落 `path_step_<帧>`） | 能带接力重启（提取指定帧全部镜像续跑） |
| `aimd_single` | 结构优化工作目录（产物落 `md/`） | 单点缺陷动力学造样 |
| `aimd_grad` | 结构优化工作目录（产物落 `gradient_md/`） | 梯度累计扣取批量 AIMD |
| `restart` | 断点所在目录（默认当前目录） | 断点接力 + 轨迹/日志重叠清洗缝合 |
| `convert` | 含 `*pos*.pdb` 轨迹的目录 | PDB 轨迹逆向提取（CONTCAR / CELL+XYZ） |
| `conv` | 含 `*.out` 或 `*-BAND*.out` 的目录 | 收敛与能带监控（含 ASE 平滑拟合势垒/TS） |
| `slurm` | 目标目录（默认当前目录） | 生成/更新提交脚本（内置 cpu/gpu profile） |
| `scf` | 失败作业所在目录 | SCF 失败诊断与 `&SCF` 升级重投 |
| `recover` | 失败作业所在目录 | 失败分类与自动恢复（只有 SCF 才改输入） |
| `spec` | 任意目录（按规格里的 workflow） | 非交互任务规格（脚本/CI 驱动） |
| `help` | 任意目录 | 帮助菜单（执行向导） |

## 命令注册表：新增命令只改一处

命令的**全部事实**都声明在 `core/registry.py` 的一张表里（`COMMANDS`，每条一个
`Command(...)`）。四个消费者全部由它派生，不再各抄一份：

| 消费者 | 怎么派生 |
|---|---|
| CLI 路由 `cp2kflow.py` | `registry.lookup()` 查表 → 通用分派（`target` + `prompts`）或具名处理器（`handler`）；入口文件只放 `main()` + 路由 |
| 帮助菜单 `cli/clihelp.py:print_help_menu()` | 表里的 `group` / `directory` / `summary` 直接渲染（分组标题在 `cli/clihelp.py:_GROUP_TITLES`） |
| spec 的 `WORKFLOW_TARGETS` / `PROMPT_ORDERS` | `registry.workflow_targets()` / `registry.prompt_orders()` |
| 执行向导（按需提问） | 表里的 `wizard` 字段；实现是 `cli/wizard.py:_prepare_command()`；`renders_submit_script` 决定脚本相关两项问不问 |

**加一条命令 = 注册表加一行 + 新写一个工作流模块**（模块对外暴露
`run_<name>_workflow(...)`，与既有工作流同款约定），`cp2kflow.py` / `cli/clihelp.py` /
`cli/spec.py` 一行都不用改。本手册要补一节——防漂移测试
`tests/test_command_registry.py` 会逐条检查"路由 / 菜单 / spec / 本文件 / 向导"五边一致。

字段速览（每个字段的完整含义见 `core/registry.py` 的模块 docstring）：

| 字段 | 作用 |
|---|---|
| `name` / `aliases` | 规范名与别名（大小写不敏感） |
| `group` / `directory` / `summary` | 菜单分组、在哪个目录执行、一行作用 |
| `target` | `(模块点分路径, 函数名)`：通用分派的落点，同名 spec workflow 也用它 |
| `handler` | 需要专门编排时（位置参数规则/子命令/就地升级/生成脚本/打印菜单）指向 `cli/handlers.py:_HANDLERS` 里的实现（`cp2kflow._HANDLERS` 是同一个字典的再导出） |
| `wizard` | 进入工作流之前"按需才问"的问题键（`data_dir` / `multiwfn` / `tm_table` / `profiles` / `cp2k_bin`） |
| `data_dir_requires_generated_script` | 只有现场生成提交脚本时才消费 data 目录（目前只有 `restart`） |
| `prompts` | 编排提问键；顺序即提问顺序，答案作为关键字参数下发给工作流 |
| `positional_default` | 第一个位置参数（目录/帧号）的默认值；留空 = 不传位置参数 |
| `passes_dry_run` / `passes_submit_flag` | `--no-submit` 下推成 `dry_run=True` / `submit=False` |
| `can_submit` / `renders_submit_script` | 会不会真的提交作业 / 会不会现场生成提交脚本 |
| `accepts_template` | 是否接受 `--template`（只有 `spec`） |
| `spec_workflows` | 该命令在 `spec` 里的 workflow 名 + 提问顺序说明（可多个、可与命令名不同） |

---

## OPT 模块：结构几何弛豫优化

### cell — 全胞变胞晶格优化初始化

- **一句话作用**：在结构优化工作目录里建档 `CELL_OPT` 控制流：自适应 UKS 自旋极化、
  过渡金属 Hubbard U 矩阵绑定与 `MULTIPLICITY` 锁死，并强制打开解析应力张量、锁死纯 Gamma 采样。
- **执行目录**：结构优化工作目录（需有 `POSCAR`；会读 `cell_opt.inp` 或 `geo_opt.inp` 作母版，没有则由 Multiwfn 生成）。
- **前置条件**
  - 当前目录必须有 `POSCAR`（缺失直接报错退出 1）。
  - 需要 Linux + `bash` + Multiwfn（默认可执行名 `Multiwfn`；不在 PATH 上时执行向导会追问
    名字或绝对路径），本命令靠 Multiwfn 生成母版控制流。
  - 需要能找到 CP2K data 目录（基组/势文件）：自动探测；探测失败时执行向导会追问目录
    （回车 = 跳过）。**已取消的环境变量 `CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` 不再被读取。**
- **执行过程中会问什么（按顺序；每项都打印可接受取值，回车 = 默认值）**
  0. **配置向导（进入工作流之前，按需才问，详见「[运行时选项](#运行时选项已取消环境变量)」）**：
     CP2K data 目录（只在自动探测失败时）→ Multiwfn（只在默认名不在 PATH 上时）→
     是否使用自定义 MAG/U 表（`y/N`，默认 N，答 `y` 再问 JSON 路径）；
  1. 协议集类型 `[1]` 全新高精 UZH 协议集（`BASIS_MOLOPT_UZH` & `POTENTIAL_UZH`，推荐，默认）/ `[2]` 传统 GTH 常规集；
  2. 是否考虑自旋极化 UKS（`y`/`n`，默认 y）；
  3. 净电荷 `CHARGE`（提示里给出会被继承的值 `净电荷 CHARGE [回车默认继承母版 0]:`；
     回车 = 不改动，母版由 Multiwfn 现场生成、`CHARGE` 恒为 0；非整数会重问）；
  4. 自旋多重度 `MULTIPLICITY`（`自旋多重度 MULTIPLICITY [回车默认由母版/MAG 推导]:`；
     回车 = 交给 `ΣMAGNETIZATION + 1` / 母版的既有推导；非整数或 `< 1` 会重问）；
  5. 若含过渡金属且开启 UKS：是否沿用默认 MAG/U（`y`/`n`），选 `n` 则逐元素微调初始磁矩与 `U_MINUS_J [eV]`；
  6. `MAX_ITER`（默认 200）；
  7. `TRUST_RADIUS`（默认 0.1 Å，写入 `&CELL_OPT/&BFGS`）；
  8. `EPS_SCF`（单位 eV，默认 `1.0E-5`，自动换算 Hartree，非法输入退化到默认值）；
  9. `MAX_SCF`（默认 500）；
  10. SCF 求解策略 `[1]` OT 轨道变换器 / `[2]` 显式对角化 + Fermi 金属 Smear；选 1 再问 OT 加速器 `[1]` DIIS（默认）/ `[2]` CG（CG 会加 `LINE_SEARCH 2PNT`）；
  11. 变胞收敛标准：直接回车 = 0.05 eV/Å（换算成 `MAX_FORCE/RMS_FORCE/MAX_DR/RMS_DR` 四项门禁），或输入任意力阈值自动换算，输入 `n` 则手填四项。
- **非交互等价（spec）**：`options` 传 `spin` / `charge` / `mult`（分别跳过对应的自旋 / 净电荷 /
  多重度提问，即第 2、3、4 条；`options.charge` / `options.mult` 就是这两条提问的非交互等价），
  另可用运行时选项键 `data_dir` / `multiwfn` / `tm_table` 跳过配置向导（见
  「[运行时选项](#运行时选项已取消环境变量)」）；`answers` 按上面第 1 条起的顺序喂答案；
  提问顺序见 `python cp2kflow.py spec --template cell` 的 `_prompt_order`。
- **产物**
  - `cell_opt.inp`（完全体重写；改写前旧的 `cell_opt.inp` 会先归档为 `cell_opt.inp.bak`，固定名覆盖式归档，防止误用陈旧产物）。
  - `cell_opt.job.json`（记录 workdir/协议集/基组与势文件路径/元素计数/电荷自旋账本，便于事后追责）。
- **常见坑**
  - 显式指定的多重度（执行过程中在「自旋多重度 MULTIPLICITY」处给出的值，或 `spec` 的 `options.mult`）
    与电子数奇偶冲突时**抛 `ChargeSpinError` 报错**，绝不静默改成别的数（CP2K 会 Abort，
    所以旧版曾"自动 +1"，现在改为大声失败并列出合法邻近值）；**派生**路径
    （Σ`MAGNETIZATION` + 1，没有显式指定）才保留 ±1 奇偶微调，并在对账单里提示。
  - 关闭 UKS（RKS）时若电子数为奇数，直接抛错并给出"在自旋极化提问处回答 y"或
    "把净电荷 CHARGE 填成 N±1"的具体建议，绝不偷偷改电荷。
  - 元素缺少价电子数 `q`（`BASIS_SET`/`POTENTIAL` 没有 `-qN` 后缀）时会跳过奇偶校验并提示，
    必要时在自旋多重度 / 净电荷提问处手工锁定（`spec`: `options.mult` / `options.charge`）。
  - Multiwfn 没能写出目标文件时**中止**（不会拿旧文件继续做手术）；UZH 数据目录探测失败同样报错退出。
  - 模板里的 `RUN_TYPE` 被强制改写为 `CELL_OPT`，所有 `&KPOINTS` 段会被移除（超胞纯 Gamma 策略）。
- **相关测试**：`tests/test_cell_opt.py`、`tests/test_charge_spin.py`、`tests/test_charge_mult_prompts.py`、`tests/test_global_flags.py`、`tests/test_cli.py`、`tests/test_spec.py`。

### geo — 固定单胞高精度优化校准

- **一句话作用**：把 `cell_opt` 母版的高级电子步与高精 SCF/混合网格参数 **1:1 精准缝合**，
  `&CELL_OPT` 换装为 `&GEO_OPT`，去掉应力张量，松弛结构写入 `POSCAR.relaxed`。
- **执行目录**：同 `cell`；母版优先 `cell_opt.inp`。
- **前置条件**
  - 结构来源优先级：当前目录的弛豫轨迹末帧 → `CONTCAR` → `POSCAR.relaxed` → `POSCAR`（都没有则报错退出 1）。
  - 母版：`cell_opt.inp`；找不到时退而取目录里第一个 `*cell_opt*.inp`，再退而取第一个非 `geo/neb/dos` 的 `*.inp`。
  - 需要 Multiwfn（用于生成 `tmp_multiwfn.inp` 几何映射元文件）；默认名不在 PATH 上时会追问。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  1. 配置向导（按需才问）：Multiwfn（只在默认名不在 PATH 上时）；
  2. 是否沿用旧行为：松弛结构覆盖 `POSCAR`（`y/N`，默认 N；原结构先归档为 `POSCAR.orig`）。
     **已取消的环境变量 `CP2KFLOW_LEGACY_POSCAR` 不再被读取**（设了只会在命令开始时被点名警告），
     脚本/CI 走 `spec` 的 `options.legacy_poscar=true`。
  3. 其余无提问：电荷/自旋/多重度原样继承 `cell_opt.inp`，**不做独立裁决**（要改就改母版）。
     `geo` 的函数签名里也**没有** `charge` / `mult` 参数，因此不提供这两条提问（也没有对应的
     `options` 键）：带电体系请先改母版，或在 `cell` 阶段就问出净电荷/多重度。
     data 目录也不问：本命令只从母版继承基组/势文件路径，不解析它们，也不生成提交脚本。
- **非交互等价（spec）**：`options.legacy_poscar`（布尔）跳过第 2 条提问，
  运行时选项键 `multiwfn` 跳过配置向导；`answers` 为空。
- **产物**
  - `geo_opt.inp`、`geo_opt.job.json`（记录母版名、结构来源、原子数、晶胞、继承到的电荷/自旋）。
  - `POSCAR.relaxed`（默认；**不动原始 `POSCAR`**）。
  - 临时文件 `tmp_multiwfn.inp` 用完即删，不留在目录里。
- **常见坑**
  - 默认**绝不覆盖**用户原始 `POSCAR`（它同时是 `cell_opt` 的输入底相）；只有在提问处回答 `y`
    （或 `spec` 的 `options.legacy_poscar=true`）才回到旧行为（已取消的 `CP2KFLOW_LEGACY_POSCAR=1` 不再生效）。
  - 母版里若没有 `FORCE_EVAL/SUBSYS` 段会报错退出（无法缝合几何）。
- **相关测试**：`tests/test_geo_opt.py`、`tests/test_cli.py`、`tests/test_spec.py`。

---

## ESC 模块：高阶电子结构计算

### dos — 超胞纯 Gamma 点 GW-DOS 建档

- **一句话作用**：在超胞目录里建档纯 Gamma 点 GW-DOS：Multiwfn 托管建档 + UZH 基组缝合 + GW/PDOS 参数面板
  （`&RI_RPA .TRUE.`、`&GW .TRUE.`、`&HF FRACTION 1.0`、`&PRINT/&PDOS`）。
- **执行目录**：已优化完成的超胞目录（需 `CONTCAR`/`POSCAR.relaxed`/`POSCAR` 之一 + 母版 inp）；产物落在子目录 `dos/`。
- **前置条件**
  - 结构底相：`CONTCAR` > `POSCAR.relaxed` > `POSCAR`（都缺则报错退出 1）。
  - 母版 `*.inp`（优先文件名含 `cell_opt`/`geo_opt` 的），用于继承基组/势/电荷/多重度/UKS/`CUTOFF`/`REL_CUTOFF`/`EPS_SCF`/`EPS_DEFAULT` 与全部 `&KIND` 段（含磁矩与 `&DFT_PLUS_U`）。
  - Multiwfn 可用；UZH 数据目录能探测到最好（探测失败会提示并沿用母版里的路径）。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  0. **配置向导（进入工作流之前，按需才问）**：CP2K data 目录（只在自动探测失败时，回车 = 跳过）
     → Multiwfn（只在默认名不在 PATH 上时）
     → 是否使用自定义提交脚本 profile（`y/N`，默认 N，答 `y` 再问 JSON 路径）
     → 是否自定义 CP2K 可执行文件路径（`y/N`，默认 N，答 `y` 再问路径）；
  1. 用哪个提交脚本配方 `profile`（内置 `cpu` 默认 / `gpu`；自定义名由上面的 profile 向导加入）；
  2. 「GW / PDOS 参数面板」（每项直接回车 = 推荐值）：
     `SELF_CONSISTENCY`（`1` G0W0 / `2` evGW0 默认 / `3` evGW）、`QUADRATURE_POINTS`（默认 30）、`CORR_MOS_OCC`（默认 10）、
     `CORR_MOS_VIRT`（默认 10）、`NLUMO`（默认 100）、`COMPONENTS`（默认 T）；再问是否展开高级选项，逐项可填
     `EV_GW_ITER`、`ADDED_MOS`、`WFC_GPW/CUTOFF`、`WFC_GPW/REL_CUTOFF`、`WFC_GPW/EPS_FILTER`（留空则不写出该关键字）。
  - **不询问**自旋/电荷/多重度：它们一律从母版继承。
- **非交互等价（spec）**：`options.profile`（提交配方）与 `options.gw_settings`（直接给面板字典，
  跳过整个面板提问），运行时选项键 `data_dir` / `multiwfn` / `slurm_profiles` / `cp2k_bin`
  跳过配置向导；`answers` 只用于面板提问。`spec` 的 workflow 名为 `dos`。
- **产物**
  - 子目录 `dos/`：`dos/POSCAR`（复制自结构底相）、`dos/dos.inp`、`dos/cp2k_slurm.sh`（动作 `generated`/`rewritten`/`reused`，`INPUT/OUTPUT` 锁定 `dos.inp`/`dos.out`）。
  - `dos/dos.inp` 是原地重写；Multiwfn 建档前会把旧的 `dos/dos.inp` 归档为 `dos/dos.inp.bak`。
- **常见坑**
  - **每类元素都必须带 `BASIS_SET RI_AUX`**（如 `RI_DZVP-GTH`）：CP2K 官方 GW 输入 19/19 都写了它，RI-RPA/GW 依赖它，
    缺失时工具会打印 `⚠️ [GW 前提]` 警告，但计算本身仍会失败——必须先补齐母版 `&KIND`。
  - 精度：`EPS_SCF` 建议 ≤ `1.0E-7`、`EPS_DEFAULT` ≤ `1.0E-15`，比这更宽松会提示 GW 对特征值精度敏感。
  - 版本：CP2K ≥ 2026.2 起 PDOS 迁到 `&PRINT/&DOS/&PDOS`，本工具生成的是 ≤ 2026.1 的 `&PRINT/&PDOS` 形式（会嗅探版本并提示自行调整）。
  - `&RI_RPA` 与 `&GW` 的开关是**段行上的 lone keyword**，写成裸段等于没启用；`WFC_GPW` 属于 `&WF_CORRELATION/&INTEGRALS`，不在 `&GW` 下。
- **相关测试**：`tests/test_esc.py`、`tests/test_esc_gw.py`、`tests/test_dependencies.py`。

---

## NEB 模块：过渡态橡皮筋能带寻径

### neb — 一体化 NEB 流水线

- **一句话作用**：一体化全自动流水线：IS/FS 端点建模 → 自动递交优化 → 进程守护监控（每 30 秒轮询）→
  收敛后自动 IDPP 插值并组装、提交 NEB。
- **执行目录**：任意目录（`POSCAR` 所在处）；端点与能带产物落在 `neb/`（`neb/IS`、`neb/FS`、`neb/path`）。
- **前置条件**
  - 当前目录必须有母版 `geo_opt.inp` 与前置结构 `CONTCAR`（源码里逐一校验，缺任一即报错退出 1）。
  - `cp2k_slurm.sh` 可选：有就改写（保留自定义），没有就用内置 profile 现场生成。
  - 需要 Slurm 集群（`sbatch`）；本机不是集群时用 `--no-submit` 只生成输入与脚本。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  0. **配置向导（进入工作流之前，按需才问）**：CP2K data 目录（只在自动探测失败时，回车 = 跳过）
     → Multiwfn（只在默认名不在 PATH 上时）→ 是否使用自定义提交脚本 profile（`y/N`，默认 N）
     → 是否自定义 CP2K 可执行文件路径（`y/N`，默认 N，答 `y` 再问路径）；
  1. 是否跳过端点建档/提交/等待，直接用既有 IS/FS 收敛轨迹插值（`y/N`，默认 N）；
  2. 提交端点后是否立即返回（不等收敛，事后再接力）（`y/N`，默认 N；上一条回答 `y` 时**不再问**）；
  3. 用哪个提交脚本配方 `profile`（默认 `cpu`）；
  4. 端点失败后的自动恢复次数（默认 `0` = 不自动恢复）；
  5. 迁移原子种类 → IS 起点序号 / FS 终点空位序号 → 自旋 UKS →
     净电荷 `CHARGE`（`净电荷 CHARGE [回车默认继承母版 N]:`，N 取母版 `geo_opt.inp` 的
     `CHARGE`；回车 = 不点名，端点删原子后仍按继承值/推导走）→ 自旋多重度 `MULTIPLICITY`
     （`自旋多重度 MULTIPLICITY [回车默认由母版/MAG 推导]:`，回车 = 由剩余磁矩推导）→
     `NUMBER_OF_REPLICA`（默认 9）→
     `NSTEPS_IT`（默认 3）→ `K_SPRING`（默认 0.05）→ 插值算法 `[1]` IDPP / `[2]` Linear →
     优化算法 `[1]` MD 阻尼退火 / `[2]` DIIS（DIIS 再问最大步数 300）→ 是否 CI-NEB →
     （启用 CI 时）先做多少步 IT-NEB（默认 5）→ 收敛力阈值（eV/Å，默认 0.05）→ Slurm 墙钟。
  - 位置参数：第 1 个位置参数是工作区根目录（默认 `neb`）。
- **非交互等价（spec）**：`options.profile`（提交配方）、`options.no_wait`、
  `options.skip_endpoints`、`options.recover_attempts`、`options.ci_neb`、`options.ci_steps`、
  `options.spin`/`charge`/`mult`（分别跳过自旋 / 净电荷 / 多重度提问；`options.charge` /
  `options.mult` 就是第 5 条里那两条提问的非交互等价），运行时选项键 `data_dir` / `multiwfn` /
  `slurm_profiles` / `cp2k_bin` / `walltime`；`answers` 只覆盖第 5 条起的工作流内部提问（含墙钟）。
- **产物**
  - 端点目录 `neb/IS/`、`neb/FS/`（目录名为大写）：`geo_opt.inp`、`endpoint.job.json`、`cp2k_slurm.sh`。
  - 路径目录 `neb/path/`：`POSCAR`、`neb.inp`、`xyz/reactant.xyz`、`xyz/replica_XX.xyz`、`xyz/product.xyz`、`xyz/POSCAR_overlay`、`cp2k_slurm.sh`。
  - 已存在的目录只增不删；`neb/path/neb.inp` 为新建/重写。
- **常见坑**
  - 回答了"提交端点后立即返回"之后重新跑本流水线时，要在提问处回答"跳过端点建档/提交/等待"，
    否则会重复建档提交端点。
  - 端点任一未收敛（日志里没有 `GEOMETRY OPTIMIZATION COMPLETED`）会中断自动化流并退出 1，需进入对应子目录排查日志。
  - 自动恢复的轮数：第 4 条提问给出的次数是每个目录的重投次数，另有单目录最多 5 轮的硬上限
    （防止集群持续 `NODE_FAIL` 把工作流拖成死循环）；只有 SCF 未收敛才改输入重投，超时/内存只给建议。
  - NEB 路径作业是"投递后即返回"，本流程不等待它跑完，也**不会**自动重投，只做一次失败分类供参考。
  - 非 Slurm 机器上提交失败会提示加 `--no-submit` 只生成输入，或到登录节点执行。
- **相关测试**：`tests/test_neb_workflow.py`、`tests/test_charge_mult_prompts.py`、`tests/test_global_flags.py`、`tests/test_cli.py`。

### neb3 — 能带接力重启

- **一句话作用**：能带时空拦截与接力重启：从 `*-pos-Replica_nr_*.xyz` 提取指定帧的全部镜像，
  重建 `&BAND` 控制流（`&OPTIMIZE_BAND`/`&REPLICA`/`&CONVERGENCE_INFO`/`&PRINT/&RESTART`）续跑。
- **执行目录**：能带工作目录（需 `neb.inp` 与 `*-pos-Replica_nr_*.xyz`）；产物落在 `path_step_<帧>`。
- **前置条件**：当前目录有至少一个含 `Replica_nr` 的位置轨迹 `*.xyz`；母版 `neb.inp`（没有则取第一个 `*.inp`）且能从里面解析出晶胞矢量。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  0. 配置向导（按需才问）：CP2K data 目录（只在自动探测失败时，回车 = 跳过；生成的提交脚本里
     要 `export CP2K_DATA_DIR`）→ 是否使用自定义提交脚本 profile（`y/N`，默认 N）
     → 是否自定义 CP2K 可执行文件路径（`y/N`，默认 N，答 `y` 再问路径）；
  1. 用哪个提交脚本配方 `profile`（默认 `cpu`）；
  2. 重启优化算法 `[1]` MD 阻尼退火 / `[2]` DIIS（默认 1）、最大优化步数（默认 300）、
     历史 `RESTART` 备份份数 `BACKUP_COPIES`（默认 1）。
  - 位置参数：帧序号（默认 `-1` = 最后一帧；非整数会退回 `-1`）。产物目录名 `path_step_<帧>`，`-1` 时为 `path_step_last`。
- **非交互等价（spec）**：`options.profile` + `options.frame_idx` +
  `options.data_dir` / `options.slurm_profiles` / `options.cp2k_bin`；
  `answers` 覆盖第 2 条提问。
- **产物**
  - `path_step_<帧>/neb.inp`、`path_step_<帧>/xyz/reactant.xyz`、`replica_XX.xyz`、`product.xyz`、`path_step_<帧>/POSCAR`、`path_step_<帧>/cp2k_slurm.sh`。
  - 每个新帧一个独立目录，不复用、不覆盖旧帧产物。
- **常见坑**
  - 找不到任何 `Replica_nr` 轨迹、没有母版 inp、或从 inp 里提不出晶胞，都会报错退出 1。
  - 读取指定帧异常（帧号越界）会打印具体文件与异常后退出 1。
- **相关测试**：`tests/test_neb3_workflow.py`。

---

## AIMD 模块：高阶动力学反应模拟

> **前置依赖（`aimd_single` 与 `aimd_grad` 共同）**：运行动力学命令前须已完成结构优化
> （生成 `geo_opt.inp` 并计算完成）；AIMD 模块会自动寻找并读取优化收敛后的结构文件
> （轨迹末帧，兜底 `POSCAR.relaxed` → `POSCAR`）。
>
> **母版继承规则（两者相同）**：母版 `&MOTION/&CONSTRAINT`（冻结原子）会被**保留**（静默丢掉会改变物理条件）；
> 显式 `&SUBSYS/&VELOCITY` **默认丢弃**，改由 CP2K 按 `&MD TEMPERATURE` 重新生成初速度（可用 `&GLOBAL/SEED` 复现）。

### aimd_single — 单点缺陷动力学造样

- **一句话作用**：单点缺陷动力学特异化造样：支持定点/随机空位剔除，注入 ASPC 外推机制、CSVR 控温与 Slurm 自动递交。
- **执行目录**：已完成结构优化的工作目录（需 `geo_opt.inp`，并会找 `geo_opt-1.restart`）；产物落在目标文件夹（默认 `md/`）。
- **前置条件**：当前目录有 `geo_opt.inp`；结构来源为轨迹末帧或 `POSCAR.relaxed`/`POSCAR`。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  0. **配置向导（进入工作流之前，按需才问）**：CP2K data 目录（只在自动探测失败时，回车 = 跳过）
     → 是否使用自定义提交脚本 profile（`y/N`，默认 N）
     → 是否自定义 CP2K 可执行文件路径（`y/N`，默认 N，答 `y` 再问路径）；
  1. 用哪个提交脚本配方 `profile`（默认 `cpu`）；
  2. 是否删原子（`y/n`，默认 n）→ 元素 / 个数 / 方式（随机或指定，随机可给种子死锁）→
     净电荷 `CHARGE`（`净电荷 CHARGE [回车默认继承母版 N]:`，N 取母版 `geo_opt.inp` 的 `CHARGE`；
     回车 = 不点名）→ 自旋多重度 `MULTIPLICITY`（`自旋多重度 MULTIPLICITY [回车默认由母版/MAG 推导]:`；
     回车 = 由剩余磁矩推导；**本命令不提问 UKS**，`UKS` 一律继承母版）→
     SCF 策略（母版有 OT 时：`[1]` 保持 OT-CG / `[2]` OT-DIIS / `[3]` 关闭 OT 退回对角化+Broyden）→
     `STEPS`（默认 10000）→ `TIMESTEP`（默认 1.0 fs）→ `TEMPERATURE`（默认 300 K）→ `ENSEMBLE`（默认 NVT）→
     （定压系综）VIRIAL 分量 → 是否沿用母版显式 `&VELOCITY` → 初速度种子 `&GLOBAL/SEED` →
     打印频率（10）/ 重启频率（1000）/ `BACKUP_COPIES`（2）/ CSVR `TIMECON`（50.0）/ `PRESSURE`（1.0 bar）/
     `BAROSTAT TIMECON`（100.0）/ `EPS_SCF`（1.0E-6）/ 是否输出受力轨迹 → Slurm 墙钟。
  - 位置参数：目标文件夹（默认 `md`）。
- **非交互等价（spec）**：`options.profile`（提交配方）、`options.barostat_virial`
  （`X`/`Y`/`Z`/`XY`/`XZ`/`YZ`/`XYZ`，跳过 VIRIAL 提问）、`options.spin`/`charge`/`mult`
  （`options.charge` / `options.mult` 是净电荷 / 多重度提问的非交互等价，给了就不问），
  运行时选项键 `data_dir` / `slurm_profiles` / `cp2k_bin` / `walltime`；
  `answers` 覆盖第 2 条起的工作流内部提问。
- **关于 VIRIAL**：回答非 `XYZ` 分量时 AIMD 只沿该方向松弛晶胞（`&BAROSTAT/VIRIAL`）；手册限 `NPT_F`，
  工具会把系综自动切换到 `NPT_F` 并提示，`XYZ` = 各向同性不筛选分量。
- **产物**：`<目标目录>/aimd.inp`、`<目标目录>/aimd.job.json`、`<目标目录>/cp2k_slurm.sh`；
  不需要二次确认，建档后**直接自动递交**（`--no-submit` 时只回显不提交）。
- **常见坑**
  - 母版里显式写的 `&SUBSYS/&VELOCITY` **默认丢弃**（改按 `&MD TEMPERATURE` 重新生成初速度）；想复现旧轨道就回答沿用母版，或用 `&GLOBAL/SEED` 复现随机初速度。
  - 母版没有开 OT 时不会再问 SCF 策略（沿用母版的算法）。
  - 交互终端与非交互终端（CI/管道）行为**完全一致**：默认都提交；不想要提交就显式加 `--no-submit`。
- **相关测试**：`tests/test_aimd_workflows.py`、`tests/test_aimd_npt.py`、`tests/test_aimd_velocity.py`、`tests/test_aimd_utils.py`、`tests/test_charge_mult_prompts.py`、`tests/test_global_flags.py`。

### aimd_grad — 梯度累计扣取批量 AIMD

- **一句话作用**：梯度累计扣取批量 AIMD：支持 0/1 奇偶模式、阶梯步长累计裁剪、随机种子死锁与 eV 门禁，
  一次性建档多个梯度子目录。
- **执行目录**：同上（结构优化工作目录）；产物落在目标文件夹（默认 `gradient_md/`）的多个子目录。
- **前置条件**：与 `aimd_single` 相同（`geo_opt.inp` + 可用的优化结构）。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  0. **配置向导（进入工作流之前，按需才问）**：CP2K data 目录（只在自动探测失败时，回车 = 跳过）
     → 是否使用自定义提交脚本 profile（`y/N`，默认 N）
     → 是否自定义 CP2K 可执行文件路径（`y/N`，默认 N，答 `y` 再问路径）；
  1. 用哪个提交脚本配方 `profile`（默认 `cpu`）；
  2. 每波并行提交的作业数上限（默认 `0` = 一次全投；`N>0` 时等上一波结束再发下一波，队列友好）；
  3. 目标元素 → 每次扣取个数 → （步长 > 1 时）模式 `0`（从全量向下阶梯）/ `1`（先扣 1 个再阶梯）→
     累计扣除上限 → 随机种子（默认 42）→ SCF 策略（母版有 OT 时）→ `TIMESTEP` → 是否按总时长（ps）换算步数 →
     `STEPS`（默认 10000）→ `TEMPERATURE`（300 K）→ `ENSEMBLE`（NVT）→ VIRIAL → 是否沿用母版初速度 → 初速度种子 →
     CSVR `TIMECON` → `PRESSURE` → `BAROSTAT TIMECON` → `EPS_SCF`（eV，默认 `1.0E-5`，自动换算 Hartree，非法输入回退 `3.67E-7`）→
     打印频率 / 重启频率 / `BACKUP_COPIES` / 是否输出受力轨迹（`*-frc-1.xyz`）→ Slurm 墙钟 →
     净电荷 `CHARGE`（`净电荷 CHARGE [回车默认继承母版 N]:`；**只在逐阶段循环之前问一次**，
     点名值对全部阶段生效）→ 自旋多重度 `MULTIPLICITY`
     （`自旋多重度 MULTIPLICITY [回车默认由母版/MAG 推导]:`；**本命令不提问 UKS**，`UKS` 继承母版）。
  - 位置参数：目标目录（默认 `gradient_md`）。
- **非交互等价（spec）**：`options.profile`、`options.max_parallel`、`options.barostat_virial`、
  `options.spin`/`charge`/`mult`（显式多重度**只锁基准（未扣取）阶段**，后续各阶段按剩余磁矩推导；
  `options.charge` / `options.mult` 是净电荷 / 多重度提问的非交互等价，给了就不问），
  运行时选项键 `data_dir` / `slurm_profiles` / `cp2k_bin` / `walltime`；
  `answers` 覆盖第 3 条起的工作流内部提问。
- **产物**
  - `gradient_md/grad_<NN>_del<NN>_left<NN>/`：每个阶段一个子目录，内含 `aimd.inp`、`aimd.job.json`、`cp2k_slurm.sh`。
  - `gradient_md/gradient_records.txt`：原子扣除审计对账单（元素总数、步长、模式、种子、每阶段扣除/保留数与剔除序号、电荷多重度、墙钟）。
- **常见坑**
  - 步长为 1 时模式 0 与 1 路径相同（会明确提示）；显式多重度只作用于基准阶段，
    其余阶段的多重度由剩余磁矩重算。
  - 磁性元素被扣光时多重度回落到单重态（会提示；要保留高自旋就在自旋多重度提问处指定，
    或 `spec` 的 `options.mult`）。
  - 默认**建档后直接批量提交**；不想提交加 `--no-submit`，分波在并行上限提问处填 `N`（或 `options.max_parallel`）。
- **相关测试**：`tests/test_aimd_workflows.py`、`tests/test_aimd_npt.py`、`tests/test_charge_mult_prompts.py`、`tests/test_global_flags.py`。

---

## RESTART 模块：原地断点接力大闸

### restart — 断点接力 + 轨迹/日志重叠清洗缝合

- **一句话作用**：🤖 断点统一自动识别入口。先打印一行体检测定（pos/frc/cell/ener 是否重叠、主日志+备份能否缝合、断点个数），
  再按序执行所有适用动作：轨迹/日志重叠清洗缝合 → 断点接力续跑（归档旧主日志为 `.out.bak` 并衍生 `cp2k_restart.sh`）；
  什么都没探测到时不写任何文件并正常退出。
- **执行目录**：断点所在目录（默认当前目录）。
- **前置条件**：接力需要至少一个 `*.restart`；清洗需要存在内部重叠的 `pos`/`frc`/`cell`/`ener` 轨迹，或主日志与 `<主日志>.bak` 具备缝合锚点。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  0. 配置向导（**只有真的会接力**——即探测到 `*.restart` 或 `continue` 子命令——才问）：
     CP2K data 目录（只在自动探测失败时，回车 = 跳过；生成的 `cp2k_restart.sh` 里要
     `export CP2K_DATA_DIR`）→ 是否使用自定义提交脚本 profile（`y/N`，默认 N）
     → 是否自定义 CP2K 可执行文件路径（`y/N`，默认 N，答 `y` 再问路径）；
  1. 用哪个提交脚本配方 `profile`（与上一条同样只在真的会接力时才问；纯清洗、没断点都不问，
     data 目录也一样不问——不生成脚本就没有消费者）；
  2. 位置参数规则：第一个位置参数**命中子命令名**（`pos`/`frc`/`cell`/`ener`/`out`/`md`/`continue`，大小写不敏感）才算子命令，
    否则一律算目录；故 `restart md`、`restart ./某目录`、`restart ./某目录 md` 都不会误判。子命令也可写在目录之后。
  - 子命令含义：
    - 无子命令（裸 `restart`）：自动识别 + 按需执行全部适用动作（含接力）。
    - `pos` / `frc` / `cell` / `ener` / `out`：只跑该模块的清洗/缝合（产物名与旧版一致）。
    - `md`：上述清洗一次跑全（**不含**接力）。
    - `continue`：只做断点接力（等同旧版裸 `restart`）。
  - 体检测定行的固定格式：`[自动识别] pos 重叠: 有|无 | frc: … | cell: … | ener: … | 主日志+备份可缝合: … | 断点: N 个`。
- **非交互等价（spec）**：`options.profile` + `options.slurm_profiles` / `options.data_dir` /
  `options.cp2k_bin`（workflow 名 `restart`）；
  `answers` 为空（多 PROJECT 选择断点时才需要答案）。
- **产物**
  - 清洗：`*-restart.xyz`（位置/受力轨迹）、`*-restart.cell`、`*-restart.ener`、`*-restart.out`（日志缝合）——一律**另存新文件**，不动原始轨迹。
  - 接力：`cp2k_restart.sh`（`INPUT_FILE` 锁定最新断点，`OUTPUT_FILE` 锁定原主日志，`--job-name cp2k_restart`），
    并把现有主日志重命名为 `<主日志>.bak`（已有同名 `.bak` 会先轮转成带时间戳的 `<主日志>.bak.<时间戳>.bak` 留档）。
  - 什么都没探测到：只打印一行提示，**不写任何文件**，退出码 0。
- **常见坑**
  - ⚠️ **行为变更**：裸 `restart` 现在先清洗再接力，不再等同于 `restart continue`；只想接力请用 `restart continue`。
  - 目录不存在报错退出 1；`restart continue` 在目录里没有 `*.restart` 时同样退出 1（明确请求失败要报错）。
  - 纯数字作业日志（如 `222.out`）与 `slurm-*.out` 被识别为"非主日志"，不会被归档或当缝合对象。
  - **轨迹文件带 UTF-8 BOM 已自动兼容**：重叠探测与分块解析按 `utf-8-sig` 读取（Windows 编辑器、
    PowerShell 5.1 `Set-Content -Encoding utf8` 写出的 BOM 会被自动忽略，等同无 BOM），
    因此带 BOM 的 `*pos*.xyz` / `*.cell` / `*.ener` / `*.out` 不会再被静默判为"无重叠"。
  - 多个 PROJECT 的断点会让你选（避免误接力别人的计算）；同时会提示 `*RESTART.wfn`（需要 `&EXT_RESTART`）与已含 `&EXT_RESTART` 的输入文件。
  - 除接力外全程非破坏且幂等：连跑两次不会重复或损坏产物。
- **相关测试**：`tests/test_restart.py`、`tests/test_restart_auto.py`、`tests/test_restart_projects.py`、`tests/test_phase6_features.py`、`tests/test_dependencies.py`。

---

## CONVERT 模块：逆向格式转换大闸

### convert — PDB 轨迹逆向提取

- **一句话作用**：`convert pdb` 从 PDB 轨迹提取最后一帧并独立导出为标准 VASP `CONTCAR`；
  `convert pdb_xyz` 把 PDB 轨迹级联分解为 CELL 与 XYZ 两套轨迹（自动处理非正交点阵矢量）。
- **执行目录**：含 `*pos*.pdb` 轨迹的目录。
- **前置条件**：当前目录有 `*.pdb`（优先 `*-pos-1.pdb`，多个候选时交互选择序号）；`pdb_xyz` 需要 numpy。
- **执行过程中会问什么**：无提问。子命令 `pdb` / `pdb_xyz` 由位置参数给出（不给会打印帮助并返回 1）；
  目录里有多个 `*.pdb` 候选时按序号选择。
- **非交互等价（spec）**：`spec` 的 workflow 名 `convert_pdb` / `convert_pdb_xyz`，
  `answers` 只在多个 PDB 时需要（文件序号）。
- **产物**
  - `convert pdb` → `CONTCAR`；**若目录里已有 `CONTCAR` 则改写为 `CONTCAR.from-pdb`**（原文件保持不动），
    后者已存在时先做时间戳归档 `CONTCAR.from-pdb.<时间戳>.bak`。
  - `convert pdb_xyz` → `<pdb基名>-from-pdb.cell` 与 `<pdb基名>-from-pdb.xyz`（刻意加 `-from-pdb` 后缀，
    避免覆盖同名的 CP2K 原生轨迹）；目标文件已存在时先做时间戳归档。
- **常见坑**：解析不出任何有效帧会报错退出 1；PDB 里既没有 `REMARK A/B/C =` 矢量也没有 `CRYST1` 时晶胞会退化为零矢量。
- **相关测试**：`tests/test_convert.py`、`tests/test_dependencies.py`。

---

## CONV 模块：多维数据矩阵监控中心

### conv — 收敛与能带监控

- **一句话作用**：基础弛豫收敛监控大表 + NEB 能量/受力/路径监控（含 ASE 平滑拟合势垒与 TS 定位）。
- **执行目录**：含 `*.out`（主日志）或 `*-BAND*.out` 的目录；`conv` 也用于 cell/geo 的 `*.out`。
- **前置条件**（按子命令）
  - `conv`：目录里有非纯数字、非 slurm 的 `*.out` 优化日志（取最新一份；cell/geo 的日志都能读，`CELL_OPT` 才有内压列）。
  - `conv neb_energy` / `conv neb_force`：`neb.out` 里的 `STEP NUMBER = n … ENERGIES [au] = …` 块，或各 `*-BAND*.out`。
  - `conv neb_traj`：`*-pos-Replica_nr_*.xyz` + `neb.inp`（或目录里任一 `*.inp` 提供晶胞）。
- **执行过程中会问什么**：无提问，只按位置参数工作。
  - `conv`：无参数。
  - `conv neb_energy [步数]`：滑动窗口大小（默认 15；别名 `conv e`）。
  - `conv neb_force`：无参数（别名 `conv f`）。
  - `conv neb_traj [帧数]`：读取第几帧（默认 `-1` = 最后一帧；别名 `conv t`）。
- **非交互等价（spec）**：`conv` / `conv_neb_energy` / `conv_neb_force` 是 spec 的 workflow 名，
  窗口大小用 `options.window_size`、帧号用 `options.frame_idx`；`answers` 为空。
- **产物**
  - `conv neb_energy` → `neb_energy.json`（每步能量/平滑拟合势垒/ΔE/TS 位置/拓扑 + 推荐参考帧）。
  - `conv neb_traj` → `POSCAR_overlay_step_<帧>`（指定帧）或 `POSCAR_overlay_relaxed`（默认最后一帧）。
  - `conv` 与 `conv neb_force` 只打印表格，不落盘。
- **常见坑**
  - 日志里没有 `STEP NUMBER` 时会退回"按行号对齐"，数据来源会明确标注 `⚠️`（某个镜像多跑一步就会整体错位）。
  - 镜像不足 3 个或样条拟合退化时会退回"原始极差"估计，并标注"⚠️ 拟合退化"。
  - 计算刚启动、还没写出步块时只提示"请稍后刷新"，不算错误。
- **相关测试**：`tests/test_conv.py`、`tests/test_phase6_features.py`、`tests/test_cli.py`。

---

## 工具命令

### slurm — 提交脚本生成器（不再依赖外源 `.sh`）

- **一句话作用**：用内置 profile（`cpu`/`gpu`）生成或更新 `cp2k_slurm.sh`，已有脚本自动时间戳备份。
- **执行目录**：目标目录（默认当前目录），用内置 profile 生成/更新 `cp2k_slurm.sh`。
- **前置条件**：无（可离线生成）；CP2K 可执行路径与 data 目录会尽力自动探测，探不到就在脚本里留注释占位。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  0. 是否使用自定义的提交脚本 profile（`y/N`，默认 N；答 `y` 再问必须存在的 JSON 路径）；
  1. 是否自定义 CP2K 可执行文件路径（`y/N`，默认 N；答 `y` 再问路径）。
     只校验"像个路径"（非空、不含空白），**不校验本机是否存在**——CP2K 二进制在集群上；
     回车 = 沿用 profile / 自动探测的现状。**已取消的环境变量 `CP2KFLOW_CP2K_BIN` 不再被读取**。
  2. 用哪个提交脚本配方 `profile`：`cpu` = MPI+OpenMP 混合并行（`.psmp`，64 任务 × 2 线程，默认）；
     `gpu` = CP2K-GPU 异构（1 MPI 进程 + 16 OpenMP 线程，`gres/gpu:1`，内置 `switch_mpi`/`LDFLAGS`）；
  3. 输入文件名 `INPUT_FILE`（默认 `cp2k.inp`）；
  4. 输出文件名 `OUTPUT_FILE`（默认与输入同名的 `.out`）；
  5. 作业名 `#SBATCH -J`（默认取 profile 的 `job_name`，内置为 `cp2k`）；
  6. 是否只打印脚本内容、不落盘（`y/N`，默认 N）。
  - 位置参数：目标目录（默认当前目录）。
  - 自定义 profile：在第 0 条提问处回答 `y` 并给出 JSON 路径即可覆盖/新增 profile
    （字段见 `slurmgen.py` 的 `SlurmProfile`），新增的名字会出现在配方提问的可选列表里。
    但**大多数情况根本不用回答 y**：用户级/目录级的 `cp2kflow.profiles.json` 会被自动读取，
    见下面的「本地 profile 文件（自动读取）」。
    **已取消的环境变量 `CP2KFLOW_SLURM_PROFILES` 不再被读取**。
  - 本命令**不**问 CP2K data 目录：它是手动生成脚本本身，data 目录只影响脚本里那行
    `export CP2K_DATA_DIR`，探不到时会在生成结果里打印"未探测到（脚本中已给出注释占位）"。
- **非交互等价**：`slurm` **不在** spec 的 workflow 列表里（它只写脚本、不跑工作流），
  需要脚本/CI 时请用 `spec` 的 `options.slurm_profiles` / `options.cp2k_bin`（驱动其他 workflow 时）
  或 `config.set_runtime_option("slurm_profiles", path)` /
  `config.set_runtime_option("cp2k_bin", path)`，或在脚本里直接调用
  `slurmgen` 的函数。
- **产物**：`<目录>/cp2k_slurm.sh`。已存在时先归档为 `cp2k_slurm.sh.<时间戳>.bak` 再写新脚本（权限 0755）。
- **常见坑**：配方名不存在会在提问处提示可用名字并要求重答；JSON 里出现无法识别的字段会**直接报错**
  （消息带文件路径与全部合法字段），不会静默回退到内置值。
- **相关测试**：`tests/test_slurmgen.py`、`tests/test_local_profiles.py`、`tests/test_slurm.py`、
  `tests/test_slurm_jobs.py`、`tests/test_cli_entrypoint.py`、`tests/test_ui.py`。

#### 本地 profile 文件（自动读取）

不想每次生成后再手工 `vim` 改 `#SBATCH`，就把集群的实际限额写进 JSON 文件——工具**每次运行都会
自动读取**，不需要任何开关，也不需要回答"是否使用自定义的提交脚本 profile"：

- **用户级（全局）**：`<配置目录>/cp2kflow/profiles.json`，其中配置目录按一条规则确定：
  1. `$XDG_CONFIG_HOME` 已设置 → `$XDG_CONFIG_HOME/cp2kflow/profiles.json`；
  2. 否则 Windows 上 `%APPDATA%` 已设置 → `%APPDATA%\cp2kflow\profiles.json`；
  3. 否则 `~/.config/cp2kflow/profiles.json`。
- **目录级（只影响这个算例）**：`<目标目录>/cp2kflow.profiles.json`
  （即 `slurm [目录]` 的位置参数；不给时为当前目录 `.`）。

优先级（低 → 高）——**按 profile、按字段**合并，没写的字段继续继承下一层，
既允许"只覆盖 `mem`"，也允许新增一个全新的 profile 名：

```text
内置默认 < 用户级文件 < 目录级文件 < 显式 slurm_profiles
```

（`显式 slurm_profiles` = 第 0 条提问答 `y` 给出的 JSON 路径，或 `spec` 的
`options.slurm_profiles` / `config.set_runtime_option("slurm_profiles", path)`。）

加载到本地文件时会在生成**之前**打印来源（一个文件一行；没有文件就完全静默）：

```text
  ➔ [profile] 已加载 /home/you/.config/cp2kflow/profiles.json（覆盖: cpu）
  ➔ [profile] 已加载 /data/calc/cp2kflow.profiles.json（覆盖: cpu；新增: gpu_h200）
```

生成后还会打印**生效资源**，方便一眼核对：

```text
   资源       = 分区 debug | 账户 admin | 1 节点 × 64 MPI × 2 线程 | 440G | 120:00:00
```

一份完整的目录级示例（字段名就是 `SlurmProfile` 的字段名；只写你想改的字段即可）：

```json
{
  "cpu": {
    "partition": "debug",
    "account": "admin",
    "nodes": 1,
    "ntasks_per_node": 64,
    "cpus_per_task": 2,
    "mem": "440G",
    "walltime": "120:00:00",
    "cp2k_bin": "/opt/cp2k/exe/local/cp2k.psmp",
    "job_name": "cp2k"
  },
  "gpu_h200": {
    "partition": "gpu",
    "account": "admin",
    "nodes": 1,
    "ntasks_per_node": 1,
    "cpus_per_task": 32,
    "gres": "gpu:1",
    "mem": "0",
    "walltime": "24:00:00",
    "cp2k_bin": "/opt/cp2k-cuda/exe/local/cp2k.psmp",
    "job_name": "cp2k_gpu"
  }
}
```

- 新增的名字（如 `gpu_h200`）会出现在"用哪个提交脚本配方 profile"的可选列表里，
  序号或名字都能选。
- 未知字段、形状不对（例如值不是 `{字段: 值}` 对象）或 JSON 语法错误都会**直接报错**，
  消息里带文件路径与全部合法字段：`partition`、`account`、`nodes`、`ntasks_per_node`、
  `cpus_per_task`、`mem`、`walltime`、`job_name`、`gres`、`launcher`、`output_pattern`、
  `error_pattern`、`cp2k_bin`、`cp2k_data_dir`、`env_sources`、`extra_exports`、
  `omp_stacksize`、`header_comment`（`name` 由 profile 的键决定，不在这里改）。
  JSON 用 UTF-8 编码即可，带不带 BOM 都能读（Windows 记事本 / PowerShell 5.1 写出的 BOM 已兼容）。
- ⚠️ 重新运行 `slurm` 会**覆盖** `<目标目录>/cp2k_slurm.sh`（旧脚本先归档为
  `cp2k_slurm.sh.<时间戳>.bak`），所以手工 `vim` 的修改留不住——要改设置就改这份 JSON。

### scf — SCF 失败诊断与 `&SCF` 升级重投

- **一句话作用**：读日志诊断 SCF 不收敛 → 按阶梯升级 `&SCF` 策略（原输入时间戳留档）→ 打印/执行重投命令。
- **执行目录**：失败作业所在目录（需 `*.out` 日志与配套 `*.inp`）。
- **前置条件**：目录里能找到主日志（`*.out`/`*.log`，优先 `<PROJECT>.out`）与配套输入（同名 `.inp` 优先，其次唯一的 `.inp`，再取最新）。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  1. 是否强制指定 `&SCF` 升级级别（`y/N`，默认 N = 按阶梯自动推导）——
     **只有诊断结论是"升级"时才会问**；结论是"无需降级/需人工介入"时直接返回，不问。
  2. 上一条回答 `y` 时：升级级别 `1` / `2` / `3`（默认 1）。
  - 位置参数：目录（默认 `.`）。
  - 升级阶梯：级别 1 `OT + DIIS + FULL_SINGLE_INVERSE + &OUTER_SCF`；级别 2 `OT + CG + LINE_SEARCH 2PNT + &OUTER_SCF`；
    级别 3 关闭 OT + `ADDED_MOS` + Fermi-Dirac `SMEAR`（800 K）+ Broyden 混合。
- **非交互等价**：`scf` **不在** spec 的 workflow 列表里（它不生成工作流产物，只做诊断与就地升级），
  脚本化请直接调用 `flows.scf_guard.plan_recovery` / `apply_level`。
- **`--no-submit`**：照样诊断并升级 `&SCF`、原输入照样时间戳留档，只是**不提交**，改回显手动 `sbatch` 命令（默认升级后直接重投）。
- **产物**：原地改写 `<inp>` 的 `&SCF` 段；改写前把原输入归档为 `<inp>.<时间戳>.bak`（不覆盖旧备份）。
- **常见坑**：日志没有正常收尾（无 `PROGRAM ENDED AT`）又没有 SCF 失败签名时判为"需人工介入"并返回 1，**不会盲目升级**；
  已到级别 3 仍不收敛则提示人工检查几何/磁性/展宽/基组；升级只动 `&SCF`，治不了超时/内存不足。
- **相关测试**：`tests/test_scf_guard.py`。

### recover — 失败分类与自动恢复

- **一句话作用**：失败分类与自动恢复：**只有 SCF 未收敛才改输入**并重投；超时/内存/磁盘只给建议不改输入；
  节点瞬时故障（`NODE_FAIL`）原样重投。
- **执行目录**：失败作业所在目录（需 `*.out` 日志与配套 `*.inp`）。
- **前置条件**：目录里有日志；没有日志时必须在提问处回答"按 Slurm 状态判定"并给出状态码；
  有输入文件才能对 SCF 类升级。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  1. 允许的自动恢复次数（默认 1；填 0 = 只诊断不重投）；
  2. 是否直接按 Slurm 状态判定（`y/N`，默认 N = 读日志特征）；
  3. 上一条回答 `y` 时：Slurm 状态（默认 `OUT_OF_MEMORY`，可填
     `TIMEOUT`/`DEADLINE`/`OUT_OF_MEMORY`/`OOM`/`NODE_FAIL`/`BOOT_FAIL`/`CANCELLED`/`COMPLETED`…；状态优先于日志特征）。
  - 位置参数：目录（默认 `.`）。
- **非交互等价**：`recover` **不在** spec 的 workflow 列表里，脚本化请直接调用
  `flows.recovery.recover_directory(directory, state=..., attempts_left=..., submit=...)`。
- **`--no-submit`**：照常分类、按需升级输入，只是不重投（打印手动 `sbatch` 命令）；默认升级后直接重投。
- **产物**
  - 仅 SCF 类会改输入（原输入时间戳留档 `<inp>.<时间戳>.bak`）。
  - 重投成功打印 Job ID；`--no-submit` 时打印手动命令 `cd <目录> && sbatch cp2k_slurm.sh`。
- **常见坑**：没有日志又在"是否按 Slurm 状态判定"处回答了否，会报错退出 1；类别 `unknown` 退出码为 1；
  `timeout`/`memory`/`disk` 刻意不自动重投（盲目重投会掩盖真实故障并浪费机时）。
- **相关测试**：`tests/test_recovery.py`。

### spec — 非交互任务规格（脚本/CI 驱动）

- **一句话作用**：按规格文件跑完整工作流，不再逐条提问。
- **执行目录**：任意目录；按规格文件里的 workflow 决定实际工作目录。
- **前置条件**：规格文件（JSON 用标准库即可；`.yaml`/`.yml` 需要环境里有 PyYAML，否则请用 JSON）；
  `options` 会用真实函数签名校验，写错名字立刻报错。
- **执行过程中会问什么（按顺序；回车 = 默认值）**
  1. `spec --template` **没给 workflow** 时会列出可用 workflow 并询问用哪个（默认 `cell`）；
  2. 执行规格文件时**不再有任何提问**——控制一律通过 `options` 传，只有工作流内部的
     提问才从 `answers` 逐条取（顺序见该 workflow 的 `_prompt_order`）。
- **用法**
  - `spec <规格.json>`：按规格执行。
  - `spec --template [workflow]`：生成骨架（含全部可传参数与 `_prompt_order` 提问顺序说明）；
    省略 workflow 时按上面的提问选择。
  - 可驱动的 workflow（名单与落点由 `core/registry.py` 的命令注册表派生，不是手写的）：
    `cell`、`geo`、`dos`、`neb`、`neb3`、`aimd_single`、`aimd_grad`、`restart`、
    `convert_pdb`、`convert_pdb_xyz`、`conv`、`conv_neb_energy`、`conv_neb_force`。
  - 规格顶层字段只允许 `workflow` / `options` / `answers` / `_prompt_order` / `description`。
  - `options` 里除了工作流参数，还可以直接写**运行时选项**：`data_dir` / `multiwfn` /
    `walltime` / `tm_table` / `slurm_profiles` / `cp2k_bin`（取代已取消的环境变量，
    只在本次运行内生效，跑完/异常后自动恢复原值）。写错名字照样报错，并会提示可用的运行时选项名。
    `legacy_poscar` 是 `geo` 的工作流参数（不是运行时选项）。
- **产物**：取决于被驱动的工作流本身（同各命令）；spec 只负责喂答案。
- **常见坑**：`answers` 数量不足会立刻抛错并**回显具体那条提问**；顶层出现未知字段直接报错；
  控制只能通过 `options` 传（如 `{"profile": "gpu", "spin": true, "data_dir": "/opt/cp2k/data"}`），
  命令行开关与环境变量一律不参与。
- **相关测试**：`tests/test_spec.py`、`tests/test_runtime_options.py`。

### help — 帮助菜单

- **一句话作用**：打印执行向导（命令 + 在哪个目录执行 + 一行作用），完整细节指向本文件 `docs/commands.md`。
- **执行目录**：任意目录。
- **执行过程中会问什么**：无（纯打印）。
- **用法**：`help` / `h` / `-h` / `--help`；不带参数运行也会打印菜单（返回码 1）。
- **产物**：无（纯打印）。快照见 [`cli-help.txt`](cli-help.txt)。
- **常见坑**：改命令注册表 `core/registry.py` 后必须同步本文件；`tests/test_command_registry.py` 会逐条检查"路由 / 菜单 / spec / 本文件 / 向导"五边一致，漏一处即失败（菜单本身由注册表渲染，已不可能漂移）。
- **相关测试**：`tests/test_clihelp.py`、`tests/test_command_registry.py`、`tests/test_cli.py`。

---

## 唯一的开关：`--no-submit`

| 开关 | 一行作用 | 可附加在这些命令之后 |
|---|---|---|
| `--no-submit` | **命令行唯一保留的开关**：只生成输入文件与提交脚本，回显将执行的 `sbatch` 命令，不真正提交 | 会提交作业的命令：`neb`、`aimd_single`、`aimd_grad`、`scf`、`recover`、`spec`（对其余命令无副作用） |

`help` / `h` / `-h` / `--help` 是命令别名；`spec --template [workflow]` 的 `--template`
只是用来区分"规格文件路径"与"生成骨架"的标记（不给 workflow 时会提问），三者都不是控制开关。

## 控制 ↔ 提问 ↔ spec options 对照

除 `--no-submit` 外的一切控制都在**执行过程中提问**（回车 = 默认值）。同一个控制
在 `spec` 里一律走 `options`（函数关键字参数，写错名字会被签名校验拒绝）：

| 控制 | 在哪条命令里被问到（默认值） | spec 的等价 options 键 |
|---|---|---|
| 提交脚本配方 | `dos`、`neb`、`neb3`、`aimd_single`、`aimd_grad`、`slurm`，以及 `restart` 真的会接力时（默认 `cpu`） | `profile`（各 workflow；`slurm` 除外） |
| 每波并行上限 | `aimd_grad`（默认 0 = 一次全投） | `max_parallel` |
| 跳过端点建档/提交/等待 | `neb`（默认否） | `skip_endpoints` |
| 提交端点后立即返回 | `neb`（默认否；仅在未跳过端点时问） | `no_wait` |
| 端点失败自动恢复次数 | `neb`（默认 0 = 不自动恢复） | `recover_attempts` |
| CI-NEB 开关 / 起跑步数 | `neb`（默认否 / 5） | `ci_neb` / `ci_steps` |
| 定向晶胞弛豫 VIRIAL | `aimd_single`、`aimd_grad` 的定压系综（默认 XYZ） | `barostat_virial` |
| 自旋极化 UKS | `cell`、`neb`（默认继承母版）；`aimd_single`/`aimd_grad` **不提问**，一律继承母版 UKS | `spin` |
| 净电荷 / 自旋多重度 | `cell`、`neb`（紧跟 UKS 提问）、`aimd_single`、`aimd_grad`（紧跟删原子；`aimd_grad` 在逐阶段循环之前只问一次）：默认继承母版 `CHARGE` / 由母版·`ΣMAG` 推导，回车 = 不改动 | `charge` / `mult` |
| 是否覆盖 POSCAR | `geo`（默认否） | `legacy_poscar` |
| CP2K data 目录 | `cell`/`dos`（自己解析基组/势文件）、`neb`/`neb3`/`aimd_single`/`aimd_grad`/`restart`（真的会接力时）（**只在自动探测失败时**；回车 = 跳过） | `data_dir`（运行时选项） |
| Multiwfn 可执行名/路径 | `cell`/`geo`/`dos`/`neb`（**只在默认 `Multiwfn` 不在 PATH 上时**） | `multiwfn`（运行时选项） |
| 自定义 MAG/U 表 | `cell`（先问 `y/N`，默认 N；答 `y` 再问 JSON 路径；`geo`/`dos` 从母版继承，不查这张表） | `tm_table`（运行时选项） |
| 自定义提交脚本 profile | `dos`/`neb`/`neb3`/`aimd_single`/`aimd_grad`/`restart`（真的会接力时）/`slurm`（先问 `y/N`，默认 N） | `slurm_profiles`（运行时选项） |
| 自定义 CP2K 可执行文件路径 | 同上（会生成提交脚本的命令；先问 `y/N`，默认 N，答 `y` 再问路径；不校验本机存在） | `cp2k_bin`（运行时选项） |
| Slurm 默认墙钟 | `neb`/`aimd_single`/`aimd_grad`（回车 = 母版或 `120:00:00`） | `walltime`（运行时选项） |
| `&SCF` 升级级别 | `scf`（默认按阶梯自动推导） | 无（`scf` 不在 spec 的 workflow 列表里） |
| 自动恢复次数 / Slurm 状态判定 | `recover`（默认 1 / 否 = 读日志） | 无（同上） |
| 输入/输出文件名、作业名、只打印 | `slurm`（默认 `cp2k.inp` / 同名 `.out` / profile 的 job_name / 否） | 无（同上） |
| 帧号 / 目录 / 子命令 | 位置参数，不是开关 | `frame_idx` / `target_dir` / `base_dir` 等 |

## 已取消的开关 → 替代提问

旧脚本里出现下面任何一个开关都会**立即报错退出 1**（并打印替代提问与 spec 的用法），
不会再被静默忽略：

| 已取消的开关 | 替代提问（在哪条命令里） |
|---|---|
| `--profile` | 用哪个提交脚本配方（`dos`/`neb`/`neb3`/`aimd_single`/`aimd_grad`/`restart`/`slurm`） |
| `--max-parallel` | 每波并行提交上限（`aimd_grad`） |
| `--ci-neb` / `--no-ci-neb` / `--ci-steps` | 是否启用爬坡像 CI-NEB / 先做多少步 IT-NEB（`neb`） |
| `--npt-virial` | 定向晶胞弛豫 VIRIAL 分量（`aimd_single`/`aimd_grad` 定压系综） |
| `--scf-fallback` | 端点失败自动恢复次数（`neb`） |
| `--spin` / `--no-spin` | 是否考虑自旋极化 UKS（`cell`/`neb`；`aimd_*` 不提问，继承母版 UKS） |
| `--charge` / `--mult` | 净电荷 `CHARGE` / 自旋多重度 `MULTIPLICITY`（`cell`/`neb`/`aimd_single`/`aimd_grad`，紧跟各自的 UKS 提问；非交互用 `spec` 的 `options.charge` / `options.mult`） |
| `--no-wait` / `--skip-endpoints` | 提交端点后立即返回 / 跳过端点建档提交等待（`neb`） |
| `--level` | 是否强制指定 `&SCF` 升级级别（`scf`） |
| `--attempts` / `--state` | 允许的自动恢复次数 / 是否按 Slurm 状态判定（`recover`） |
| `--print` / `--input` / `--output` / `--job-name` | 只打印 / 输入文件名 / 输出文件名 / 作业名（`slurm`） |
| `--legacy-poscar` | 是否让松弛结构覆盖 `POSCAR`（`geo`）；非交互用 `spec` 的 `options.legacy_poscar` |
| `--poll` | 已取消且无替代：端点守护固定每 30 秒轮询一次 |
| `--dry-run` / `--submit` | 改用 `--no-submit`（`--submit` 直接删掉，提交本就是默认行为） |
| `--template` | **保留**（只是 `spec` 的标记），但 `spec --template` 不给 workflow 时会提问 |

## 电子数 / 多重度裁决规则（所有工作流共用）

`flows/common.py::compute_charge_multiplicity` 是唯一允许决定 `CHARGE`/`MULTIPLICITY`/`UKS` 的地方：

1. 价电子数全部已知时 `N = Σq - CHARGE`；有元素缺 `q` 则跳过奇偶校验并提示。
2. 关闭 UKS（RKS）时 `N` 必须为偶数，否则抛错并给出"在自旋极化提问处回答 y" /
   "把净电荷 CHARGE 填成 N±1"（`spec`: `options.spin` / `options.charge`）的具体建议。
3. 开启 UKS 时多重度优先由 `Σ(&KIND MAGNETIZATION) + 1` 得到（删原子后自动重算），
   无任何磁矩时才沿用母版；**派生值与 `N` 奇偶冲突时自动 `+1` 微调并在对账单里提示**。
4. 显式点名的多重度（提问处的值，或 `spec` 的 `options.mult`）**必须原样落地**：
   与 `N` 奇偶冲突时抛 `ChargeSpinError`（报出请求值、电子数、奇偶与合法邻近值），
   相容时写入该值并打印一行 `[自旋锁定] MULTIPLICITY 已按指定值锁定为 N`。

## 运行时选项（已取消环境变量）

用户可见的 8 个环境变量**已取消**：设了就在每条命令开始时**逐条大声点名**并**忽略**
（绝不静默吞掉），它们一律不再被读取。替代通道有两级：

- **交互**：执行向导在**真正需要**的时候才问，且每项的回车都等于"保持现状"；
- **脚本/CI**：`spec` 的 `options` 里直接写同名键（唯一非交互通道），
  程序化调用还可以用 `core.config.set_runtime_option(name, value)`。

| 已取消的环境变量 | 以前做什么 | 现在什么时候问（回车 = 现状） | spec options 键 |
|---|---|---|---|
| `CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` | 指定 CP2K data 目录（基组/势文件） | `cell`/`dos`（自己解析基组/势文件）、`neb`/`neb3`/`aimd_single`/`aimd_grad`/`restart`（真的会接力时；生成的提交脚本里要 `export CP2K_DATA_DIR`）：**自动探测失败时**才问；回车 = 跳过（保持未探测到的现状，生成的提交脚本里仍写 `# export CP2K_DATA_DIR="..."` 占位）。`geo` 不问（只从 `cell_opt` 母版继承路径），独立的 `slurm` 也不问（它就是手动生成脚本本身，探不到时当场打印占位提示） | `data_dir` |
| `CP2KFLOW_MULTIWFN` | Multiwfn 可执行名或绝对路径 | `cell`/`geo`/`dos`/`neb`：**默认 `Multiwfn` 不在 PATH 上时**才问；回车 = 保持默认 `Multiwfn` | `multiwfn` |
| `CP2KFLOW_WALLTIME` | Slurm 默认墙钟时间（默认 `120:00:00`） | 沿用 `neb`/`aimd_single`/`aimd_grad` 里既有的墙钟提问（回车 = 提交脚本/默认值，即 `120:00:00`） | `walltime` |
| `CP2KFLOW_TM_TABLE` | 覆盖过渡金属 `MAG`/`U` 默认值的 JSON | `cell`：先问"是否使用自定义 MAG/U 表"（`y/N`，**默认 N**），答 `y` 再问路径并校验文件存在（只有结构优化路径真的消费这张表） | `tm_table` |
| `CP2KFLOW_SLURM_PROFILES` | 覆盖/新增 Slurm profile 的 JSON | `dos`/`neb`/`neb3`/`aimd_single`/`aimd_grad`/`restart`（真的会接力时）/`slurm`：先问 `y/N`（**默认 N**），答 `y` 再问路径并校验文件存在 | `slurm_profiles` |
| `CP2KFLOW_CP2K_BIN` | 覆盖提交脚本里的 CP2K 可执行文件路径 | 同上一行的命令集合（会生成提交脚本的命令）：先问"是否自定义 CP2K 可执行文件路径"（`y/N`，**默认 N**），答 `y` 再问路径——只校验"像个路径"（非空、无空白），**不要求本机存在**（二进制在集群上） | `cp2k_bin` |
| `CP2KFLOW_DEBUG=1` | 打印完整异常堆栈 | **没有替代提问**：未处理异常现在**总是**打印完整堆栈（栈走 stderr，正常输出仍在 stdout）——隐藏开关比直接显示栈更糟 | 无 |
| `CP2KFLOW_LEGACY_POSCAR=1` | 让 `geo` 覆盖 `POSCAR`（不再提问） | `geo` 里既有的"是否让松弛结构覆盖 `POSCAR`"提问（`y/N`，默认否） | `legacy_poscar`（工作流参数，不是运行时选项） |

配置向导的**固定顺序**是：CP2K data 目录 → Multiwfn → 自定义 MAG/U 表 → 自定义 profile →
自定义 CP2K 可执行文件路径
（不适用/不需要的项直接跳过，因此"一路回车"与旧版不设任何环境变量时完全一致）。

`spec` 里的写法（运行时选项只在本次运行内生效，跑完或异常后都会恢复原值）：

```json
{
  "workflow": "cell",
  "options": {"spin": true, "charge": -1, "mult": 5,
              "data_dir": "/opt/cp2k/data", "walltime": "48:00:00"},
  "answers": ["1", "", "", "", "", "", "1", "1", ""]
}
```

上面这份 `answers` 比"完全不点名电荷/多重度"时少两项，因为 `options.charge` / `options.mult`
已经点名：**`options.charge` / `options.mult` 就是净电荷 / 自旋多重度提问的非交互等价**，
给了就不再问（`answers` 相应少两项）。

生成提交脚本的工作流（如 `dos`/`neb`）还可以用 `options.cp2k_bin` 指定集群上的
CP2K 可执行文件路径（替代已取消的 `CP2KFLOW_CP2K_BIN`），例如
`{"workflow": "neb", "options": {"profile": "gpu", "cp2k_bin": "/opt/cp2k/exe/local/cp2k.psmp"}}`。

程序化调用（测试同款）：

```python
from core import config
previous = config.set_runtime_option("data_dir", "/opt/cp2k/data")   # 返回原值，便于恢复
config.set_runtime_option("data_dir", previous)
config.clear_runtime_options()                                        # 一次性清空
config.runtime_options_snapshot() / config.restore_runtime_options(...)  # 快照与恢复
```

**用户可见的环境变量只剩测试脚手架这一个**：`CP2KFLOW_KEEP_TMP`（跑完保留 `tests/_tmp` 现场）。
用户可见的 8 个环境变量全部已取消，设了只会被逐条点名警告并忽略。
（另有一组**仅供离线回归**的队列命令注入钩子，见下一节——它们不是用户开关，也不进 CLI 帮助。）

### 测试注入钩子：`FLOW_SBATCH_CMD` / `FLOW_SQUEUE_CMD` / `FLOW_SACCT_CMD`

`ui.py` 里的三条队列命令**不写死**，而是在**每次调用时**读环境变量，未设置（或空串）
时回落到同名默认值；三种读法各自走一个访问器，测试可以只 monkeypatch 访问器、也可以只设环境变量：

| 环境变量 | 默认值 | 访问器 | 谁在用它 |
|---|---|---|---|
| `FLOW_SBATCH_CMD` | `sbatch` | `ui.sbatch_command()` | `submit()` / `submit_many()` / `build_submit_args()` / `available()` 实际执行的命令 |
| `FLOW_SQUEUE_CMD` | `squeue` | `ui.squeue_command()` | `job_state()` 第一步：在队列里按 Job ID 查状态 |
| `FLOW_SACCT_CMD` | `sacct` | `ui.sacct_command()` | `job_state()` 出队后的复核、`job_report()` |

- **用途只有一个：离线回归 / 离线样例**。把命令指向一个 stub（例如
  `FLOW_SBATCH_CMD="<python> -c \"print('Submitted batch job 4242')\""`），测试就能走
  **真实的提交代码路径**，断言 `cwd=work_dir`、Job ID 解析、退出码处理、
  `squeue → sacct` 状态回落，而不是把 `ui.submit` 整个 mock 掉
  （那样 `cwd=work_dir` 这类契约根本没被覆盖）；
- **不是用户开关**：它们不出现在命令行、`help` 菜单与命令注册表里，也不参与
  "已取消的环境变量"点名——这三个是**故意保留**的测试通道：设了就生效，既不警告也不忽略；
- 值允许带参数（按平台拆分：POSIX 用 `shlex`，Windows 保留反斜杠并剥掉成对的外层引号）；
  未设置时行为与改动前**逐字一致**（`--no-submit` / `dry_run=True` 依旧在真实派发之前拦截）；
- 守住这些契约的测试：`tests/test_slurm_injection.py`
  （`tests/test_slurm_jobs.py` 继续用假 `_run` 覆盖编排与状态分支，两者互补）。

## 提交行为的统一约定

所有提交都经过 `ui.submit_task()`，提交控制只有一个开关：

- 默认（不加任何开关）→ **提交**：不问、不看终端类型，交互与 CI/管道行为完全一致；
- `--no-submit` → 永不提交，只打印手动 `sbatch` 命令；
- 程序化调用方还可以传 `submit=False` 明确表示"不提交"（工作流内部短路用）；
- 提交成功打印 Job ID；脚本缺失或没拿到 Job ID 时给出明确提示。

## 相关测试

每个命令对应的测试文件见各自小节末尾；测试怎么跑、每个文件覆盖什么，见 [`testing.md`](testing.md)。
命令注册表的单一真相源验收见 `tests/test_command_registry.py`：逐条检查"路由 / 菜单 /
spec / 本文件 / 向导"五边一致，并实测"注册表加一行 + 一个新模块"就能挂上一条新命令。
改动前的常规验证：

```bash
python -m pytest -q -p no:cacheprovider
python tests/run_tests.py
python -m compileall -q .
```
