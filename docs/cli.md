# 命令总览

入口：`python cp2kflow.py <命令> [参数]`（`pip install -e .` 之后也可直接 `cp2kflow <命令>`）。

> **细节一律看 [`commands.md`](commands.md)**：每条命令的执行目录、前置条件、参数与开关、产物、
> 常见坑与相关测试都在那里。本文件只留一张速览表，避免两处各写一份长描述后互相矛盾。
> 帮助菜单的原始快照见 [`cli-help.txt`](cli-help.txt)，或运行 `python cp2kflow.py help`。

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

## 全局开关

每个开关分别能附加在哪些命令之后（完整描述与适用命令见
[`commands.md` 的「全局开关」一节](commands.md#全局开关各自属于哪些命令)）：

| 开关 | 一行作用 |
|---|---|
| `--spin` / `--no-spin` | 强制开/关 UKS（省略则交互询问，优先继承母版） |
| `--charge N` / `--mult N` | 强制指定净电荷 / 自旋多重度 |
| `--profile cpu\|gpu` | 用哪个提交脚本配方（默认 cpu，内置） |
| `--no-submit` | **唯一的提交控制开关**：只生成输入与脚本，回显 `sbatch`，不提交（默认提交） |
| `--max-parallel N` | `aimd_grad` 批量提交时每波并行上限 |
| `--no-wait` / `--skip-endpoints` | `neb` 分段接力 |
| `--ci-neb` / `--no-ci-neb` / `--ci-steps N` | `neb` 爬坡像 CI-NEB |
| `--npt-virial X\|Y\|Z\|XY\|XZ\|YZ` | AIMD 定向晶胞松弛（`&BAROSTAT/VIRIAL`，自动切 `NPT_F`） |
| `--scf-fallback N` | `neb` 端点失败自动分类恢复 |
| `--level N` / `--attempts N` / `--state STATE` | `scf` 升级级别 / `recover` 恢复次数与 Slurm 状态判定 |

## 提交行为的统一约定

所有提交都经过 `ui.submit_task()`，提交控制只有一个开关：

- **默认执行到底并提交作业**（`python cp2kflow.py <命令> [目录]`），不问、不看终端类型；
- `--no-submit` → 永不提交，只打印手动 `sbatch` 命令；
- `--dry-run` ≡ `--no-submit`、`--submit` 无副作用，两者都是**兼容别名**（不再出现在帮助菜单）。
- 完整说明见 [`commands.md` 的「提交控制（--no-submit）」一节](commands.md#提交控制--no-submit)。

> `restart` 的位置参数规则、`aimd` 系列的母版继承规则（`&VELOCITY`、`&CONSTRAINT`）等细节点，
> 见 [`commands.md`](commands.md) 对应小节——那里是唯一权威版本，本文件不再复述。
