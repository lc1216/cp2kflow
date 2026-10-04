# CP2K 用户决策面参数清单（中文版）

本文件与 [`USER_PARAMETERS.md`](USER_PARAMETERS.md) **条目完全相同**，只是把说明换成了中文。

全树有 2952 个段、27425 处参数；手册用粗体标为**常用/重要**的只有 **386 处 / 324 个不同名字**（1.4%）。本文件就是这份清单，另补 30 个「不写就没法启用功能」的关键入口子段。

> 分工：
> - 想知道**存在什么** → [`CP2K_INPUT_REFERENCE.txt`](CP2K_INPUT_REFERENCE.txt)（全量）
> - 想学**怎么写**（带完整示例）→ [`COMMON_SETTINGS.md`](COMMON_SETTINGS.md)（教程）
> - 想知道**该关心哪几个** → 本文件（中文）／[`USER_PARAMETERS.md`](USER_PARAMETERS.md)（英文原文）

**怎么读**：`类型 / 默认值` 取自手册；带 `◆` 的是子段（入口），
不带的是参数。⭐ 是手册自己的「常用」标注。

说明为中文翻译/整理，参数名、段名与取值保持英文 —— 它们在输入文件里要原样写。
个别参数名在不同段含义不同（如 `EPS_FILTER`、`ALGORITHM`），已按所在段分别给出。

## 清单

- **`&ATOM`**
  - **`&METHOD`**
    - **`&XC`**
      - **`&HF`**
        - **`&RI`**
          - `EPS_FILTER` — `real` / `1.00000000E-009` — DBT 张量收缩的过滤阈值
          - `MEMORY_CUT` — `integer` / `3` — 内存缩减因子：把张量收缩拆成更小的批次分块处理，细节随 RI_FLAVOR 而变
          - `RI_METRIC` — `enum` / `HFX` — RI 算符的类型
      - **`&XC_GRID`**
        - `XC_DERIV` — `enum` / `PW` — 计算 XC 导数所用的方法
- **`&FORCE_EVAL`**
  - `METHOD` — `enum` / `QS` — 该 FORCE_EVAL 计算能量/受力所用的方法（QS/FIST/QMMM/NNP 等）
  - `STRESS_TENSOR` — `enum` / `NONE` — 是否计算应力张量，以及用解析还是数值方法（变胞/弹性常数需要）
  - **`&DFT`**
    - `AUTO_BASIS` — `string[ ]` / `X X` — 自动生成的辅助（RI）基组的类型与大小，需正好两个参数
    - `BASIS_SET_FILE_NAME` — `string` / `BASIS_SET` — 基组库文件名，可含路径
    - `CHARGE` — `integer` / `0` — 体系总电荷
    - `MULTIPLICITY` — `integer` / `0` — 自旋多重度 2S+1（两倍总自旋加一）
    - `POTENTIAL_FILE_NAME` — `string` / `POTENTIAL` — 赝势库文件名，可含路径
    - `SORT_BASIS` — `enum` / `DEFAULT` — 按选定规则对基函数排序
    - `UKS` — `logical` / `F` — 是否用 alpha/beta 两套轨道做自旋极化计算（开自旋必须为真）
    - `WFN_RESTART_FILE_NAME` — `string` — 波函数重启文件名，可含路径（续算用）
    - **`&AUXILIARY_DENSITY_MATRIX_METHOD`**
      - `ADMM_TYPE` — `enum` / `NONE` — 文献中命名的 ADMM 变体
      - `EXCH_CORRECTION_FUNC` — `enum` / `DEFAULT` — ADMM 修正所用的交换泛函
    - **`&KG_METHOD`**
      - `COLORING_METHOD` — `enum` / `DSATUR` — 图着色所用的算法
      - `TNADD_METHOD` — `enum` / `EMBEDDING` — 非加和动能的计算算法
    - **`&KPOINTS`**
      - `DEBUG_FULL_KPOINT_SYMMETRY` — `logical` / `T` — DEBUG 有限差分点上是否也用完整原子 k 点对称性
      - `EPS_SYMMETRY` — `real` / `1.00000000E-006` — 对称性判定的精度
      - `GAMMA_CENTERED` — `logical` / `F` — 是否生成以 Gamma 为中心的 Monkhorst-Pack/MacDonald 网格
      - `INVERSION_SYMMETRY_ONLY` — `logical` / `F` — k 点约化是否只利用 k 空间反演（时间反演）对称性
      - `KPOINT` — `real[4]` — 指定 k 点坐标与权重
      - `PARALLEL_GROUP_SIZE` — `integer` / `-1` — 单个 k 点使用的 MPI 进程数
      - `SCHEME` — `string[ ]` — k 点生成方案
      - `SYMMETRY` — `logical` / `F` — 是否利用对称性减少 k 点数
      - `SYMMETRY_BACKEND` — `enum` / `K290` — 提供并施加原子 k 点对称操作的 backend
      - `SYMMETRY_REDUCTION_METHOD` — `enum` / `K290` — 启用原子对称性时约化 Monkhorst-Pack/MacDonald 网格的方法
      - `UNITS` — `string` / `B_VECTOR` — 特殊 k 点的单位（倒格矢或笛卡尔坐标）
      - `VERBOSE` — `logical` / `F` — 是否输出详细过程信息
      - `WAVEFUNCTIONS` — `enum` / `COMPLEX` — k 点允许时，使用实数还是复数波函数
    - **`&LS_SCF`**
      - `EPS_FILTER` — `real` / `1.00000000E-006` — 稀疏矩阵运算的过滤阈值
      - `EPS_SCF` — `real` / `1.00000000E-007` — SCF 收敛阈值
      - `RESTART_WRITE` — `logical` / `F` — 是否在 SCF 结束时写出密度矩阵（目前要求 EXTRAPOLATION_ORDER>0）
      - **`&PAO`**
        - `EPS_PAO` — `real` / `1.00000000E-005` — PAO 优化的收敛判据
        - `LINPOT_REGULARIZATION_DELTA` — `real` / `0.00000000E+000` — 正则化所用的本征值阈值
        - `MAX_CYCLES` — `integer` / `75` — 给定哈密顿量下 PAO 线搜索的最大循环数
        - `MAX_PAO` — `integer` / `1000` — PAO 基组优化的最大步数
        - `MIXING` — `real` / `5.00000000E-001` — 新旧优化解的混合比例
        - **`&LINE_SEARCH`**
          - `METHOD` — `enum` / `ADAPT` — 线搜索方法
        - **`&MACHINE_LEARNING`**
          - `GP_SCALE` — `real` / `5.00000000E-002` — 高斯过程机器学习所用的长度尺度
    - **`&MGRID`** ◆ — 平面波网格：CUTOFF/REL_CUTOFF，精度与代价的总开关
      - `CUTOFF` — `real` / `2.80000000E+002 [Ry]` — 最细实空间网格层的平面波截断能
      - `NGRIDS` — `integer` / `4` — 多重网格的层数
      - `PROGRESSION_FACTOR` — `real` / `3.00000000E+000` — 未显式给出时，用来推导各粗网格层截断能的因子
      - `REL_CUTOFF` — `real` / `4.00000000E+001 [Ry]` — 决定高斯乘积被映射到哪一层多重网格
    - **`&POISSON`**
      - `PERIODIC` — `enum` / `XYZ` — 静电计算中施加周期性边界条件的方向
      - `POISSON_SOLVER` — `enum` / `PERIODIC` — 求解泊松方程所用的求解器类型
      - **`&IMPLICIT`**
        - `BOUNDARY_CONDITIONS` — `enum` / `PERIODIC` — 边界条件的类型
    - **`&PRINT`** ◆ — 电子结构量输出（轨道、密度、布居、态密度）
      - **`&DOS`**
        - `DELTA_E` — `real` / `1.00000000E-003` — DOS/PDOS 输出网格的能量间隔
        - `NLUMO` — `integer` / `0` — DOS/PDOS 中包含的空轨道数（-1 表示全部）
        - **`&CURVE`**
          - `ENERGY_UNIT` — `enum` / `HARTREE` — DOS/PDOS 能量轴所用单位
          - `ENERGY_ZERO` — `enum` / `AUTO` — DOS/PDOS 能量轴的参考零点
          - **`&BROADEN`**
            - `WIDTH` — `real` / `1.00000000E-001 [eV]` — DOS/PDOS 展宽函数的半高全宽（FWHM）
        - **`&PDOS`**
          - `COMPONENTS` — `logical` / `F` — 是否分角度动量分量输出
      - **`&HIRSHFELD`**
        - `SHAPE_FUNCTION` — `enum` / `GAUSSIAN` — Hirshfeld 划分所用的形状函数类型
      - **`&MO`**
        - `CARTESIAN` — `logical` / `F` — 用笛卡尔基而非默认球谐基打印 MO
        - `CARTESIAN_OVERLAP` — `logical` / `F` — 随笛卡尔 MO 系数一并输出笛卡尔重叠矩阵
        - `COEFFICIENTS` — `logical` / `F` — 是否输出 MO 系数（本征向量）
        - `ENERGIES` — `logical` / `F` — 是否打印 MO 能量（本征值）
        - `MO_INDEX_RANGE` — `integer[2]` / `0 0` — 只输出指定范围内的 MO
        - `OCCUPATION_NUMBERS` — `logical` / `F` — 是否输出 MO 占据数
      - **`&MO_CUBES`**
        - `HOMO_LIST` — `integer[ ]` — 指定要输出为 openPMD 的 HOMO 编号
        - `MAX_FILE_SIZE_MB` — `real` / `0.00000000E+000` — 通过自动抽取步长来限制 cube 文件大小
        - `NHOMO` — `integer` / `1` — 输出为 cube 的 HOMO 个数（-1 表示全部）
        - `NLUMO` — `integer` / `0` — 打印并输出为 cube 的 LUMO 个数（-1 表示全部）
        - `STRIDE` — `integer[ ]` / `2 2 2` — 写出 cube/openPMD 文件时的抽样步长（越大文件越小）
        - `WRITE_CUBE` — `logical` / `T` — 是否写出 cube 文件
      - **`&MO_KP`**
        - `AO_EXPORT_TYPE` — `enum` / `GTO_BASIS` — 解析 MO 系数时原子轨道信息的提供方式
      - **`&MO_MOLDEN`**
        - `GTO_KIND` — `enum` / `SPHERICAL` — 高斯型轨道的表示形式
        - `MARK_GHOST` — `logical` / `F` — 是否把鬼原子的原子序数置零以标记
        - `NLUMO` — `integer` / `0` — 写入 Molden 文件的空轨道数
        - `WRITE_CELL` — `logical` / `F` — 是否写出 [Cell] 块
        - `WRITE_PSEUDO` — `logical` / `F` — 是否写出 [Pseudo] 块
      - **`&MO_OPENPMD`**
        - `HOMO_LIST` — `integer[ ]` — 指定要输出为 openPMD 的 HOMO 编号
        - `NHOMO` — `integer` / `1` — 输出为 openPMD 的 HOMO 个数（-1 表示全部）
        - `NLUMO` — `integer` / `0` — 打印并输出为 openPMD 的 LUMO 个数（-1 表示全部）
        - `OPENPMD_CFG` — `string` / `{}` — openPMD 输出的内联运行配置
        - `OPENPMD_CFG_FILE` — `string` — openPMD 输出的运行配置文件
        - `STRIDE` — `integer[ ]` / `1 1 1` — 写 openPMD 文件时的抽样步长（越大文件越小）
      - **`&STM`**
        - `APPEND` — `logical` / `F` — 文件已存在时是否追加而不是覆盖
        - `BIAS` — `real[ ]` / `0.00000000E+000 [eV]` — 扫描隧道显微镜成像所用的偏压能量
        - `NLUMO` — `integer` / `0` — 为重现 STM 图像额外计算的 LUMO 个数
        - `REF_ENERGY` — `real` / `0.00000000E+000 [eV]` — 参考能量（默认取费米能）
        - `STRIDE` — `integer[ ]` / `2 2 2` — 写 cube 文件时的抽样步长（越大文件越小）
        - `TH_TORB` — `enum` / `S` — Tersoff-Hamann 近似下针尖轨道的对称性
      - **`&TREXIO`**
        - `CARTESIAN` — `logical` / `F` — 用笛卡尔基而非默认球谐基存储 MO
        - `FILENAME` — `string` / `TREXIO` — TREXIO 文件名主体
        - `FULL_KPOINT_GRID` — `logical` / `F` — 对约化 k 点计算，是否在完整未约化 k 点网格上导出 MO
        - `REUSE_SCF_MOS` — `logical` / `T` — FULL_KPOINT_GRID 启用时，尝试从对称约化的 SCF 解重建完整网格的 MO 系数
      - **`&WANNIER90`**
        - `ADDED_MOS` — `integer` / `0` — 能带结构计算中额外加入的 MO/能带数
        - `EXCLUDE_BANDS` — `integer[ ]` — Wannier 计算中排除的能带
        - `KPOINTS_SOURCE` — `enum` / `MP_GRID` — Wannier90 导出的 k 点来源
        - `MP_GRID` — `integer[ ]` / `10 10 10` — Monkhorst-Pack k 点网格的维度
        - `REUSE_SCF_MOS` — `logical` / `T` — KPOINTS_SOURCE 取 SCF 时，尝试复用 SCF 的 k 点 MO 系数
        - `USE_BLOCH_PHASES` — `logical` / `F` — 是否施加 CP2K Bloch 相位规范
        - `VALIDATE_REUSE_SCF_MOS` — `logical` / `F` — 复用前是否先构造完整网格参考做校验
        - `WANNIER_FUNCTIONS` — `integer` / `0` — 要计算的 Wannier 函数个数
    - **`&QS`** ◆ — Quickstep 主设置（GPW/GAPW、积分阈值、波函数外推）
      - `EPSFIT` — `real` / `1.00000000E-004` — GAPW：控制高斯基函数拆分为硬原子中心部分与软网格展开部分的容差
      - `EPSRHO0` — `real` / `1.00000000E-006` — GAPW：确定 V(rho0-rho0_soft) 补偿项作用范围的容差
      - `EPSSVD` — `real` / `1.00000000E-008` — GAPW：投影矩阵奇异值分解所用的容差
      - `EPS_DEFAULT` — `real` / `1.00000000E-010` — 把各个 EPS_xxx 统一设到使能量精确到 EPS_DEFAULT 的水平
      - `EXTRAPOLATION` — `enum` / `ASPC` — MD/优化过程中波函数的外推策略
      - `EXTRAPOLATION_ORDER` — `integer` / `3` — 外推阶数（PS/ASPC 常用 2~4）
      - `METHOD` — `enum` / `GPW` — 所用的电子结构方法
      - **`&CDFT`**
        - `STRENGTH` — `real[ ]` / `0.00000000E+000` — 约束的力常数（拉格朗日乘子）
        - `TARGET` — `real[ ]` / `0.00000000E+000` — 约束的目标值
        - `TYPE_OF_CONSTRAINT` — `enum` / `NONE` — 所用约束的类型
        - **`&ATOM_GROUP`**
          - `ATOMS` — `integer[ ]` — 该约束组包含的原子列表
          - `COEFF` — `real[ ]` — 列表中各原子的系数
          - `CONSTRAINT_TYPE` — `enum` / `CHARGE` — 施加的约束类型
          - `FRAGMENT_CONSTRAINT` — `logical` / `F` — 是否使用基于片段的约束
        - **`&BECKE_CONSTRAINT`**
          - `ADJUST_SIZE` — `logical` / `F` — 是否用原子半径调整 Becke 单元边界
          - `ATOMIC_RADII` — `real[ ]` / `[angstrom]` — 用于生成异核截断曲线的原子半径
          - `CAVITY_CONFINE` — `logical` / `F` — 是否启用高斯空腔限制
          - `CUTOFF_TYPE` — `enum` / `GLOBAL` — 构造 Becke 权重函数所用的截断类型
        - **`&HIRSHFELD_CONSTRAINT`**
          - `GAUSSIAN_SHAPE` — `enum` / `DEFAULT` — SHAPE_FUNCTION 取 GAUSSIAN 时所用高斯类型
          - `SHAPE_FUNCTION` — `enum` / `GAUSSIAN` — Hirshfeld 划分所用的形状函数类型
        - **`&OUTER_SCF`**
          - `EPS_SCF` — `real` / `1.00000000E-005` — SCF 收敛阈值
          - `OPTIMIZER` — `enum` / `NONE` — 把外层循环推到驻点所用的方法
          - **`&CDFT_OPT`**
            - `JACOBIAN_FREQ` — `integer[2]` / `1 1` — 显式 Jacobian 的构建频率（部分优化器需要）
      - **`&LRIGPW`**
        - `LRI_OVERLAP_MATRIX` — `enum` / `INVERSE` — 辅助基重叠矩阵求逆还是求伪逆
        - `MAX_CONDITION_NUM` — `real` / `2.00000000E+001` — 条件数上限（超过则改用其他求逆方式）
        - `SHG_LRI_INTEGRALS` — `logical` / `T` — 是否使用 SHG（实心球谐高斯）积分方案
      - **`&XTB`**
        - `CHECK_ATOMIC_CHARGES` — `logical` / `T` — 原子电荷超出化学合理范围时是否停止计算
        - `COULOMB_INTERACTION` — `logical` / `T` — 是否使用库仑相互作用项（静电 + TB3）
        - `COULOMB_LR` — `logical` / `T` — 是否使用库仑长程（1/r）相互作用项
        - `DO_EWALD` — `logical` / `F` — xTB Ewald 处理的调试用覆盖开关（已废弃，默认由 SUBSYS/CELL/PERIODIC 推断）
        - `DO_NONBONDED` — `logical` / `F` — 是否计算实空间（短程）非键相互作用作为 xTB 修正
        - `GFN_TYPE` — `enum` / `1` — 选择 xTB 后端
        - `TB3_INTERACTION` — `logical` / `T` — 是否使用 TB3 相互作用项
        - `USE_HALOGEN_CORRECTION` — `logical` / `T` — 是否使用卤键（XB）相互作用项
        - **`&NONBONDED`**
          - **`&GENPOT`**
            - `FUNCTION` — `string` — 以数学记法给出的函数形式
            - `PARAMETERS` — `string[ ]` — 函数形式的参数
            - `VARIABLES` — `string[ ]` — 函数形式的变量
        - **`&PARAMETER`**
          - `PARAM_FILE_NAME` — `string` / `xTB_parameters` — xTB 默认参数文件名
          - `PARAM_FILE_PATH` — `string` — xTB 参数文件所在目录
        - **`&TBLITE`**
          - `ACCURACY` — `real` / `1.00000000E+000` — CP2K/tblite 后端的数值精度因子
          - `METHOD` — `enum` / `GFN2` — tblite 所用的 xTB 哈密顿量模型
          - `PARAM` — `string` — 自定义 tblite 参数文件
    - **`&REAL_TIME_PROPAGATION`**
      - `APPLY_DELTA_PULSE` — `logical` / `F` — 对初始波函数施加 delta kick
      - `DELTA_PULSE_DIRECTION` — `integer[3]` / `1 0 0` — 所施加电场的方向
      - `DELTA_PULSE_SCALE` — `real` / `1.00000000E-003` — k 向量的缩放
      - `DENSITY_PROPAGATION` — `logical` / `F` — 传播密度矩阵而非分子轨道
      - `EPS_ITER` — `real` / `1.00000000E-007` — 子空间迭代的收敛阈值
      - `EXP_ACCURACY` — `real` / `1.00000000E-009` — Taylor/Padé 近似的精度
      - `INITIAL_WFN` — `enum` / `SCF_WFN` — 传播所用初始波函数的来源
      - `MAT_EXP` — `enum` / `ARNOLDI` — 传播子中指数运算的计算方法
      - `MAX_ITER` — `integer` / `10` — 自洽传播子循环的最大迭代数
      - `PERIODIC` — `logical` / `T` — 施加与周期性边界条件相容的 delta kick
      - **`&FT`**
        - `DAMPING` — `real` / `-1.00000000E+000 [fs]` — 傅里叶变换所用的阻尼
        - `START_TIME` — `real` / `0.00000000E+000 [fs]` — 开始施加阻尼、并计入傅里叶变换迹的起始时间
        - **`&PADE`**
          - `E_MAX` — `real` / `2.72113839E+003 [eV]` — Padé 插值输出的最大能量
          - `E_MIN` — `real` / `0.00000000E+000 [eV]` — Padé 插值输出的最小能量
          - `E_STEP` — `real` / `2.00000000E-002 [eV]` — Padé 插值输出的能量分辨率
          - `FIT_E_MAX` — `real` / `-2.72113839E+001 [eV]` — 拟合 Padé 参数所用点的能量上界
          - `FIT_E_MIN` — `real` / `-2.72113839E+001 [eV]` — 拟合 Padé 参数所用点的能量下界
      - **`&PRINT`**
        - **`&PROJECTION_MO`**
          - `REF_MO_INDEX` — `integer[ ]` / `1` — 从参考文件读取的参考 MO 编号
          - `SUM_ON_ALL_REF` — `logical` / `F` — 是否对所有参考 MO 的投影求和
          - `SUM_ON_ALL_TD` — `logical` / `F` — 是否对所有含时 MO 的投影求和
          - `TD_MO_INDEX` — `integer[ ]` / `1` — 要投影到参考 MO 上的含时 MO 编号
        - **`&RESTART`**
          - **`&EACH`**
            - `MD` — `integer` / `20` — MD 步的迭代层级
    - **`&SCF`** ◆ — SCF 迭代控制：收敛阈值与最大步数
      - `ADDED_MOS` — `string[ ]` / `0` — 每个自旋通道额外增加的分子轨道数
      - `EPS_SCF` — `real` / `1.00000000E-005` — SCF 收敛阈值
      - `EXTERNAL_DENSITY_FILE_NAME` — `string` — SCF_GUESS 取 EXTERNAL_DENSITY 时所用的电子密度 cube 文件
      - `IGNORE_CONVERGENCE_FAILURE` — `logical` / `F` — 为真时 SCF 未收敛只给警告而不中止
      - `MAX_SCF` — `integer` / `50` — 一次电子优化内层 SCF 的最大迭代数
      - `SCF_GUESS` — `enum` / `ATOMIC` — 初始波函数/密度矩阵的生成方式
      - **`&DIAGONALIZATION`** ◆ — 传统对角化求解器；金属/展宽走这条路径
        - `ALGORITHM` — `enum` / `STANDARD` — 对角化所用的算法（标准 AO 基 KS 对角化等）
        - `EPS_JACOBI` — `real` / `0.00000000E+000` — 低于该 SCF 收敛阈值时改用 Jacobi 旋转的伪对角化
      - **`&MIXING`** ◆ — 对角化模式的密度混合（SCF 震荡就调它）
        - `METHOD` — `enum` / `DIRECT_P_MIXING` — 所用的混合方法
      - **`&MOM`** ◆ — 钉住轨道占据，用于锁定特定自旋态
      - **`&OT`** ◆ — 轨道变换求解器（大体系推荐）；与传统对角化互斥
        - `ALGORITHM` — `enum` / `STRICT` — OT 所用的算法（严格正交 / IRAC 等）
        - `ENERGIES` — `logical` / `F` — 是否为 direct SCF/OT 的 Mermin 展宽优化辅助轨道能量（需同时开启 ROTATION 与展宽）
        - `LINESEARCH` — `enum` / `2PNT` — 配合 OT 最小化器的一维线搜索算法（越往后越稳也越贵）
        - `MINIMIZER` — `enum` / `CG` — OT 所用的最小化算法
        - `OCCUPATION_PRECONDITIONER` — `logical` / `F` — 在 direct SCF/OT 的轨道度规中加入固定 N 的占据响应耦合
        - `PRECONDITIONER` — `enum` / `FULL_KINETIC` — 所有最小化方案共用的预条件子类型
        - `ROTATION` — `logical` / `F` — 引入额外变量以允许占据子空间旋转（做展宽时需要）
      - **`&OUTER_SCF`** ◆ — 两层 SCF（外层循环收敛）
        - `MAX_SCF` — `integer` / `50` — 外层 SCF 循环的最大次数
      - **`&SMEAR`** ◆ — 分数占据与展宽；金属性体系必需
        - `ELECTRONIC_TEMPERATURE` — `real` / `3.00000000E+002 [K]` — Fermi-Dirac 展宽所用的电子温度
        - `METHOD` — `enum` / `GAUSSIAN` — 所用的展宽方法
        - `SIGMA` — `real` / `2.00000000E-003 [hartree]` — 展宽宽度 sigma（能量单位），用于 Gaussian/Methfessel-Paxton 等展宽
    - **`&XAS_TDP`**
      - `EPS_FILTER` — `real` / `1.00000000E-010` — 稀疏矩阵运算的过滤阈值
      - `EPS_PGF_XAS` — `real` — 决定构造中所用原初高斯函数空间范围的阈值
      - `EXCITATIONS` — `enum` / `RCS_SINGLET` — 所考虑的激发类型
      - `GRID` — `string[3]` — 指定原子种类的角向与径向网格
      - `SPIN_ORBIT_COUPLING` — `logical` / `F` — 是否加入自旋轨道耦合
      - **`&DONOR_STATES`**
        - `N_SEARCH` — `integer` / `-1` — 每个自旋要搜索多少个 MO 以找到指定的施主芯轨道
      - **`&GW2X`**
        - `C_OS` — `real` / `1.00000000E+000` — 反自旋缩放因子
        - `C_SS` — `real` / `1.00000000E+000` — 同自旋缩放因子
        - `EPS_GW2X` — `real` / `1.00000000E-002` — GW2X 迭代的收敛阈值（eV）
        - `MAX_GW2X_ITER` — `integer` / `10` — GW2X 的最大迭代数
        - `PSEUDO_CANONICAL` — `logical` / `T` — 是否使用伪正则形式的 GW2X
        - `XPS_ONLY` — `logical` / `F` — 为真时只做 XPS 的 GW2X 计算，跳过全部 XAS
      - **`&KERNEL`**
        - `RI_REGION` — `real` / `0.00000000E+000` — 以激发原子为球心、指定半径的球内的 RI_XAS 基函数参与计算
    - **`&XC`**
      - **`&HF`**
        - **`&MEMORY`**
          - `MAX_MEMORY` — `integer` / `512` — 整个 HFX 模块可消耗的内存上限（MiB）
        - **`&RI`**
          - `EPS_FILTER` — `real` / `1.00000000E-009` — DBT 张量收缩的过滤阈值
          - `EPS_PGF_ORB` — `real` / `1.00000000E-005` — 积分张量的精度
          - `KP_NGROUPS` — `integer` / `1` — SCF 期间并行工作的 MPI 子组数
          - `KP_USE_DELTA_P` — `logical` / `T` — 每个 SCF 循环中 KS 矩阵是否由密度矩阵的贡献增量构建
          - `RI_METRIC` — `enum` / `HFX` — RI 算符的类型
          - **`&PRINT`**
            - `KP_RI_MEMORY_ESTIMATE` — `logical` / `F` — 是否估算并打印运行 RI-HFXk 单点所需内存的上界
            - `KP_RI_PROGRESS_BAR` — `logical` / `F` — 是否为各 SCF 步打印进度条
        - **`&SCREENING`**
          - `SCREEN_ON_INITIAL_P` — `logical` / `F` — 是否用初始密度矩阵做屏蔽
      - **`&VDW_POTENTIAL`** ◆ — 色散修正（D3、VV10 等）
      - **`&WF_CORRELATION`**
        - `GROUP_SIZE` — `integer` / `1` — GPW/MME 积分与 MP2 相关能计算所用的分组大小
        - `SCALE_S` — `real` / `1.00000000E+000` — MP2/RI-MP2/SOS-MP2 相关能中单重态（反自旋）分量的缩放因子
        - `SCALE_T` — `real` / `1.00000000E+000` — MP2/RI-MP2 相关能中三重态（同自旋）分量的缩放因子
        - **`&CANONICAL_GRADIENTS`**
          - `DOT_PRODUCT_BLKSIZE` — `integer` / `-1` — 计算 RPA/SOS-MP2 密度矩阵时点积的分批大小
          - `EPS_CANONICAL` — `real` / `1.00000000E-007` — 低于该阈值的一对 ij 或 ab 视为简并
          - `MAX_PARALLEL_COMM` — `integer` / `2` — 非阻塞通信方案中并行通信步骤的上限
        - **`&INTEGRALS`**
          - `ERI_METHOD` — `enum` / `DEFAULT` — 周期电子排斥积分的计算方法
        - **`&RI_RPA`**
          - `QUADRATURE_POINTS` — `integer` / `40` — RI-RPA 数值积分的求积点数
          - `RSE` — `logical` / `F` — 是否加入 singles 修正
          - `SCALE_RPA` — `real` / `1.00000000E+000` — RPA 能量分量（RPA 与交换修正）的缩放
          - **`&GW`**
            - `SELF_CONSISTENCY` — `enum` / `G0W0` — 本征值（准粒子能量）的自洽层级
            - **`&BSE`**
              - `BSE_DIAG_METHOD` — `enum` / `FULLDIAG` — BSE 计算所用方法
              - `ENERGY_CUTOFF_EMPTY` — `real` / `-2.72113839E+001 [eV]` — 按与 LUMO 的能量差筛掉部分空轨道
              - `ENERGY_CUTOFF_OCC` — `real` / `-2.72113839E+001 [eV]` — 按与 HOMO 的能量差筛掉部分占据轨道
              - `EPS_X` — `real` / `1.00000000E-001` — 打印单粒子跃迁贡献的阈值
              - `NUM_PRINT_EXC` — `integer` / `25` — 打印多少个激发态及其能量与振子强度
              - `NUM_PRINT_EXC_DESCR` — `integer` / `0` — 对多少个激发态计算激子描述符
              - `SPIN_CONFIG` — `enum` / `SINGLET` — 选择计算单重态还是三重态激发
              - `TDA` — `enum` / `ON` — BSE 计算所用的近似层级
              - **`&BSE_ITERAT`**
                - `NUM_EXC_EN` — `integer` / `10` — 计算并打印的最低激发能个数
              - **`&BSE_SPECTRUM`**
                - `ETA_LIST` — `real[ ]` / `1.00000000E-002 [eV]` — 吸收谱中各峰的展宽列表
              - **`&NTO_ANALYSIS`**
                - `CUBE_FILES` — `logical` / `T` — 是否把 NTO 输出为 cube 文件
          - **`&HF`**
            - **`&MEMORY`**
              - `MAX_MEMORY` — `integer` / `512` — 该模块可消耗的内存上限（MiB）
      - **`&XC_FUNCTIONAL`** ◆ — 泛函选择：名字写在段名后面，如 &XC_FUNCTIONAL PBE
  - **`&MIXED`**
    - `MIXING_TYPE` — `enum` / `LINEAR_COMBINATION` — 所采用的混合类型
    - `NGROUPS` — `integer` — 想要的分组数
    - **`&MIXED_CDFT`**
      - `DLB` — `logical` / `F` — 混合 CDFT 计算中是否启用动态负载均衡
      - `FORCE_STATES` — `integer[2]` / `1 2` — 用来转换体系的 CDFT 态
      - `LAMBDA` — `real` — 公式中的混合参数 lambda
      - `LOWDIN` — `logical` / `F` — 是否用 Löwdin 正交化计算 CDFT 电子耦合元
      - `PARALLEL_BUILD` — `logical` / `F` — 是否在启动 CDFT SCF 前在所有 MPI 进程上并行构建 CDFT 权重函数与梯度
      - `WFN_OVERLAP` — `logical` / `F` — 除标准方法外，是否用波函数重叠法计算 CDFT 电子耦合元
  - **`&MM`**
    - **`&FORCEFIELD`**
      - `PARM_FILE_NAME` — `string` — 力场参数文件名
      - **`&NONBONDED`**
        - **`&ACE`**
          - `ATOMS` — `string[ ]` — 定义的原子种类；须保证 ATOMS 列表到 ACE 原子类型的映射正确
          - `POT_FILE_NAME` — `string` / `test.yaml` — 势/模型参数文件名
        - **`&DEEPMD`**
          - `ATOMS` — `string[ ]` — Deep Potential 涉及的原子种类
          - `ATOMS_DEEPMD_TYPE` — `integer[ ]` — DeePMD-kit 势的原子 TYPE
        - **`&MACE`**
          - `ATOMS` — `string[ ]` — MACE 势涉及的原子种类
          - `POT_FILE_NAME` — `string` — 势/模型参数文件名
        - **`&NEQUIP`**
          - `ATOMS` — `string[ ]` — NEQUIP 势涉及的原子种类
          - `MODEL_TYPE` — `string` — 所用模型的类型
          - `POT_FILE_NAME` — `string` — 势/模型参数文件名
  - **`&PRINT`** ◆ — 受力、应力等输出控制
  - **`&PROPERTIES`**
    - **`&BANDSTRUCTURE`**
      - **`&DOS`**
        - `KPOINTS` — `integer[3]` / `-1 -1 -1` — 计算态密度所用的 Monkhorst-Pack k 点网格
      - **`&GW`**
        - `CUTOFF_RADIUS_RI` — `real` / `3.00000000E+000 [angstrom]` — 截断库仑算符的截断半径（埃）
        - `EPS_FILTER` — `real` / `1.00000000E-008` — DBCSR 稀疏矩阵乘法的阈值
        - `MEMORY_PER_PROC` — `real` / `-1.00000000E+000` — 每个 MPI 进程可用的内存（GB）
        - `NUM_TIME_FREQ_POINTS` — `integer` / `30` — 虚时间网格与虚频率网格的离散点数
        - `REGULARIZATION_RI` — `real` / `-1.00000000E+000` — GW 中 RI 拟合矩阵的正则化量
    - **`&BSE`**
      - `MEMORY_PER_PROC` — `real` / `-1.00000000E+000` — BSE 每个 MPI 进程可用的内存（GB），对应 GW 段的同名参数
      - **`&NTO_ANALYSIS`**
        - `CUBE_FILES` — `logical` / `T` — 是否把 NTO 输出为 cube 文件
    - **`&RESP`**
      - `INTEGER_TOTAL_CHARGE` — `logical` / `T` — 强制总电荷取整
      - `RESTRAIN_HEAVIES_STRENGTH` — `real` / `1.00000000E-006` — 把非氢原子约束到零的强度
      - `RESTRAIN_HEAVIES_TO_ZERO` — `logical` / `T` — 是否把非氢原子约束到零
      - `USE_REPEAT_METHOD` — `logical` / `F` — 是否用 repeat 方法拟合势的方差
      - **`&CONSTRAINT`**
        - `ATOM_COEF` — `real[ ]` — 该原子在线性约束中的系数
        - `ATOM_LIST` — `integer[ ]` — 该约束涉及的原子列表
        - `TARGET` — `real` / `0.00000000E+000` — 该约束的目标值
      - **`&RESTRAINT`**
        - `STRENGTH` — `real` / `1.00000000E-003` — 该限制的目标值
      - **`&SLAB_SAMPLING`**
        - `ATOM_LIST` — `integer[ ]` — 用于定义 RESP 拟合区域的原子编号列表
        - `LENGTH` — `real` / `3.00000000E+000 [angstrom]` — 取样盒的长度
        - `RANGE` — `real[2]` / `[angstrom]` — 拟合点取样的范围
        - `SURF_DIRECTION` — `enum` / `Z` — 指定「表面之上」的方向
      - **`&SPHERE_SAMPLING`**
        - `AUTO_RMAX_SCALE` — `real` / `1.00000000E+002` — 未给 RMAX/RMAX_KIND 时，自动确定拟合点离原子的最大距离
        - `AUTO_RMIN_SCALE` — `real` / `1.00000000E+000` — 未给 RMIN/RMIN_KIND 时，自动确定拟合点离原子的最小距离
        - `AUTO_VDW_RADII_TABLE` — `enum` / `CAMBRIDGE` — 自动确定 RMIN_KIND/RMAX_KIND 时所用的范德华半径表
        - `RMAX` — `real` / `2.50000000E+000 [angstrom]` — 拟合点离原子的最大距离
        - `RMAX_KIND` — `string[ ]` — 拟合点离指定种类原子的最大距离
        - `RMIN` — `real` / `2.10000000E+000 [angstrom]` — 拟合点离原子的最小距离
        - `RMIN_KIND` — `string[ ]` — 拟合点离指定种类原子的最小距离
    - **`&TDDFPT`**
      - `CONVERGENCE` — `real` / `1.00000000E-005 [hartree]` — 激发态能量的目标精度
      - `EOS_SHIFT` — `real` / `0.00000000E+000 [eV]` — 开壳层本征值的常数平移
      - `EV_SHIFT` — `real` / `0.00000000E+000 [eV]` — 虚轨道本征值的常数平移
      - `KERNEL` — `enum` / `FULL` — 核的计算选项
      - `MIN_AMPLITUDE` — `real` / `5.00000000E-002` — 打印所需的最小激发振幅
      - `NLUMO` — `integer` / `-1` — 考虑的空轨道数
      - `NSTATES` — `integer` / `1` — 需要收敛的激发态数目
      - `RESTART` — `logical` / `F` — 若存在重启文件则续算 TDDFPT
      - `RKS_TRIPLETS` — `logical` / `F` — 是否用自旋非极化的 MO 计算三重态激发
      - `WFN_RESTART_FILE_NAME` — `string` — 波函数重启文件名，可含路径（续算用）
      - **`&DIPOLE_MOMENTS`**
        - `DIPOLE_FORM` — `enum` / `VELOCITY` — 偶极跃迁积分的形式
        - `REFERENCE` — `enum` / `COM` — 用长度形式偶极积分计算电偶极矩时的参考点
        - `REFERENCE_POINT` — `real[3]` / `[bohr]` — 用户自定义的参考点
      - **`&PRINT`**
        - **`&FORCES`**
          - `LIST` — `integer[ ]` — 要做受力计算的状态列表
          - `THRESHOLD` — `real` / `0.00000000E+000` — 筛掉态的振子强度阈值
        - **`&NAMD_PRINT`**
          - `PRINT_PHASES` — `logical` / `F` — 是否打印占据与虚轨道的相位
      - **`&STDA`**
        - `DO_EWALD` — `logical` / `F` — 库仑相互作用是否使用 Ewald 方法
        - `FRACTION` — `real` / `0.00000000E+000` — 核中所用 TB Hartree-Fock 交换的比例
        - `MATAGA_NISHIMOTO_CEXP` — `real` / `-9.90000000E+001` — Mataga-Nishimoto 库仑式（alpha）所用指数
        - `MATAGA_NISHIMOTO_XEXP` — `real` / `-9.90000000E+001` — Mataga-Nishimoto 交换式（beta）所用指数
  - **`&QMMM`**
    - `E_COUPL` — `enum` / `NONE` — 静电相互作用所用的 QM-MM 耦合模型
    - **`&IMAGE_CHARGE`**
      - `DETERM_COEFF` — `enum` / `CALC_MATRIX` — 像电荷系数的确定方式
      - `EXT_POTENTIAL` — `real` / `0.00000000E+000 [volt]` — 施加到金属电极上的外势
      - `IMAGE_MATRIX_METHOD` — `enum` / `MME` — 像电荷矩阵的计算方法
      - `MM_ATOM_LIST` — `integer[ ]` — 携带诱导高斯电荷的 MM 原子列表
      - `RESTART_IMAGE_MATRIX` — `logical` / `F` — 是否重启像电荷矩阵
      - `WIDTH` — `real` / `3.00000000E+000 [angstrom^-2]` — 每个 MM 原子所带（诱导）高斯电荷分布的宽度
  - **`&RESCALE_FORCES`**
    - `MAX_FORCE` — `real` / `4.21648784E-002 [bohr^-1*hartree]` — 收敛判据：当前构型的最大力分量
  - **`&SUBSYS`**
    - **`&CELL`**
      - `ABC` — `real[3]` / `[angstrom]` — 晶胞向量 A、B、C 的长度
      - `ALPHA_BETA_GAMMA` — `real[3]` / `9.00000000E+001 9.00000000E+001 9.00000000E+001 [deg]` — 使用 ABC 时，向量 A、B、C 之间的夹角（度）
      - `PERIODIC` — `enum` / `XYZ` — 施加周期性边界条件（PBC）的方向
      - `SYMMETRY` — `enum` / `NONE` — 是否利用对称性减少 k 点数
    - **`&KIND`** ◆ — 按元素种类给基组、赝势与初始磁矩
      - `BASIS_SET` — `string[ ]` — 该原子种类所用的高斯基组
      - `GHOST` — `logical` / `F` — 是否把该种类的所有原子当作鬼原子（只保留基组、不带电子）
      - `LEBEDEV_GRID` — `integer` / `50` — GAPW：该种类原子中心积分所用的角向 Lebedev 网格大小
      - `MAGNETIZATION` — `real` / `0.00000000E+000` — 原子初猜所用的磁化
      - `PAO_BASIS_SIZE` — `integer` / `0` — 极化原子轨道基所用的块大小
      - `POTENTIAL` — `string[ ]` — 该原子种类所用赝势的类型与名字
      - `RADIAL_GRID` — `integer` / `50` — GAPW：该种类原子中心积分所用的径向网格点数
      - **`&DFT_PLUS_U`** ◆ — DFT+U：给该元素指定角动量 L 与有效 U
      - **`&PAO_DESCRIPTOR`**
        - `BETA` — `real` / `1.00000000E+000` — 高斯势项的指数
        - `SCREENING` — `real` / `2.00000000E-001` — 高斯屏蔽项的指数
      - **`&PAO_POTENTIAL`**
        - `BETA` — `real` / `1.00000000E+000` — 高斯势项的指数
    - **`&TOPOLOGY`**
      - `CONN_FILE_NAME` — `string` — 分子连接性文件名
- **`&GLOBAL`** ◆ — 任务类型、项目名、并行与输出等全局设置
  - `DLAF_CHOLESKY_N_MIN` — `integer` / `1024` — Matrix size 达到该值以上才使用 DLA-Future 的 Cholesky 分解
  - `DLAF_NEIGVEC_MIN` — `integer` / `1024` — 本征向量数达到该值以上才使用 DLA-Future 的特征求解器
  - `PREFERRED_CHOLESKY_LIBRARY` — `enum` / `SCALAPACK` — 指定使用哪个 Cholesky 分解库
  - `PREFERRED_DIAG_LIBRARY` — `enum` / `ELPA` — 指定使用哪个对角化库
  - `PRINT_LEVEL` — `enum` / `MEDIUM` — 主日志输出详细程度
  - `PROJECT_NAME` — `string` / `PROJECT` — 项目名；所有输出文件都以此为前缀
  - `RUN_TYPE` — `enum` / `ENERGY_FORCE` — 顶层任务类型：单点能、能量+受力、分子动力学、几何优化等
  - `WALLTIME` — `string` — 本次运行的最长执行时间，超时 CP2K 会尽量干净收尾
- **`&MOTION`**
  - **`&BAND`** ◆ — NEB 微动弹性带；两端点用 &REPLICA 给出
    - **`&CONVERGENCE_CONTROL`** ◆ — NEB 的收敛判据
    - **`&OPTIMIZE_BAND`** ◆ — 路径优化器选择（DIIS/SD/MD）
      - `OPT_TYPE` — `enum` / `DIIS` — 路径优化所用的优化器类型
  - **`&CELL_OPT`** ◆ — 原子与晶胞同时优化（变胞）；与 &GEO_OPT 二选一
    - `CONSTRAINT` — `enum` / `NONE` — 通过固定指定晶胞分量来约束压强张量
    - `EXTERNAL_PRESSURE` — `real[ ]` / `1.00000000E+002 0.00000000E+000 0.00000000E+000 0.00000000E+000 1.00000000E+002 0.00000000E+000 0.00000000E+000 0.00000000E+000 1.00000000E+002 [bar]` — 变胞过程中施加的外压（1 个值或完整 9 个分量）
    - `KEEP_ANGLES` — `logical` / `F` — 保持晶胞向量间夹角不变，只允许长度变化
    - `KEEP_SPACE_GROUP` — `logical` / `F` — 识别体系空间群并在优化过程中保持
    - `KEEP_SYMMETRY` — `logical` / `F` — 在变胞过程中保持 SUBSYS/CELL 里指定的初始晶胞对称性
    - `KEEP_VOLUME` — `logical` / `F` — 变胞过程中保持晶胞体积不变
    - `OPTIMIZER` — `enum` / `BFGS` — 几何优化所用的方法
    - `PRESSURE_TOLERANCE` — `real` / `1.00000000E+002 [bar]` — 变胞过程中压强相对外压需要达到的容差
    - **`&BFGS`** ◆ — BFGS 优化器参数（信赖域、模型 Hessian）
  - **`&CONSTRAINT`**
    - **`&COLLECTIVE`**
      - `INTERMOLECULAR` — `logical` / `F` — 该约束/限制是否为分子间
      - `TARGET_GROWTH` — `real` / `0.00000000E+000 [internal_cp2k]` — MD 过程中受约束集合变量目标值的增长速率
      - `TARGET_LIMIT` — `real` / `[internal_cp2k]` — 受约束集合变量目标值的增长上限
    - **`&FIXED_ATOMS`**
      - `COMPONENTS_TO_FIX` — `enum` / `XYZ` — 要固定的分数坐标分量（X/Y/Z 或其组合）
      - `LIST` — `integer[ ]` — 要冻结的原子列表
  - **`&DRIVER`**
    - `HOST` — `string` / `localhost` — i-PI 服务器的主机名
    - `PORT` — `integer` / `12345` — i-PI 服务器的端口号
    - `UNIX` — `logical` / `F` — 是否使用 UNIX socket 而非 INET socket
  - **`&FREE_ENERGY`**
    - **`&METADYN`**
      - `NT_HILLS` — `integer` / `30` — 相邻两个高斯山之间允许的最大 MD 步间隔
      - `WW` — `real` / `1.00000000E-001 [hartree]` — 所撒高斯山的高度
      - **`&METAVAR`**
        - `SCALE` — `real` / `[internal_cp2k]` — 后续集合变量的缩放因子
  - **`&GEO_OPT`** ◆ — 固定晶胞的原子位置优化；与 &CELL_OPT 二选一
    - `KEEP_SPACE_GROUP` — `logical` / `F` — 识别体系空间群并在优化过程中保持
    - `MAX_DR` — `real` / `3.00000000E-003 [bohr]` — 收敛判据：与上一步之间的最大几何变化
    - `MAX_FORCE` — `real` / `4.50000000E-004 [bohr^-1*hartree]` — 收敛判据：当前构型的最大力分量
    - `MAX_ITER` — `integer` / `200` — 几何优化的最大步数
    - `OPTIMIZER` — `enum` / `BFGS` — 几何优化所用的方法
    - `RMS_DR` — `real` / `1.50000000E-003 [bohr]` — 收敛判据：与上一步之间的几何变化均方根
    - `RMS_FORCE` — `real` / `3.00000000E-004 [bohr^-1*hartree]` — 收敛判据：当前构型的力均方根
    - `TYPE` — `enum` / `MINIMIZATION` — 几何优化的类型（找极小点 / 找过渡态）
    - **`&BFGS`** ◆ — BFGS 优化器参数（信赖域、模型 Hessian）
      - `TRUST_RADIUS` — `real` / `2.50000000E-001 [angstrom]` — BFGS 所用的信赖域半径
      - `USE_MODEL_HESSIAN` — `logical` / `T` — 用模型 Hessian 作为初猜，而不是单位矩阵
    - **`&CG`**
      - **`&LINE_SEARCH`**
        - `TYPE` — `enum` / `GOLD` — CG 优化器所用的一维线搜索算法
        - **`&2PNT`**
          - `MAX_ALLOWED_STEP` — `real` / `2.50000000E-001 [internal_cp2k]` — 线搜索单步的最大允许值
        - **`&GOLD`**
          - `INITIAL_STEP` — `real` / `2.00000000E-001 [internal_cp2k]` — 初始步长
    - **`&LBFGS`**
      - `PRINT_LEVEL` — `enum` / `LOW` — LBFGS 算法的输出详细程度
      - `TRUST_RADIUS` — `real` / `-5.29177209E-001 [angstrom]` — LBFGS 所用的信赖域半径
      - `WANTED_PROJ_GRADIENT` — `real` / `1.00000000E-016 [internal_cp2k]` — 收敛判据（覆盖通用判据）：投影梯度的目标范数阈值
      - `WANTED_REL_F_ERROR` — `real` / `1.00000000E-016 [internal_cp2k]` — 收敛判据（覆盖通用判据）：目标函数的相对误差阈值
  - **`&MC`**
    - `BOX2_FILE_NAME` — `string` — GEMC 时另一个盒子的输入文件名
    - `ENSEMBLE` — `enum` / `TRADITIONAL` — 模拟类型
    - `LBIAS` — `logical` / `F` — 是否用不同势做预采样
    - `LSTOP` — `logical` / `F` — nstep 按步而不是按循环计
    - `NSTEP` — `integer` / `100` — MC 循环次数
    - `RESTART` — `logical` / `F` — 是否从重启文件读取初始构型
  - **`&MD`** ◆ — 从头算分子动力学；系综由 ENSEMBLE 决定
    - `ANGVEL_TOL` — `real` / `[au_t^-1*bohr]` — 允许的角速度上限
    - `ANGVEL_ZERO` — `logical` / `F` — 是否把初始角速度置零
    - `COMVEL_TOL` — `real` / `[au_t^-1*bohr]` — 允许的质心速度上限
    - `ENSEMBLE` — `enum` / `NVE` — MD 传播所用的系综/积分器
    - `INITIALIZATION_METHOD` — `enum` / `DEFAULT` — MD 初始化所用的方式
    - `MAX_STEPS` — `integer` / `1000000000` — 要跑的 MD 步数（从第 1 步起算）
    - `STEPS` — `integer` / `3` — 要跑的 MD 步数（从 step_start_val 起算）
    - `TEMPERATURE` — `real` / `3.00000000E+002 [K]` — 温度（K）：初始化速度，以及 NVT/NPT 的目标温度
    - `TEMP_TOL` — `real` / `0.00000000E+000 [K]` — 全局温度相对目标温度允许的最大偏差，超过就重新标定
    - `TIMESTEP` — `real` / `5.00000000E-001 [fs]` — 积分步长（用 RESPA 时指大的那个步长）
    - **`&BAROSTAT`** ◆ — 控压（NPT 必需）
      - `PRESSURE` — `real` / `0.00000000E+000 [bar]` — 初始/目标压强
      - `TIMECON` — `real` / `1.00000000E+003 [fs]` — 恒温/恒压器的时间常数
      - `VIRIAL` — `enum` / `XYZ` — 维里的处理方式（NPT_F 下可屏蔽部分分量以只放松某些方向）
    - **`&LANGEVIN`**
      - `GAMMA` — `real` / `0.00000000E+000 [fs^-1]` — Langevin 动力学的摩擦系数
    - **`&THERMAL_REGION`**
      - `DO_LANGEVIN_DEFAULT` — `logical` / `F` — ENSEMBLE=LANGEVIN 时，未定义在控温区域内的原子是否也做 Langevin
      - **`&DEFINE_REGION`**
        - `DO_LANGEVIN` — `logical` / `T` — ENSEMBLE=LANGEVIN 时，该控温区域内的原子是否做 Langevin
        - `LIST` — `integer[ ]` — 属于该区域的原子列表
        - `TEMPERATURE` — `real` / `0.00000000E+000 [K]` — 用于初始化该区域原子速度的温度
    - **`&THERMOSTAT`** ◆ — 控温（NVT 必需）
      - `TYPE` — `enum` / `NOSE` — 恒温系综所用的控温器
      - **`&CSVR`**
        - `TIMECON` — `real` / `1.00000000E+003 [fs]` — 恒温/恒压器的时间常数
  - **`&PRINT`** ◆ — 轨迹、重启文件、收尾结构的输出控制
    - **`&FINAL_STRUCTURE`** ◆ — 收尾结构（默认同时输出 xyz 与 cif）
    - **`&RESTART`** ◆ — 重启文件（续算必需）
    - **`&TRAJECTORY`** ◆ — 轨迹文件（格式、单位、文件名）
- **`&VIBRATIONAL_ANALYSIS`**
  - `NPROC_REP` — `integer` / `1` — 每个 replica 使用的进程数

## 附录：按名字索引

同一个名字常出现在多个段（例如 `EPS_SCF` 在 SCF、OUTER_SCF、LS_SCF 都有）。下表列出每个 ⭐ 名字出现在哪些段，便于判断「我改的是不是那个」。

| 参数名 | 出现段数 | 所在段 |
|---|---|---|
| `ABC` | 1 | `CELL` |
| `ACCURACY` | 1 | `TBLITE` |
| `ADDED_MOS` | 2 | `WANNIER90`, `SCF` |
| `ADJUST_SIZE` | 1 | `BECKE_CONSTRAINT` |
| `ADMM_TYPE` | 1 | `AUXILIARY_DENSITY_MATRIX_METHOD` |
| `ALGORITHM` | 2 | `DIAGONALIZATION`, `OT` |
| `ALPHA_BETA_GAMMA` | 1 | `CELL` |
| `ANGVEL_TOL` | 1 | `MD` |
| `ANGVEL_ZERO` | 1 | `MD` |
| `AO_EXPORT_TYPE` | 1 | `MO_KP` |
| `APPEND` | 1 | `STM` |
| `APPLY_DELTA_PULSE` | 1 | `REAL_TIME_PROPAGATION` |
| `ATOMIC_RADII` | 1 | `BECKE_CONSTRAINT` |
| `ATOMS` | 5 | `ATOM_GROUP`, `ACE`, `DEEPMD`, `MACE`, `NEQUIP` |
| `ATOMS_DEEPMD_TYPE` | 1 | `DEEPMD` |
| `ATOM_COEF` | 1 | `CONSTRAINT` |
| `ATOM_LIST` | 2 | `CONSTRAINT`, `SLAB_SAMPLING` |
| `AUTO_BASIS` | 1 | `DFT` |
| `AUTO_RMAX_SCALE` | 1 | `SPHERE_SAMPLING` |
| `AUTO_RMIN_SCALE` | 1 | `SPHERE_SAMPLING` |
| `AUTO_VDW_RADII_TABLE` | 1 | `SPHERE_SAMPLING` |
| `BASIS_SET` | 1 | `KIND` |
| `BASIS_SET_FILE_NAME` | 1 | `DFT` |
| `BETA` | 2 | `PAO_DESCRIPTOR`, `PAO_POTENTIAL` |
| `BIAS` | 1 | `STM` |
| `BOUNDARY_CONDITIONS` | 1 | `IMPLICIT` |
| `BOX2_FILE_NAME` | 1 | `MC` |
| `BSE_DIAG_METHOD` | 1 | `BSE` |
| `CARTESIAN` | 2 | `MO`, `TREXIO` |
| `CARTESIAN_OVERLAP` | 1 | `MO` |
| `CAVITY_CONFINE` | 1 | `BECKE_CONSTRAINT` |
| `CHARGE` | 1 | `DFT` |
| `CHECK_ATOMIC_CHARGES` | 1 | `XTB` |
| `COEFF` | 1 | `ATOM_GROUP` |
| `COEFFICIENTS` | 1 | `MO` |
| `COLORING_METHOD` | 1 | `KG_METHOD` |
| `COMPONENTS` | 1 | `PDOS` |
| `COMPONENTS_TO_FIX` | 1 | `FIXED_ATOMS` |
| `COMVEL_TOL` | 1 | `MD` |
| `CONN_FILE_NAME` | 1 | `TOPOLOGY` |
| `CONSTRAINT` | 1 | `CELL_OPT` |
| `CONSTRAINT_TYPE` | 1 | `ATOM_GROUP` |
| `CONVERGENCE` | 1 | `TDDFPT` |
| `COULOMB_INTERACTION` | 1 | `XTB` |
| `COULOMB_LR` | 1 | `XTB` |
| `CUBE_FILES` | 2 | `NTO_ANALYSIS`, `NTO_ANALYSIS` |
| `CUTOFF` | 1 | `MGRID` |
| `CUTOFF_RADIUS_RI` | 1 | `GW` |
| `CUTOFF_TYPE` | 1 | `BECKE_CONSTRAINT` |
| `C_OS` | 1 | `GW2X` |
| `C_SS` | 1 | `GW2X` |
| `DAMPING` | 1 | `FT` |
| `DEBUG_FULL_KPOINT_SYMMETRY` | 1 | `KPOINTS` |
| `DELTA_E` | 1 | `DOS` |
| `DELTA_PULSE_DIRECTION` | 1 | `REAL_TIME_PROPAGATION` |
| `DELTA_PULSE_SCALE` | 1 | `REAL_TIME_PROPAGATION` |
| `DENSITY_PROPAGATION` | 1 | `REAL_TIME_PROPAGATION` |
| `DETERM_COEFF` | 1 | `IMAGE_CHARGE` |
| `DIPOLE_FORM` | 1 | `DIPOLE_MOMENTS` |
| `DLAF_CHOLESKY_N_MIN` | 1 | `GLOBAL` |
| `DLAF_NEIGVEC_MIN` | 1 | `GLOBAL` |
| `DLB` | 1 | `MIXED_CDFT` |
| `DOT_PRODUCT_BLKSIZE` | 1 | `CANONICAL_GRADIENTS` |
| `DO_EWALD` | 2 | `XTB`, `STDA` |
| `DO_LANGEVIN` | 1 | `DEFINE_REGION` |
| `DO_LANGEVIN_DEFAULT` | 1 | `THERMAL_REGION` |
| `DO_NONBONDED` | 1 | `XTB` |
| `ELECTRONIC_TEMPERATURE` | 1 | `SMEAR` |
| `ENERGIES` | 2 | `MO`, `OT` |
| `ENERGY_CUTOFF_EMPTY` | 1 | `BSE` |
| `ENERGY_CUTOFF_OCC` | 1 | `BSE` |
| `ENERGY_UNIT` | 1 | `CURVE` |
| `ENERGY_ZERO` | 1 | `CURVE` |
| `ENSEMBLE` | 2 | `MC`, `MD` |
| `EOS_SHIFT` | 1 | `TDDFPT` |
| `EPSFIT` | 1 | `QS` |
| `EPSRHO0` | 1 | `QS` |
| `EPSSVD` | 1 | `QS` |
| `EPS_CANONICAL` | 1 | `CANONICAL_GRADIENTS` |
| `EPS_DEFAULT` | 1 | `QS` |
| `EPS_FILTER` | 5 | `RI`, `LS_SCF`, `XAS_TDP`, `RI`, `GW` |
| `EPS_GW2X` | 1 | `GW2X` |
| `EPS_ITER` | 1 | `REAL_TIME_PROPAGATION` |
| `EPS_JACOBI` | 1 | `DIAGONALIZATION` |
| `EPS_PAO` | 1 | `PAO` |
| `EPS_PGF_ORB` | 1 | `RI` |
| `EPS_PGF_XAS` | 1 | `XAS_TDP` |
| `EPS_SCF` | 3 | `LS_SCF`, `OUTER_SCF`, `SCF` |
| `EPS_SYMMETRY` | 1 | `KPOINTS` |
| `EPS_X` | 1 | `BSE` |
| `ERI_METHOD` | 1 | `INTEGRALS` |
| `ETA_LIST` | 1 | `BSE_SPECTRUM` |
| `EV_SHIFT` | 1 | `TDDFPT` |
| `EXCH_CORRECTION_FUNC` | 1 | `AUXILIARY_DENSITY_MATRIX_METHOD` |
| `EXCITATIONS` | 1 | `XAS_TDP` |
| `EXCLUDE_BANDS` | 1 | `WANNIER90` |
| `EXP_ACCURACY` | 1 | `REAL_TIME_PROPAGATION` |
| `EXTERNAL_DENSITY_FILE_NAME` | 1 | `SCF` |
| `EXTERNAL_PRESSURE` | 1 | `CELL_OPT` |
| `EXTRAPOLATION` | 1 | `QS` |
| `EXTRAPOLATION_ORDER` | 1 | `QS` |
| `EXT_POTENTIAL` | 1 | `IMAGE_CHARGE` |
| `E_COUPL` | 1 | `QMMM` |
| `E_MAX` | 1 | `PADE` |
| `E_MIN` | 1 | `PADE` |
| `E_STEP` | 1 | `PADE` |
| `FILENAME` | 1 | `TREXIO` |
| `FIT_E_MAX` | 1 | `PADE` |
| `FIT_E_MIN` | 1 | `PADE` |
| `FORCE_STATES` | 1 | `MIXED_CDFT` |
| `FRACTION` | 1 | `STDA` |
| `FRAGMENT_CONSTRAINT` | 1 | `ATOM_GROUP` |
| `FULL_KPOINT_GRID` | 1 | `TREXIO` |
| `FUNCTION` | 1 | `GENPOT` |
| `GAMMA` | 1 | `LANGEVIN` |
| `GAMMA_CENTERED` | 1 | `KPOINTS` |
| `GAUSSIAN_SHAPE` | 1 | `HIRSHFELD_CONSTRAINT` |
| `GFN_TYPE` | 1 | `XTB` |
| `GHOST` | 1 | `KIND` |
| `GP_SCALE` | 1 | `MACHINE_LEARNING` |
| `GRID` | 1 | `XAS_TDP` |
| `GROUP_SIZE` | 1 | `WF_CORRELATION` |
| `GTO_KIND` | 1 | `MO_MOLDEN` |
| `HOMO_LIST` | 2 | `MO_CUBES`, `MO_OPENPMD` |
| `HOST` | 1 | `DRIVER` |
| `IGNORE_CONVERGENCE_FAILURE` | 1 | `SCF` |
| `IMAGE_MATRIX_METHOD` | 1 | `IMAGE_CHARGE` |
| `INITIALIZATION_METHOD` | 1 | `MD` |
| `INITIAL_STEP` | 1 | `GOLD` |
| `INITIAL_WFN` | 1 | `REAL_TIME_PROPAGATION` |
| `INTEGER_TOTAL_CHARGE` | 1 | `RESP` |
| `INTERMOLECULAR` | 1 | `COLLECTIVE` |
| `INVERSION_SYMMETRY_ONLY` | 1 | `KPOINTS` |
| `JACOBIAN_FREQ` | 1 | `CDFT_OPT` |
| `KEEP_ANGLES` | 1 | `CELL_OPT` |
| `KEEP_SPACE_GROUP` | 2 | `CELL_OPT`, `GEO_OPT` |
| `KEEP_SYMMETRY` | 1 | `CELL_OPT` |
| `KEEP_VOLUME` | 1 | `CELL_OPT` |
| `KERNEL` | 1 | `TDDFPT` |
| `KPOINT` | 1 | `KPOINTS` |
| `KPOINTS` | 1 | `DOS` |
| `KPOINTS_SOURCE` | 1 | `WANNIER90` |
| `KP_NGROUPS` | 1 | `RI` |
| `KP_RI_MEMORY_ESTIMATE` | 1 | `PRINT` |
| `KP_RI_PROGRESS_BAR` | 1 | `PRINT` |
| `KP_USE_DELTA_P` | 1 | `RI` |
| `LAMBDA` | 1 | `MIXED_CDFT` |
| `LBIAS` | 1 | `MC` |
| `LEBEDEV_GRID` | 1 | `KIND` |
| `LENGTH` | 1 | `SLAB_SAMPLING` |
| `LINESEARCH` | 1 | `OT` |
| `LINPOT_REGULARIZATION_DELTA` | 1 | `PAO` |
| `LIST` | 3 | `FORCES`, `FIXED_ATOMS`, `DEFINE_REGION` |
| `LOWDIN` | 1 | `MIXED_CDFT` |
| `LRI_OVERLAP_MATRIX` | 1 | `LRIGPW` |
| `LSTOP` | 1 | `MC` |
| `MAGNETIZATION` | 1 | `KIND` |
| `MARK_GHOST` | 1 | `MO_MOLDEN` |
| `MATAGA_NISHIMOTO_CEXP` | 1 | `STDA` |
| `MATAGA_NISHIMOTO_XEXP` | 1 | `STDA` |
| `MAT_EXP` | 1 | `REAL_TIME_PROPAGATION` |
| `MAX_ALLOWED_STEP` | 1 | `2PNT` |
| `MAX_CONDITION_NUM` | 1 | `LRIGPW` |
| `MAX_CYCLES` | 1 | `PAO` |
| `MAX_DR` | 1 | `GEO_OPT` |
| `MAX_FILE_SIZE_MB` | 1 | `MO_CUBES` |
| `MAX_FORCE` | 2 | `RESCALE_FORCES`, `GEO_OPT` |
| `MAX_GW2X_ITER` | 1 | `GW2X` |
| `MAX_ITER` | 2 | `REAL_TIME_PROPAGATION`, `GEO_OPT` |
| `MAX_MEMORY` | 2 | `MEMORY`, `MEMORY` |
| `MAX_PAO` | 1 | `PAO` |
| `MAX_PARALLEL_COMM` | 1 | `CANONICAL_GRADIENTS` |
| `MAX_SCF` | 2 | `SCF`, `OUTER_SCF` |
| `MAX_STEPS` | 1 | `MD` |
| `MD` | 1 | `EACH` |
| `MEMORY_CUT` | 1 | `RI` |
| `MEMORY_PER_PROC` | 2 | `GW`, `BSE` |
| `METHOD` | 6 | `FORCE_EVAL`, `LINE_SEARCH`, `QS`, `TBLITE`, `MIXING`, `SMEAR` |
| `MINIMIZER` | 1 | `OT` |
| `MIN_AMPLITUDE` | 1 | `TDDFPT` |
| `MIXING` | 1 | `PAO` |
| `MIXING_TYPE` | 1 | `MIXED` |
| `MM_ATOM_LIST` | 1 | `IMAGE_CHARGE` |
| `MODEL_TYPE` | 1 | `NEQUIP` |
| `MO_INDEX_RANGE` | 1 | `MO` |
| `MP_GRID` | 1 | `WANNIER90` |
| `MULTIPLICITY` | 1 | `DFT` |
| `NGRIDS` | 1 | `MGRID` |
| `NGROUPS` | 1 | `MIXED` |
| `NHOMO` | 2 | `MO_CUBES`, `MO_OPENPMD` |
| `NLUMO` | 6 | `DOS`, `MO_CUBES`, `MO_MOLDEN`, `MO_OPENPMD`, `STM`, `TDDFPT` |
| `NPROC_REP` | 1 | `VIBRATIONAL_ANALYSIS` |
| `NSTATES` | 1 | `TDDFPT` |
| `NSTEP` | 1 | `MC` |
| `NT_HILLS` | 1 | `METADYN` |
| `NUM_EXC_EN` | 1 | `BSE_ITERAT` |
| `NUM_PRINT_EXC` | 1 | `BSE` |
| `NUM_PRINT_EXC_DESCR` | 1 | `BSE` |
| `NUM_TIME_FREQ_POINTS` | 1 | `GW` |
| `N_SEARCH` | 1 | `DONOR_STATES` |
| `OCCUPATION_NUMBERS` | 1 | `MO` |
| `OCCUPATION_PRECONDITIONER` | 1 | `OT` |
| `OPENPMD_CFG` | 1 | `MO_OPENPMD` |
| `OPENPMD_CFG_FILE` | 1 | `MO_OPENPMD` |
| `OPTIMIZER` | 3 | `OUTER_SCF`, `CELL_OPT`, `GEO_OPT` |
| `OPT_TYPE` | 1 | `OPTIMIZE_BAND` |
| `PAO_BASIS_SIZE` | 1 | `KIND` |
| `PARALLEL_BUILD` | 1 | `MIXED_CDFT` |
| `PARALLEL_GROUP_SIZE` | 1 | `KPOINTS` |
| `PARAM` | 1 | `TBLITE` |
| `PARAMETERS` | 1 | `GENPOT` |
| `PARAM_FILE_NAME` | 1 | `PARAMETER` |
| `PARAM_FILE_PATH` | 1 | `PARAMETER` |
| `PARM_FILE_NAME` | 1 | `FORCEFIELD` |
| `PERIODIC` | 3 | `POISSON`, `REAL_TIME_PROPAGATION`, `CELL` |
| `POISSON_SOLVER` | 1 | `POISSON` |
| `PORT` | 1 | `DRIVER` |
| `POTENTIAL` | 1 | `KIND` |
| `POTENTIAL_FILE_NAME` | 1 | `DFT` |
| `POT_FILE_NAME` | 3 | `ACE`, `MACE`, `NEQUIP` |
| `PRECONDITIONER` | 1 | `OT` |
| `PREFERRED_CHOLESKY_LIBRARY` | 1 | `GLOBAL` |
| `PREFERRED_DIAG_LIBRARY` | 1 | `GLOBAL` |
| `PRESSURE` | 1 | `BAROSTAT` |
| `PRESSURE_TOLERANCE` | 1 | `CELL_OPT` |
| `PRINT_LEVEL` | 2 | `GLOBAL`, `LBFGS` |
| `PRINT_PHASES` | 1 | `NAMD_PRINT` |
| `PROGRESSION_FACTOR` | 1 | `MGRID` |
| `PROJECT_NAME` | 1 | `GLOBAL` |
| `PSEUDO_CANONICAL` | 1 | `GW2X` |
| `QUADRATURE_POINTS` | 1 | `RI_RPA` |
| `RADIAL_GRID` | 1 | `KIND` |
| `RANGE` | 1 | `SLAB_SAMPLING` |
| `REFERENCE` | 1 | `DIPOLE_MOMENTS` |
| `REFERENCE_POINT` | 1 | `DIPOLE_MOMENTS` |
| `REF_ENERGY` | 1 | `STM` |
| `REF_MO_INDEX` | 1 | `PROJECTION_MO` |
| `REGULARIZATION_RI` | 1 | `GW` |
| `REL_CUTOFF` | 1 | `MGRID` |
| `RESTART` | 2 | `TDDFPT`, `MC` |
| `RESTART_IMAGE_MATRIX` | 1 | `IMAGE_CHARGE` |
| `RESTART_WRITE` | 1 | `LS_SCF` |
| `RESTRAIN_HEAVIES_STRENGTH` | 1 | `RESP` |
| `RESTRAIN_HEAVIES_TO_ZERO` | 1 | `RESP` |
| `REUSE_SCF_MOS` | 2 | `TREXIO`, `WANNIER90` |
| `RI_METRIC` | 2 | `RI`, `RI` |
| `RI_REGION` | 1 | `KERNEL` |
| `RKS_TRIPLETS` | 1 | `TDDFPT` |
| `RMAX` | 1 | `SPHERE_SAMPLING` |
| `RMAX_KIND` | 1 | `SPHERE_SAMPLING` |
| `RMIN` | 1 | `SPHERE_SAMPLING` |
| `RMIN_KIND` | 1 | `SPHERE_SAMPLING` |
| `RMS_DR` | 1 | `GEO_OPT` |
| `RMS_FORCE` | 1 | `GEO_OPT` |
| `ROTATION` | 1 | `OT` |
| `RSE` | 1 | `RI_RPA` |
| `RUN_TYPE` | 1 | `GLOBAL` |
| `SCALE` | 1 | `METAVAR` |
| `SCALE_RPA` | 1 | `RI_RPA` |
| `SCALE_S` | 1 | `WF_CORRELATION` |
| `SCALE_T` | 1 | `WF_CORRELATION` |
| `SCF_GUESS` | 1 | `SCF` |
| `SCHEME` | 1 | `KPOINTS` |
| `SCREENING` | 1 | `PAO_DESCRIPTOR` |
| `SCREEN_ON_INITIAL_P` | 1 | `SCREENING` |
| `SELF_CONSISTENCY` | 1 | `GW` |
| `SHAPE_FUNCTION` | 2 | `HIRSHFELD`, `HIRSHFELD_CONSTRAINT` |
| `SHG_LRI_INTEGRALS` | 1 | `LRIGPW` |
| `SIGMA` | 1 | `SMEAR` |
| `SORT_BASIS` | 1 | `DFT` |
| `SPIN_CONFIG` | 1 | `BSE` |
| `SPIN_ORBIT_COUPLING` | 1 | `XAS_TDP` |
| `START_TIME` | 1 | `FT` |
| `STEPS` | 1 | `MD` |
| `STRENGTH` | 2 | `CDFT`, `RESTRAINT` |
| `STRESS_TENSOR` | 1 | `FORCE_EVAL` |
| `STRIDE` | 3 | `MO_CUBES`, `MO_OPENPMD`, `STM` |
| `SUM_ON_ALL_REF` | 1 | `PROJECTION_MO` |
| `SUM_ON_ALL_TD` | 1 | `PROJECTION_MO` |
| `SURF_DIRECTION` | 1 | `SLAB_SAMPLING` |
| `SYMMETRY` | 2 | `KPOINTS`, `CELL` |
| `SYMMETRY_BACKEND` | 1 | `KPOINTS` |
| `SYMMETRY_REDUCTION_METHOD` | 1 | `KPOINTS` |
| `TARGET` | 2 | `CDFT`, `CONSTRAINT` |
| `TARGET_GROWTH` | 1 | `COLLECTIVE` |
| `TARGET_LIMIT` | 1 | `COLLECTIVE` |
| `TB3_INTERACTION` | 1 | `XTB` |
| `TDA` | 1 | `BSE` |
| `TD_MO_INDEX` | 1 | `PROJECTION_MO` |
| `TEMPERATURE` | 2 | `MD`, `DEFINE_REGION` |
| `TEMP_TOL` | 1 | `MD` |
| `THRESHOLD` | 1 | `FORCES` |
| `TH_TORB` | 1 | `STM` |
| `TIMECON` | 2 | `BAROSTAT`, `CSVR` |
| `TIMESTEP` | 1 | `MD` |
| `TNADD_METHOD` | 1 | `KG_METHOD` |
| `TRUST_RADIUS` | 2 | `BFGS`, `LBFGS` |
| `TYPE` | 3 | `GEO_OPT`, `LINE_SEARCH`, `THERMOSTAT` |
| `TYPE_OF_CONSTRAINT` | 1 | `CDFT` |
| `UKS` | 1 | `DFT` |
| `UNITS` | 1 | `KPOINTS` |
| `UNIX` | 1 | `DRIVER` |
| `USE_BLOCH_PHASES` | 1 | `WANNIER90` |
| `USE_HALOGEN_CORRECTION` | 1 | `XTB` |
| `USE_MODEL_HESSIAN` | 1 | `BFGS` |
| `USE_REPEAT_METHOD` | 1 | `RESP` |
| `VALIDATE_REUSE_SCF_MOS` | 1 | `WANNIER90` |
| `VARIABLES` | 1 | `GENPOT` |
| `VERBOSE` | 1 | `KPOINTS` |
| `VIRIAL` | 1 | `BAROSTAT` |
| `WALLTIME` | 1 | `GLOBAL` |
| `WANNIER_FUNCTIONS` | 1 | `WANNIER90` |
| `WANTED_PROJ_GRADIENT` | 1 | `LBFGS` |
| `WANTED_REL_F_ERROR` | 1 | `LBFGS` |
| `WAVEFUNCTIONS` | 1 | `KPOINTS` |
| `WFN_OVERLAP` | 1 | `MIXED_CDFT` |
| `WFN_RESTART_FILE_NAME` | 2 | `DFT`, `TDDFPT` |
| `WIDTH` | 2 | `BROADEN`, `IMAGE_CHARGE` |
| `WRITE_CELL` | 1 | `MO_MOLDEN` |
| `WRITE_CUBE` | 1 | `MO_CUBES` |
| `WRITE_PSEUDO` | 1 | `MO_MOLDEN` |
| `WW` | 1 | `METADYN` |
| `XC_DERIV` | 1 | `XC_GRID` |
| `XPS_ONLY` | 1 | `GW2X` |

## 生成

中文说明维护在 [`tools/user_params_zh.py`](../tools/user_params_zh.py)。

```bash
python tools/make_user_params_zh.py          # 重新生成
python tools/make_user_params_zh.py --check  # 只校验是否最新
```
