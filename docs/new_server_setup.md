# 新服务器部署 cp2kflow

本文档只使用占位符，不记录具体服务器名、用户名或本机绝对路径。实际运行时由
`setup` 从 `$HOME`、`PATH`、`ldd`、`sinfo` 和 Slurm 自动探测。

## 1. 创建 Python 环境

```bash
conda create -n cp2kflow -c conda-forge python=3.11 numpy scipy ase -y
conda activate cp2kflow
```

也可以：

```bash
conda env create -f environment.yml
conda activate cp2kflow
```

`cp2kflow` 不需要安装，直接运行：

```bash
python /path/to/cp2kflow/cp2kflow.py help
```

## 2. 自动登记服务器环境

```bash
python /path/to/cp2kflow/cp2kflow.py setup
python /path/to/cp2kflow/cp2kflow.py setup gpu
```

`setup` 会自动：

- 在 `$HOME` 常见目录、`PATH` 和已配置的 `CP2KFLOW_CP2K_BIN` 中查找
  `cp2k.psmp`；
- 从 CP2K 可执行文件旁的 `data/` 查找 `BASIS_MOLOPT`；
- 查找 `mpirun`；
- 查询 Slurm 分区、账户和节点内存；
- 查找 Multiwfn 并创建 `$HOME/bin/Multiwfn` 入口；
- 写入 `~/.cp2kflow/env.sh`（CPU）或 `env_gpu.sh`（GPU）。

如果同一台机器有多个 CP2K 构建，`setup` 会列出编号供选择；不需要手工输入
用户名、主目录或服务器名。

## 3. 覆盖自动探测结果

只有在自动探测不符合实际环境时，才需要显式覆盖：

```bash
export CP2KFLOW_CP2K_BIN="$HOME/path/to/cp2k.psmp"
export CP2KFLOW_CP2K_DATA="$HOME/path/to/cp2k/data"
export CP2KFLOW_MPI_LAUNCHER="$(command -v mpirun)"
python /path/to/cp2kflow/cp2kflow.py setup
```

其他可选键：

```bash
export CP2KFLOW_PARTITION="<partition>"
export CP2KFLOW_ACCOUNT="<account-or-empty>"
export CP2KFLOW_NTASKS_PER_NODE="<ntasks>"
export CP2KFLOW_CPUS_PER_TASK="<cpus>"
export CP2KFLOW_MEMORY="<memory>"
export CP2KFLOW_TIME="<walltime>"
```

这些值只会写入当前用户的 `~/.cp2kflow/`，不会被硬编码进源码。

## 4. CPU/GPU 两套配置

```bash
python /path/to/cp2kflow/cp2kflow.py setup
python /path/to/cp2kflow/cp2kflow.py slurm
```

GPU：

```bash
python /path/to/cp2kflow/cp2kflow.py setup gpu
python /path/to/cp2kflow/cp2kflow.py slurm gpu
```

`setup gpu` 会优先查找 `build-gpu/bin/cp2k.psmp`，并根据二进制实际链接的
`libnvrtc` 自动选择 CUDA 库目录。

### toolchain setup

默认**不会**自动 source CP2K toolchain setup，避免覆盖系统 MPI 的 PMIx
环境。确实需要时再显式指定：

```bash
export CP2KFLOW_CP2K_SETUP="$HOME/path/to/setup"
python /path/to/cp2kflow/cp2kflow.py setup gpu
```

## 5. 生成 Slurm 脚本

在任务目录：

```bash
cd /path/to/task
python /path/to/cp2kflow/cp2kflow.py slurm
```

GPU：

```bash
python /path/to/cp2kflow/cp2kflow.py slurm gpu
```

生成后检查：

```bash
grep -n 'CP2K_BIN\|CP2K_DATA_DIR\|mpirun\|srun\|#SBATCH' cp2k_slurm.sh
```

应使用实际检测到的 CP2K、数据目录、MPI 启动器和队列参数。`mpirun` 使用
`-np`，`srun` 使用 `-n`。

提交：

```bash
sbatch cp2k_slurm.sh
squeue -u "$USER"
```

## 6. Multiwfn

`cell` / `geo` / `dos` / NEB 通过 `bash -ic Multiwfn` 调 Multiwfn。若
`setup` 找到 `Multiwfn_noGUI`，会创建：

```text
$HOME/bin/Multiwfn -> .../Multiwfn_noGUI
```

`Multiwfnpath` 会写入 `~/.cp2kflow/env.sh`；不需要把用户名或具体安装路径写进
源码。

## 7. 常见检查

```bash
source ~/.cp2kflow/env.sh
ldd "$CP2KFLOW_CP2K_BIN" | grep -E 'not found|gomp'
```

GPU：

```bash
source ~/.cp2kflow/env_gpu.sh
ldd "$CP2KFLOW_CP2K_BIN" | grep -E 'gomp|nvrtc|cudart'
```

注意：

- 任务目录路径尽量不要带 `@`（CP2K 输入预处理可能丢弃含 `@` 的路径）；
- `newbasis` / `newpotentials` 使用相对路径，应在任务目录运行；
- 若 CP2K 在大量 MPI 进程下出现 `calculate_rho_core`，降低
  `CP2KFLOW_NTASKS_PER_NODE`；
- 若出现 `libgomp`/`libnvomp` 混用，优先使用系统 GCC `libgomp`，不要用
  HPC SDK 的 `libnvomp` 替代。
