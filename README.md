# cp2kflow

cp2kflow 是面向 CP2K 第一性原理计算的本地工作流工具，覆盖：

- 固定单胞/变胞结构优化（`geo`、`cell`）
- AIMD 造样、批量扣原子、续算、合并（`aimd_*`）
- NEB 端点、插值、接力（`neb_*`）
- 轨迹/日志清洗、格式转换、收敛监控
- CPU/GPU 环境配置与 Slurm 脚本生成
- 当前目录文件打包（`pack`）

> 科学计算注意事项（扩胞、DFT+U 警告、Gamma 点策略）见
> [docs/cp2k_notes.md](docs/cp2k_notes.md)。
> 各命令的输入/产物/参数速查见 [docs/commands.md](docs/commands.md)。

---

## 安装

推荐 Python 3.11 和 conda 环境：

```bash
conda env create -f environment.yml
conda activate cp2kflow
```

或者直接使用已有环境：

```bash
python -m pip install numpy scipy ase
```

本项目按源码目录运行，不需要 `pip install`：

```bash
python cp2kflow.py -h
```

运行测试：

```bash
python -m pip install pytest
python -m pytest
```

---

## 快速开始

### 1. 配置服务器

CPU 配置：

```bash
python cp2kflow.py setup
```

GPU 配置：

```bash
python cp2kflow.py setup gpu
```

`setup` 会生成：

```text
~/.cp2kflow/env.sh
~/.cp2kflow/env_gpu.sh
```

其中包含 CP2K 可执行文件、数据目录、MPI 启动器、Slurm 默认值，以及 GPU
所需的 CUDA/nvrtc 库路径。生成的 Slurm 脚本会自动 source 对应文件。

### 2. 生成并提交结构优化

```bash
# 在当前目录已有 POSCAR 时
python cp2kflow.py cell

# 从包含 CONTCAR 的 VASP 目录创建工作目录
python cp2kflow.py cell cp2k
```

第二个命令会：

1. 创建 `cp2k/`；
2. 优先把当前目录的 `CONTCAR` 复制为 `cp2k/POSCAR`；
3. 进入 `cp2k/` 执行 `cell`；
4. 生成 `cp2k/cell_opt.inp`。

生成 Slurm 脚本：

```bash
python cp2kflow.py slurm
# GPU 版
python cp2kflow.py slurm gpu
```

### 3. AIMD

```bash
# 在完成结构优化的目录执行
python cp2kflow.py aimd_single
```

`aimd_single` 支持：

```text
[1] CONTCAR
[2] POSCAR
[3] 轨迹末帧
```

默认创建 `aimd_<温度>/` 目录。已有目录默认拒绝覆盖，显式加参数：

```bash
python cp2kflow.py aimd_single aimd_900 --force --no-submit
```

`--force` 允许覆盖已有目录，`--no-submit` 只生成输入而不自动 `sbatch`。

续算：

```bash
python cp2kflow.py aimd_restart aimd_900
```

续算会读取任务目录中的 `manifest.json`（若存在）来确认总步数，新建
`aimd_900_restart/`，只补跑剩余步数并更新 manifest。

### 4. 打包

```bash
python cp2kflow.py pack
```

按编号选择文件：

```text
1 3 5
1,3,5
1-3
```

直接回车选择全部。压缩包写入当前目录的 `pack/`：

```text
pack/pack_YYYYmmdd_HHMMSS.tar.gz
```

---

## 命令总览

| 命令 | 作用 |
|---|---|
| `setup [gpu]` | 写入 CPU/GPU 环境配置 |
| `cell [文件夹]` | 生成 `cell_opt.inp`；给文件夹时创建目录并复制结构 |
| `geo` | 生成固定单胞 `geo_opt.inp` |
| `slurm [gpu]` | 生成 `cp2k_slurm.sh` |
| `pack` | 选择当前目录文件并打包到 `pack/` |
| `aimd_single [目录] [--force] [--no-submit]` | 生成 AIMD 输入，可选自动提交 |
| `aimd_grad_opt [目录]` | 批量扣原子并生成 `cell_opt` 任务 |
| `aimd_grad_aimd [目录]` | 检查 `cell_opt` 收敛后生成 AIMD |
| `aimd_restart [目录]` | 从 restart 断点续算剩余步数 |
| `aimd_merge [主目录] [续算目录] [输出目录]` | 合并主算和续算轨迹/输出 |
| `aimd_grad` | 旧版批量 AIMD，保留兼容但建议使用两阶段命令 |
| `neb_endpoint` / `neb_interpolation` / `neb_relay` | NEB 工作流 |
| `restart ...` / `convert ...` / `conv ...` | 轨迹清洗、格式转换、收敛监控 |
| `dos` | evGW0 DOS 初始化 |

完整说明见 `python cp2kflow.py -h`。

---

## 目录结构

```text
cp2kflow.py              CLI 入口（路由、参数、profile 选择）
config.py                配置目录/profile 文件约定
setup_env.py             CPU/GPU 环境自动检测与 env 文件生成
manifest.py              任务元数据 manifest
common.py                ASE/轨迹/单位/文件辅助
basis_sets.py            GTH/UZH 基组与赝势拼接
opt/                     cell/geo 结构优化
aimd/                    AIMD、批量扣原子、续算、合并
neb/                     NEB 工作流
slurm/                   Slurm 节点查询和脚本生成
packer/                  打包源码包
restart.py               轨迹/日志清洗
convert.py               PDB → CONTCAR/CELL+XYZ
conv.py                  收敛监控
esc.py                   evGW0 DOS
docs/                    架构、HPC 配置和科学注意事项
tests/                   单元测试
```

---

## 环境与 profile 约定

- CPU 使用 `~/.cp2kflow/env.sh`；
- GPU 使用 `~/.cp2kflow/env_gpu.sh`；
- `python cp2kflow.py slurm gpu` 会读取 GPU profile；
- `setup` 默认**不自动 source CP2K toolchain setup**，避免覆盖系统 MPI 的
  PMIx 环境。确实需要时，显式设置 `CP2KFLOW_CP2K_SETUP`；
- GPU 配置中系统 `libgomp` 会排在 HPC SDK 的 `libnvomp` 前面。

详细说明见 [docs/hpc_setup.md](docs/hpc_setup.md)。

---

## 开发与测试

架构说明见 [docs/architecture.md](docs/architecture.md)。

当前测试覆盖：

- 输入改写（`&CELL`/轨迹输出）；
- AIMD 续算总步数；
- manifest 读写；
- Slurm 渲染（`mpirun`/`srun`、GPU GRES）；
- 打包与编号选择；
- 轨迹按最新文件选择；
- CUDA 库目录解析；
- 多重度保持；
- CLI 参数解析。

运行：

```bash
python -m pytest
```
