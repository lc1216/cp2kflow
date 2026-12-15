# CP2KFLOW 命令参考

统一入口：

```bash
python cp2kflow.py <指令> [参数]
```

本文件说明每个指令的**执行位置、输入、产出和常用参数**。交互细节仍以
终端提示和 `python cp2kflow.py -h` 为准。

## 全局约定

- `<目录名>` 省略时，使用该模块的默认目录；
- `help / -h / --help`：显示速查；
- `version / --version`：打印版本号；
- `--no-submit`：当前 `aimd_single` 支持，只生成输入，不执行 `sbatch`；
- `--force`：当前 `aimd_single` 支持，允许覆盖已有 `aimd_<温度>` 目录。

---

## SETUP：环境配置

```bash
python cp2kflow.py setup
python cp2kflow.py setup gpu
```

| 参数 | 说明 |
|---|---|
| 无 | 写 `~/.cp2kflow/env.sh`（CPU profile） |
| `gpu` | 写 `~/.cp2kflow/env_gpu.sh`（GPU profile） |

`setup` 会探测 CP2K 可执行文件、数据目录、MPI 启动器、分区/账户、
GPU 资源，并调用 Multiwfn 入口。

注意：

- 默认不自动 source CP2K toolchain setup；
- GPU profile 会把系统 `libgomp` 放在 HPC SDK 的 `libnvomp` 之前；
- 如果确实需要 toolchain setup，显式设置 `CP2KFLOW_CP2K_SETUP` 后重新运行。

---

## OPT：结构优化和 Slurm

### `cell [目录名]`

```bash
python cp2kflow.py cell
python cp2kflow.py cell cp2k
```

- 输入：当前目录 `POSCAR`，或当前目录 `CONTCAR`；
- 产物：目标目录中的 `POSCAR`、`cell_opt.inp`；
- 给目录名时创建目录，优先把 `CONTCAR` 复制为 `POSCAR`，再进入目标目录执行；
- 电子步协议、基组、UKS、多重度和色散在校验后由 Multiwfn/模板生成。

### `geo`

- 输入：当前目录 `cell_opt.inp`；
- 产物：`geo_opt.inp`；
- 用于固定晶胞的几何弛豫。

### `slurm [gpu]`

```bash
python cp2kflow.py slurm
python cp2kflow.py slurm gpu
```

- 输入：当前目录的 `.inp`（自动探测 `cell_opt.inp` 等）；
- 产物：`cp2k_slurm.sh`；
- `gpu` 会读取 `~/.cp2kflow/env_gpu.sh`；
- `MPI_LAUNCHER` 为 `mpirun` 时使用 `-np`，为 `srun` 时使用 `-n`。

---

## AIMD / MD

### `aimd_single [目录名]`

```bash
python cp2kflow.py aimd_single
python cp2kflow.py aimd_single aimd_900 --force --no-submit
```

- 输入：`geo_opt.inp` 或 `cell_opt.inp`，以及 `CONTCAR`/`POSCAR`/轨迹；
- 结构来源交互选择；
- 产物：`aimd_<温度>/aimd.inp`、`manifest.json`、复制/改写的 `cp2k_slurm.sh`；
- 默认温度对应目录名 `aimd_300` 等；
- 已存在目录默认拒绝覆盖；`--force` 才覆盖；
- `--no-submit` 只生成，不自动提交。

### `aimd_grad_opt [目录名]`

- 输入：当前目录 `cell_opt.inp`、`CONTCAR`/`POSCAR`/轨迹；
- 产物：`gradient_opt/grad_*/cell_opt.inp`、`POSCAR`、`manifest.json`；
- 用于批量扣原子后的全胞弛豫。

### `aimd_grad_aimd [目录名]`

- 输入：`gradient_opt/grad_*/cell_opt.out`、结构轨迹；
- 只在 `cell_opt` 标记完成后生成 AIMD；
- 兼容 `.xyz` 和旧目录的 `.pdb` 回退；
- 产物：各 `grad_*/aimd.inp`、`manifest.json`。

### `aimd_restart [目录名]`

- 输入：`aimd-1.restart`、`manifest.json`、`aimd.inp`、`.ener/.out`；
- 产物：`<目录>_restart/`，其中 `aimd-1.restart` 的 `STEPS` 已改为剩余步数；
- 总步数优先取 manifest，其次 `aimd.inp`，再其次 `checkpoint + restart STEPS`；
- 自动复制 `newbasis`、`newpotentials`、`cp2k_slurm.sh`。

### `aimd_merge [主目录] [续算目录] [输出目录]`

- 输入：主算与续算目录的 `ener/cell/xyz/out`；
- 产物：合并目录及 `<merged>.tar.gz`；
- 源目录只读；重复执行会更新合并结果。

### `aimd_grad [目录名]`

已弃用。保留兼容，但推荐：

```bash
python cp2kflow.py aimd_grad_opt
python cp2kflow.py aimd_grad_aimd
```

---

## NEB

| 指令 | 用途 |
|---|---|
| `neb_endpoint [目录]` | 生成 IS/FS 端点并提交 `geo_opt` |
| `neb_interpolation [目录]` | 等待端点收敛，生成插值路径并提交 NEB |
| `neb_relay [帧数]` | 提取指定帧重建路径续跑；别名 `neb_continue` |
| `neb [目录]` | 一键执行 endpoint + interpolation |

---

## CONV：收敛监控

| 指令 | 用途 |
|---|---|
| `conv` | 当前目录基础弛豫收敛大表 |
| `conv neb_energy [n]` | NEB 能量监控，默认 15 步 |
| `conv neb_force` | NEB 受力监控 |
| `conv neb_traj [帧数]` | NEB 迁移路径叠加图 |

---

## RESTART：轨迹和日志清洗

| 指令 | 用途 |
|---|---|
| `restart` | 原地接力续跑控制 |
| `restart pos` | 清洗位置轨迹重复帧 |
| `restart frc` | 清洗受力轨迹重复帧 |
| `restart cell` | 清洗晶胞轨迹重复帧 |
| `restart ener` | 清洗能量轨迹重复帧 |
| `restart out` | 拼接主日志与 `.bak` |
| `restart md` | 一键清洗 pos/frc/cell/ener/out |

---

## CONVERT：格式转换

| 指令 | 用途 |
|---|---|
| `convert pdb` | 从 `*pos*.pdb` 最后一帧导出 `CONTCAR` |
| `convert pdb_xyz` | 从 PDB 轨迹提取 CELL 和 XYZ |

---

## ESC：电子结构

### `dos`

- 当前目录执行；
- 用于纯 Gamma 点的高级 evGW0 DOS 初始化；
- 依赖 Multiwfn 和 UZH 基组配置。

---

## TOOL：打包

### `pack`

```bash
python cp2kflow.py pack
```

- 列出当前目录普通文件；
- 按编号选择一个或多个，支持 `1 3 5`、`1,3,5`、`1-3`；
- 直接回车选择全部；
- 产物：`pack/pack_YYYYmmdd_HHMMSS.tar.gz`；
- 打包时显示进度条。

---

## 帮助

```bash
python cp2kflow.py help
python cp2kflow.py -h
python cp2kflow.py --version
```
