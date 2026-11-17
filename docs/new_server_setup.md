# 新服务器部署 cp2kflow

以 `bms-10974418`、CP2K 2026.1、Multiwfn 2026.10.1 为例。

## 0. 一条命令自动配置

在服务器上（先激活 cp2kflow 环境）执行：

```bash
python /path/to/cp2kflow/cp2kflow.py setup
```

它会自动：

- 搜索 `cp2k.psmp`（`dft_software/cp2k-*/build/bin`、`conda3/cp2k-*/exe/local`、`PATH`）；
- 找相邻的 `data` 目录；
- 根据 `ldd` 决定是否需要 toolchain `setup`；
- 找 `mpirun`、`sinfo` 分区、CPU 数、内存；
- 找 Multiwfn 并创建 `~/bin/Multiwfn` 入口；
- 生成 `~/.cp2kflow/env.sh`，但**不修改 `~/.bashrc`**；
- 该文件由 cp2kflow 自动读取，生成的 `cp2k_slurm.sh` 也会在作业开头 `source` 它。

之后直接：

```bash
python /path/to/cp2kflow/cp2kflow.py slurm
```

不需要在 shell 里手动 `source`，也不会写进登录脚本。

`cp2k_slurm.sh` 中会自动包含：

```bash
if [ -f "/home/zyn/.cp2kflow/env.sh" ]; then
    source "/home/zyn/.cp2kflow/env.sh"
fi
```

旧服务器、新服务器分别运行一次即可，不会改坏另一台机器的配置。

---

## 1. 创建 conda 环境

```bash
conda create -n cp2kflow -c conda-forge python=3.11 numpy scipy ase -y
conda activate cp2kflow

python - <<'PY'
import numpy, scipy, ase
print("numpy", numpy.__version__)
print("scipy", scipy.__version__)
print("ase", ase.__version__)
PY
```

也可以：

```bash
conda env create -f environment.yml
```

`cp2kflow` 本身不需要安装，直接运行：

```bash
python /path/to/cp2kflow/cp2kflow.py help
```

## 2. 让 `bash -ic Multiwfn` 可用

`cell` / `geo` / `dos` / NEB 通过 `bash -ic Multiwfn` 调 Multiwfn。
Multiwfn 的二进制叫 `Multiwfn_noGUI`，需要建一个名为 `Multiwfn` 的入口。

```bash
mkdir -p ~/bin
ln -sf /home/zyn/dft_software/Multiwfn_2026.10.1_bin_Linux_noGUI/Multiwfn_noGUI ~/bin/Multiwfn

grep -q 'HOME/bin' ~/.bashrc || echo 'export PATH=$HOME/bin:$PATH' >> ~/.bashrc
grep -q 'OMP_STACKSIZE' ~/.bashrc || echo 'export OMP_STACKSIZE=512M' >> ~/.bashrc
grep -q 'Multiwfnpath' ~/.bashrc || echo 'export Multiwfnpath=/home/zyn/dft_software/Multiwfn_2026.10.1_bin_Linux_noGUI' >> ~/.bashrc

source ~/.bashrc
```

验证：

```bash
bash -ic 'which Multiwfn; echo OMP_STACKSIZE=$OMP_STACKSIZE; echo Multiwfnpath=$Multiwfnpath'
```

`Multiwfnpath` 用来让 Multiwfn 找到 `settings.ini`；不设置会出现
`settings.ini was found neither...` 警告。

## 3. CP2K 运行环境

CP2K 2026.1 的路径：

```text
BIN  : /home/zyn/dft_software/cp2k-2026.1/build/bin/cp2k.psmp
DATA : /home/zyn/dft_software/cp2k-2026.1/data
MPIRUN: /home/zyn/anaconda3/bin/mpirun
```

如果 CP2K 依赖 base conda 的库，做一个环境脚本：

```bash
cat > /home/zyn/dft_software/cp2k_env.sh <<'EOF'
#!/bin/bash
source /home/zyn/anaconda3/etc/profile.d/conda.sh
conda activate base
EOF
chmod +x /home/zyn/dft_software/cp2k_env.sh
```

如果 `ldd build/bin/cp2k.psmp` 没有 `not found`，也可以不用这个脚本，把
`CP2KFLOW_CP2K_SETUP` 设为空。

## 4. 设置 cp2kflow 的服务器参数

追加到 `~/.bashrc`（或在当前 shell 里 export）：

```bash
export CP2KFLOW_CP2K_BIN=/home/zyn/dft_software/cp2k-2026.1/build/bin/cp2k.psmp
export CP2KFLOW_CP2K_DATA=/home/zyn/dft_software/cp2k-2026.1/data

# 需要 base conda 时：
export CP2KFLOW_CP2K_SETUP=/home/zyn/dft_software/cp2k_env.sh
# 不需要时：
# export CP2KFLOW_CP2K_SETUP=""

export CP2KFLOW_MPI_LAUNCHER=/home/zyn/anaconda3/bin/mpirun

export CP2KFLOW_PARTITION=debug
export CP2KFLOW_ACCOUNT=""
export CP2KFLOW_NTASKS_PER_NODE=64
export CP2KFLOW_CPUS_PER_TASK=2
export CP2KFLOW_MEMORY=440G
export CP2KFLOW_TIME=120:00:00
```

说明：

- `CP2KFLOW_ACCOUNT=""`：这台机器没有 accounting，不写 `#SBATCH -A`；
- `CP2KFLOW_PARTITION=debug`：`sinfo -s` 的默认分区；
- 128 核节点：`64 × 2 = 128`；如果 64 进程出现 CP2K 并行问题，改成 `48`；
- 所有键都可用 `CP2KFLOW_<KEY>` 覆盖 `slurm/generator.py` 的 `DEFAULTS`。

## 4.5 GPU / CPU 两套配置

默认命令是 CPU：

```bash
python cp2kflow.py setup
python cp2kflow.py slurm
```

GPU 单独一套，不覆盖 CPU：

```bash
python cp2kflow.py setup gpu
python cp2kflow.py slurm gpu
```

- `setup gpu` 写 `~/.cp2kflow/env_gpu.sh`，优先找 `build-gpu/bin/cp2k.psmp`，默认 `CP2KFLOW_GRES=gpu:1`、`NTASKS=8`、`CPUS_PER_TASK=4`；
- 如果 CP2K 目录下存在 `tools/toolchain/install/setup`，`setup` 会自动把它写进配置，Slurm 脚本里会自动 `source`，不需要手动 export；
- 不想 source 时：`export CP2KFLOW_CP2K_SETUP=""` 后再运行 `setup`；
- `slurm gpu` 只读 `env_gpu.sh`，生成带 `#SBATCH --gres=gpu:1` 的脚本；
- `setup` / `slurm` 仍然只读写 `env.sh`，CPU 配置不受影响。

## 5. 生成提交脚本

在任务目录：

```bash
conda activate cp2kflow
cd /path/to/task

python /path/to/cp2kflow/cp2kflow.py slurm
```

向导会先打印节点表，然后逐项确认；默认值来自上面的环境变量。

生成后检查：

```bash
grep -n 'CP2K_BIN\|CP2K_DATA_DIR\|mpirun\|#SBATCH' cp2k_slurm.sh
```

应类似：

```bash
#SBATCH -p debug
# 未指定账户，使用默认账户
#SBATCH --ntasks-per-node=64
#SBATCH --cpus-per-task=2
#SBATCH --mem=440G
...
CP2K_BIN="/home/zyn/dft_software/cp2k-2026.1/build/bin/cp2k.psmp"
export CP2K_DATA_DIR="/home/zyn/dft_software/cp2k-2026.1/data"
...
/home/zyn/anaconda3/bin/mpirun -np $SLURM_NTASKS ...
```

提交：

```bash
sbatch cp2k_slurm.sh
squeue -u $USER
```

## 6. 验证 cell / Multiwfn

```bash
bash -ic 'Multiwfn'
# 能进入 Multiwfn 主菜单即可，q 退出
```

在含 `POSCAR` 的目录：

```bash
conda activate cp2kflow
python /path/to/cp2kflow/cp2kflow.py cell
```

注意：

- 任务目录路径不要带 `@`（CP2K 的输入预处理器会丢弃含 `@` 的绝对文件路径）；
- `newbasis` / `newpotentials` 现在是相对路径，`cell` 应在任务目录运行；
- AIMD / NEB / DOS 会自动把 `newbasis` / `newpotentials` 复制到子目录；
- 如果 CP2K 在 64 MPI 下出现 `calculate_rho_core`，把 `CP2KFLOW_NTASKS_PER_NODE` 改为 `48` 或 `32`。
