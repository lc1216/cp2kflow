# CP2K 计算经验与避坑指南 (Computational Notes)

在使用 CP2K 进行第一性原理（DFT+U）及凝聚相固态体系计算时，总结了以下两条关键经验与底层物理机制解释，用于指导结构建模与日志分析。

## 1. 小单胞的扩胞法则：防止非物理结构相变

CP2K 的局域基组架构与积分网格策略不适合原子数过少的极小单胞体系。在小周期尺度下进行变胞优化（`CELL_OPT`）时，过强的自身镜像相互作用与受限的空间自由度，极易诱发材料发生非物理的结构畸变。

*   **典型翻车案例（Li2FeCl4-Cmmm）**：
    该相的常规原胞仅含 14 个原子。如果直接以单胞为输入运行几何优化，真实的 FeCl6 八面体配位骨架会因应力释放受限，非物理地扭曲并坍塌为 FeCl4 四面体结构。
*   **标准解决方案（Supercell 扩胞）**：
    对于此类小单胞，**必须进行扩胞处理**。例如，将上述 Cmmm 相扩胞 8 倍构建为 `2×1×4` 超胞（112 个原子），在此超胞尺度下再次进行计算，结构即可完成正常的健康弛豫，FeCl6 八面体完美保持稳定，不再发生伪相变。计算量虽然上升，但物理置信度得到了本质保障。

---

## 2. 破除伪警报：解析“DFT+U 负能量”报错

在包含过渡金属的致密固态体系中，SCF 电子步收敛期间往往会高频刷屏抛出以下警告：
> `*** WARNING in dft_plus_u.F:1471 :: DFT+U energy contibution is negative possibly due to unphysical Mulliken charges! ***`

**结论定调：该警告完全无害，并不代表计算或结构有任何实质性问题。** 它是 CP2K 高斯基组特性与老式电荷分析方法结合时产生的“数学噪音”。

### 底层物理与数学机制剖析：

*   **高斯基函数的严重重叠**
    CP2K 采用高斯局域轨道基组。在致密晶格中（如 Fe 与 Cl 紧密配位），相邻原子的高斯基函数尾部会发生极度严重的重叠（Overlap）。
*   **Mulliken 分析的致命缺陷**
    Hubbard +U 修正模块在切分局域电荷时，依赖于最古老的 Mulliken 电子布居分析。面对极大的基函数重叠，Mulliken 算法会极其机械地将重叠区电子按矩阵“五五开”平分。这种粗暴的分割极易导致某些过渡金属 d 轨道的投影电子数在数学上计算为**负数**或**严重超载**。+U 模块读到这个“非物理的局部占有数”后，就会在代码底层被动触发上述警告。
*   **为何不影响最终结果？**
    Mulliken 电荷划分的账面异常，**绝对不会影响空间中总电荷密度（Total Electron Density）的物理正确性**。
    目前体系采用的 OT（轨道变换）算法，是直接在全局波函数空间内寻找总能量极小值的。只要观察到 SCF 日志中的能量梯度（CG / LS 搜索步的 `Change` 值）在稳定下降，就说明全体系的电子云正在顺利、健康地向着真实的物理基态弛豫。

**总结**：只要总能量在稳定收敛，且最终输出的过渡金属磁矩未发生异常崩塌，该警告即可完全无视。这仅仅是系统在做局部算账时“账面数字不好看”而已。

---

## 3. 倒空间网格（K-points）的局限性与 Gamma 点哲学

**CP2K 的底层物理架构天生并不依赖于复杂的动量空间（K 点）网格，且其针对多 K 点的相关算法至今并不成熟。**

*   **为什么传统软件需要 K 点？**
    在传统纯平面波（Plane-Wave）软件（如 VASP）中，当单胞内原子数太少、实空间体积太小时，必须在倒格子空间（K 空间）进行密集的网格划分采样，才能保证波函数积分的精度。
*   **CP2K 的底层冲突**：
    CP2K 核心采用 GPW（高斯与平面波混合）方法，高斯局域轨道天生驻扎在**实空间（Real Space）**。强行引入多 K 点网络会导致实空间重叠矩阵转化为极度复杂的复数矩阵。这不仅会让 CP2K 丧失其引以为傲的 $O(N)$ 线性标度极速求解能力，还会导致众多高级王牌算法（如极速 OT 轨道变换算法、实空间 Broyden 密度混合、以及部分解析应力求导模块）直接失效或引发底层 Bug（如 `ADDED_MOS -1` 内存死锁、`Method not implemented` 闪退等）。
*   **最佳实践建议（Supercell + Gamma-Only）**：
    在 CP2K 的世界里，**“退一步海阔天空，扩胞做 Gamma 点才是王道”**。与其在极小单胞下死磕极不成熟的多 K 点网络，不如直接扩建超胞（结合第 1 点原则）。当体系在实空间足够大时，倒空间会自动坍缩为一点。此时只需关闭 K 点配置（单 $\Gamma$ 点采样），即可火力全开解锁 CP2K 的完全体性能，实现计算速度、收敛稳定性与物理精度的全面共赢。

    这是一份为你定制的 **README.md**。它完整梳理了我们刚刚在线拆解、调试并最终在 **RTX 5090 (Blackwell)** 节点上完美通关的 CP2K 2026.1 异构并行编译流水线。

你可以直接将以下内容保存为 `README.md`，方便日后维护或在其他节点上快速复现。

---

# CP2K 2026.1 (GPU/CUDA) 编译与安装指南 (RTX 5090 优化版)

本指南记录了在含有多套 MPI/OpenMP 环境的 Slurm 超算节点上，使用 **GCC 13 + OpenMPI 5 + CUDA 12.8/13.1** 完美总装 **CP2K 2026.1** 混合并行版 (`psmp`) 且精准释放 **RTX 5090 (Blackwell 架构, 算力 100)** 硬件加速核心的完整流程。

---

## 一、 编译前环境排查与预检

在开始编译前，必须确保核心编译器、CUDA 工具链以及 MPI 通信网版本握手正确。

### 1. 快速排查组合命令
```bash
echo "=== Compiler ===" && gfortran --version | head -n 1
echo "=== MPI ==="      && mpirun --version | head -n 1
echo "=== CUDA ==="     && nvcc --version | head -n 4 | tail -n 1

```

### 2. 细项环境检查清单

* **GNU 编译器检查**：`gfortran --version` / `gcc --version` (推荐 GCC 13+)
* **Intel 编译器检查 (备选)**：`ifx --version` / `icx --version`
* **CUDA 环境检查**：`nvcc --version` 以及 `nvidia-smi`（确认驱动状态）
* **MPI 编译环境**：`mpif90 --version` / `mpirun --version`
* **OpenMPI 的 CUDA 支撑**：`ompi_info | grep -i cuda`
* **数学库路径变量**：`echo $MKLROOT` / `echo $CUDA_HOME`

---

## 二、 第一阶段：Toolchain 依赖库构建

Toolchain 主要负责编译 CP2K 依赖的底层复杂子库（如 Libint2, Libxc, SIRIUS, DBCSR 等）。最新的 2026.1 版本重构了 CUDA 传参语法，并且由于尚未原生枚举 Blackwell (sm_100) 架构，此处采用 **“H100 伪装借道”** 策略。

### 1. 注入动态库路径与编译容错变量

为了防止子库（如 ELPA）找不到 `cublas` 导致死锁，以及 GCC 13 对旧代码的严苛语法检查，先注入以下变量：

```bash
# 切换至指定的 OpenMPI 5.0 环境
source $HOME/switch_mpi.sh 5.0

# 声明 CUDA 路径
export CUDA_PATH=/usr/local/cuda
export PATH=$CUDA_PATH/bin:$PATH
export LD_LIBRARY_PATH=$CUDA_PATH/lib64:$LD_LIBRARY_PATH

# 注入旧版 Fortran 容错旗标
export FFLAGS="-std=legacy"
export FCFLAGS="-std=legacy"

```

### 2. 执行 Toolchain 脚本

切入 toolchain 目录，**必须把 CMake 交给 toolchain 自动升级安装**，以避开现代子库（如 SIRIUS）对旧版 CMake 策略的硬报错：

```bash
cd tools/toolchain

./install_cp2k_toolchain.sh --with-gcc=system \
                            --with-openmpi=system \
                            --enable-cuda \
                            --gpu-ver=H100 \
                            --with-cmake=install

```

*注：编译大约需要 15~30 分钟，直到终端打印出 `Done! ... source .../setup` 字样代表通过。*

---

## 三、 第二阶段：主工程现代化 CMake 配置与算力解锁

CP2K 2026.1 已经彻底废弃了 legacy 的 `local.psmp` 文本配置生成。我们直接使用现代 CMake，并在命令行中**精准解锁 RTX 5090 的 `sm_100` 原生算力**。

### 1. 解决 OpenMP 符号隐式抢道冲突

由于节点上同时存在 NVIDIA HPC SDK 和系统 GCC Toolset 13，两者的 `libgomp.so` 会发生隐式冲突，导致 CMake 判定 MPI 混合并行环境存在异常而强制降级为串行多线程（`ssmp`）。

在主目录执行 CMake 前，必须注入以下 Rpath 变量**强行压制 NVIDIA 路径符号抢道**：

```bash
cd ../../
source tools/toolchain/install/setup

export LDFLAGS="-Wl,-rpath,/opt/rh/gcc-toolset-13/root/usr/lib64 -L/opt/rh/gcc-toolset-13/root/usr/lib64"

```

### 2. 现代 CMake 精准“做减法”配置

彻底清空旧缓存，直接强硬绑定 `openmpi-5.0.10` 绝对路径编译器，挂载 Toolchain 依赖，激活 `CUDA` 并注入 **`CMAKE_CUDA_ARCHITECTURES=100`**。同时，一次性关闭未在 Toolchain 中编译的冷门/实验性色散与机器学习势函数库：

```bash
rm -rf build

cmake -S . -B build \
  -DCMAKE_C_COMPILER=/home/user/software/openmpi-5.0.10/bin/mpicc \
  -DCMAKE_CXX_COMPILER=/home/user/software/openmpi-5.0.10/bin/mpic++ \
  -DCMAKE_Fortran_COMPILER=/home/user/software/openmpi-5.0.10/bin/mpifort \
  -DCMAKE_PREFIX_PATH=/home/user/conda3/cp2k-2026.1/tools/toolchain/install \
  -DCP2K_USE_ACCEL=CUDA \
  -DCMAKE_CUDA_ARCHITECTURES=100 \
  -DCP2K_USE_MPI=ON \
  -DCP2K_USE_GREENX=OFF \
  -DCP2K_USE_MIMIC=OFF \
  -DCP2K_USE_TREXIO=OFF \
  -DCP2K_USE_ACE=OFF \
  -DCP2K_USE_DEEPMD=OFF \
  -DCP2K_USE_LIBTORCH=OFF \
  -DCP2K_USE_LIBSMEAGOL=OFF \
  -DCP2K_USE_DFTD4=OFF \
  -DCP2K_USE_TBLITE=OFF \
  -DCP2K_USE_PLUMED=OFF \
  -DCP2K_USE_DLAF=OFF \
  -DCP2K_USE_PEXSI=OFF

```

#### 🎯 关键通关检查点：

配置完成时，输出的摘要必须显示：

1. **`Hardware Acceleration: CUDA (GPU architecture number: 100)`** 且 PW、GRID、DBM 模块皆为 **`ON`**。
2. 尾部引导测试行必须显示为 **`psmp`**（代表混合并行成功激活，没有降级为 `ssmp`）。

---

## 四、 第三阶段：最终总装编译与验证

### 1. 并行编译

配置无误后，调用 16 个核心开足马力进行最终熔炼：

```bash
cmake --build build -j 16

```

直到终端显示 `[100%] Built target cp2k-bin` 代表全线总装完成。

### 2. 终极版本校验

```bash
./build/bin/cp2k.psmp --version

```

## 文档

- 索引：[docs/README.md](docs/README.md)
- 目录结构与模块职责：[docs/architecture.md](docs/architecture.md)
- 命令总览：[docs/cli.md](docs/cli.md) ｜ 帮助快照：[docs/cli-help.txt](docs/cli-help.txt)
- 测试与 CP2K 关键字事实备忘：[docs/testing.md](docs/testing.md)
- **CP2K 全部输入参数的层级结构**：[cp2k_input_params/cp2k-input-reference.md](cp2k_input_params/cp2k-input-reference.md)
  ｜ 产物目录：[cp2k_input_params/](cp2k_input_params/)
  ｜ 用户决策面清单（手册标 ⭐ 的 324 个参数）：[USER_PARAMETERS.md](cp2k_input_params/USER_PARAMETERS.md) ／ 中文版 [USER_PARAMETERS_CHINESE.md](cp2k_input_params/USER_PARAMETERS_CHINESE.md)
  ｜ 常用参数速查（单点能/SCF/基组/弛豫/AIMD/NEB/输出/自旋/Hubbard/多重态）：[COMMON_SETTINGS.md](cp2k_input_params/COMMON_SETTINGS.md)
  ｜ 骨架大纲：[CP2K_INPUT_OUTLINE.txt](cp2k_input_params/CP2K_INPUT_OUTLINE.txt)
  ｜ 完整层级树：[CP2K_INPUT_REFERENCE.txt](cp2k_input_params/CP2K_INPUT_REFERENCE.txt)
  （2952 个 section / 27425 个 keyword）

