# 命令总览

入口：`python cp2kflow.py <命令> [参数]`（`pip install -e .` 之后也可直接 `cp2kflow <命令>`）。
完整菜单见 [`cli-help.txt`](cli-help.txt)，或运行 `python cp2kflow.py help`。

## 结构优化（`flows/opt/`）

| 命令 | 作用 |
|---|---|
| `cell` | 全胞变胞晶格优化初始化：自适应 UKS 自旋、过渡金属 Hubbard U 绑定、`MULTIPLICITY` 锁定、解析应力 |
| `geo` | 固定单胞高精度优化：把母版的高级电子步/SCF/网格参数 1:1 缝进 `GEO_OPT`；松弛结构写入 `POSCAR.relaxed` |

## 电子结构（`flows/esc.py`）

| 命令 | 作用 |
|---|---|
| `dos [--profile cpu\|gpu]` | 超胞纯 Gamma 点 GW-DOS 建档：Multiwfn 出几何、UZH 基组缝合、**GW/PDOS 参数面板** |

## 能带寻径（`flows/neb/`）

| 命令 | 作用 |
|---|---|
| `neb [文件夹]` | 一体化流水线：端点建模优化 → 自动递交 → 守护监控 → 收敛后插值并提交 NEB |
| `neb3 [帧数]` | 能带接力重启：按指定帧提取全部镜像，重建 `&BAND` 控制流续跑 |

## 分子动力学（`flows/aimd/`）

| 命令 | 作用 |
|---|---|
| `aimd_single [文件夹]` | 单点缺陷动力学造样（定点/随机空位剔除、ASPC 外推、CSVR 控温、自动递交） |
| `aimd_grad [文件夹]` | 梯度累计扣取批量 AIMD（奇偶模式、阶梯裁剪、随机种子、eV 门禁、`--submit/--max-parallel` 分波提交） |

> AIMD 需要先有 `geo_opt.inp` 与优化后的结构；母版里的 `&CONSTRAINT`（冻结原子）会被保留，
> 显式 `&SUBSYS/&VELOCITY` 默认丢弃（改按 `&MD TEMPERATURE` 重新生成初速度，可用 `&GLOBAL/SEED` 复现）。

## 断点与转换

| 命令 | 作用 |
|---|---|
| `restart` | 原地接力：分组挑断点（多 PROJECT 时让你选）→ 归档旧主日志 → 生成 `cp2k_restart.sh` |
| `restart pos/frc/cell/ener/out/md` | 轨迹与日志的重叠清洗/缝合（续跑产生的重复帧） |
| `convert pdb` / `convert pdb_xyz` | PDB 轨迹逆向提取 `CONTCAR` / 级联分解为 CELL + XYZ |

## 监控（`flows/conv.py`）

| 命令 | 作用 |
|---|---|
| `conv` | 弛豫收敛大表（受力/位移格栅 + CELL_OPT 内压收敛列） |
| `conv neb_energy [步数]` | 能带能量监控：**ASE 平滑拟合势垒 / ΔE / TS 定位** + 拓扑审计，导出 `neb_energy.json` |
| `conv neb_force` | 能带受力门禁监控 |
| `conv neb_traj [帧数]` | 迁移路径时空叠加，导出平衡态 `POSCAR` |

## 工具（`core/`）

| 命令 | 作用 |
|---|---|
| `slurm [目录] [--profile cpu\|gpu] [--print]` | 用内置 profile 生成/更新提交脚本，不再依赖外源 `.sh` 母版 |
| `scf [目录] [--level N] [--dry-run] [--submit]` | 读日志诊断 SCF 不收敛 → 按阶梯升级 `&SCF`（原输入时间戳留档）→ 打印/执行重投 |
| `recover [目录] [--attempts N] [--state STATE] [--submit]` | **失败分类与自动恢复**：只有 SCF 未收敛才改输入并重投；超时/内存/磁盘只给建议不改输入；`NODE_FAIL` 等瞬时故障原样重投。`--state` 可直接按 Slurm 状态判定 |
| `spec <规格.json>` | 非交互跑完整工作流（参数用真实函数签名校验，回答不足时指出具体提问） |
| `spec --template <workflow>` | 生成规格骨架（含全部可传参数与提问顺序） |
| `help` / `-h` | 帮助菜单 |

## 全局开关

| 开关 | 作用 |
|---|---|
| `--spin` / `--no-spin` | 强制开/关 UKS（省略则交互询问，优先继承母版） |
| `--charge N` / `--mult N` | 强制指定净电荷 / 自旋多重度 |
| `--profile cpu\|gpu` | 用哪个提交脚本配方（默认 cpu，内置） |
| `--dry-run` | 只生成输入与脚本，回显将执行的 `sbatch`，不提交 |
| `--no-wait` / `--skip-endpoints` | `neb` 的分段接力 |
| `--submit` / `--max-parallel N` | `aimd_grad` 批量提交与分波上限 |
| `--ci-neb` / `--no-ci-neb` / `--ci-steps N` | `neb` 爬坡像 CI-NEB |
| `--npt-virial X\|Y\|Z\|XY\|XZ\|YZ` | AIMD 只沿指定方向松弛晶胞（`&BAROSTAT/VIRIAL`，手册限 NPT_F，工具自动切换并提示） |

## 提交行为的统一约定

所有提交都经过 `ui.submit_task()`：

- `--dry-run` → 永不提交；
- **非交互终端（CI/管道）默认不提交**，只打印手动 `sbatch` 命令，避免脚本挂住或误提交；
- 交互时逐条确认，提交成功打印 Job ID。
