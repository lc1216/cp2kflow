# CP2K 常用参数速查

覆盖：单点能 · SCF 详细控制 · 基础设置（基组/泛函）· 离子与单胞弛豫 · AIMD · NEB · 输出控制 · 自旋磁矩 · Hubbard(+U) · 多重态

本文件由 [`tools/make_cheatsheet.py`](../tools/make_cheatsheet.py) 生成；**参数的类型与默认值自动取自** [`CP2K_INPUT_REFERENCE.json`](CP2K_INPUT_REFERENCE.json)（源自 CP2K 官方手册），说明文字在生成脚本里维护。

> 全量层级树见 [`CP2K_INPUT_REFERENCE.txt`](CP2K_INPUT_REFERENCE.txt)；本文件只挑日常最常改的部分，方便照着写输入。
> 想知道「某个段里到底该关心哪几个参数」，看 [`USER_PARAMETERS.md`](USER_PARAMETERS.md)（手册标 ⭐ 的参数清单）。
> 表格里 `&XXX` 是**子段**，不带 `&` 的才是参数。

## 目录

1. [单点能（Single Point Energy）](#1-单点能single-point-energy)
2. [SCF 详细控制（&FORCE_EVAL/&DFT/&SCF）](#2-scf-详细控制force_evaldftscf)
3. [基础设置（&GLOBAL / &SUBSYS / 基组 / 泛函）](#3-基础设置global-subsys-基组-泛函)
4. [离子与单胞弛豫控制（&GEO_OPT / &CELL_OPT）](#4-离子与单胞弛豫控制geo_opt-cell_opt)
5. [AIMD（&MOTION/&MD 从头算分子动力学）](#5-aimdmotionmd-从头算分子动力学)
6. [NEB（&MOTION/&BAND 微动弹性带）](#6-nebmotionband-微动弹性带)
7. [输出文件控制（&PRINT 与 &EACH）](#7-输出文件控制print-与-each)
8. [自旋与磁矩（UKS / MAGNETIZATION / MULTIPLICITY）](#8-自旋与磁矩uks-magnetization-multiplicity)
9. [Hubbard（DFT+U / &DFT_PLUS_U）](#9-hubbarddftu-dft_plus_u)
10. [多重态与自旋态控制（MULTIPLICITY / MOM / ROKS / 线性响应）](#10-多重态与自旋态控制multiplicity-mom-roks-线性响应)

## 1. 单点能（Single Point Energy）

单点能 = 固定几何、只算一次能量。核心就一个开关 `RUN_TYPE`：
`ENERGY` 只算能量（最省），`ENERGY_FORCE`（默认）顺带算受力。
**注意默认是 `ENERGY_FORCE`**，做纯单点想省时间就显式写 `ENERGY`。

### `&GLOBAL`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `RUN_TYPE` | `enum`，默认 `ENERGY_FORCE` | 任务类型：`ENERGY` 单点能／`ENERGY_FORCE` 能量+受力（默认）／`GEO_OPT`／`CELL_OPT`／`MD`／`VIBRATIONAL_ANALYSIS` |
| `PROJECT_NAME` | `string`，默认 `PROJECT` | 项目名，决定所有输出文件的前缀 |
| `PRINT_LEVEL` | `enum`，默认 `MEDIUM` | 主日志详细度：`LOW`／`MEDIUM`（默认）／`HIGH`／`DEBUG` |
| `WALLTIME` | `string` | 墙钟上限，超时后 CP2K 会尽量干净地收尾 |
| `OUTPUT_FILE_NAME` | `string` | 指定主输出文件名（默认用 PROJECT_NAME） |

<sub>该段其余参数：`ALLTOALL_SGL`, `BLACS_GRID`, `BLACS_REPEATABLE`, `CALLGRAPH`, `CALLGRAPH_FILE_NAME`, `DIRECT_GENERALIZED_DIAGONALIZATION`, `DLAF_CHOLESKY_N_MIN`, `DLAF_NEIGVEC_MIN`, `ECHO_ALL_HOSTS`, `ECHO_INPUT`, `ELPA_COMPLEX_KERNEL`, `ELPA_KERNEL`, `ELPA_NEIGVEC_MIN`, `ELPA_ONE_STAGE`, `ELPA_PRINT`, `ELPA_QR`, `ENABLE_MPI_IO`, `EPS_CHECK_DIAG`, `FFTW_PLAN_TYPE`, `FFTW_WISDOM_FILE_NAME`, `FFT_POOL_SCRATCH_LIMIT`, `FLUSH_SHOULD_FLUSH`, `PREFERRED_CHOLESKY_LIBRARY`, `PREFERRED_DGEMM_LIBRARY`, `PREFERRED_DIAG_LIBRARY`, `PREFERRED_FFT_LIBRARY`, `PROGRAM_NAME`, `SAVE_MEM`, `SEED`, `TRACE`, `TRACE_MASTER`, `TRACE_MAX`, `TRACE_ROUTINES`</sub>

### `&FORCE_EVAL`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `METHOD` | `enum`，默认 `QS` | 能量/受力算法：`QS`（Quickstep，DFT/GPW，默认）／`FIST`（经典力场）／`QMMM`／`EIP`／`NNP` |
| `STRESS_TENSOR` | `enum`，默认 `NONE` | 应力张量算法：`NONE`（默认）／`ANALYTICAL`／`NUMERICAL`。算变胞/弹性常数要开 |

### `&FORCE_EVAL/&DFT（单点能最常改的几项）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `CHARGE` | `integer`，默认 `0` | 体系总电荷（整数），默认 0 |
| `MULTIPLICITY` | `integer`，默认 `0` | 自旋多重度 2S+1；0 表示让 CP2K 自己定（见第 7 节） |
| `UKS` | `logical`，默认 `F` | 是否用自旋极化（非限制性）计算；开自旋必须 `T` |
| `BASIS_SET_FILE_NAME` | `string`，默认 `BASIS_SET` | 基组文件（可多个，按顺序找） |
| `POTENTIAL_FILE_NAME` | `string`，默认 `POTENTIAL` | 赝势文件，默认 `POTENTIAL` |
| `WFN_RESTART_FILE_NAME` | `string` | 波函数重启文件，续算时用（省掉重新收敛） |
| `ROKS` | `logical`，默认 `F` | 限制性开壳层（ROKS），用于强关联/对称性破缺体系 |

<sub>该段其余参数：`AUTO_BASIS`, `CORE_CORR_DIP`, `EPS_U_J_LOOP`, `MAX_MTLR_LOOP`, `MTLR_REFERENCE_SCF`, `PLUS_U_METHOD`, `RELAX_MULTIPLICITY`, `SORT_BASIS`, `SUBCELLS`, `SURFACE_DIPOLE_CORRECTION`, `SURF_DIP_DIR`, `SURF_DIP_POS`, `SURF_DIP_SWITCH`</sub>

### `&FORCE_EVAL/&DFT/&MGRID（精度与代价的总开关）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `CUTOFF` | `real`，默认 `2.80000000E+002 [Ry]` | 平面波截断 [Ry]，**精度第一开关**；默认 280，收敛测试要扫它 |
| `REL_CUTOFF` | `real`，默认 `4.00000000E+001 [Ry]` | 网格相对截断 [Ry]，默认 40；配合 CUTOFF 一起收敛 |
| `NGRIDS` | `integer`，默认 `4` | 多重网格层数，默认 4 |
| `PROGRESSION_FACTOR` | `real`，默认 `3.00000000E+000` | 相邻网格间距比，默认 3.0 |

<sub>该段其余参数：`COMMENSURATE`, `MULTIGRID_CUTOFF`, `MULTIGRID_SET`, `REALSPACE`, `SKIP_LOAD_BALANCE_DISTRIBUTED`</sub>

### `&FORCE_EVAL/&DFT/&QS`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `METHOD` | `enum`，默认 `GPW` | GPW（默认）／GAPW（全电子/高精度）／MNDO 等半经验 |
| `EPS_DEFAULT` | `real`，默认 `1.00000000E-010` | 所有积分阈值的统一基准（默认 1e-10），改它等于整体调精度 |
| `EXTRAPOLATION` | `enum`，默认 `ASPC` | 波函数外推：`ASPC`（默认）/ `PS` / `FROZEN`，MD/优化里省 SCF |
| `EXTRAPOLATION_ORDER` | `integer`，默认 `3` | 外推阶数，默认 3 |

<sub>该段其余参数：`ALMO_SCF`, `ALPHA0_HARD`, `ALPHA_WEIGHTS`, `CLUSTER_EMBED_SUBSYS`, `CORE_PPL`, `DFET_EMBEDDED`, `DMFET_EMBEDDED`, `EMBED_CUBE_FILE_NAME`, `EMBED_RESTART_FILE_NAME`, `EMBED_SPIN_CUBE_FILE_NAME`, `EPSFIT`, `EPSISO`, `EPSRHO0`, `EPSSVD`, `EPS_CORE_CHARGE`, `EPS_CPC`, `EPS_FILTER_MATRIX`, `EPS_GVG_RSPACE`, `EPS_KG_ORB`, `EPS_PGF_ORB`, `EPS_PPL`, `EPS_PPNL`, `EPS_RHO`, `EPS_RHO_GSPACE`, `EPS_RHO_RSPACE`, `FORCE_PAW`, `GAPW_1C_BASIS`, `GAPW_ACCURATE_XCINT`, `HIGH_LEVEL_EMBED_SUBSYS`, `KG_METHOD`, `LADDN0`, `LMAXN0`, `LMAXN1`, `LS_SCF`, `MAX_RAD_LOCAL`, `MIN_PAIR_LIST_RADIUS`, `ORDER_WEIGHTS`, `PW_GRID`, `PW_GRID_BLOCKED`, `PW_GRID_LAYOUT`, `QUADRATURE`, `REF_EMBED_SUBSYS`, `STO_NG`, `TRANSPORT`</sub>

### 最小可跑示例

```text
&GLOBAL
  PROJECT_NAME   single_point
  RUN_TYPE       ENERGY            ! 只算单点能（默认是 ENERGY_FORCE）
  PRINT_LEVEL    MEDIUM
&END GLOBAL

&FORCE_EVAL
  METHOD   QS
  &DFT
    BASIS_SET_FILE_NAME   BASIS_MOLOPT
    POTENTIAL_FILE_NAME   POTENTIAL
    CHARGE                0
    UKS                   F           ! 闭壳层；开自旋就设 T
    &MGRID
      CUTOFF        400            ! Ry，按收敛测试结果定
      REL_CUTOFF    60
    &END MGRID
    &QS
      EPS_DEFAULT   1.0E-12
    &END QS
    &SCF
      SCF_GUESS   ATOMIC
      EPS_SCF     1.0E-6
      MAX_SCF     50
    &END SCF
    &XC
      &XC_FUNCTIONAL PBE          ! 泛函写在段名后面
      &END XC_FUNCTIONAL
    &END XC
  &END DFT
  &SUBSYS
    ! &CELL / &COORD / &KIND …
  &END SUBSYS
&END FORCE_EVAL
```

## 2. SCF 详细控制（&FORCE_EVAL/&DFT/&SCF）

SCF 是每次几何步里最贵的部分。先定**用哪个求解器**：
`&OT`（轨道变换，对大体系快且稳，默认不开）或传统对角化 `&DIAGONALIZATION`。
**两者互斥不能用同一个 SCF**：给了 `&OT` 走 OT，否则走对角化。
OT 模式下 `&SMEAR`、部分对角化参数不生效。

### `&FORCE_EVAL/&DFT/&SCF`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `EPS_SCF` | `real`，默认 `1.00000000E-005` | **SCF 收敛阈值**（能量/密度变化），最常改；默认 1e-5，一般收紧到 1e-6 |
| `MAX_SCF` | `integer`，默认 `50` | SCF 最大迭代步数，默认 50；难收敛体系要加到 100~200 |
| `SCF_GUESS` | `enum`，默认 `ATOMIC` | 初始猜测：`ATOMIC`（默认）／`RESTART`（读 wfn）／`MOPAC`／`NONE`／`RANDOM`／`EXTERNAL_DENSITY` |
| `ADDED_MOS` | `string[ ]`，默认 `0` | 额外空轨道数；开 smearing 或算 DOS 时要加（默认 0） |
| `LEVEL_SHIFT` | `real`，默认 `0.00000000E+000 [hartree]` | 能级平移 [hartree]，金属/难收敛体系常用 0.1~0.5 |
| `EPS_DIIS` | `real`，默认 `1.00000000E-001` | 从第几步开始用 DIIS，默认 0.1 |
| `MAX_DIIS` | `integer`，默认 `4` | DIIS 子空间大小，默认 4 |
| `IGNORE_CONVERGENCE_FAILURE` | `logical`，默认 `F` | 没收敛也继续（默认 F，即报错终止） |
| `CHOLESKY` | `enum`，默认 `RESTORE` | 重叠矩阵求逆方式：`RESTORE`（默认）／`REDUCE`／`OFF` |
| `EPS_EIGVAL` | `real`，默认 `1.00000000E-005` | 丢弃重叠矩阵小本征值的阈值，默认 1e-5 |

<sub>该段其余参数：`EPS_LUMO`, `EPS_SCF_HISTORY`, `EXTERNAL_DENSITY_FILE_NAME`, `FORCE_SCF_CALCULATION`, `MAX_ITER_LUMO`, `MAX_SCF_HISTORY`, `NCOL_BLOCK`, `NROW_BLOCK`, `ROKS_F`, `ROKS_PARAMETERS`, `ROKS_SCHEME`</sub>

### `求解器一：&FORCE_EVAL/&DFT/&SCF/&OT（推荐大体系）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `logical`，默认 `F` | **段本身的值就是开关**：写 `&OT` 默认 T；要显式关闭写 `&OT F` |
| `MINIMIZER` | `enum`，默认 `CG` | 轨道最小化算法：`CG`（默认）／`DIIS`／`SD`／`BROYDEN`／`LBFGS` |
| `PRECONDITIONER` | `enum`，默认 `FULL_KINETIC` | 预条件子：`FULL_KINETIC`（默认，一般最好）／`FULL_SINGLE_INVERSE`／`FULL_ALL`／`NONE` |
| `ALGORITHM` | `enum`，默认 `STRICT` | `STRICT`（默认）／`IRAC`（迭代对角化，用于金属/小 gap） |
| `ENERGIES` | `logical`，默认 `F` | 是否输出 OT 的能量分解，调试用 |
| `LINESEARCH` | `enum`，默认 `2PNT` | 线搜索：`2PNT`（默认）／`3PNT`／`GOLD` |
| `ROTATION` | `logical`，默认 `F` | 是否同时优化轨道旋转（默认 F；开 smearing 时可开） |
| `STEPSIZE` | `real`，默认 `-1.00000000E+000` | 固定步长；-1 表示由线搜索决定 |
| `N_HISTORY_VEC` | `integer`，默认 `7` | DIIS/Broyden 历史向量数，默认 7 |
| `ENERGY_GAP` | `real`，默认 `-1.00000000E+000` | IRAC 用的能隙估计，默认 -1（自动） |
| `OCCUPATION_PRECONDITIONER` | `logical`，默认 `F` | 占据数预条件，金属体系有时有帮助 |

<sub>该段其余参数：`BROYDEN_ADAPTIVE_SIGMA`, `BROYDEN_BETA`, `BROYDEN_ENABLE_FLIP`, `BROYDEN_ETA`, `BROYDEN_FORGET_HISTORY`, `BROYDEN_GAMMA`, `BROYDEN_OMEGA`, `BROYDEN_SIGMA`, `BROYDEN_SIGMA_DECREASE`, `BROYDEN_SIGMA_MIN`, `CHEBYSHEV_DEGREE`, `CHOLESKY`, `EPS_IRAC`, `EPS_IRAC_FILTER_MATRIX`, `EPS_IRAC_QUICK_EXIT`, `EPS_IRAC_SWITCH`, `EPS_TAYLOR`, `FERMI_LOW_RANK_BASE`, `FERMI_LOW_RANK_MAX_RANK`, `GOLD_TARGET`, `IRAC_DEGREE`, `LATTICE_FFT`, `LATTICE_FFT_LOCAL_CELLS`, `LBFGS_CURVATURE_TOL`, `LBFGS_DAMPING`, `MAX_IRAC`, `MAX_SCF_DIIS`, `MAX_TAYLOR`, `NONDIAG_ENERGY`, `NONDIAG_ENERGY_STRENGTH`, `ON_THE_FLY_LOC`, `ORTHO_IRAC`, `PRECOND_SOLVER`, `SAFE_DIIS`</sub>

### `求解器二：&FORCE_EVAL/&DFT/&SCF/&DIAGONALIZATION`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `logical`，默认 `F` | 写 `&DIAGONALIZATION` 即启用（默认 T） |
| `ALGORITHM` | `enum`，默认 `STANDARD` | `STANDARD`（默认）／`OT`（先用 OT 预热再对角化） |
| `EPS_ITER` | `real`，默认 `1.00000000E-008` | 子空间迭代收敛阈值，默认 1e-8 |
| `EPS_ADAPT` | `real`，默认 `0.00000000E+000` | 自适应阈值，0 表示关闭 |
| `MAX_ITER` | `integer`，默认 `2` | 每个 SCF 步内子空间迭代上限，默认 2 |
| `EPS_JACOBI` | `real`，默认 `0.00000000E+000` | Jacobi 旋转阈值，0 关闭 |
| `JACOBI_THRESHOLD` | `real`，默认 `1.00000000E-007` | Jacobi 阈值，默认 1e-7 |
| `UPDATE_METHOD` | `enum`，默认 `MIXING` | 子空间更新：`MIXING`（默认）／`DAVIDSON`／`KRYLOV` |

### `&FORCE_EVAL/&DFT/&SCF/&MIXING（对角化模式的密度混合）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `METHOD` | `enum`，默认 `DIRECT_P_MIXING` | 混合方案：`DIRECT_P_MIXING`（默认）／`BROYDEN_MIXING`／`PULAY_MIXING`／`KERKER_MIXING`／`MULTISECANT` |
| `ALPHA` | `real`，默认 `4.00000000E-001` | 混合系数，默认 0.4。**收敛震荡就调小它**（0.1~0.2） |
| `BETA` | `real`，默认 `5.00000000E-001 [bohr^-1]` | Kerker 阻尼 [bohr^-1]，默认 0.5 |
| `NBUFFER` | `integer`，默认 `4` | 历史缓冲长度，默认 4；难收敛可加到 10~20 |
| `NMIXING` | `integer`，默认 `2` | 参与混合的历史密度数，默认 2 |
| `NSKIP` | `integer`，默认 `0` | 前几步先不做混合，默认 0 |
| `N_SIMPLE_MIX` | `integer`，默认 `0` | 先做几步简单混合再切主方案 |
| `MAX_STEP` | `real`，默认 `1.00000000E-001` | 单步密度变化上限，默认 0.1 |
| `BROY_W0` | `real`，默认 `1.00000000E-002` | Broyden 初始权重，默认 0.01 |
| `BROY_WMAX` | `real`，默认 `1.00000000E+005` | Broyden 权重上限，默认 1e5 |
| `BROY_WREF` | `real`，默认 `1.00000000E-002` | Broyden 参考权重，默认 0.01 |
| `ALPHA_MAG` | `real`，默认 `-1.00000000E+000` | 磁化密度的混合系数（负值＝沿用 ALPHA） |
| `BETA_MAG` | `real`，默认 `-1.00000000E+000 [bohr^-1]` | 磁化密度的 Kerker 阻尼（负值＝沿用 BETA） |
| `REGULARIZATION` | `real`，默认 `1.00000000E-005` | 混合矩阵正则化，默认 1e-5 |

<sub>该段其余参数：`SECTION_PARAMETERS`, `GMIX_P`, `MAX_GVEC_EXP`, `PULAY_ALPHA`, `PULAY_BETA`, `QK`, `QKAPPA`, `QM`, `R_FACTOR`</sub>

### `&FORCE_EVAL/&DFT/&SCF/&SMEAR（金属/小 gap 必开）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `logical`，默认 `F` | 写 `&SMEAR ON` 或 `&SMEAR T` 才启用（默认 F） |
| `METHOD` | `enum`，默认 `GAUSSIAN` | 展宽函数：`FERMI_DIRAC`（金属常用）／`GAUSSIAN`（默认）／`METHFESSEL_PAXTON`／`MARZARI_VANDERBILT` |
| `ELECTRONIC_TEMPERATURE` | `real`，默认 `3.00000000E+002 [K]` | 电子温度 [K]，默认 300；金属一般 300~1000 |
| `SIGMA` | `real`，默认 `2.00000000E-003 [hartree]` | 展宽宽度 [hartree]（GAUSSIAN 等用），默认 0.002 |
| `EPS_FERMI_DIRAC` | `real`，默认 `1.00000000E-010` | 费米能搜索阈值，默认 1e-10 |
| `FIXED_MAGNETIC_MOMENT` | `real`，默认 `-1.00000000E+002` | 固定总磁矩（负值＝不固定，默认 -100） |
| `WINDOW_SIZE` | `real`，默认 `0.00000000E+000 [hartree]` | 只对费米面附近窗口展宽 [hartree] |
| `LIST` | `real[ ]` | 手动指定各态占据数（一般不用） |

### `&FORCE_EVAL/&DFT/&SCF/&OUTER_SCF（两层 SCF）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `logical`，默认 `F` | 写 `&OUTER_SCF` 即启用 |
| `EPS_SCF` | `real`，默认 `1.00000000E-005` | 外层收敛阈值，默认 1e-5 |
| `MAX_SCF` | `integer`，默认 `50` | 外层最大步数，默认 50 |
| `OPTIMIZER` | `enum`，默认 `NONE` | 外层优化器：`NONE`（默认）／`DIIS`／`SD`／`BISECT` |
| `STEP_SIZE` | `real`，默认 `5.00000000E-001` | 外层步长，默认 0.5 |
| `DIIS_BUFFER_LENGTH` | `integer`，默认 `3` | 外层 DIIS 缓冲，默认 3 |
| `EXTRAPOLATION_ORDER` | `integer`，默认 `3` | 外推阶数，默认 3 |

<sub>该段其余参数：`BISECT_TRUST_COUNT`, `TYPE`</sub>

### `&FORCE_EVAL/&DFT/&SCF/&MOM（固定占据/找特定态）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `MOM_TYPE` | `enum`，默认 `MOM` | `MOM`（默认）／`IMOM`／`SCM` |
| `OCC_ALPHA` | `integer[ ]`，默认 `0` | alpha 通道要占据的轨道编号列表 |
| `OCC_BETA` | `integer[ ]`，默认 `0` | beta 通道要占据的轨道编号列表 |
| `DEOCC_ALPHA` | `integer[ ]`，默认 `0` | alpha 通道要清空的轨道编号列表 |
| `DEOCC_BETA` | `integer[ ]`，默认 `0` | beta 通道要清空的轨道编号列表 |
| `START_ITER` | `integer`，默认 `0` | 从第几步开始施加 MOM，默认 0 |
| `PROJ_FORMULA` | `enum`，默认 `NORM` | 投影判据：`NORM`（默认）等 |

<sub>该段其余参数：`SECTION_PARAMETERS`</sub>

### `&FORCE_EVAL/&DFT/&SCF/&ADIIS`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `MAX_HISTORY` | `integer`，默认 `16` | ADIIS 历史长度，默认 16 |
| `ADAPTIVE_LEVEL_SHIFT` | `real`，默认 `0.00000000E+000 [hartree]` | 自适应能级平移 [hartree] |
| `VERBOSE` | `logical`，默认 `F` | 是否打印 ADIIS 细节 |

### 最小可跑示例

```text
&FORCE_EVAL
  &DFT
    &SCF
      SCF_GUESS   RESTART          ! 续算；首次用 ATOMIC
      EPS_SCF     1.0E-6           ! 比默认 1e-5 更严
      MAX_SCF     100              ! 默认 50，难收敛就加大
      &OT                          ! 大体系推荐：走 OT 求解器
        MINIMIZER       CG
        PRECONDITIONER  FULL_KINETIC
        ALGORITHM       STRICT
      &END OT
    &END SCF

    ! ---- 金属体系：改用对角化 + smearing ----
    ! &SCF
    !   EPS_SCF     1.0E-6
    !   MAX_SCF     200
    !   ADDED_MOS   20            ! 开 smearing 必须留空轨道
    !   &DIAGONALIZATION
    !     ALGORITHM  STANDARD
    !   &END DIAGONALIZATION
    !   &MIXING
    !     METHOD     BROYDEN_MIXING
    !     ALPHA      0.2          ! 震荡就继续调小
    !     NBUFFER    10
    !   &END MIXING
    !   &SMEAR  ON
    !     METHOD                    FERMI_DIRAC
    !     ELECTRONIC_TEMPERATURE    500     ! K
    !   &END SMEAR
    ! &END SCF
  &END DFT
&END FORCE_EVAL
```

## 3. 基础设置（&GLOBAL / &SUBSYS / 基组 / 泛函）

这几项几乎每个输入文件都要写。`&KIND` 按元素种类给基组和赝势，
`&XC_FUNCTIONAL` 的泛函名**写在段名后面**（不是关键字）。

### `&FORCE_EVAL/&SUBSYS/&KIND`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `string`，默认 `DEFAULT` | 元素符号，例如 `&KIND Fe` |
| `ELEMENT` | `string` | 该 KIND 对应的元素 |
| `BASIS_SET` | `string[ ]` | 基组名（可写轨道基组+辅助基组），如 `DZVP-MOLOPT-SR-GTH` 或 `DZVP-MOLOPT-SR-GTH DZVP-MOLOPT-SR-GTH-q12` |
| `POTENTIAL` | `string[ ]` | 赝势名，如 `GTH-PBE-q16` |
| `MAGNETIZATION` | `real`，默认 `0.00000000E+000` | 该原子的初始磁矩（μB），**初猜**用；配合 UKS |
| `GHOST` | `logical`，默认 `F` | 是否作为鬼原子（只留基组不占电子） |
| `RADIAL_GRID` | `integer`，默认 `50` | 径向网格点数，默认 50 |
| `LEBEDEV_GRID` | `integer`，默认 `50` | 角向网格点数，默认 50 |
| `CORE_CORRECTION` | `real`，默认 `0.00000000E+000` | 芯修正（部分赝势需要） |
| `NO_OPTIMIZE` | `logical`，默认 `F` | 优化时冻结该 KIND 的原子 |

<sub>该段其余参数：`COVALENT_RADIUS`, `DFTB3_PARAM`, `ECP_SEMI_LOCAL`, `ELEC_CONF`, `FLOATING_BASIS_CENTER`, `GPW_TYPE`, `HARD_EXP_RADIUS`, `KG_POTENTIAL`, `KG_POTENTIAL_FILE_NAME`, `LMAX_DFTB`, `MAO`, `MASS`, `MAX_RAD_LOCAL`, `MM_RADIUS`, `MONOVALENT`, `PAO_BASIS_SIZE`, `PAO_MODEL_FILE`, `POTENTIAL_FILE_NAME`, `POTENTIAL_TYPE`, `RHO0_EXP_RADIUS`, `SE_P_ORBITALS_ON_H`, `VDW_RADIUS`</sub>

### `&FORCE_EVAL/&SUBSYS/&KIND/&BASIS`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `string`，默认 `Orbital` | 基组类型，默认 `Orbital` |
| `DEFAULT_KEYWORD` | `string` | 内联基组数据（直接在输入里给基组时用） |

### `&FORCE_EVAL/&SUBSYS/&KIND/&POTENTIAL`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `DEFAULT_KEYWORD` | `string` | 内联赝势数据（直接在输入里给赝势时用） |

### `&FORCE_EVAL/&DFT/&XC/&XC_FUNCTIONAL（泛函）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `real`，默认 `0.00000000E+000` | **泛函名写在段名后**：`&XC_FUNCTIONAL PBE`；也可用 `&LIBXC` 子段 |
| **`&LIBXC`** | 子段 | 用 LibXC 指定任意泛函（子段） |
| **`&PBE`** | 子段 | 单独调 PBE 的参数（子段） |
| **`&BECKE88 / &LYP / &VWN …`** | 子段 | 各泛函分量可单独开关与调参（子段） |

### `&FORCE_EVAL/&DFT/&XC/&VDW_POTENTIAL（色散修正）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `POTENTIAL_TYPE` | `enum`，默认 `NONE` | 色散方案：`NONE`（默认）／`PAIR_POTENTIAL`（D3 等）／`NON_LOCAL`（VV10 等） |
| **`&PAIR_POTENTIAL`** | 子段（31 个参数） | 对势型色散（如 DFTD3）的参数（子段） |
| **`&NON_LOCAL`** | 子段（6 个参数） | 非局域范德华泛函的参数（子段） |

### `&FORCE_EVAL/&DFT/&XC（数值网格）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `DENSITY_CUTOFF` | `real`，默认 `1.00000000E-010` | 密度截断，默认 1e-10 |
| `GRADIENT_CUTOFF` | `real`，默认 `1.00000000E-010` | 梯度截断，默认 1e-10 |
| `TAU_CUTOFF` | `real`，默认 `1.00000000E-010` | 动能密度截断，默认 1e-10 |
| `NSTEPS` | `integer`，默认 `3` | XC 网格细化步数，默认 3 |
| **`&XC_GRID`** | 子段（4 个参数） | XC 数值积分网格设置（子段） |

<sub>该段其余参数：`2ND_DERIV_ANALYTICAL`, `3RD_DERIV_ANALYTICAL`, `DENSITY_SMOOTH_CUTOFF_RANGE`, `LIBXC_GPU_BACKEND`, `STEP_SIZE`</sub>

### 最小可跑示例

```text
&FORCE_EVAL
  &DFT
    BASIS_SET_FILE_NAME   BASIS_MOLOPT
    BASIS_SET_FILE_NAME   BASIS_MOLOPT_UZH
    POTENTIAL_FILE_NAME   POTENTIAL
    &XC
      &XC_FUNCTIONAL PBE
      &END XC_FUNCTIONAL
      &VDW_POTENTIAL
        POTENTIAL_TYPE   PAIR_POTENTIAL
        &PAIR_POTENTIAL
          TYPE          DFTD3(BJ)
          PARAMETER_FILE_NAME  dftd3.dat
        &END PAIR_POTENTIAL
      &END VDW_POTENTIAL
    &END XC
  &END DFT
  &SUBSYS
    &CELL
      ABC   5.0 5.0 5.0
    &END CELL
    &COORD
      Fe  0.0 0.0 0.0
      Cl  1.2 1.2 1.2
    &END COORD
    &KIND Fe
      BASIS_SET      DZVP-MOLOPT-SR-GTH
      POTENTIAL      GTH-PBE-q16
      MAGNETIZATION  4.0          ! 初猜磁矩，需配 UKS T
    &END KIND
    &KIND Cl
      BASIS_SET   DZVP-MOLOPT-SR-GTH
      POTENTIAL   GTH-PBE-q7
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
```

## 4. 离子与单胞弛豫控制（&GEO_OPT / &CELL_OPT）

只弛豫原子位置（固定晶胞）用 `&GEO_OPT`；原子+晶胞一起优化（变胞）用 `&CELL_OPT`。
两者都在 `&MOTION` 里，**只能二选一**。收敛要求四个量**同时**满足：
`MAX_DR`/`RMS_DR`（位移）与 `MAX_FORCE`/`RMS_FORCE`（受力）。

### `&MOTION/&GEO_OPT`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `OPTIMIZER` | `enum`，默认 `BFGS` | 优化算法：`BFGS`（默认，稳）／`CG`／`LBFGS`（大体系省内存） |
| `TYPE` | `enum`，默认 `MINIMIZATION` | `MINIMIZATION` 找极小点；`TRANSITION_STATE` 找过渡态 |
| `MAX_ITER` | `integer`，默认 `200` | 最大优化步数，默认 200，通常要按体系调大 |
| `MAX_FORCE` | `real`，默认 `4.50000000E-004 [bohr^-1*hartree]` | 收敛判据：单原子最大受力 [hartree/bohr]。**最常改这一项** |
| `RMS_FORCE` | `real`，默认 `3.00000000E-004 [bohr^-1*hartree]` | 收敛判据：受力均方根 [hartree/bohr] |
| `MAX_DR` | `real`，默认 `3.00000000E-003 [bohr]` | 收敛判据：单原子最大位移 [bohr] |
| `RMS_DR` | `real`，默认 `1.50000000E-003 [bohr]` | 收敛判据：位移均方根 [bohr] |
| `KEEP_SPACE_GROUP` | `logical`，默认 `F` | 是否保持空间群对称性 |

<sub>该段其余参数：`EPS_SYMMETRY`, `SHOW_SPACE_GROUP`, `SPGR_PRINT_ATOMS`, `STEP_START_VAL`, `SYMM_EXCLUDE_RANGE`, `SYMM_REDUCTION`</sub>

### `&MOTION/&GEO_OPT/&BFGS`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `TRUST_RADIUS` | `real`，默认 `2.50000000E-001 [angstrom]` | 信赖域半径 [angstrom]，优化震荡时调小它 |
| `USE_MODEL_HESSIAN` | `logical`，默认 `T` | 用模型 Hessian 起步；`F` 表示从零开始估计 |
| `RESTART_HESSIAN` | `logical`，默认 `F` | 从文件读回 Hessian（续算用） |
| `RESTART_FILE_NAME` | `string` | 读 Hessian 的文件名 |
| `METHOD` | `enum`，默认 `DIRECT` | Hessian 更新方式：`DIRECT`（默认）／`BFGS` |
| `USE_RAT_FUN_OPT` | `logical`，默认 `F` | 有理函数优化（特殊场景） |

### `&MOTION/&CELL_OPT`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `OPTIMIZER` | `enum`，默认 `BFGS` | 同 GEO_OPT：`BFGS`（默认）／`CG`／`LBFGS` |
| `EXTERNAL_PRESSURE` | `real[ ]`，默认 `1.00000000E+002 0.00000000E+000 0.00000000E+000 0.00000000E+000 1.00000000E+002 0.00000000E+000 0.00000000E+000 0.00000000E+000 1.00000000E+002 [bar]` | 外加压强张量 [bar]；各向同性写 1 个值，各向异性写 9 个 |
| `PRESSURE_TOLERANCE` | `real`，默认 `1.00000000E+002 [bar]` | 压强收敛容差 [bar]，默认 100 |
| `CONSTRAINT` | `enum`，默认 `NONE` | 晶胞约束：`NONE`（默认）／`X`／`Y`／`Z`／`XY`／`XZ`／`YZ`／`XYZ` |
| `KEEP_ANGLES` | `logical`，默认 `F` | 只优化晶胞长度、保持角度不变 |
| `KEEP_SYMMETRY` | `logical`，默认 `F` | 保持初始对称性 |
| `KEEP_VOLUME` | `logical`，默认 `F` | 只优化形状、体积不变 |
| `MAX_ITER` | `integer`，默认 `200` | 最大步数，默认 200 |
| `MAX_FORCE` | `real`，默认 `4.50000000E-004 [bohr^-1*hartree]` | 收敛判据：最大受力 [hartree/bohr] |
| `RMS_FORCE` | `real`，默认 `3.00000000E-004 [bohr^-1*hartree]` | 收敛判据：受力均方根 [hartree/bohr] |
| `MAX_DR` | `real`，默认 `3.00000000E-003 [bohr]` | 收敛判据：最大位移 [bohr] |
| `RMS_DR` | `real`，默认 `1.50000000E-003 [bohr]` | 收敛判据：位移均方根 [bohr] |

<sub>该段其余参数：`EPS_SYMMETRY`, `KEEP_SPACE_GROUP`, `SHOW_SPACE_GROUP`, `SPGR_PRINT_ATOMS`, `STEP_START_VAL`, `SYMM_EXCLUDE_RANGE`, `SYMM_REDUCTION`</sub>

### `&MOTION/&CELL_OPT/&BFGS`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `TRUST_RADIUS` | `real`，默认 `2.50000000E-001 [angstrom]` | 信赖域半径 [angstrom] |
| `USE_MODEL_HESSIAN` | `logical`，默认 `F` | 是否用模型 Hessian 起步（默认 F） |
| `RESTART_HESSIAN` | `logical`，默认 `F` | 从文件读回 Hessian |
| `METHOD` | `enum`，默认 `DIRECT` | Hessian 更新方式 |

<sub>该段其余参数：`RESTART_FILE_NAME`, `USE_RAT_FUN_OPT`</sub>

### 最小可跑示例

```text
&MOTION
  &GEO_OPT                     ! 固定晶胞，优化原子位置
    OPTIMIZER   BFGS
    MAX_ITER    500
    MAX_FORCE   4.5E-4         ! hartree/bohr，≈0.023 eV/A
    RMS_FORCE   3.0E-4
    MAX_DR      3.0E-3
    RMS_DR      1.5E-3
    &BFGS
      TRUST_RADIUS   0.25      ! 震荡就调到 0.1
    &END BFGS
  &END GEO_OPT
&END MOTION

! 变胞优化：把上面整段换成下面这段（两者不能同时用）
! &MOTION
!   &CELL_OPT
!     OPTIMIZER           BFGS
!     MAX_ITER            500
!     EXTERNAL_PRESSURE   0.0          ! bar；各向异性写 9 个数
!     PRESSURE_TOLERANCE  100.0
!     CONSTRAINT          NONE         ! 或 X / XY / XYZ…
!     KEEP_SYMMETRY       F
!     MAX_FORCE           4.5E-4
!   &END CELL_OPT
! &END MOTION
```

## 5. AIMD（&MOTION/&MD 从头算分子动力学）

`&MOTION/&MD` 做 Born-Oppenheimer 分子动力学，每一步都跑一次 SCF。
系综由 `ENSEMBLE` 决定：`NVE`（默认）、`NVT`（要 `&THERMOSTAT`）、
`NPT_*`（要 `&BAROSTAT`）。**默认 `STEPS` 只有 3 步**，正式算必须显式给大值。

### `&MOTION/&MD`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `ENSEMBLE` | `enum`，默认 `NVE` | 系综：`NVE`（默认）／`NVT`／`NPT_I`／`NPT_F`／`NPT_XYZ`／`MSST`／`LANGEVIN` |
| `STEPS` | `integer`，默认 `3` | 跑多少步；**默认只有 3**，正式算必须显式给大值 |
| `TIMESTEP` | `real`，默认 `5.00000000E-001 [fs]` | 时间步长 [fs]，默认 0.5；含氢体系用 0.5，纯重元素可到 1~2 |
| `TEMPERATURE` | `real`，默认 `3.00000000E+002 [K]` | 目标温度 [K]，默认 300 |
| `MAX_STEPS` | `integer`，默认 `1000000000` | 步数上限安全阀，默认 1e9，一般不动 |
| `INITIALIZATION_METHOD` | `enum`，默认 `DEFAULT` | 初速度：`DEFAULT`／`RANDOM`／`FROM_FILE`／`RESTART` |
| `TEMP_TOL` | `real`，默认 `0.00000000E+000 [K]` | 温度容差 [K]，0 表示每步严格控温 |
| `ANNEALING` | `real`，默认 `1.00000000E+000` | 退火因子（每步温度乘它） |
| `TEMPERATURE_ANNEALING` | `real`，默认 `1.00000000E+000` | 温度退火因子 |
| `COMVEL_TOL` | `real`，默认 `[au_t^-1*bohr]` | 质心速度清零的容差 |
| `ANGVEL_ZERO` | `logical`，默认 `F` | 是否把角速度清零 |

<sub>该段其余参数：`ANGVEL_TOL`, `ANNEALING_CELL`, `DISPLACEMENT_TOL`, `ECONS_START_VAL`, `SCALE_TEMP_KIND`, `STEP_START_VAL`, `TEMP_KIND`, `TIME_START_VAL`</sub>

### `&MOTION/&MD/&THERMOSTAT`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `TYPE` | `enum`，默认 `NOSE` | 控温方式：`NOSE`（默认，Nose-Hoover，采样正确）／`CSVR`／`GLE`／`BERENDSEN`／`NOSE_CHAIN` |
| `REGION` | `enum`，默认 `GLOBAL` | 控温区域：`GLOBAL`（默认）／`MOLECULE` |

### `&MOTION/&MD/&BAROSTAT`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `PRESSURE` | `real`，默认 `0.00000000E+000 [bar]` | 目标压强 [bar]，默认 0 |
| `TIMECON` | `real`，默认 `1.00000000E+003 [fs]` | 压强弛豫时间 [fs]，默认 1000；太小会震荡，常用 100~1000 |
| `VIRIAL` | `enum`，默认 `XYZ` | 维里计算：`XYZ`（默认）／`ATOMIC`／`MOLECULAR` |
| `TEMPERATURE` | `real`，默认 `[K]` | 恒压时用于动能换算的温度 [K] |
| `TEMP_TOL` | `real`，默认 `0.00000000E+000 [K]` | 温度容差 [K] |

### `&MOTION/&MD/&LANGEVIN`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `GAMMA` | `real`，默认 `0.00000000E+000 [fs^-1]` | 摩擦系数 [fs^-1]，默认 0（关闭） |
| `NOISY_GAMMA` | `real`，默认 `0.00000000E+000 [fs^-1]` | 附加随机力强度 [fs^-1] |
| `SHADOW_GAMMA` | `real`，默认 `0.00000000E+000 [fs^-1]` | 影子 Langevin 阻尼 [fs^-1] |

### `&MOTION/&MD/&AVERAGES`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `ACQUISITION_START_TIME` | `real`，默认 `0.00000000E+000 [fs]` | 从第几 fs 开始统计平均（跳过平衡段） |
| `AVERAGE_COLVAR` | `logical`，默认 `F` | 是否对集合变量求平均 |

<sub>该段其余参数：`SECTION_PARAMETERS`</sub>

### `&MOTION/&MD/&RESPA`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `FREQUENCY` | `integer`，默认 `5` | 多重时间步：快力每 N 步算一次、慢力每步算，默认 5 |

### 最小可跑示例

```text
&MOTION
  &MD
    ENSEMBLE              NVT
    STEPS                 10000       ! 默认只有 3，正式算必须给
    TIMESTEP              0.5         ! fs
    TEMPERATURE           330         ! K
    INITIALIZATION_METHOD RANDOM      ! 或 RESTART 续算
    &THERMOSTAT
      TYPE   NOSE
    &END THERMOSTAT
  &END MD
&END MOTION

! 恒压 NPT：再加一段 BAROSTAT
!   &BAROSTAT
!     PRESSURE  1.0        ! bar
!     TIMECON   200.0      ! fs
!   &END BAROSTAT
```

## 6. NEB（&MOTION/&BAND 微动弹性带）

`&MOTION/&BAND` 用一串 replica（image）连起首末态、找最小能量路径。
**只需给两个端点结构**（`&REPLICA` 写两次坐标文件），中间点 CP2K 自己插值。
找鞍点（过渡态）用 `BAND_TYPE CI-NEB`。

### `&MOTION/&BAND`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `BAND_TYPE` | `enum`，默认 `IT-NEB` | 路径方法：`IT-NEB`（默认，改进切线）／`CI-NEB`（爬坡像）／`NEB` |
| `NUMBER_OF_REPLICA` | `integer`，默认 `10` | replica 数量（含两端），默认 10，通常要 16~32 |
| `K_SPRING` | `real`，默认 `2.00000000E-002` | 相邻 replica 的弹簧常数，默认 0.02；越大路径越紧、越不易甩出去 |
| `POT_TYPE` | `enum`，默认 `FULL` | 势能类型：`FULL`（默认）／`MIXED`（配合 &MIXED） |
| `NPROC_REP` | `integer`，默认 `1` | 每个 replica 分几个 MPI 进程 |
| `PROC_DIST_TYPE` | `enum`，默认 `BLOCKED` | 进程分配：`BLOCKED`（默认）／`INTERLEAVED` |
| `ALIGN_FRAMES` | `logical`，默认 `T` | 自动对齐（消掉整体平移/转动） |
| `ROTATE_FRAMES` | `logical`，默认 `T` | 自动转动对齐 |
| `USE_COLVARS` | `logical`，默认 `F` | 是否用集合变量约束路径 |

### `&MOTION/&BAND/&OPTIMIZE_BAND`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `OPT_TYPE` | `enum`，默认 `DIIS` | 优化器：`DIIS`（默认，快）／`SD`（稳）／`MD` |
| `OPTIMIZE_END_POINTS` | `logical`，默认 `F` | 是否也优化两个端点结构 |

### `&MOTION/&BAND/&OPTIMIZE_BAND/&DIIS`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `MAX_STEPS` | `integer`，默认 `100` | 最大迭代步数，默认 100 |
| `N_DIIS` | `integer`，默认 `7` | DIIS 子空间大小，默认 7 |
| `STEPSIZE` | `real`，默认 `1.00000000E+000` | 初始步长，默认 1.0 |
| `MAX_STEPSIZE` | `real`，默认 `2.00000000E+000` | 步长上限，默认 2.0；发散时调小 |
| `MAX_SD_STEPS` | `integer`，默认 `1` | 先跑几步最速下降热身再切 DIIS，默认 1 |
| `NO_LS` | `logical`，默认 `F` | 关闭线搜索 |
| `NP_LS` | `integer`，默认 `2` | 线搜索点数，默认 2 |
| `CHECK_DIIS` | `logical`，默认 `T` | 是否检查 DIIS 稳定性 |

### `&MOTION/&BAND/&CONVERGENCE_CONTROL`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `MAX_FORCE` | `real`，默认 `4.50000000E-004` | 收敛判据：最大受力（默认 4.5e-4） |
| `RMS_FORCE` | `real`，默认 `3.00000000E-004` | 收敛判据：受力均方根（默认 3.0e-4） |
| `MAX_DR` | `real`，默认 `2.00000000E-004` | 收敛判据：最大位移（默认 2.0e-4） |
| `RMS_DR` | `real`，默认 `1.00000000E-004` | 收敛判据：位移均方根（默认 1.0e-4） |

### `&MOTION/&BAND/&REPLICA`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `COORD_FILE_NAME` | `string` | 该 replica 的坐标文件；**端点必填，中间点留空**由 CP2K 插值 |
| `COLLECTIVE` | `real[ ]` | 用集合变量定义该 replica（配合 &CONSTRAINT/&COLLECTIVE） |
| **`&COORD / &VELOCITY`** | 子段 | 也可直接内联坐标/速度（子段） |

### `&MOTION/&BAND/&CI_NEB`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `NSTEPS_IT` | `integer`，默认 `5` | 爬坡像的迭代间隔，默认 5 |

### `&MOTION/&BAND/&STRING_METHOD`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SMOOTHING` | `real`，默认 `2.00000000E-001` | 路径平滑参数，默认 0.2 |
| `SPLINE_ORDER` | `integer`，默认 `1` | 样条阶数，默认 1 |

### 最小可跑示例

```text
&MOTION
  &BAND
    BAND_TYPE           CI-NEB      ! 找鞍点；只找路径用 IT-NEB
    NUMBER_OF_REPLICA   16          ! 含两端
    K_SPRING            0.02
    NPROC_REP           4
    &OPTIMIZE_BAND
      OPT_TYPE   DIIS
      &DIIS
        MAX_STEPS   400
        N_DIIS      7
        STEPSIZE    1.0
      &END DIIS
    &END OPTIMIZE_BAND
    &CONVERGENCE_CONTROL
      MAX_FORCE   4.5E-4
      RMS_FORCE   3.0E-4
    &END CONVERGENCE_CONTROL
    &REPLICA
      COORD_FILE_NAME  start.xyz     ! 端点 1
    &END REPLICA
    &REPLICA                         ! 中间点留空，由 CP2K 插值
    &END REPLICA
    ! … 按 NUMBER_OF_REPLICA 补齐（共 16 个 &REPLICA）
    &REPLICA
      COORD_FILE_NAME  end.xyz       ! 端点 N
    &END REPLICA
  &END BAND
&END MOTION
```

## 7. 输出文件控制（&PRINT 与 &EACH）

CP2K 输出分两类：**主日志**（stdout）和各 `&PRINT` 段指定的文件。
每个 `&PRINT/<名字>` 段共用一套开关：段本身的值设详细程度（`SILENT`/`LOW`/
`MEDIUM`/`HIGH`/`DEBUG`），`FILENAME` 指定文件，`&EACH` 里的
`GEO_OPT`/`MD`/`QS_SCF` 等决定**隔几次输出**一次。
注意 `FILENAME` 默认 `__STD_OUT__`，表示写进主日志而非单独文件。

### `通用开关（每个 &PRINT 段都有）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | （见各子段） | 段本身的值 = 详细程度：`SILENT`／`LOW`／`MEDIUM`／`HIGH`／`DEBUG` |
| `FILENAME` | （见各子段） | 输出文件名；`__STD_OUT__` 表示写主日志 |
| `LOG_PRINT_KEY` | （见各子段） | 是否把该段输出同时写进主日志 |
| `ADD_LAST` | （见各子段） | 文件名后缀策略：`NO`／`NUMERIC`（追加步号）／`SYMBOLIC` |
| `COMMON_ITERATION_LEVELS` | （见各子段） | 与全局迭代层级的关系（一般不用改） |
| `&EACH` | （见各子段） | 输出频率：子段内按 `MD`/`GEO_OPT`/`QS_SCF` 等分别设间隔 |

### `&MOTION/&PRINT`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| **`&TRAJECTORY`** | 子段（12 个参数） | 轨迹文件：`FORMAT` 选 `XMOL`/`XYZ`/`PDB`，`UNIT` 定单位 |
| **`&FORCES`** | 子段（9 个参数） | 每步受力输出（可写单独文件，避免刷屏） |
| **`&STRESS`** | 子段（6 个参数） | 应力张量随步输出 |
| **`&CELL`** | 子段（6 个参数） | 晶胞参数随步输出 |
| **`&VELOCITIES`** | 子段（9 个参数） | 速度输出 |
| **`&RESTART`** | 子段（8 个参数） | 重启文件；`ADD_LAST NUMERIC`、`BACKUP_COPIES` 控制备份 |
| **`&RESTART_HISTORY`** | 子段（6 个参数） | 历史重启文件（每步一个，可回溯） |
| **`&FINAL_STRUCTURE`** | 子段（9 个参数） | 收尾结构：默认同时出 `.xyz` 与 `.cif` |
| **`&STRUCTURE_DATA`** | 子段（12 个参数） | 自定义几何量（`DISTANCE`/`ANGLE`/`DIHEDRAL_ANGLE`） |

<sub>该段其余参数：`MEMORY_INFO`</sub>

### `&MOTION/&PRINT/&TRAJECTORY（关键项）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `FORMAT` | `enum`，默认 `XMOL` | 轨迹格式：`XMOL`（默认）／`XYZ`／`PDB`／… |
| `UNIT` | `string`，默认 `angstrom` | 长度单位，默认 angstrom |
| `FILENAME` | `string` | 轨迹文件名，例如 `traj.xyz` |
| `ADD_LAST` | `enum`，默认 `NO` | `NUMERIC` 会在文件名后加步号 |

<sub>该段其余参数：`SECTION_PARAMETERS`, `CHARGE_BETA`, `CHARGE_EXTENDED`, `CHARGE_OCCUP`, `COMMON_ITERATION_LEVELS`, `LOG_PRINT_KEY`, `PRINT_ATOM_KIND`</sub>

### `&MOTION/&PRINT/&RESTART（续算必调）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `ADD_LAST` | `enum`，默认 `NUMERIC` | 默认 `NUMERIC`；只想要单一重启文件就设 `NO` |
| `BACKUP_COPIES` | `integer`，默认 `1` | 保留几份备份，默认 1，0 表示不备份 |
| `SPLIT_RESTART_FILE` | `logical`，默认 `F` | 是否拆成多个文件（大体系有用） |
| `FILENAME` | `string` | 重启文件名 |

<sub>该段其余参数：`SECTION_PARAMETERS`, `COMMON_ITERATION_LEVELS`, `LOG_PRINT_KEY`</sub>

### `&MOTION/&PRINT/&FINAL_STRUCTURE`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `FILENAME` | `string`，默认 `FINAL` | 输出文件名前缀，默认 `FINAL` |
| `PRINT_XYZ` | `logical`，默认 `T` | 是否输出 xyz（默认 T） |
| `PRINT_CIF` | `logical`，默认 `T` | 是否输出 cif（默认 T） |

<sub>该段其余参数：`SECTION_PARAMETERS`, `ADD_LAST`, `COMMON_ITERATION_LEVELS`, `LOG_PRINT_KEY`, `PRINT_ATOM_KIND`</sub>

### `&FORCE_EVAL/&PRINT`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| **`&FORCES`** | 子段（8 个参数） | 受力；`FORCE_UNIT` 默认 hartree/bohr，可改 eV/angstrom |
| **`&STRESS_TENSOR`** | 子段（8 个参数） | 应力张量；`STRESS_UNIT` 默认 bar |
| **`&TOTAL_NUMBERS`** | 子段（6 个参数） | 体系计数信息（原子数、电子数等） |
| **`&DISTRIBUTION1D`** | 子段（6 个参数） | 指定量的分布直方图 |
| **`&GRID_INFORMATION`** | 子段（6 个参数） | 平面波网格信息 |

### `&FORCE_EVAL/&DFT/&PRINT（电子结构量）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| **`&MO_CUBES`** | 子段（13 个参数） | 分子轨道 cube：`NHOMO`/`NLUMO` 控制输出几个，`STRIDE` 抽稀 |
| **`&E_DENSITY_CUBE`** | 子段（11 个参数） | 电子密度 cube |
| **`&MULLIKEN`** | 子段（8 个参数） | Mulliken 布居分析（含磁矩） |
| **`&HIRSHFELD`** | 子段（11 个参数） | Hirshfeld 布居分析 |
| **`&DOS`** | 子段（12 个参数） | 态密度；`DELTA_E` 展宽、`NLUMO` 空带数 |
| **`&BAND_STRUCTURE`** | 子段（2 个参数） | 能带结构（需先算 k 点） |
| **`&PLUS_U`** | 子段（6 个参数） | DFT+U 的占据矩阵/有效 U 输出（见第 6 节） |

### `&FORCE_EVAL/&DFT/&SCF/&PRINT`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `DM_RESTART_WRITE` | `logical`，默认 `F` | 是否写密度矩阵重启文件 |
| **`&ITERATION_INFO`** | 子段（7 个参数） | 每次 SCF 迭代的详细信息（子段） |
| **`&DIIS_INFO`** | 子段（6 个参数） | DIIS 过程信息（子段） |
| **`&TOTAL_DENSITIES`** | 子段（6 个参数） | 总密度输出（子段） |
| **`&MO_MAGNITUDE`** | 子段（6 个参数） | 轨道磁矩相关输出（子段） |
| **`&RESTART / &RESTART_HISTORY`** | 子段 | SCF 重启文件（子段） |

### `&MOTION/&MD/&PRINT`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `FORCE_LAST` | `logical`，默认 `F` | MD 最后一步是否强制输出受力，默认 F |

### 最小可跑示例

```text
&MOTION
  &PRINT
    &TRAJECTORY
      FILENAME   traj.xyz
      FORMAT     XYZ
      &EACH
        GEO_OPT    1              ! 每步写一次
        MD         1
      &END EACH
    &END TRAJECTORY
    &RESTART                      ! 续算用
      FILENAME          cp2k.restart
      ADD_LAST          NUMERIC
      BACKUP_COPIES     2
      &EACH
        GEO_OPT    1
        MD         10
      &END EACH
    &END RESTART
    &FINAL_STRUCTURE              ! 收尾结构（默认出 xyz + cif）
      FILENAME     FINAL
      &EACH
        GEO_OPT    1
      &END EACH
    &END FINAL_STRUCTURE
    &FORCES                       ! 受力写单独文件，别刷屏
      FILENAME   forces.xyz
      FORMAT     XMOL
      &EACH
        GEO_OPT    1
      &END EACH
    &END FORCES
  &END PRINT
&END MOTION

&FORCE_EVAL
  &DFT
    &PRINT
      &MO_CUBES
        NHOMO   3                 ! 3 个占据轨道
        NLUMO   2                 ! 2 个空轨道
        STRIDE  2 2 2             ! 抽稀，控体积
      &END MO_CUBES
      &MULLIKEN
      &END MULLIKEN               ! 布居 + 原子磁矩
    &END PRINT
  &END DFT
&END FORCE_EVAL
```

## 8. 自旋与磁矩（UKS / MAGNETIZATION / MULTIPLICITY）

开自旋分三步：① `UKS T` 打开自旋极化；② 用 `MULTIPLICITY` 或各原子的
`MAGNETIZATION` 设初始自旋；③ 收敛后用 `&PRINT/&MULLIKEN` 看原子磁矩。
`MAGNETIZATION` 只是**初猜**，不约束最终磁矩；要固定磁矩用 `&SMEAR` 的
`FIXED_MAGNETIC_MOMENT` 或 `&MOM`。

### `&FORCE_EVAL/&DFT（自旋总开关）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `UKS` | `logical`，默认 `F` | **自旋极化总开关**：闭壳层 `F`（默认），开自旋必须 `T` |
| `MULTIPLICITY` | `integer`，默认 `0` | 自旋多重度 2S+1；`0`（默认）表示由磁矩/电子数自动定 |
| `CHARGE` | `integer`，默认 `0` | 总电荷，会直接影响可用的多重度 |
| `RELAX_MULTIPLICITY` | `real`，默认 `0.00000000E+000` | 多重度保持的模式（默认 0） |
| `ROKS` | `logical`，默认 `F` | 限制性开壳层（ROKS），对称性破缺场景 |

<sub>该段其余参数：`AUTO_BASIS`, `BASIS_SET_FILE_NAME`, `CORE_CORR_DIP`, `EPS_U_J_LOOP`, `MAX_MTLR_LOOP`, `MTLR_REFERENCE_SCF`, `PLUS_U_METHOD`, `POTENTIAL_FILE_NAME`, `SORT_BASIS`, `SUBCELLS`, `SURFACE_DIPOLE_CORRECTION`, `SURF_DIP_DIR`, `SURF_DIP_POS`, `SURF_DIP_SWITCH`, `WFN_RESTART_FILE_NAME`</sub>

### `&FORCE_EVAL/&SUBSYS/&KIND（每元素初猜磁矩）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `MAGNETIZATION` | `real`，默认 `0.00000000E+000` | 该元素每个原子的初始磁矩 [μB]。**只是初猜**；铁磁给正、反铁磁给交替正负 |
| `BASIS_SET` | `string[ ]` | 基组（自旋极化要选带极化的基组） |
| `POTENTIAL` | `string[ ]` | 赝势（注意赝势的 valence 配置影响可容纳的磁矩） |

<sub>该段其余参数：`SECTION_PARAMETERS`, `CORE_CORRECTION`, `COVALENT_RADIUS`, `DFTB3_PARAM`, `ECP_SEMI_LOCAL`, `ELEC_CONF`, `ELEMENT`, `FLOATING_BASIS_CENTER`, `GHOST`, `GPW_TYPE`, `HARD_EXP_RADIUS`, `KG_POTENTIAL`, `KG_POTENTIAL_FILE_NAME`, `LEBEDEV_GRID`, `LMAX_DFTB`, `MAO`, `MASS`, `MAX_RAD_LOCAL`, `MM_RADIUS`, `MONOVALENT`, `NO_OPTIMIZE`, `PAO_BASIS_SIZE`, `PAO_MODEL_FILE`, `POTENTIAL_FILE_NAME`, `POTENTIAL_TYPE`, `RADIAL_GRID`, `RHO0_EXP_RADIUS`, `SE_P_ORBITALS_ON_H`, `VDW_RADIUS`</sub>

### `&FORCE_EVAL/&DFT/&SCF（收敛与初猜）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SCF_GUESS` | `enum`，默认 `ATOMIC` | 初猜来源：首次 `ATOMIC`；续算 `RESTART` 可保住磁矩态 |
| `EPS_SCF` | `real`，默认 `1.00000000E-005` | 收敛阈值；磁矩对收敛很敏感，建议收到 1e-6 |
| `MAX_SCF` | `integer`，默认 `50` | 迭代上限；磁性体系常需要 100~200 |
| `LEVEL_SHIFT` | `real`，默认 `0.00000000E+000 [hartree]` | 能级平移，帮助磁性/金属体系收敛 |
| `ADDED_MOS` | `string[ ]`，默认 `0` | 空轨道数；smearing 或算自旋态时需要 |
| **`&SMEAR`** | 子段（8 个参数） | 金属性磁体：展宽 + `FIXED_MAGNETIC_MOMENT` 固定总磁矩 |
| **`&MOM`** | 子段（8 个参数） | 需要特定占据（如高自旋/低自旋态）时用它钉住轨道占据 |

<sub>该段其余参数：`CHOLESKY`, `EPS_DIIS`, `EPS_EIGVAL`, `EPS_LUMO`, `EPS_SCF_HISTORY`, `EXTERNAL_DENSITY_FILE_NAME`, `FORCE_SCF_CALCULATION`, `IGNORE_CONVERGENCE_FAILURE`, `MAX_DIIS`, `MAX_ITER_LUMO`, `MAX_SCF_HISTORY`, `NCOL_BLOCK`, `NROW_BLOCK`, `ROKS_F`, `ROKS_PARAMETERS`, `ROKS_SCHEME`</sub>

### `&FORCE_EVAL/&DFT/&PRINT（读磁矩）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| **`&MULLIKEN`** | 子段（8 个参数） | Mulliken 布居 + 各原子磁矩，最常用的看磁矩方式 |
| **`&HIRSHFELD`** | 子段（11 个参数） | Hirshfeld 布居（对基组依赖更小） |
| **`&MO_CUBES`** | 子段（13 个参数） | 看自旋密度/轨道空间分布 |
| **`&E_DENSITY_CUBE`** | 子段（11 个参数） | 自旋密度 cube（UKS 下会分 alpha/beta） |

### 最小可跑示例

```text
&FORCE_EVAL
  &DFT
    UKS            T              ! 打开自旋极化
    MULTIPLICITY   5              ! 2S+1；设 0 让它自己定
    CHARGE         0
    &SCF
      SCF_GUESS   ATOMIC
      EPS_SCF     1.0E-6
      MAX_SCF     200
      ADDED_MOS   10
    &END SCF
    &PRINT
      &MULLIKEN
      &END MULLIKEN               ! 收敛后看各原子磁矩
    &END PRINT
  &END DFT
  &SUBSYS
    &KIND Fe
      BASIS_SET      DZVP-MOLOPT-SR-GTH
      POTENTIAL      GTH-PBE-q16
      MAGNETIZATION  4.0          ! 初猜：Fe 高自旋
    &END KIND
    &KIND Cl
      BASIS_SET      DZVP-MOLOPT-SR-GTH
      POTENTIAL      GTH-PBE-q7
      MAGNETIZATION  0.0
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
```

## 9. Hubbard（DFT+U / &DFT_PLUS_U）

DFT+U 作用在 **&KIND 下的 &DFT_PLUS_U 子段**，即按元素种类分别给 U。
最常用写法：给 `L`（角动量）和 `U_MINUS_J`（有效 U，单位 hartree）。
**1 hartree = 27.2114 eV**；常见过渡金属氧化物 U_eff 约 2~5 eV。
投影方式由 `&FORCE_EVAL/&DFT` 的 `PLUS_U_METHOD` 选（默认 MULLIKEN）。

### `&FORCE_EVAL/&SUBSYS/&KIND/&DFT_PLUS_U`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `logical`，默认 `F` | 写 `&DFT_PLUS_U` 即对该 KIND 启用（默认 F） |
| `L` | `integer`，默认 `-1` | **作用在哪层轨道**：0=s，1=p，2=d，3=f。过渡金属 d 电子填 2 |
| `U_MINUS_J` | `real`，默认 `0.00000000E+000 [hartree]` | **有效 U（U−J）[hartree]**，最常用的写法，直接填这一个 |
| `U` | `real`，默认 `0.00000000E+000 [hartree]` | 单独的库仑 U [hartree]（与 J 配合用） |
| `J` | `real`，默认 `0.00000000E+000 [hartree]` | 单独的交换 J [hartree] |
| `J0` | `real`，默认 `0.00000000E+000 [hartree]` | 裸交换参数 [hartree] |
| `ALPHA` | `real`，默认 `0.00000000E+000 [hartree]` | 占据矩阵与投影的混合参数 [hartree] |
| `BETA` | `real`，默认 `0.00000000E+000 [hartree]` | 另一个线性响应参数 [hartree] |
| `N` | `integer`，默认 `-1` | 要约束的电子数；-1 表示自动（默认） |
| `OCCUPATION` | `real`，默认 `0.00000000E+000` | 目标占据数，用于约束占据 |
| `U_RAMPING` | `real`，默认 `0.00000000E+000 [hartree]` | U 的线性爬坡终值 [hartree]，避免一开始就上大 U 导致 SCF 崩 |
| `EPS_U_RAMPING` | `real`，默认 `1.00000000E-005` | 爬坡收敛阈值 |
| `INIT_U_RAMPING_EACH_SCF` | `logical`，默认 `F` | 每次 SCF 是否重新初始化爬坡 |
| **`&ENFORCE_OCCUPATION`** | 子段（6 个参数） | 强制特定 d 轨道占据（子段），用于钉住组态 |
| **`&MINIMUM_TRACKING_LINEAR_RESPONSE`** | 子段（3 个参数） | 线性响应法自动算 U（子段） |
| **`&ATOMIC_PROJECTOR_TENSORIAL`** | 子段（2 个参数） | 张量型原子投影（子段） |

### `&FORCE_EVAL/&DFT（+U 的全局设置）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `PLUS_U_METHOD` | `enum`，默认 `MULLIKEN` | 投影方式：`MULLIKEN`（默认）／`MULLIKEN_CHARGES`／`LOWDIN`／`ORTHOGONALIZATION` |
| `EPS_U_J_LOOP` | `real`，默认 `1.00000000E-002 [hartree]` | U/J 自洽循环阈值 [hartree]，默认 0.01 |
| `MAX_MTLR_LOOP` | `integer`，默认 `10` | 线性响应自洽循环上限，默认 10 |
| `MTLR_REFERENCE_SCF` | `logical` | 线性响应参考 SCF 设置 |

<sub>该段其余参数：`AUTO_BASIS`, `BASIS_SET_FILE_NAME`, `CHARGE`, `CORE_CORR_DIP`, `MULTIPLICITY`, `POTENTIAL_FILE_NAME`, `RELAX_MULTIPLICITY`, `ROKS`, `SORT_BASIS`, `SUBCELLS`, `SURFACE_DIPOLE_CORRECTION`, `SURF_DIP_DIR`, `SURF_DIP_POS`, `SURF_DIP_SWITCH`, `UKS`, `WFN_RESTART_FILE_NAME`</sub>

### `&FORCE_EVAL/&SUBSYS/&KIND/&DFT_PLUS_U/&ENFORCE_OCCUPATION`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `logical`，默认 `F` | 写 `&ENFORCE_OCCUPATION` 即启用 |
| `NELEC` | `real[ ]`，默认 `0.00000000E+000` | 强制各自旋通道的电子数（如 5 5 表示 d5 高自旋） |
| `ORBITALS` | `integer[ ]`，默认 `0` | 强制占据的轨道编号 |
| `SMEAR` | `logical`，默认 `F` | 是否允许在这几个轨道内展宽 |
| `EPS_SCF` | `real`，默认 `1.00000000E+030` | 内层收敛阈值（默认极大值，表示不额外收敛） |
| `MAX_SCF` | `integer`，默认 `-1` | 内层最大步数，默认 -1（沿用外层） |

### `&FORCE_EVAL/&DFT/&PRINT/&PLUS_U（诊断）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SECTION_PARAMETERS` | `enum`，默认 `HIGH` | 详细度（默认 `HIGH`） |
| `FILENAME` | `string`，默认 `__STD_OUT__` | 输出文件；`__STD_OUT__` 表示写主日志 |
| `ADD_LAST` | `enum`，默认 `NO` | 文件名后缀策略 |
| **`&EACH`** | 子段 | 输出频率 |

<sub>该段其余参数：`COMMON_ITERATION_LEVELS`, `LOG_PRINT_KEY`</sub>

### 最小可跑示例

```text
&FORCE_EVAL
  &DFT
    UKS             T
    PLUS_U_METHOD   MULLIKEN      ! 投影方式（默认就是它）
    &PRINT
      &PLUS_U
      &END PLUS_U                 ! 打印 +U 的占据矩阵，便于检查
    &END PRINT
  &END DFT
  &SUBSYS
    &KIND Fe
      BASIS_SET      DZVP-MOLOPT-SR-GTH
      POTENTIAL      GTH-PBE-q16
      MAGNETIZATION  4.0
      &DFT_PLUS_U
        L         2               ! d 轨道
        U_MINUS_J 4.0             ! 有效 U = 4 eV -> 换成 hartree 填这里
        ! 注意：U_MINUS_J 单位是 hartree，4 eV = 0.147 hartree
        ! 写成  U_MINUS_J  0.147
      &END DFT_PLUS_U
    &END KIND
    &KIND O
      BASIS_SET   DZVP-MOLOPT-SR-GTH
      POTENTIAL   GTH-PBE-q6
      &DFT_PLUS_U
        L         1               ! p 轨道（O 2p）
        U_MINUS_J 0.0
      &END DFT_PLUS_U
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
```

## 10. 多重态与自旋态控制（MULTIPLICITY / MOM / ROKS / 线性响应）

「多重态」在 CP2K 里落在三处：`MULTIPLICITY`（总自旋）、
`&MOM`（钉住轨道占据以锁定特定自旋态）、以及 `ROKS`/`&LOW_SPIN_ROKS`
（对称性破缺/低自旋态）。要比较不同自旋态能量就固定 `MULTIPLICITY` 各算一次。

### `&FORCE_EVAL/&DFT（多重度）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `MULTIPLICITY` | `integer`，默认 `0` | 自旋多重度 2S+1：1=单重态、3=三重态、5=五重态…。`0`（默认）自动判定 |
| `UKS` | `logical`，默认 `F` | 自旋极化开关，比较不同多重态时必须 `T` |
| `CHARGE` | `integer`，默认 `0` | 总电荷；改变它会影响可达的多重度 |
| `ROKS` | `logical`，默认 `F` | 限制性开壳层：处理对称性破缺/强关联 |

<sub>该段其余参数：`AUTO_BASIS`, `BASIS_SET_FILE_NAME`, `CORE_CORR_DIP`, `EPS_U_J_LOOP`, `MAX_MTLR_LOOP`, `MTLR_REFERENCE_SCF`, `PLUS_U_METHOD`, `POTENTIAL_FILE_NAME`, `RELAX_MULTIPLICITY`, `SORT_BASIS`, `SUBCELLS`, `SURFACE_DIPOLE_CORRECTION`, `SURF_DIP_DIR`, `SURF_DIP_POS`, `SURF_DIP_SWITCH`, `WFN_RESTART_FILE_NAME`</sub>

### `&FORCE_EVAL/&DFT/&SCF/&MOM（钉住占据）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `MOM_TYPE` | `enum`，默认 `MOM` | `MOM`（默认）／`IMOM`（迭代 MOM）／`SCM`（自洽 MOM） |
| `OCC_ALPHA` | `integer[ ]`，默认 `0` | alpha 通道要**占据**的轨道号列表 |
| `OCC_BETA` | `integer[ ]`，默认 `0` | beta 通道要**占据**的轨道号列表 |
| `DEOCC_ALPHA` | `integer[ ]`，默认 `0` | alpha 通道要**清空**的轨道号列表 |
| `DEOCC_BETA` | `integer[ ]`，默认 `0` | beta 通道要**清空**的轨道号列表 |
| `START_ITER` | `integer`，默认 `0` | 从第几步开始施加，默认 0 |
| `PROJ_FORMULA` | `enum`，默认 `NORM` | 投影判据：`NORM`（默认）等 |

<sub>该段其余参数：`SECTION_PARAMETERS`</sub>

### `&FORCE_EVAL/&DFT/&SCF/&SMEAR（允许分数占据）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `FIXED_MAGNETIC_MOMENT` | `real`，默认 `-1.00000000E+002` | **固定总磁矩**（μB）；负值表示不固定（默认 -100） |
| `METHOD` | `enum`，默认 `GAUSSIAN` | 展宽函数：`FERMI_DIRAC`／`GAUSSIAN`（默认） |
| `ELECTRONIC_TEMPERATURE` | `real`，默认 `3.00000000E+002 [K]` | 电子温度 [K]，默认 300 |
| `SIGMA` | `real`，默认 `2.00000000E-003 [hartree]` | 展宽宽度 [hartree]，默认 0.002 |

<sub>该段其余参数：`SECTION_PARAMETERS`, `EPS_FERMI_DIRAC`, `LIST`, `WINDOW_SIZE`</sub>

### `&FORCE_EVAL/&DFT/&LOW_SPIN_ROKS`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `SPIN_CONFIGURATION` | `integer[ ]` | 指定各轨道的自旋排布（低自旋态） |
| `ENERGY_SCALING` | `real[ ]` | 各组的能量缩放因子 |

### `&FORCE_EVAL/&BSSE/&CONFIGURATION（片段多重度）`

| 参数 | 类型/默认值 | 说明 |
|---|---|---|
| `MULTIPLICITY` | `integer`，默认 `0` | 片段各自的多重度（做 BSSE/片段分析时用） |
| `CHARGE` | `integer`，默认 `0` | 片段电荷 |

<sub>该段其余参数：`GLB_CONF`, `SUB_CONF`</sub>

### 最小可跑示例

```text
! 比较同一体系的高自旋 / 低自旋态：分别固定 MULTIPLICITY 各算一次
&FORCE_EVAL
  &DFT
    UKS            T
    MULTIPLICITY   5              ! 高自旋 2S+1=5；改 1 就是低自旋
    CHARGE         0
    &SCF
      SCF_GUESS   ATOMIC          ! 换自旋态时别用 RESTART，以免锁在旧态
      EPS_SCF     1.0E-6
      MAX_SCF     200
      ADDED_MOS   10
      &MOM                        ! 需要精确锁定占据时启用
        MOM_TYPE     IMOM
        OCC_ALPHA    1 2 3 4 5     ! 按需填轨道编号（1-based）
        OCC_BETA     1 2 3
      &END MOM
    &END SCF
    &PRINT
      &MULLIKEN
      &END MULLIKEN               ! 核对最终磁矩是否符合预期
    &END PRINT
  &END DFT
&END FORCE_EVAL

! 固定总磁矩的做法（金属性/需要指定 M 时）：
!   &SCF
!     &SMEAR  ON
!       METHOD                  FERMI_DIRAC
!       ELECTRONIC_TEMPERATURE  500
!       FIXED_MAGNETIC_MOMENT   4.0     ! μB
!     &END SMEAR
!   &END SCF
```

## 生成与校验

```bash
python tools/make_cheatsheet.py          # 重新生成本文件
python tools/make_cheatsheet.py --check  # 只检查是否最新
```
