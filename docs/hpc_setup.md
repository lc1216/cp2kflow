# CPU/GPU 环境配置说明

## 1. 首次配置

```bash
# CPU profile
python cp2kflow.py setup

# GPU profile
python cp2kflow.py setup gpu
```

`setup` 会把配置写入：

```text
~/.cp2kflow/env.sh
~/.cp2kflow/env_gpu.sh
```

生成的 `cp2k_slurm.sh` 会自动 source 对应文件。

## 2. CPU/GPU profile

- 默认 `setup` 选择 `build/bin/cp2k.psmp`（CPU）；
- `setup gpu` 选择 `build-gpu/bin/cp2k.psmp`（CUDA）；
- `python cp2kflow.py slurm gpu` 加载 `env_gpu.sh`；
- 其他命令使用当前环境；需要在当前 shell 使用时先 `source` 对应文件：

```bash
source ~/.cp2kflow/env_gpu.sh
```

## 3. GPU/nvrtc 与 libgomp

### nvrtc

GPU 版 CP2K 运行 `libnvrtc-builtins`。`setup gpu` 会按以下顺序寻找：

1. `ldd cp2k.psmp` 中解析到的 `libnvrtc.so` 路径；
2. `CUDA_HOME`；
3. `/opt/nvidia/hpc_sdk/...` 和 `/usr/local/cuda*`。

写入 `env_gpu.sh` 的 `LD_LIBRARY_PATH` 会把系统目录放在第一位，并只保留
匹配到的 CUDA/nvrtc 版本，避免多个 CUDA 版本混用。

### libgomp

CP2K/DBCSR/ScaLAPACK 由 GCC 编译时，运行期必须使用 GCC 的 `libgomp`。
NVIDIA HPC SDK 的 `libgomp.so.1` 可能实际指向 `libnvomp.so`，不能替代
GCC OpenMP 运行时。

检查：

```bash
ldd /path/to/cp2k.psmp | grep gomp
```

期望：

```text
libgomp.so.1 => /usr/lib/x86_64-linux-gnu/libgomp.so.1
```

`setup` 生成的 `env_gpu.sh` 会把 `/usr/lib/x86_64-linux-gnu` 放在
`LD_LIBRARY_PATH` 最前面。

### toolchain setup

`setup` 默认**不**把 CP2K toolchain 的 `setup` 写入运行脚本，因为：

- toolchain setup 可能改变 MPI/PMIx 环境；
- 系统 OpenMPI 和 toolchain OpenMPI 混用会出现：
  ```text
  undefined symbol: pmix_value_load
  ```

如果确实需要，显式设置：

```bash
export CP2KFLOW_CP2K_SETUP=/path/to/setup
python cp2kflow.py setup gpu
```

确认之后再由 `slurm` 脚本 source。

## 4. MPI 启动器

`mpirun` 和 `srun` 参数不同：

```bash
mpirun -np N ...
srun -n N ...
```

`slurm/generator.py` 会根据启动器自动写 `-np` 或 `-n`。

为了兼容性，建议在本项目默认使用：

```text
/usr/bin/mpirun
```

如果集群要求 `srun`，在 `slurm` 交互中填写 `srun` 即可。

## 5. Slurm 示例

```bash
cd /path/to/task
python cp2kflow.py slurm
sbatch cp2k_slurm.sh
```

GPU：

```bash
python cp2kflow.py slurm gpu
sbatch cp2k_slurm.sh
```

## 6. 常见异常

### `Use the LSD option for an odd number of electrons`

检查 `.inp`：

```text
UKS  .TRUE.
MULTIPLICITY 2
```

注意 `UKS` 和 `.TRUE.` 之间可能有多个空格，使用：

```bash
sed -i 's/UKS[[:space:]]*\.FALSE\./UKS .TRUE./' input.inp
```

### `Cholesky decompose failed`

先排除：

- 是否使用了错误的 `libgomp`；
- 是否混用不同 CUDA/MPI 环境；
- 是否使用不同版本的 CP2K 编译；
- 基组组合是否导致重叠矩阵病态。

不要只通过删除元素或反复降低 `EPS_DEFAULT` 来排查。

### `The specified OLD file ... cannot be opened`

这是输入文件不存在或工作目录不对，与 CP2K 安装无关。检查：

```bash
pwd
ls -l input.inp
```

## 7. 修改环境后重启作业

```bash
source ~/.cp2kflow/env_gpu.sh
ldd build-gpu/bin/cp2k.psmp | grep -E 'gomp|nvrtc'
```

再运行 `slurm gpu` 重新生成脚本，避免使用旧的 `cp2k_slurm.sh`。
