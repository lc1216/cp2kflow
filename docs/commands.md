# 命令参考手册（执行向导的完整版）

`python cp2kflow.py help` 只回答三件事：**敲什么命令、在哪个目录敲、这条命令干什么**。
本篇是那份短菜单的完整版：每条命令都写清
**一句话作用 / 执行目录 / 前置条件 / 主要参数与开关 / 产物 / 常见坑 / 相关测试**。

入口统一为 `python cp2kflow.py <命令> [参数]`（`pip install -e .` 之后也可以直接 `cp2kflow <命令>`）。

## 提交控制（--no-submit）

提交控制只有一个开关：**默认执行到底并提交作业**——不再逐条确认，也不再需要 `--submit`。

- `python cp2kflow.py <命令> [目录]` → 建档完成后**直接提交**（调用 `sbatch`），成功时打印 Job ID；
- `python cp2kflow.py <命令> [目录] --no-submit` → **只生成输入文件与提交脚本**，
  并打印手动 `sbatch` 命令，全程不调用 `sbatch`；
- `--no-submit` 对**每一条会提交作业的命令**都生效：`neb`、`aimd_single`、`aimd_grad`、`scf`、`recover`，
  以及 `spec` 驱动的那几个 workflow（`spec` 会把 `dry_run=True` 注入接受它的 workflow）；
- 不提交作业的命令（`cell`、`geo`、`dos`、`neb3`、`restart`、`convert`、`conv`、`slurm`、`help`）
  本来就只生成产物/只打印，`--no-submit` 对它们无副作用；
- **兼容别名**（帮助菜单不再列出，只为不打断旧脚本）：
  - `--dry-run` ≡ `--no-submit`（效果完全相同）；
  - `--submit` 仍被接受，但提交已是默认行为，因此它**不改变任何行为**。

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

---

## OPT 模块：结构几何弛豫优化

### cell — 全胞变胞晶格优化初始化

- **一句话作用**：在结构优化工作目录里建档 `CELL_OPT` 控制流：自适应 UKS 自旋极化、
  过渡金属 Hubbard U 矩阵绑定与 `MULTIPLICITY` 锁死，并强制打开解析应力张量、锁死纯 Gamma 采样。
- **执行目录**：结构优化工作目录（需有 `POSCAR`；会读 `cell_opt.inp` 或 `geo_opt.inp` 作母版，没有则由 Multiwfn 生成）。
- **前置条件**
  - 当前目录必须有 `POSCAR`（缺失直接报错退出 1）。
  - 需要 Linux + `bash` + Multiwfn（可执行名由 `CP2KFLOW_MULTIWFN` 指定），本命令靠 Multiwfn 生成母版控制流。
  - 需要能找到 CP2K data 目录（基组/势文件；`CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR`，默认自动探测）。
- **主要参数与开关**
  - `--spin` / `--no-spin`：强制开启/关闭自旋极化 UKS（省略则交互询问，默认 y）。
  - `--charge N`：强制指定净电荷 `CHARGE`（默认继承母版/由裁决函数推导）。
  - `--mult N`：强制指定初始自旋多重度 `MULTIPLICITY`。
  - 交互提问顺序（`spec` 的 `_prompt_order` 与此一致）：
    1. 协议集类型 `[1]` 全新高精 UZH 协议集（`BASIS_MOLOPT_UZH` & `POTENTIAL_UZH`，推荐）/ `[2]` 传统 GTH 常规集；
    2. 是否考虑自旋极化 UKS（`y`/`n`，默认 y）；
    3. 若含过渡金属且开启 UKS：是否沿用默认 MAG/U（`y`/`n`），选 `n` 则逐元素微调初始磁矩与 `U_MINUS_J [eV]`；
    4. `MAX_ITER`（默认 200）；
    5. `TRUST_RADIUS`（默认 0.1 Å，写入 `&CELL_OPT/&BFGS`）；
    6. `EPS_SCF`（单位 eV，默认 `1.0E-5`，自动换算 Hartree，非法输入退化到默认值）；
    7. `MAX_SCF`（默认 500）；
    8. SCF 求解策略 `[1]` OT 轨道变换器 / `[2]` 显式对角化 + Fermi 金属 Smear；选 1 再问 OT 加速器 `[1]` DIIS（默认）/ `[2]` CG（CG 会加 `LINE_SEARCH 2PNT`）；
    9. 变胞收敛标准：直接回车 = 0.05 eV/Å（换算成 `MAX_FORCE/RMS_FORCE/MAX_DR/RMS_DR` 四项门禁），或输入任意力阈值自动换算，输入 `n` 则手填四项。
- **产物**
  - `cell_opt.inp`（完全体重写；改写前旧的 `cell_opt.inp` 会先归档为 `cell_opt.inp.bak`，固定名覆盖式归档，防止误用陈旧产物）。
  - `cell_opt.job.json`（记录 workdir/协议集/基组与势文件路径/元素计数/电荷自旋账本，便于事后追责）。
- **常见坑**
  - `--mult` 与电子数奇偶冲突时会被**自动 +1 修正**（CP2K 会 Abort，所以必须修正）；修正会在电子/自旋对账单里提示。
  - 关闭 UKS（RKS）时若电子数为奇数，直接抛错并给出"去掉 `--no-spin`"或"`--charge N±1`"的具体建议，绝不偷偷改电荷。
  - 元素缺少价电子数 `q`（`BASIS_SET`/`POTENTIAL` 没有 `-qN` 后缀）时会跳过奇偶校验并提示，必要时用 `--mult`/`--charge` 手工锁定。
  - Multiwfn 没能写出目标文件时**中止**（不会拿旧文件继续做手术）；UZH 数据目录探测失败同样报错退出。
  - 模板里的 `RUN_TYPE` 被强制改写为 `CELL_OPT`，所有 `&KPOINTS` 段会被移除（超胞纯 Gamma 策略）。
- **相关测试**：`tests/test_cell_opt.py`、`tests/test_charge_spin.py`、`tests/test_global_flags.py`、`tests/test_cli.py`、`tests/test_spec.py`。

### geo — 固定单胞高精度优化校准

- **一句话作用**：把 `cell_opt` 母版的高级电子步与高精 SCF/混合网格参数 **1:1 精准缝合**，
  `&CELL_OPT` 换装为 `&GEO_OPT`，去掉应力张量，松弛结构写入 `POSCAR.relaxed`。
- **执行目录**：同 `cell`；母版优先 `cell_opt.inp`。
- **前置条件**
  - 结构来源优先级：当前目录的弛豫轨迹末帧 → `CONTCAR` → `POSCAR.relaxed` → `POSCAR`（都没有则报错退出 1）。
  - 母版：`cell_opt.inp`；找不到时退而取目录里第一个 `*cell_opt*.inp`，再退而取第一个非 `geo/neb/dos` 的 `*.inp`。
  - 需要 Multiwfn（用于生成 `tmp_multiwfn.inp` 几何映射元文件）。
- **主要参数与开关**
  - 无全局物理量开关，也**不做独立裁决**：电荷/自旋/多重度原样继承 `cell_opt.inp`（要改就改母版）。
  - 隐藏兼容开关 `--legacy-poscar`（或环境变量 `CP2KFLOW_LEGACY_POSCAR=1`）：松弛结构覆盖 `POSCAR`，同时把原始 `POSCAR` 归档为 `POSCAR.orig`。
  - 无交互提问。
- **产物**
  - `geo_opt.inp`、`geo_opt.job.json`（记录母版名、结构来源、原子数、晶胞、继承到的电荷/自旋）。
  - `POSCAR.relaxed`（默认；**不动原始 `POSCAR`**）。
  - 临时文件 `tmp_multiwfn.inp` 用完即删，不留在目录里。
- **常见坑**
  - 默认**绝不覆盖**用户原始 `POSCAR`（它同时是 `cell_opt` 的输入底相）；只有加 `--legacy-poscar` 才回到旧行为。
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
- **主要参数与开关**
  - `--profile cpu|gpu`：用哪个提交脚本配方（默认 `cpu`）。
  - **不接受** `--spin`/`--charge`/`--mult`：电荷、自旋、多重度一律从母版继承。
  - 交互「GW / PDOS 参数面板」（每项直接回车 = 推荐值）：
    `SELF_CONSISTENCY`（`1` G0W0 / `2` evGW0 默认 / `3` evGW）、`QUADRATURE_POINTS`（默认 30）、`CORR_MOS_OCC`（默认 10）、
    `CORR_MOS_VIRT`（默认 10）、`NLUMO`（默认 100）、`COMPONENTS`（默认 T）；再问是否展开高级选项，逐项可填
    `EV_GW_ITER`、`ADDED_MOS`、`WFC_GPW/CUTOFF`、`WFC_GPW/REL_CUTOFF`、`WFC_GPW/EPS_FILTER`（留空则不写出该关键字）。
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
- **主要参数与开关**
  - `--spin` / `--no-spin`、`--charge N`、`--mult N`：端点（IS/FS）电荷与自旋覆盖；默认继承 `geo_opt.inp`，
    删原子后按剩余 `MAGNETIZATION` 重算多重度。
  - `--profile cpu|gpu`：提交脚本配方（默认 `cpu`）。
  - `--no-submit`：只生成全部输入文件与提交脚本、回显将执行的 `sbatch`，不真正提交（默认提交）。
  - `--no-wait`：提交端点后立即返回（配合事后 `--skip-endpoints` 接力）。
  - `--skip-endpoints`：跳过端点建档/提交/等待，直接用既有 IS/FS 收敛轨迹插值（已存在的 `neb/IS|FS/geo_opt.inp` 不会被覆盖）。
  - `--ci-neb` / `--no-ci-neb`：是否启用爬坡像 CI-NEB（`&CI_NEB` 段存在即启用）。
  - `--ci-steps N`：启用 CI 前先做多少步 IT-NEB（默认 5）。
  - `--scf-fallback N`：端点作业失败时自动分类并恢复；只有 SCF 未收敛才改输入重投，超时/内存只给建议。
  - 位置参数：第 1 个位置参数是工作区根目录（默认 `neb`）。
  - 交互提问：迁移原子种类 → IS 起点序号 / FS 终点空位序号 → 自旋 UKS → `NUMBER_OF_REPLICA`（默认 9）→
    `NSTEPS_IT`（默认 3）→ `K_SPRING`（默认 0.05）→ 插值算法 `[1]` IDPP / `[2]` Linear →
    优化算法 `[1]` MD 阻尼退火 / `[2]` DIIS（DIIS 再问最大步数 300）→ 是否 CI-NEB → 收敛力阈值（eV/Å，默认 0.05）→ Slurm 墙钟。
- **产物**
  - 端点目录 `neb/IS/`、`neb/FS/`（目录名为大写）：`geo_opt.inp`、`endpoint.job.json`、`cp2k_slurm.sh`。
  - 路径目录 `neb/path/`：`POSCAR`、`neb.inp`、`xyz/reactant.xyz`、`xyz/replica_XX.xyz`、`xyz/product.xyz`、`xyz/POSCAR_overlay`、`cp2k_slurm.sh`。
  - 已存在的目录只增不删；`neb/path/neb.inp` 为新建/重写。
- **常见坑**
  - `--no-wait` 之后重新跑本流水线时要加 `--skip-endpoints`，否则会重复建档提交端点。
  - 端点任一未收敛（日志里没有 `GEOMETRY OPTIMIZATION COMPLETED`）会中断自动化流并退出 1，需进入对应子目录排查日志。
  - 自动恢复的轮数：`--scf-fallback N` 是每个目录的重投次数，另有单目录最多 5 轮的硬上限（防止集群持续 `NODE_FAIL` 把工作流拖成死循环）。
  - NEB 路径作业是"投递后即返回"，本流程不等待它跑完，也**不会**自动重投，只做一次失败分类供参考。
  - 非 Slurm 机器上提交失败会提示改用 `--no-submit` 或到登录节点执行。
- **相关测试**：`tests/test_neb_workflow.py`、`tests/test_global_flags.py`、`tests/test_cli.py`。

### neb3 — 能带接力重启

- **一句话作用**：能带时空拦截与接力重启：从 `*-pos-Replica_nr_*.xyz` 提取指定帧的全部镜像，
  重建 `&BAND` 控制流（`&OPTIMIZE_BAND`/`&REPLICA`/`&CONVERGENCE_INFO`/`&PRINT/&RESTART`）续跑。
- **执行目录**：能带工作目录（需 `neb.inp` 与 `*-pos-Replica_nr_*.xyz`）；产物落在 `path_step_<帧>`。
- **前置条件**：当前目录有至少一个含 `Replica_nr` 的位置轨迹 `*.xyz`；母版 `neb.inp`（没有则取第一个 `*.inp`）且能从里面解析出晶胞矢量。
- **主要参数与开关**
  - 位置参数：帧序号（默认 `-1` = 最后一帧；非整数会退回 `-1`）。产物目录名 `path_step_<帧>`，`-1` 时为 `path_step_last`。
  - `--profile cpu|gpu`：提交脚本配方（默认 `cpu`）。
  - 交互提问：重启优化算法 `[1]` MD 阻尼退火 / `[2]` DIIS（默认 1）、最大优化步数（默认 300）、历史 `RESTART` 备份份数 `BACKUP_COPIES`（默认 1）。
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
- **主要参数与开关**
  - `--spin` / `--no-spin`、`--charge N`、`--mult N`：电荷/自旋覆盖（默认继承 `geo_opt.inp`，删原子后按剩余磁矩重算）。
  - `--no-submit`：只生成输入与脚本并回显将执行的 `sbatch`，不提交（默认提交）。
  - `--profile cpu|gpu`：提交脚本配方（默认 `cpu`）。
  - `--npt-virial X|Y|Z|XY|XZ|YZ`：AIMD 只沿指定方向松弛晶胞（`&BAROSTAT/VIRIAL`）；手册限 `NPT_F`，
    非 `XYZ` 分量会把系综自动切换到 `NPT_F` 并提示，`XYZ` = 各向同性不筛选分量。
  - 位置参数：目标文件夹（默认 `md`）。
  - 交互提问：是否删原子（`y/n`，默认 n）→ 元素 / 个数 / 方式（随机或指定，随机可给种子死锁）→
    SCF 策略（母版有 OT 时：`[1]` 保持 OT-CG / `[2]` OT-DIIS / `[3]` 关闭 OT 退回对角化+Broyden）→
    `STEPS`（默认 10000）→ `TIMESTEP`（默认 1.0 fs）→ `TEMPERATURE`（默认 300 K）→ `ENSEMBLE`（默认 NVT）→
    （定压系综）VIRIAL 分量 → 是否沿用母版显式 `&VELOCITY` → 初速度种子 `&GLOBAL/SEED` →
    打印频率（10）/ 重启频率（1000）/ `BACKUP_COPIES`（2）/ CSVR `TIMECON`（50.0）/ `PRESSURE`（1.0 bar）/
    `BAROSTAT TIMECON`（100.0）/ `EPS_SCF`（1.0E-6）/ 是否输出受力轨迹 → Slurm 墙钟。
- **产物**：`<目标目录>/aimd.inp`、`<目标目录>/aimd.job.json`、`<目标目录>/cp2k_slurm.sh`；
  不需要二次确认，建档后**直接自动递交**（`--no-submit` 时只回显不提交）。
- **常见坑**
  - 母版里显式写的 `&SUBSYS/&VELOCITY` **默认丢弃**（改按 `&MD TEMPERATURE` 重新生成初速度）；想复现旧轨道就回答沿用母版，或用 `&GLOBAL/SEED` 复现随机初速度。
  - 母版没有开 OT 时不会再问 SCF 策略（沿用母版的算法）。
  - 交互终端与非交互终端（CI/管道）行为**完全一致**：默认都提交；不想要提交就显式加 `--no-submit`。
- **相关测试**：`tests/test_aimd_workflows.py`、`tests/test_aimd_npt.py`、`tests/test_aimd_velocity.py`、`tests/test_aimd_utils.py`、`tests/test_global_flags.py`。

### aimd_grad — 梯度累计扣取批量 AIMD

- **一句话作用**：梯度累计扣取批量 AIMD：支持 0/1 奇偶模式、阶梯步长累计裁剪、随机种子死锁与 eV 门禁，
  一次性建档多个梯度子目录。
- **执行目录**：同上（结构优化工作目录）；产物落在目标文件夹（默认 `gradient_md/`）的多个子目录。
- **前置条件**：与 `aimd_single` 相同（`geo_opt.inp` + 可用的优化结构）。
- **主要参数与开关**
  - `--spin` / `--no-spin`、`--charge N`、`--mult N`：`--mult` **只锁基准（未扣取）阶段**，后续各阶段按剩余磁矩推导。
  - `--no-submit`：只建档不提交（默认建档后直接批量提交）；提交时回显每个子目录的 Job ID。
  - `--max-parallel N`：每波最多并行几个作业，等上一波结束再发下一波（队列友好）。
  - `--profile cpu|gpu`、`--npt-virial X|Y|Z|XY|XZ|YZ`：同 `aimd_single`。
  - 位置参数：目标目录（默认 `gradient_md`）。
  - 交互提问：目标元素 → 每次扣取个数 → （步长 > 1 时）模式 `0`（从全量向下阶梯）/ `1`（先扣 1 个再阶梯）→
    累计扣除上限 → 随机种子（默认 42）→ SCF 策略（母版有 OT 时）→ `TIMESTEP` → 是否按总时长（ps）换算步数 →
    `STEPS`（默认 10000）→ `TEMPERATURE`（300 K）→ `ENSEMBLE`（NVT）→ VIRIAL → 是否沿用母版初速度 → 初速度种子 →
    CSVR `TIMECON` → `PRESSURE` → `BAROSTAT TIMECON` → `EPS_SCF`（eV，默认 `1.0E-5`，自动换算 Hartree，非法输入回退 `3.67E-7`）→
    打印频率 / 重启频率 / `BACKUP_COPIES` / 是否输出受力轨迹（`*-frc-1.xyz`）→ Slurm 墙钟。
- **产物**
  - `gradient_md/grad_<NN>_del<NN>_left<NN>/`：每个阶段一个子目录，内含 `aimd.inp`、`aimd.job.json`、`cp2k_slurm.sh`。
  - `gradient_md/gradient_records.txt`：原子扣除审计对账单（元素总数、步长、模式、种子、每阶段扣除/保留数与剔除序号、电荷多重度、墙钟）。
- **常见坑**
  - 步长为 1 时模式 0 与 1 路径相同（会明确提示）；`--mult` 只作用于基准阶段，其余阶段的多重度由剩余磁矩重算。
  - 磁性元素被扣光时多重度回落到单重态（会提示；要保留高自旋需 `--mult`）。
  - 默认**建档后直接批量提交**；不想提交加 `--no-submit`，分波用 `--max-parallel N`。
- **相关测试**：`tests/test_aimd_workflows.py`、`tests/test_aimd_npt.py`、`tests/test_global_flags.py`。

---

## RESTART 模块：原地断点接力大闸

### restart — 断点接力 + 轨迹/日志重叠清洗缝合

- **一句话作用**：🤖 断点统一自动识别入口。先打印一行体检测定（pos/frc/cell/ener 是否重叠、主日志+备份能否缝合、断点个数），
  再按序执行所有适用动作：轨迹/日志重叠清洗缝合 → 断点接力续跑（归档旧主日志为 `.out.bak` 并衍生 `cp2k_restart.sh`）；
  什么都没探测到时不写任何文件并正常退出。
- **执行目录**：断点所在目录（默认当前目录）。
- **前置条件**：接力需要至少一个 `*.restart`；清洗需要存在内部重叠的 `pos`/`frc`/`cell`/`ener` 轨迹，或主日志与 `<主日志>.bak` 具备缝合锚点。
- **主要参数与开关**
  - `--profile cpu|gpu`：接力脚本现场生成时用哪个配方。
  - 位置参数规则：第一个位置参数**命中子命令名**（`pos`/`frc`/`cell`/`ener`/`out`/`md`/`continue`，大小写不敏感）才算子命令，
    否则一律算目录；故 `restart md`、`restart ./某目录`、`restart ./某目录 md` 都不会误判。子命令也可写在目录之后。
  - 子命令含义：
    - 无子命令（裸 `restart`）：自动识别 + 按需执行全部适用动作（含接力）。
    - `pos` / `frc` / `cell` / `ener` / `out`：只跑该模块的清洗/缝合（产物名与旧版一致）。
    - `md`：上述清洗一次跑全（**不含**接力）。
    - `continue`：只做断点接力（等同旧版裸 `restart`）。
  - 体检测定行的固定格式：`[自动识别] pos 重叠: 有|无 | frc: … | cell: … | ener: … | 主日志+备份可缝合: … | 断点: N 个`。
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
- **主要参数与开关**：子命令 `pdb` / `pdb_xyz`（不给子命令会打印帮助并返回 1）；无全局物理量开关、无提交开关。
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
- **主要参数与开关**
  - `conv`：无参数。
  - `conv neb_energy [步数]`：滑动窗口大小（默认 15；别名 `conv e`）。
  - `conv neb_force`：无参数（别名 `conv f`）。
  - `conv neb_traj [帧数]`：读取第几帧（默认 `-1` = 最后一帧；别名 `conv t`）。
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
- **主要参数与开关**
  - `--profile cpu|gpu`：`cpu` = MPI+OpenMP 混合并行（`.psmp`，64 任务 × 2 线程）；`gpu` = CP2K-GPU 异构（1 MPI 进程 + 16 OpenMP 线程，`gres/gpu:1`，内置 `switch_mpi`/`LDFLAGS`）。
  - `--input FILE`（默认 `cp2k.inp`）、`--output FILE`（默认与输入同名 `.out`）、`--job-name NAME`。
  - `--print`：只打印脚本内容，不落盘。
  - 位置参数：目标目录（默认当前目录）。
  - 环境变量 `CP2KFLOW_SLURM_PROFILES=<json>` 可覆盖/新增 profile（字段见 `core/slurmgen.py` 的 `SlurmProfile`）。
- **产物**：`<目录>/cp2k_slurm.sh`。已存在时先归档为 `cp2k_slurm.sh.<时间戳>.bak` 再写新脚本（权限 0755）。
- **常见坑**：profile 名不存在会提示可用名字并回退到 `cpu`；JSON 里无法识别的字段会警告并忽略。
- **相关测试**：`tests/test_slurmgen.py`、`tests/test_slurm.py`、`tests/test_slurm_jobs.py`、`tests/test_cli_entrypoint.py`、`tests/test_ui.py`。

### scf — SCF 失败诊断与 `&SCF` 升级重投

- **一句话作用**：读日志诊断 SCF 不收敛 → 按阶梯升级 `&SCF` 策略（原输入时间戳留档）→ 打印/执行重投命令。
- **执行目录**：失败作业所在目录（需 `*.out` 日志与配套 `*.inp`）。
- **前置条件**：目录里能找到主日志（`*.out`/`*.log`，优先 `<PROJECT>.out`）与配套输入（同名 `.inp` 优先，其次唯一的 `.inp`，再取最新）。
- **主要参数与开关**
  - `--level N`：强制升级到指定级别（1/2/3），覆盖自动推导。
  - `--no-submit`：照样诊断并升级 `&SCF`、原输入照样时间戳留档，只是**不提交**，改回显手动 `sbatch` 命令（默认升级后直接重投）。
  - 位置参数：目录（默认 `.`）。
  - 升级阶梯：级别 1 `OT + DIIS + FULL_SINGLE_INVERSE + &OUTER_SCF`；级别 2 `OT + CG + LINE_SEARCH 2PNT + &OUTER_SCF`；
    级别 3 关闭 OT + `ADDED_MOS` + Fermi-Dirac `SMEAR`（800 K）+ Broyden 混合。
- **产物**：原地改写 `<inp>` 的 `&SCF` 段；改写前把原输入归档为 `<inp>.<时间戳>.bak`（不覆盖旧备份）。
- **常见坑**：日志没有正常收尾（无 `PROGRAM ENDED AT`）又没有 SCF 失败签名时判为"需人工介入"并返回 1，**不会盲目升级**；
  已到级别 3 仍不收敛则提示人工检查几何/磁性/展宽/基组；升级只动 `&SCF`，治不了超时/内存不足。
- **相关测试**：`tests/test_scf_guard.py`。

### recover — 失败分类与自动恢复

- **一句话作用**：失败分类与自动恢复：**只有 SCF 未收敛才改输入**并重投；超时/内存/磁盘只给建议不改输入；
  节点瞬时故障（`NODE_FAIL`）原样重投。
- **执行目录**：失败作业所在目录（需 `*.out` 日志与配套 `*.inp`）。
- **前置条件**：目录里有日志，或显式给 `--state`（可无日志）；有输入文件才能对 SCF 类升级。
- **主要参数与开关**
  - `--attempts N`：允许的恢复次数（默认 1）。
  - `--state STATE`：直接按 Slurm 状态判定（`TIMEOUT`/`DEADLINE`/`OUT_OF_MEMORY`/`OOM`/`NODE_FAIL`/`BOOT_FAIL`/`CANCELLED`/`COMPLETED`…）；状态优先于日志特征。
  - `--no-submit`：照常分类、按需升级输入，只是不重投（打印手动 `sbatch` 命令）；默认升级后直接重投。
  - 位置参数：目录（默认 `.`）。
- **产物**
  - 仅 SCF 类会改输入（原输入时间戳留档 `<inp>.<时间戳>.bak`）。
  - 重投成功打印 Job ID；`--no-submit` 时打印手动命令 `cd <目录> && sbatch cp2k_slurm.sh`。
- **常见坑**：没有日志又没给 `--state` 会报错退出 1；类别 `unknown` 退出码为 1；
  `timeout`/`memory`/`disk` 刻意不自动重投（盲目重投会掩盖真实故障并浪费机时）。
- **相关测试**：`tests/test_recovery.py`。

### spec — 非交互任务规格（脚本/CI 驱动）

- **一句话作用**：按规格文件跑完整工作流，不再逐条提问。
- **执行目录**：任意目录；按规格文件里的 workflow 决定实际工作目录。
- **前置条件**：规格文件（JSON 用标准库即可；`.yaml`/`.yml` 需要环境里有 PyYAML，否则请用 JSON）；
  `options` 会用真实函数签名校验，写错名字立刻报错。
- **主要参数与开关**
  - `spec <规格.json>`：按规格执行。
  - `spec --template <workflow>`：生成骨架（含全部可传参数与 `_prompt_order` 提问顺序说明）。
  - 可驱动的 workflow：`cell`、`geo`、`dos`、`neb`、`neb3`、`aimd_single`、`aimd_grad`、`restart`、
    `convert_pdb`、`convert_pdb_xyz`、`conv`、`conv_neb_energy`、`conv_neb_force`。
  - 规格顶层字段只允许 `workflow` / `options` / `answers` / `_prompt_order` / `description`。
- **产物**：取决于被驱动的工作流本身（同各命令）；spec 只负责喂答案。
- **常见坑**：`answers` 数量不足会立刻抛错并**回显具体那条提问**；顶层出现未知字段直接报错；
  规格里的物理量开关只能通过 `options` 传（如 `{"spin": true}`），命令行开关不参与。
- **相关测试**：`tests/test_spec.py`。

### help — 帮助菜单

- **一句话作用**：打印执行向导（命令 + 在哪个目录执行 + 一行作用），完整细节指向本文件 `docs/commands.md`。
- **执行目录**：任意目录。
- **主要参数与开关**：`help` / `h` / `-h` / `--help`；不带参数运行也会打印菜单（返回码 1）。
- **产物**：无（纯打印）。快照见 [`cli-help.txt`](cli-help.txt)。
- **常见坑**：改命令注册表 `clihelp.COMMANDS` 后必须同步本文件与菜单，否则 `tests/test_clihelp.py` 的防漂移会失败。
- **相关测试**：`tests/test_clihelp.py`、`tests/test_cli.py`。

---

## 全局开关：各自属于哪些命令

| 开关 | 一行作用 | 可附加在这些命令之后 |
|---|---|---|
| `--spin` / `--no-spin` | 强制开启/关闭自旋极化 UKS（省略即交互询问，优先继承母版） | `cell`、`neb`、`aimd_single`、`aimd_grad` |
| `--charge N` | 强制指定净电荷 `CHARGE`（默认继承母版） | 同上 |
| `--mult N` | 强制指定初始自旋多重度 `MULTIPLICITY`（`aimd_grad` 只锁未扣取的基准态） | 同上 |
| `--profile cpu\|gpu` | 用哪个提交脚本配方（默认 `cpu`；内置，无需外源 `.sh` 母版） | `dos`、`neb`、`neb3`、`aimd_single`、`aimd_grad`、`restart`、`slurm` |
| `--no-submit` | **唯一的提交控制开关**：只生成输入文件与提交脚本，回显将执行的 `sbatch` 命令，不真正提交 | `neb`、`aimd_single`、`aimd_grad`、`scf`、`recover`、`spec` |
| `--max-parallel N` | `aimd_grad` 批量提交时每波并行上限（队列友好） | `aimd_grad` |
| `--no-wait` | 提交端点后立即返回（配合 `--skip-endpoints` 事后接力） | `neb` |
| `--skip-endpoints` | 跳过端点建档/提交/等待，直接用既有 IS/FS 收敛轨迹插值 | `neb` |
| `--ci-neb` / `--no-ci-neb` | `neb` 启用/关闭爬坡像 CI-NEB（`&CI_NEB` 段存在即启用） | `neb` |
| `--ci-steps N` | 启用 CI 前先做多少步 IT-NEB（默认 5） | `neb` |
| `--npt-virial X\|Y\|Z\|XY\|XZ\|YZ` | AIMD 只沿指定方向松弛晶胞（`&BAROSTAT/VIRIAL`，手册限 `NPT_F`；工具会自动切换到 `NPT_F` 并提示） | `aimd_single`、`aimd_grad` |
| `--scf-fallback N` | `neb` 端点作业失败时自动分类并恢复（只有 SCF 未收敛才改输入重投；超时/内存只给建议） | `neb` |
| `--level N` | `scf` 强制升级到指定 `&SCF` 级别 | `scf` |
| `--attempts N` | `recover` 允许的自动恢复次数 | `recover` |
| `--state STATE` | `recover` 直接按 Slurm 状态判定（如 `OUT_OF_MEMORY`/`TIMEOUT`/`NODE_FAIL`） | `recover` |
| `--print` / `--input FILE` / `--output FILE` / `--job-name NAME` | 提交脚本生成器的细项控制 | `slurm` |
| `--template <workflow>` | 生成 spec 骨架 | `spec` |
| `--legacy-poscar` | 让 `geo` 覆盖 `POSCAR`（原结构归档为 `POSCAR.orig`）；等价环境变量 `CP2KFLOW_LEGACY_POSCAR=1` | `geo` |
| `--dry-run` / `--submit` | **兼容别名**（不再出现在帮助菜单，见「提交控制（--no-submit）」）：`--dry-run` ≡ `--no-submit`；`--submit` 无副作用（提交已是默认行为） | 同 `--no-submit` |

## 电子数 / 多重度裁决规则（所有工作流共用）

`flows/common.py::compute_charge_multiplicity` 是唯一允许决定 `CHARGE`/`MULTIPLICITY`/`UKS` 的地方：

1. 价电子数全部已知时 `N = Σq - CHARGE`；有元素缺 `q` 则跳过奇偶校验并提示。
2. 关闭 UKS（RKS）时 `N` 必须为偶数，否则抛错并给出 `--spin` / `--charge` 的具体建议。
3. 开启 UKS 时多重度优先由 `Σ(&KIND MAGNETIZATION) + 1` 得到（删原子后自动重算），
   无任何磁矩时才沿用母版；**派生值与 `N` 奇偶冲突时自动 `+1` 微调并在对账单里提示**。
4. 命令行 `--charge` / `--mult` / `--spin` 优先级最高。显式 `--mult` **必须原样落地**：
   与 `N` 奇偶冲突时抛 `ChargeSpinError`（报出请求值、电子数、奇偶与合法邻近值），
   相容时写入该值并打印一行 `[自旋锁定] MULTIPLICITY 由命令行锁定为 N`。

## 环境变量

| 变量 | 作用 |
|---|---|
| `CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` | CP2K data 目录（基组/势文件，默认自动探测） |
| `CP2KFLOW_MULTIWFN` | Multiwfn 可执行名或绝对路径（默认 `Multiwfn`） |
| `CP2KFLOW_WALLTIME` | Slurm 默认墙钟时间（默认 `120:00:00`） |
| `CP2KFLOW_TM_TABLE` | 覆盖过渡金属 `MAG`/`U` 默认值的 JSON 文件 |
| `CP2KFLOW_SLURM_PROFILES` | 覆盖/新增 Slurm profile 的 JSON 文件 |
| `CP2KFLOW_DEBUG=1` | 打印完整异常堆栈 |
| `CP2KFLOW_LEGACY_POSCAR=1` | 等价 `geo --legacy-poscar` |

## 提交行为的统一约定

所有提交都经过 `ui.submit_task()`，提交控制只有一个开关：

- 默认（不加任何开关）→ **提交**：不问、不看终端类型，交互与 CI/管道行为完全一致；
- `--no-submit`（兼容别名 `--dry-run`）→ 永不提交，只打印手动 `sbatch` 命令；
- 程序化调用方还可以传 `submit=False` 明确表示"不提交"（工作流内部短路用）；
- 提交成功打印 Job ID；脚本缺失或没拿到 Job ID 时给出明确提示。

## 相关测试

每个命令对应的测试文件见各自小节末尾；测试怎么跑、每个文件覆盖什么，见 [`testing.md`](testing.md)。
改动前的常规验证：

```bash
python -m pytest -q -p no:cacheprovider
python tests/run_tests.py
python -m compileall -q .
```
