# 命令总览

入口：`python cp2kflow.py <命令> [目录] [--no-submit]`（`pip install -e .` 之后也可直接 `cp2kflow <命令>`）。

> **命令行只剩一个开关**：`--no-submit`（提交控制）。其余控制——提交脚本配方 `profile`、
> 每波并行上限、CI-NEB、NPT 定向 VIRIAL、恢复次数、升级级别、Slurm 状态、自旋/电荷/多重度、
> `slurm` 的输入输出与作业名、CP2K data 目录 / Multiwfn / 自定义 MAG-U 表 / 自定义 profile /
> 自定义 CP2K 可执行文件路径……——
> **全部改为在执行过程中提问**（每项都打印可接受取值，回车 = 默认值，因此一路回车等于旧版
> 不加开关、不设环境变量的默认行为）。"按需才问"的那几项（data 目录只在自动探测失败时、
> Multiwfn 只在不在 PATH 上时、三个自定义项先问 `y/N` 默认 N）见
> [`commands.md` 的「运行时选项（已取消环境变量）」](commands.md#运行时选项已取消环境变量)。
> 旧脚本里的这些开关**已取消**：出现即大声报错退出 1，绝不会被当成目录名静默吞掉。
>
> **用户可见的 8 个环境变量也已取消**（`CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` /
> `CP2KFLOW_MULTIWFN` / `CP2KFLOW_WALLTIME` / `CP2KFLOW_TM_TABLE` /
> `CP2KFLOW_SLURM_PROFILES` / `CP2KFLOW_DEBUG` / `CP2KFLOW_LEGACY_POSCAR` /
> `CP2KFLOW_CP2K_BIN`）：设了只会被
> 逐条点名警告并忽略。脚本 / CI 请走 `spec` 的 `options`（唯一的非交互通道，运行时选项
> 写同名键，如 `options.data_dir` / `options.cp2k_bin`；程序化调用可用
> `core.config.set_runtime_option`）。
> 完整对照表见 [`commands.md` 的「开关已取消」与「控制 ↔ 提问 ↔ spec options 对照」](commands.md#开关已取消改成执行过程中提问迁移必读)。

> **细节一律看 [`commands.md`](commands.md)**：每条命令的执行目录、前置条件、会问什么、产物、
> 常见坑与相关测试都在那里。本文件只留一张速览表，避免两处各写一份长描述后互相矛盾。
> 帮助菜单的原始快照见 [`cli-help.txt`](cli-help.txt)，或运行 `python cp2kflow.py help`。
>
> **`slurm` 的资源设置可持久化**：工具会自动读取用户级 `<配置目录>/cp2kflow/profiles.json`
> 与目录级 `<目标目录>/cp2kflow.profiles.json`，按字段覆盖内置默认（`-p debug` / `--mem=440G` …），
> 不必每次生成后再手改 `cp2k_slurm.sh`。见
> [`commands.md` 的「本地 profile 文件（自动读取）」](commands.md#本地-profile-文件自动读取)。

## 命令速览

| 命令 | 执行目录 | 一句话作用 |
|---|---|---|
| `cell` | 结构优化工作目录（需 `POSCAR`） | 全胞变胞晶格优化初始化 |
| `geo` | 同 `cell`（母版优先 `cell_opt.inp`） | 固定单胞高精度优化校准（松弛写 `POSCAR.relaxed`） |
| `dos` | 已优化超胞目录（产物落 `dos/`） | 纯 Gamma 点 GW-DOS 建档 |
| `neb` | 任意目录（产物落 `neb/`） | 一体化 NEB 流水线 |
| `neb3` | 能带工作目录（产物落 `path_step_<帧>`） | 能带接力重启 |
| `aimd_single` | 结构优化工作目录（产物落 `md/`） | 单点缺陷动力学造样 |
| `aimd_grad` | 结构优化工作目录（产物落 `gradient_md/`） | 梯度累计扣取批量 AIMD |
| `restart` | 断点所在目录（默认当前目录） | 断点接力 + 轨迹/日志重叠清洗缝合 |
| `convert` | 含 `*pos*.pdb` 轨迹的目录 | PDB 轨迹逆向提取（`CONTCAR` / CELL+XYZ） |
| `conv` | 含 `*.out` 或 `*-BAND*.out` 的目录 | 收敛与能带监控（`neb_energy` / `neb_force` / `neb_traj`） |
| `slurm` | 目标目录（默认当前目录） | 生成/更新 `cp2k_slurm.sh`（内置 cpu/gpu profile） |
| `scf` | 失败作业所在目录 | SCF 诊断与 `&SCF` 阶梯升级重投 |
| `recover` | 失败作业所在目录 | 失败分类与自动恢复 |
| `spec` | 任意目录（按规格里的 workflow） | 非交互任务规格（脚本/CI 驱动） |
| `help` | 任意目录 | 帮助菜单 |

> **新增命令 = 改一处**：命令的全部事实（名字/别名、菜单那一行、调用的模块、会问什么、
> spec 的 workflow 与提问顺序）声明在 `core/registry.py` 的注册表里，路由 / 帮助菜单 /
> `spec` 都由它派生，加一条命令只需"注册表一行 + 一个新模块"。本表与
> [`commands.md`](commands.md) 是文档，需要跟着补一行/一节（防漂移测试守着
> `commands.md`；详见 [`commands.md#命令注册表新增命令只改一处`](commands.md#命令注册表新增命令只改一处)）。

## 开关

| 开关 | 一行作用 |
|---|---|
| `--no-submit` | **命令行唯一保留的开关**：只生成输入与脚本，回显 `sbatch`，不提交（默认提交） |

`help` / `h` / `-h` / `--help` 是命令别名；`spec --template [workflow]` 的 `--template`
只是区分"规格文件路径"与"生成骨架"的标记（不给 workflow 时提问）。

**已取消的开关**（出现即报错退出 1，替代方式见
[`commands.md`](commands.md#已取消的开关--替代提问)）：
`--profile`、`--max-parallel`、`--ci-neb` / `--no-ci-neb` / `--ci-steps`、`--npt-virial`、
`--scf-fallback`、`--spin` / `--no-spin` / `--charge` / `--mult`、`--no-wait` / `--skip-endpoints`、
`--level`、`--attempts`、`--state`、`--print` / `--input` / `--output` / `--job-name`、
`--legacy-poscar`、`--poll`、`--dry-run` / `--submit`。

## 提交行为的统一约定

所有提交都经过 `ui.submit_task()`，提交控制只有一个开关：

- **默认执行到底并提交作业**（`python cp2kflow.py <命令> [目录]`），不问、不看终端类型；
- `--no-submit` → 永不提交，只打印手动 `sbatch` 命令；
- 完整说明见 [`commands.md` 的「提交控制（--no-submit）」一节](commands.md#提交控制--no-submit)。

> `restart` 的位置参数规则、`aimd` 系列的母版继承规则（`&VELOCITY`、`&CONSTRAINT`）等细节点，
> 见 [`commands.md`](commands.md) 对应小节——那里是唯一权威版本，本文件不再复述。
