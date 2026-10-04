"""生成"结构优化 / AIMD / NEB / 输出控制"四类常用参数的速查文档。

为什么单独做这个
----------------
``cp2k_input_params/`` 里那份全量层级树（2.9 万个参数）适合查"某参数属于哪一段"，
但不适合照着写输入文件 —— 真正常改的只是其中很小一部分。这里把日常最常用的
四类挑出来，做成能直接对着抄的速查表。

设计取舍
--------
1. **默认值/类型不手写**，一律从 ``CP2K_INPUT_REFERENCE.json`` 里查。手册一更新、
   产物一重生成，这里跟着变，不会出现"文档说默认是 A、其实是 B"的漂移。
2. **说明文字集中维护**在下面的 ``NOTES`` 里（也就是本文件）—— 这是唯一需要人工
   核对的部分，其余都是机械提取。
3. 只覆盖 4 个主题：控制结构优化、AIMD、NEB、输出文件控制。

用法::

    python tools/make_cheatsheet.py                 # 写入 cp2k_input_params/
    python tools/make_cheatsheet.py --check         # 只校验产物是否最新（CI 友好）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cp2k_ref_hierarchy as H  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUTFILE = "COMMON_SETTINGS.md"


# --------------------------------------------------------------------------- #
# 人工维护部分：主题 → 段落 → 参数说明
# --------------------------------------------------------------------------- #
# 每条 = (参数名, 一句话说明；空串表示"看名字就懂，不必解释")
NOTES: dict[str, dict] = {
    "单点能": {
        "title": "单点能（Single Point Energy）",
        "intro": (
            "单点能 = 固定几何、只算一次能量。核心就一个开关 `RUN_TYPE`：\n"
            "`ENERGY` 只算能量（最省），`ENERGY_FORCE`（默认）顺带算受力。\n"
            "**注意默认是 `ENERGY_FORCE`**，做纯单点想省时间就显式写 `ENERGY`。"
        ),
        "blocks": [
            ("&GLOBAL", "GLOBAL", [
                ("RUN_TYPE", "任务类型：`ENERGY` 单点能／`ENERGY_FORCE` 能量+受力（默认）／`GEO_OPT`／`CELL_OPT`／`MD`／`VIBRATIONAL_ANALYSIS`"),
                ("PROJECT_NAME", "项目名，决定所有输出文件的前缀"),
                ("PRINT_LEVEL", "主日志详细度：`LOW`／`MEDIUM`（默认）／`HIGH`／`DEBUG`"),
                ("WALLTIME", "墙钟上限，超时后 CP2K 会尽量干净地收尾"),
                ("OUTPUT_FILE_NAME", "指定主输出文件名（默认用 PROJECT_NAME）"),
            ]),
            ("&FORCE_EVAL", "FORCE_EVAL", [
                ("METHOD", "能量/受力算法：`QS`（Quickstep，DFT/GPW，默认）／`FIST`（经典力场）／`QMMM`／`EIP`／`NNP`"),
                ("STRESS_TENSOR", "应力张量算法：`NONE`（默认）／`ANALYTICAL`／`NUMERICAL`。算变胞/弹性常数要开"),
            ]),
            ("&FORCE_EVAL/&DFT（单点能最常改的几项）", "FORCE_EVAL.DFT", [
                ("CHARGE", "体系总电荷（整数），默认 0"),
                ("MULTIPLICITY", "自旋多重度 2S+1；0 表示让 CP2K 自己定（见第 7 节）"),
                ("UKS", "是否用自旋极化（非限制性）计算；开自旋必须 `T`"),
                ("BASIS_SET_FILE_NAME", "基组文件（可多个，按顺序找）"),
                ("POTENTIAL_FILE_NAME", "赝势文件，默认 `POTENTIAL`"),
                ("WFN_RESTART_FILE_NAME", "波函数重启文件，续算时用（省掉重新收敛）"),
                ("ROKS", "限制性开壳层（ROKS），用于强关联/对称性破缺体系"),
            ]),
            ("&FORCE_EVAL/&DFT/&MGRID（精度与代价的总开关）", "FORCE_EVAL.DFT.MGRID", [
                ("CUTOFF", "平面波截断 [Ry]，**精度第一开关**；默认 280，收敛测试要扫它"),
                ("REL_CUTOFF", "网格相对截断 [Ry]，默认 40；配合 CUTOFF 一起收敛"),
                ("NGRIDS", "多重网格层数，默认 4"),
                ("PROGRESSION_FACTOR", "相邻网格间距比，默认 3.0"),
            ]),
            ("&FORCE_EVAL/&DFT/&QS", "FORCE_EVAL.DFT.QS", [
                ("METHOD", "GPW（默认）／GAPW（全电子/高精度）／MNDO 等半经验"),
                ("EPS_DEFAULT", "所有积分阈值的统一基准（默认 1e-10），改它等于整体调精度"),
                ("EXTRAPOLATION", "波函数外推：`ASPC`（默认）/ `PS` / `FROZEN`，MD/优化里省 SCF"),
                ("EXTRAPOLATION_ORDER", "外推阶数，默认 3"),
            ]),
        ],
        "example": """&GLOBAL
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
&END FORCE_EVAL""",
    },
    "SCF 控制": {
        "title": "SCF 详细控制（&FORCE_EVAL/&DFT/&SCF）",
        "intro": (
            "SCF 是每次几何步里最贵的部分。先定**用哪个求解器**：\n"
            "`&OT`（轨道变换，对大体系快且稳，默认不开）或传统对角化 `&DIAGONALIZATION`。\n"
            "**两者互斥不能用同一个 SCF**：给了 `&OT` 走 OT，否则走对角化。\n"
            "OT 模式下 `&SMEAR`、部分对角化参数不生效。"
        ),
        "blocks": [
            ("&FORCE_EVAL/&DFT/&SCF", "FORCE_EVAL.DFT.SCF", [
                ("EPS_SCF", "**SCF 收敛阈值**（能量/密度变化），最常改；默认 1e-5，一般收紧到 1e-6"),
                ("MAX_SCF", "SCF 最大迭代步数，默认 50；难收敛体系要加到 100~200"),
                ("SCF_GUESS", "初始猜测：`ATOMIC`（默认）／`RESTART`（读 wfn）／`MOPAC`／`NONE`／`RANDOM`／`EXTERNAL_DENSITY`"),
                ("ADDED_MOS", "额外空轨道数；开 smearing 或算 DOS 时要加（默认 0）"),
                ("LEVEL_SHIFT", "能级平移 [hartree]，金属/难收敛体系常用 0.1~0.5"),
                ("EPS_DIIS", "从第几步开始用 DIIS，默认 0.1"),
                ("MAX_DIIS", "DIIS 子空间大小，默认 4"),
                ("IGNORE_CONVERGENCE_FAILURE", "没收敛也继续（默认 F，即报错终止）"),
                ("CHOLESKY", "重叠矩阵求逆方式：`RESTORE`（默认）／`REDUCE`／`OFF`"),
                ("EPS_EIGVAL", "丢弃重叠矩阵小本征值的阈值，默认 1e-5"),
            ]),
            ("求解器一：&FORCE_EVAL/&DFT/&SCF/&OT（推荐大体系）", "FORCE_EVAL.DFT.SCF.OT", [
                ("SECTION_PARAMETERS", "**段本身的值就是开关**：写 `&OT` 默认 T；要显式关闭写 `&OT F`"),
                ("MINIMIZER", "轨道最小化算法：`CG`（默认）／`DIIS`／`SD`／`BROYDEN`／`LBFGS`"),
                ("PRECONDITIONER", "预条件子：`FULL_KINETIC`（默认，一般最好）／`FULL_SINGLE_INVERSE`／`FULL_ALL`／`NONE`"),
                ("ALGORITHM", "`STRICT`（默认）／`IRAC`（迭代对角化，用于金属/小 gap）"),
                ("ENERGIES", "是否输出 OT 的能量分解，调试用"),
                ("LINESEARCH", "线搜索：`2PNT`（默认）／`3PNT`／`GOLD`"),
                ("ROTATION", "是否同时优化轨道旋转（默认 F；开 smearing 时可开）"),
                ("STEPSIZE", "固定步长；-1 表示由线搜索决定"),
                ("N_HISTORY_VEC", "DIIS/Broyden 历史向量数，默认 7"),
                ("ENERGY_GAP", "IRAC 用的能隙估计，默认 -1（自动）"),
                ("OCCUPATION_PRECONDITIONER", "占据数预条件，金属体系有时有帮助"),
            ]),
            ("求解器二：&FORCE_EVAL/&DFT/&SCF/&DIAGONALIZATION", "FORCE_EVAL.DFT.SCF.DIAGONALIZATION", [
                ("SECTION_PARAMETERS", "写 `&DIAGONALIZATION` 即启用（默认 T）"),
                ("ALGORITHM", "`STANDARD`（默认）／`OT`（先用 OT 预热再对角化）"),
                ("EPS_ITER", "子空间迭代收敛阈值，默认 1e-8"),
                ("EPS_ADAPT", "自适应阈值，0 表示关闭"),
                ("MAX_ITER", "每个 SCF 步内子空间迭代上限，默认 2"),
                ("EPS_JACOBI", "Jacobi 旋转阈值，0 关闭"),
                ("JACOBI_THRESHOLD", "Jacobi 阈值，默认 1e-7"),
                ("UPDATE_METHOD", "子空间更新：`MIXING`（默认）／`DAVIDSON`／`KRYLOV`"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF/&MIXING（对角化模式的密度混合）", "FORCE_EVAL.DFT.SCF.MIXING", [
                ("METHOD", "混合方案：`DIRECT_P_MIXING`（默认）／`BROYDEN_MIXING`／`PULAY_MIXING`／`KERKER_MIXING`／`MULTISECANT`"),
                ("ALPHA", "混合系数，默认 0.4。**收敛震荡就调小它**（0.1~0.2）"),
                ("BETA", "Kerker 阻尼 [bohr^-1]，默认 0.5"),
                ("NBUFFER", "历史缓冲长度，默认 4；难收敛可加到 10~20"),
                ("NMIXING", "参与混合的历史密度数，默认 2"),
                ("NSKIP", "前几步先不做混合，默认 0"),
                ("N_SIMPLE_MIX", "先做几步简单混合再切主方案"),
                ("MAX_STEP", "单步密度变化上限，默认 0.1"),
                ("BROY_W0", "Broyden 初始权重，默认 0.01"),
                ("BROY_WMAX", "Broyden 权重上限，默认 1e5"),
                ("BROY_WREF", "Broyden 参考权重，默认 0.01"),
                ("ALPHA_MAG", "磁化密度的混合系数（负值＝沿用 ALPHA）"),
                ("BETA_MAG", "磁化密度的 Kerker 阻尼（负值＝沿用 BETA）"),
                ("REGULARIZATION", "混合矩阵正则化，默认 1e-5"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF/&SMEAR（金属/小 gap 必开）", "FORCE_EVAL.DFT.SCF.SMEAR", [
                ("SECTION_PARAMETERS", "写 `&SMEAR ON` 或 `&SMEAR T` 才启用（默认 F）"),
                ("METHOD", "展宽函数：`FERMI_DIRAC`（金属常用）／`GAUSSIAN`（默认）／`METHFESSEL_PAXTON`／`MARZARI_VANDERBILT`"),
                ("ELECTRONIC_TEMPERATURE", "电子温度 [K]，默认 300；金属一般 300~1000"),
                ("SIGMA", "展宽宽度 [hartree]（GAUSSIAN 等用），默认 0.002"),
                ("EPS_FERMI_DIRAC", "费米能搜索阈值，默认 1e-10"),
                ("FIXED_MAGNETIC_MOMENT", "固定总磁矩（负值＝不固定，默认 -100）"),
                ("WINDOW_SIZE", "只对费米面附近窗口展宽 [hartree]"),
                ("LIST", "手动指定各态占据数（一般不用）"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF/&OUTER_SCF（两层 SCF）", "FORCE_EVAL.DFT.SCF.OUTER_SCF", [
                ("SECTION_PARAMETERS", "写 `&OUTER_SCF` 即启用"),
                ("EPS_SCF", "外层收敛阈值，默认 1e-5"),
                ("MAX_SCF", "外层最大步数，默认 50"),
                ("OPTIMIZER", "外层优化器：`NONE`（默认）／`DIIS`／`SD`／`BISECT`"),
                ("STEP_SIZE", "外层步长，默认 0.5"),
                ("DIIS_BUFFER_LENGTH", "外层 DIIS 缓冲，默认 3"),
                ("EXTRAPOLATION_ORDER", "外推阶数，默认 3"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF/&MOM（固定占据/找特定态）", "FORCE_EVAL.DFT.SCF.MOM", [
                ("MOM_TYPE", "`MOM`（默认）／`IMOM`／`SCM`"),
                ("OCC_ALPHA", "alpha 通道要占据的轨道编号列表"),
                ("OCC_BETA", "beta 通道要占据的轨道编号列表"),
                ("DEOCC_ALPHA", "alpha 通道要清空的轨道编号列表"),
                ("DEOCC_BETA", "beta 通道要清空的轨道编号列表"),
                ("START_ITER", "从第几步开始施加 MOM，默认 0"),
                ("PROJ_FORMULA", "投影判据：`NORM`（默认）等"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF/&ADIIS", "FORCE_EVAL.DFT.SCF.ADIIS", [
                ("MAX_HISTORY", "ADIIS 历史长度，默认 16"),
                ("ADAPTIVE_LEVEL_SHIFT", "自适应能级平移 [hartree]"),
                ("VERBOSE", "是否打印 ADIIS 细节"),
            ]),
        ],
        "example": """&FORCE_EVAL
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
&END FORCE_EVAL""",
    },
    "基础设置": {
        "title": "基础设置（&GLOBAL / &SUBSYS / 基组 / 泛函）",
        "intro": (
            "这几项几乎每个输入文件都要写。`&KIND` 按元素种类给基组和赝势，\n"
            "`&XC_FUNCTIONAL` 的泛函名**写在段名后面**（不是关键字）。"
        ),
        "blocks": [
            ("&FORCE_EVAL/&SUBSYS/&KIND", "FORCE_EVAL.SUBSYS.KIND", [
                ("SECTION_PARAMETERS", "元素符号，例如 `&KIND Fe`"),
                ("ELEMENT", "该 KIND 对应的元素"),
                ("BASIS_SET", "基组名（可写轨道基组+辅助基组），如 `DZVP-MOLOPT-SR-GTH` 或 `DZVP-MOLOPT-SR-GTH DZVP-MOLOPT-SR-GTH-q12`"),
                ("POTENTIAL", "赝势名，如 `GTH-PBE-q16`"),
                ("MAGNETIZATION", "该原子的初始磁矩（μB），**初猜**用；配合 UKS"),
                ("GHOST", "是否作为鬼原子（只留基组不占电子）"),
                ("RADIAL_GRID", "径向网格点数，默认 50"),
                ("LEBEDEV_GRID", "角向网格点数，默认 50"),
                ("CORE_CORRECTION", "芯修正（部分赝势需要）"),
                ("NO_OPTIMIZE", "优化时冻结该 KIND 的原子"),
            ]),
            ("&FORCE_EVAL/&SUBSYS/&KIND/&BASIS", "FORCE_EVAL.SUBSYS.KIND.BASIS", [
                ("SECTION_PARAMETERS", "基组类型，默认 `Orbital`"),
                ("DEFAULT_KEYWORD", "内联基组数据（直接在输入里给基组时用）"),
            ]),
            ("&FORCE_EVAL/&SUBSYS/&KIND/&POTENTIAL", "FORCE_EVAL.SUBSYS.KIND.POTENTIAL", [
                ("DEFAULT_KEYWORD", "内联赝势数据（直接在输入里给赝势时用）"),
            ]),
            ("&FORCE_EVAL/&DFT/&XC/&XC_FUNCTIONAL（泛函）", "FORCE_EVAL.DFT.XC.XC_FUNCTIONAL", [
                ("SECTION_PARAMETERS", "**泛函名写在段名后**：`&XC_FUNCTIONAL PBE`；也可用 `&LIBXC` 子段"),
                ("&LIBXC", "用 LibXC 指定任意泛函（子段）"),
                ("&PBE", "单独调 PBE 的参数（子段）"),
                ("&BECKE88 / &LYP / &VWN …", "各泛函分量可单独开关与调参（子段）"),
            ]),
            ("&FORCE_EVAL/&DFT/&XC/&VDW_POTENTIAL（色散修正）", "FORCE_EVAL.DFT.XC.VDW_POTENTIAL", [
                ("POTENTIAL_TYPE", "色散方案：`NONE`（默认）／`PAIR_POTENTIAL`（D3 等）／`NON_LOCAL`（VV10 等）"),
                ("&PAIR_POTENTIAL", "对势型色散（如 DFTD3）的参数（子段）"),
                ("&NON_LOCAL", "非局域范德华泛函的参数（子段）"),
            ]),
            ("&FORCE_EVAL/&DFT/&XC（数值网格）", "FORCE_EVAL.DFT.XC", [
                ("DENSITY_CUTOFF", "密度截断，默认 1e-10"),
                ("GRADIENT_CUTOFF", "梯度截断，默认 1e-10"),
                ("TAU_CUTOFF", "动能密度截断，默认 1e-10"),
                ("NSTEPS", "XC 网格细化步数，默认 3"),
                ("&XC_GRID", "XC 数值积分网格设置（子段）"),
            ]),
        ],
        "example": """&FORCE_EVAL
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
&END FORCE_EVAL""",
    },
    "结构优化": {
        "title": "离子与单胞弛豫控制（&GEO_OPT / &CELL_OPT）",
        "intro": (
            "只弛豫原子位置（固定晶胞）用 `&GEO_OPT`；原子+晶胞一起优化（变胞）用 `&CELL_OPT`。\n"
            "两者都在 `&MOTION` 里，**只能二选一**。收敛要求四个量**同时**满足：\n"
            "`MAX_DR`/`RMS_DR`（位移）与 `MAX_FORCE`/`RMS_FORCE`（受力）。"
        ),
        "blocks": [
            ("&MOTION/&GEO_OPT", "MOTION.GEO_OPT", [
                ("OPTIMIZER", "优化算法：`BFGS`（默认，稳）／`CG`／`LBFGS`（大体系省内存）"),
                ("TYPE", "`MINIMIZATION` 找极小点；`TRANSITION_STATE` 找过渡态"),
                ("MAX_ITER", "最大优化步数，默认 200，通常要按体系调大"),
                ("MAX_FORCE", "收敛判据：单原子最大受力 [hartree/bohr]。**最常改这一项**"),
                ("RMS_FORCE", "收敛判据：受力均方根 [hartree/bohr]"),
                ("MAX_DR", "收敛判据：单原子最大位移 [bohr]"),
                ("RMS_DR", "收敛判据：位移均方根 [bohr]"),
                ("KEEP_SPACE_GROUP", "是否保持空间群对称性"),
            ]),
            ("&MOTION/&GEO_OPT/&BFGS", "MOTION.GEO_OPT.BFGS", [
                ("TRUST_RADIUS", "信赖域半径 [angstrom]，优化震荡时调小它"),
                ("USE_MODEL_HESSIAN", "用模型 Hessian 起步；`F` 表示从零开始估计"),
                ("RESTART_HESSIAN", "从文件读回 Hessian（续算用）"),
                ("RESTART_FILE_NAME", "读 Hessian 的文件名"),
                ("METHOD", "Hessian 更新方式：`DIRECT`（默认）／`BFGS`"),
                ("USE_RAT_FUN_OPT", "有理函数优化（特殊场景）"),
            ]),
            ("&MOTION/&CELL_OPT", "MOTION.CELL_OPT", [
                ("OPTIMIZER", "同 GEO_OPT：`BFGS`（默认）／`CG`／`LBFGS`"),
                ("EXTERNAL_PRESSURE", "外加压强张量 [bar]；各向同性写 1 个值，各向异性写 9 个"),
                ("PRESSURE_TOLERANCE", "压强收敛容差 [bar]，默认 100"),
                ("CONSTRAINT", "晶胞约束：`NONE`（默认）／`X`／`Y`／`Z`／`XY`／`XZ`／`YZ`／`XYZ`"),
                ("KEEP_ANGLES", "只优化晶胞长度、保持角度不变"),
                ("KEEP_SYMMETRY", "保持初始对称性"),
                ("KEEP_VOLUME", "只优化形状、体积不变"),
                ("MAX_ITER", "最大步数，默认 200"),
                ("MAX_FORCE", "收敛判据：最大受力 [hartree/bohr]"),
                ("RMS_FORCE", "收敛判据：受力均方根 [hartree/bohr]"),
                ("MAX_DR", "收敛判据：最大位移 [bohr]"),
                ("RMS_DR", "收敛判据：位移均方根 [bohr]"),
            ]),
            ("&MOTION/&CELL_OPT/&BFGS", "MOTION.CELL_OPT.BFGS", [
                ("TRUST_RADIUS", "信赖域半径 [angstrom]"),
                ("USE_MODEL_HESSIAN", "是否用模型 Hessian 起步（默认 F）"),
                ("RESTART_HESSIAN", "从文件读回 Hessian"),
                ("METHOD", "Hessian 更新方式"),
            ]),
        ],
        "example": """&MOTION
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
! &END MOTION""",
    },
    "AIMD": {
        "title": "AIMD（&MOTION/&MD 从头算分子动力学）",
        "intro": (
            "`&MOTION/&MD` 做 Born-Oppenheimer 分子动力学，每一步都跑一次 SCF。\n"
            "系综由 `ENSEMBLE` 决定：`NVE`（默认）、`NVT`（要 `&THERMOSTAT`）、\n"
            "`NPT_*`（要 `&BAROSTAT`）。**默认 `STEPS` 只有 3 步**，正式算必须显式给大值。"
        ),
        "blocks": [
            ("&MOTION/&MD", "MOTION.MD", [
                ("ENSEMBLE", "系综：`NVE`（默认）／`NVT`／`NPT_I`／`NPT_F`／`NPT_XYZ`／`MSST`／`LANGEVIN`"),
                ("STEPS", "跑多少步；**默认只有 3**，正式算必须显式给大值"),
                ("TIMESTEP", "时间步长 [fs]，默认 0.5；含氢体系用 0.5，纯重元素可到 1~2"),
                ("TEMPERATURE", "目标温度 [K]，默认 300"),
                ("MAX_STEPS", "步数上限安全阀，默认 1e9，一般不动"),
                ("INITIALIZATION_METHOD", "初速度：`DEFAULT`／`RANDOM`／`FROM_FILE`／`RESTART`"),
                ("TEMP_TOL", "温度容差 [K]，0 表示每步严格控温"),
                ("ANNEALING", "退火因子（每步温度乘它）"),
                ("TEMPERATURE_ANNEALING", "温度退火因子"),
                ("COMVEL_TOL", "质心速度清零的容差"),
                ("ANGVEL_ZERO", "是否把角速度清零"),
            ]),
            ("&MOTION/&MD/&THERMOSTAT", "MOTION.MD.THERMOSTAT", [
                ("TYPE", "控温方式：`NOSE`（默认，Nose-Hoover，采样正确）／`CSVR`／`GLE`／`BERENDSEN`／`NOSE_CHAIN`"),
                ("REGION", "控温区域：`GLOBAL`（默认）／`MOLECULE`"),
            ]),
            ("&MOTION/&MD/&BAROSTAT", "MOTION.MD.BAROSTAT", [
                ("PRESSURE", "目标压强 [bar]，默认 0"),
                ("TIMECON", "压强弛豫时间 [fs]，默认 1000；太小会震荡，常用 100~1000"),
                ("VIRIAL", "维里计算：`XYZ`（默认）／`ATOMIC`／`MOLECULAR`"),
                ("TEMPERATURE", "恒压时用于动能换算的温度 [K]"),
                ("TEMP_TOL", "温度容差 [K]"),
            ]),
            ("&MOTION/&MD/&LANGEVIN", "MOTION.MD.LANGEVIN", [
                ("GAMMA", "摩擦系数 [fs^-1]，默认 0（关闭）"),
                ("NOISY_GAMMA", "附加随机力强度 [fs^-1]"),
                ("SHADOW_GAMMA", "影子 Langevin 阻尼 [fs^-1]"),
            ]),
            ("&MOTION/&MD/&AVERAGES", "MOTION.MD.AVERAGES", [
                ("ACQUISITION_START_TIME", "从第几 fs 开始统计平均（跳过平衡段）"),
                ("AVERAGE_COLVAR", "是否对集合变量求平均"),
            ]),
            ("&MOTION/&MD/&RESPA", "MOTION.MD.RESPA", [
                ("FREQUENCY", "多重时间步：快力每 N 步算一次、慢力每步算，默认 5"),
            ]),
        ],
        "example": """&MOTION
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
!   &END BAROSTAT""",
    },
    "NEB": {
        "title": "NEB（&MOTION/&BAND 微动弹性带）",
        "intro": (
            "`&MOTION/&BAND` 用一串 replica（image）连起首末态、找最小能量路径。\n"
            "**只需给两个端点结构**（`&REPLICA` 写两次坐标文件），中间点 CP2K 自己插值。\n"
            "找鞍点（过渡态）用 `BAND_TYPE CI-NEB`。"
        ),
        "blocks": [
            ("&MOTION/&BAND", "MOTION.BAND", [
                ("BAND_TYPE", "路径方法：`IT-NEB`（默认，改进切线）／`CI-NEB`（爬坡像）／`NEB`"),
                ("NUMBER_OF_REPLICA", "replica 数量（含两端），默认 10，通常要 16~32"),
                ("K_SPRING", "相邻 replica 的弹簧常数，默认 0.02；越大路径越紧、越不易甩出去"),
                ("POT_TYPE", "势能类型：`FULL`（默认）／`MIXED`（配合 &MIXED）"),
                ("NPROC_REP", "每个 replica 分几个 MPI 进程"),
                ("PROC_DIST_TYPE", "进程分配：`BLOCKED`（默认）／`INTERLEAVED`"),
                ("ALIGN_FRAMES", "自动对齐（消掉整体平移/转动）"),
                ("ROTATE_FRAMES", "自动转动对齐"),
                ("USE_COLVARS", "是否用集合变量约束路径"),
            ]),
            ("&MOTION/&BAND/&OPTIMIZE_BAND", "MOTION.BAND.OPTIMIZE_BAND", [
                ("OPT_TYPE", "优化器：`DIIS`（默认，快）／`SD`（稳）／`MD`"),
                ("OPTIMIZE_END_POINTS", "是否也优化两个端点结构"),
            ]),
            ("&MOTION/&BAND/&OPTIMIZE_BAND/&DIIS", "MOTION.BAND.OPTIMIZE_BAND.DIIS", [
                ("MAX_STEPS", "最大迭代步数，默认 100"),
                ("N_DIIS", "DIIS 子空间大小，默认 7"),
                ("STEPSIZE", "初始步长，默认 1.0"),
                ("MAX_STEPSIZE", "步长上限，默认 2.0；发散时调小"),
                ("MAX_SD_STEPS", "先跑几步最速下降热身再切 DIIS，默认 1"),
                ("NO_LS", "关闭线搜索"),
                ("NP_LS", "线搜索点数，默认 2"),
                ("CHECK_DIIS", "是否检查 DIIS 稳定性"),
            ]),
            ("&MOTION/&BAND/&CONVERGENCE_CONTROL", "MOTION.BAND.CONVERGENCE_CONTROL", [
                ("MAX_FORCE", "收敛判据：最大受力（默认 4.5e-4）"),
                ("RMS_FORCE", "收敛判据：受力均方根（默认 3.0e-4）"),
                ("MAX_DR", "收敛判据：最大位移（默认 2.0e-4）"),
                ("RMS_DR", "收敛判据：位移均方根（默认 1.0e-4）"),
            ]),
            ("&MOTION/&BAND/&REPLICA", "MOTION.BAND.REPLICA", [
                ("COORD_FILE_NAME", "该 replica 的坐标文件；**端点必填，中间点留空**由 CP2K 插值"),
                ("COLLECTIVE", "用集合变量定义该 replica（配合 &CONSTRAINT/&COLLECTIVE）"),
                ("&COORD / &VELOCITY", "也可直接内联坐标/速度（子段）"),
            ]),
            ("&MOTION/&BAND/&CI_NEB", "MOTION.BAND.CI_NEB", [
                ("NSTEPS_IT", "爬坡像的迭代间隔，默认 5"),
            ]),
            ("&MOTION/&BAND/&STRING_METHOD", "MOTION.BAND.STRING_METHOD", [
                ("SMOOTHING", "路径平滑参数，默认 0.2"),
                ("SPLINE_ORDER", "样条阶数，默认 1"),
            ]),
        ],
        "example": """&MOTION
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
&END MOTION""",
    },
    "输出控制": {
        "title": "输出文件控制（&PRINT 与 &EACH）",
        "intro": (
            "CP2K 输出分两类：**主日志**（stdout）和各 `&PRINT` 段指定的文件。\n"
            "每个 `&PRINT/<名字>` 段共用一套开关：段本身的值设详细程度（`SILENT`/`LOW`/\n"
            "`MEDIUM`/`HIGH`/`DEBUG`），`FILENAME` 指定文件，`&EACH` 里的\n"
            "`GEO_OPT`/`MD`/`QS_SCF` 等决定**隔几次输出**一次。\n"
            "注意 `FILENAME` 默认 `__STD_OUT__`，表示写进主日志而非单独文件。"
        ),
        "blocks": [
            ("通用开关（每个 &PRINT 段都有）", None, [
                ("SECTION_PARAMETERS", "段本身的值 = 详细程度：`SILENT`／`LOW`／`MEDIUM`／`HIGH`／`DEBUG`"),
                ("FILENAME", "输出文件名；`__STD_OUT__` 表示写主日志"),
                ("LOG_PRINT_KEY", "是否把该段输出同时写进主日志"),
                ("ADD_LAST", "文件名后缀策略：`NO`／`NUMERIC`（追加步号）／`SYMBOLIC`"),
                ("COMMON_ITERATION_LEVELS", "与全局迭代层级的关系（一般不用改）"),
                ("&EACH", "输出频率：子段内按 `MD`/`GEO_OPT`/`QS_SCF` 等分别设间隔"),
            ]),
            ("&MOTION/&PRINT", "MOTION.PRINT", [
                ("&TRAJECTORY", "轨迹文件：`FORMAT` 选 `XMOL`/`XYZ`/`PDB`，`UNIT` 定单位"),
                ("&FORCES", "每步受力输出（可写单独文件，避免刷屏）"),
                ("&STRESS", "应力张量随步输出"),
                ("&CELL", "晶胞参数随步输出"),
                ("&VELOCITIES", "速度输出"),
                ("&RESTART", "重启文件；`ADD_LAST NUMERIC`、`BACKUP_COPIES` 控制备份"),
                ("&RESTART_HISTORY", "历史重启文件（每步一个，可回溯）"),
                ("&FINAL_STRUCTURE", "收尾结构：默认同时出 `.xyz` 与 `.cif`"),
                ("&STRUCTURE_DATA", "自定义几何量（`DISTANCE`/`ANGLE`/`DIHEDRAL_ANGLE`）"),
            ]),
            ("&MOTION/&PRINT/&TRAJECTORY（关键项）", "MOTION.PRINT.TRAJECTORY", [
                ("FORMAT", "轨迹格式：`XMOL`（默认）／`XYZ`／`PDB`／…"),
                ("UNIT", "长度单位，默认 angstrom"),
                ("FILENAME", "轨迹文件名，例如 `traj.xyz`"),
                ("ADD_LAST", "`NUMERIC` 会在文件名后加步号"),
            ]),
            ("&MOTION/&PRINT/&RESTART（续算必调）", "MOTION.PRINT.RESTART", [
                ("ADD_LAST", "默认 `NUMERIC`；只想要单一重启文件就设 `NO`"),
                ("BACKUP_COPIES", "保留几份备份，默认 1，0 表示不备份"),
                ("SPLIT_RESTART_FILE", "是否拆成多个文件（大体系有用）"),
                ("FILENAME", "重启文件名"),
            ]),
            ("&MOTION/&PRINT/&FINAL_STRUCTURE", "MOTION.PRINT.FINAL_STRUCTURE", [
                ("FILENAME", "输出文件名前缀，默认 `FINAL`"),
                ("PRINT_XYZ", "是否输出 xyz（默认 T）"),
                ("PRINT_CIF", "是否输出 cif（默认 T）"),
            ]),
            ("&FORCE_EVAL/&PRINT", "FORCE_EVAL.PRINT", [
                ("&FORCES", "受力；`FORCE_UNIT` 默认 hartree/bohr，可改 eV/angstrom"),
                ("&STRESS_TENSOR", "应力张量；`STRESS_UNIT` 默认 bar"),
                ("&TOTAL_NUMBERS", "体系计数信息（原子数、电子数等）"),
                ("&DISTRIBUTION1D", "指定量的分布直方图"),
                ("&GRID_INFORMATION", "平面波网格信息"),
            ]),
            ("&FORCE_EVAL/&DFT/&PRINT（电子结构量）", "FORCE_EVAL.DFT.PRINT", [
                ("&MO_CUBES", "分子轨道 cube：`NHOMO`/`NLUMO` 控制输出几个，`STRIDE` 抽稀"),
                ("&E_DENSITY_CUBE", "电子密度 cube"),
                ("&MULLIKEN", "Mulliken 布居分析（含磁矩）"),
                ("&HIRSHFELD", "Hirshfeld 布居分析"),
                ("&DOS", "态密度；`DELTA_E` 展宽、`NLUMO` 空带数"),
                ("&BAND_STRUCTURE", "能带结构（需先算 k 点）"),
                ("&PLUS_U", "DFT+U 的占据矩阵/有效 U 输出（见第 6 节）"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF/&PRINT", "FORCE_EVAL.DFT.SCF.PRINT", [
                ("DM_RESTART_WRITE", "是否写密度矩阵重启文件"),
                ("&ITERATION_INFO", "每次 SCF 迭代的详细信息（子段）"),
                ("&DIIS_INFO", "DIIS 过程信息（子段）"),
                ("&TOTAL_DENSITIES", "总密度输出（子段）"),
                ("&MO_MAGNITUDE", "轨道磁矩相关输出（子段）"),
                ("&RESTART / &RESTART_HISTORY", "SCF 重启文件（子段）"),
            ]),
            ("&MOTION/&MD/&PRINT", "MOTION.MD.PRINT", [
                ("FORCE_LAST", "MD 最后一步是否强制输出受力，默认 F"),
            ]),
        ],
        "example": """&MOTION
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
&END FORCE_EVAL""",
    },
    "自旋磁矩": {
        "title": "自旋与磁矩（UKS / MAGNETIZATION / MULTIPLICITY）",
        "intro": (
            "开自旋分三步：① `UKS T` 打开自旋极化；② 用 `MULTIPLICITY` 或各原子的\n"
            "`MAGNETIZATION` 设初始自旋；③ 收敛后用 `&PRINT/&MULLIKEN` 看原子磁矩。\n"
            "`MAGNETIZATION` 只是**初猜**，不约束最终磁矩；要固定磁矩用 `&SMEAR` 的\n"
            "`FIXED_MAGNETIC_MOMENT` 或 `&MOM`。"
        ),
        "blocks": [
            ("&FORCE_EVAL/&DFT（自旋总开关）", "FORCE_EVAL.DFT", [
                ("UKS", "**自旋极化总开关**：闭壳层 `F`（默认），开自旋必须 `T`"),
                ("MULTIPLICITY", "自旋多重度 2S+1；`0`（默认）表示由磁矩/电子数自动定"),
                ("CHARGE", "总电荷，会直接影响可用的多重度"),
                ("RELAX_MULTIPLICITY", "多重度保持的模式（默认 0）"),
                ("ROKS", "限制性开壳层（ROKS），对称性破缺场景"),
            ]),
            ("&FORCE_EVAL/&SUBSYS/&KIND（每元素初猜磁矩）", "FORCE_EVAL.SUBSYS.KIND", [
                ("MAGNETIZATION", "该元素每个原子的初始磁矩 [μB]。**只是初猜**；铁磁给正、反铁磁给交替正负"),
                ("BASIS_SET", "基组（自旋极化要选带极化的基组）"),
                ("POTENTIAL", "赝势（注意赝势的 valence 配置影响可容纳的磁矩）"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF（收敛与初猜）", "FORCE_EVAL.DFT.SCF", [
                ("SCF_GUESS", "初猜来源：首次 `ATOMIC`；续算 `RESTART` 可保住磁矩态"),
                ("EPS_SCF", "收敛阈值；磁矩对收敛很敏感，建议收到 1e-6"),
                ("MAX_SCF", "迭代上限；磁性体系常需要 100~200"),
                ("LEVEL_SHIFT", "能级平移，帮助磁性/金属体系收敛"),
                ("ADDED_MOS", "空轨道数；smearing 或算自旋态时需要"),
                ("&SMEAR", "金属性磁体：展宽 + `FIXED_MAGNETIC_MOMENT` 固定总磁矩"),
                ("&MOM", "需要特定占据（如高自旋/低自旋态）时用它钉住轨道占据"),
            ]),
            ("&FORCE_EVAL/&DFT/&PRINT（读磁矩）", "FORCE_EVAL.DFT.PRINT", [
                ("&MULLIKEN", "Mulliken 布居 + 各原子磁矩，最常用的看磁矩方式"),
                ("&HIRSHFELD", "Hirshfeld 布居（对基组依赖更小）"),
                ("&MO_CUBES", "看自旋密度/轨道空间分布"),
                ("&E_DENSITY_CUBE", "自旋密度 cube（UKS 下会分 alpha/beta）"),
            ]),
        ],
        "example": """&FORCE_EVAL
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
&END FORCE_EVAL""",
    },
    "Hubbard": {
        "title": "Hubbard（DFT+U / &DFT_PLUS_U）",
        "intro": (
            "DFT+U 作用在 **&KIND 下的 &DFT_PLUS_U 子段**，即按元素种类分别给 U。\n"
            "最常用写法：给 `L`（角动量）和 `U_MINUS_J`（有效 U，单位 hartree）。\n"
            "**1 hartree = 27.2114 eV**；常见过渡金属氧化物 U_eff 约 2~5 eV。\n"
            "投影方式由 `&FORCE_EVAL/&DFT` 的 `PLUS_U_METHOD` 选（默认 MULLIKEN）。"
        ),
        "blocks": [
            ("&FORCE_EVAL/&SUBSYS/&KIND/&DFT_PLUS_U", "FORCE_EVAL.SUBSYS.KIND.DFT_PLUS_U", [
                ("SECTION_PARAMETERS", "写 `&DFT_PLUS_U` 即对该 KIND 启用（默认 F）"),
                ("L", "**作用在哪层轨道**：0=s，1=p，2=d，3=f。过渡金属 d 电子填 2"),
                ("U_MINUS_J", "**有效 U（U−J）[hartree]**，最常用的写法，直接填这一个"),
                ("U", "单独的库仑 U [hartree]（与 J 配合用）"),
                ("J", "单独的交换 J [hartree]"),
                ("J0", "裸交换参数 [hartree]"),
                ("ALPHA", "占据矩阵与投影的混合参数 [hartree]"),
                ("BETA", "另一个线性响应参数 [hartree]"),
                ("N", "要约束的电子数；-1 表示自动（默认）"),
                ("OCCUPATION", "目标占据数，用于约束占据"),
                ("U_RAMPING", "U 的线性爬坡终值 [hartree]，避免一开始就上大 U 导致 SCF 崩"),
                ("EPS_U_RAMPING", "爬坡收敛阈值"),
                ("INIT_U_RAMPING_EACH_SCF", "每次 SCF 是否重新初始化爬坡"),
                ("&ENFORCE_OCCUPATION", "强制特定 d 轨道占据（子段），用于钉住组态"),
                ("&MINIMUM_TRACKING_LINEAR_RESPONSE", "线性响应法自动算 U（子段）"),
                ("&ATOMIC_PROJECTOR_TENSORIAL", "张量型原子投影（子段）"),
            ]),
            ("&FORCE_EVAL/&DFT（+U 的全局设置）", "FORCE_EVAL.DFT", [
                ("PLUS_U_METHOD", "投影方式：`MULLIKEN`（默认）／`MULLIKEN_CHARGES`／`LOWDIN`／`ORTHOGONALIZATION`"),
                ("EPS_U_J_LOOP", "U/J 自洽循环阈值 [hartree]，默认 0.01"),
                ("MAX_MTLR_LOOP", "线性响应自洽循环上限，默认 10"),
                ("MTLR_REFERENCE_SCF", "线性响应参考 SCF 设置"),
            ]),
            ("&FORCE_EVAL/&SUBSYS/&KIND/&DFT_PLUS_U/&ENFORCE_OCCUPATION", "FORCE_EVAL.SUBSYS.KIND.DFT_PLUS_U.ENFORCE_OCCUPATION", [
                ("SECTION_PARAMETERS", "写 `&ENFORCE_OCCUPATION` 即启用"),
                ("NELEC", "强制各自旋通道的电子数（如 5 5 表示 d5 高自旋）"),
                ("ORBITALS", "强制占据的轨道编号"),
                ("SMEAR", "是否允许在这几个轨道内展宽"),
                ("EPS_SCF", "内层收敛阈值（默认极大值，表示不额外收敛）"),
                ("MAX_SCF", "内层最大步数，默认 -1（沿用外层）"),
            ]),
            ("&FORCE_EVAL/&DFT/&PRINT/&PLUS_U（诊断）", "FORCE_EVAL.DFT.PRINT.PLUS_U", [
                ("SECTION_PARAMETERS", "详细度（默认 `HIGH`）"),
                ("FILENAME", "输出文件；`__STD_OUT__` 表示写主日志"),
                ("ADD_LAST", "文件名后缀策略"),
                ("&EACH", "输出频率"),
            ]),
        ],
        "example": """&FORCE_EVAL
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
&END FORCE_EVAL""",
    },
    "多重态": {
        "title": "多重态与自旋态控制（MULTIPLICITY / MOM / ROKS / 线性响应）",
        "intro": (
            "「多重态」在 CP2K 里落在三处：`MULTIPLICITY`（总自旋）、\n"
            "`&MOM`（钉住轨道占据以锁定特定自旋态）、以及 `ROKS`/`&LOW_SPIN_ROKS`\n"
            "（对称性破缺/低自旋态）。要比较不同自旋态能量就固定 `MULTIPLICITY` 各算一次。"
        ),
        "blocks": [
            ("&FORCE_EVAL/&DFT（多重度）", "FORCE_EVAL.DFT", [
                ("MULTIPLICITY", "自旋多重度 2S+1：1=单重态、3=三重态、5=五重态…。`0`（默认）自动判定"),
                ("UKS", "自旋极化开关，比较不同多重态时必须 `T`"),
                ("CHARGE", "总电荷；改变它会影响可达的多重度"),
                ("ROKS", "限制性开壳层：处理对称性破缺/强关联"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF/&MOM（钉住占据）", "FORCE_EVAL.DFT.SCF.MOM", [
                ("MOM_TYPE", "`MOM`（默认）／`IMOM`（迭代 MOM）／`SCM`（自洽 MOM）"),
                ("OCC_ALPHA", "alpha 通道要**占据**的轨道号列表"),
                ("OCC_BETA", "beta 通道要**占据**的轨道号列表"),
                ("DEOCC_ALPHA", "alpha 通道要**清空**的轨道号列表"),
                ("DEOCC_BETA", "beta 通道要**清空**的轨道号列表"),
                ("START_ITER", "从第几步开始施加，默认 0"),
                ("PROJ_FORMULA", "投影判据：`NORM`（默认）等"),
            ]),
            ("&FORCE_EVAL/&DFT/&SCF/&SMEAR（允许分数占据）", "FORCE_EVAL.DFT.SCF.SMEAR", [
                ("FIXED_MAGNETIC_MOMENT", "**固定总磁矩**（μB）；负值表示不固定（默认 -100）"),
                ("METHOD", "展宽函数：`FERMI_DIRAC`／`GAUSSIAN`（默认）"),
                ("ELECTRONIC_TEMPERATURE", "电子温度 [K]，默认 300"),
                ("SIGMA", "展宽宽度 [hartree]，默认 0.002"),
            ]),
            ("&FORCE_EVAL/&DFT/&LOW_SPIN_ROKS", "FORCE_EVAL.DFT.LOW_SPIN_ROKS", [
                ("SPIN_CONFIGURATION", "指定各轨道的自旋排布（低自旋态）"),
                ("ENERGY_SCALING", "各组的能量缩放因子"),
            ]),
            ("&FORCE_EVAL/&BSSE/&CONFIGURATION（片段多重度）", "FORCE_EVAL.BSSE.CONFIGURATION", [
                ("MULTIPLICITY", "片段各自的多重度（做 BSSE/片段分析时用）"),
                ("CHARGE", "片段电荷"),
            ]),
        ],
        "example": """! 比较同一体系的高自旋 / 低自旋态：分别固定 MULTIPLICITY 各算一次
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
!   &END SCF""",
    },
}



# --------------------------------------------------------------------------- #
# 提取层
# --------------------------------------------------------------------------- #
def load_tree() -> dict:
    path = ROOT / H.OUTDIR / "CP2K_INPUT_REFERENCE.json"
    if not path.is_file():
        sys.exit(f"找不到 {path}，先跑 python tools/cp2k_ref_hierarchy.py")
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def index_sections(tree: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}

    def walk(nodes, parent=""):
        for n in nodes:
            path = f"{parent}.{n['name']}" if parent else n["name"]
            out[path] = n
            walk(n.get("sections", []), path)

    walk(tree["sections"])
    return out


def find_by_suffix(index: dict[str, dict], suffix: str) -> dict | None:
    """按段名找一个唯一匹配的 section（用于自动补 &PRINT 子段的默认信息）。"""
    hits = [n for path, n in index.items() if path.endswith(suffix)]
    return hits[0] if len(hits) == 1 else None


def kw_lookup(section: dict) -> dict[str, dict]:
    return {k["name"]: k for k in section.get("keywords", [])}


def fmt_meta(kw: dict) -> str:
    """把类型/默认值渲染成紧凑的一行。"""
    dtype = kw.get("type") or "?"
    default = kw.get("default") or ""
    if default:
        # 默认值里有单位（如 "3.00000000E-003 [bohr]"），压缩一下数字位数
        return f"`{dtype}`，默认 `{default}`"
    return f"`{dtype}`"


#: 表格里以 `&` 开头的名字默认按"该段的子段"核对存在性。但有些条目只是想说明
#: "这里还能挂这类子段"（例如任意泛函分量、&EACH），在手册里未必是独立子段，
#: 这类按原样展示、不做存在性校验。
GENERIC_MARKERS = {
    "&EACH",
    "&LIBXC",
    "&PBE",
    "&BECKE88 / &LYP / &VWN …",
    "&COORD / &VELOCITY",
    "&RESTART / &RESTART_HISTORY",
}


def gh_slug(heading: str) -> str:
    """按 GitHub/CommonMark 的规则把标题转成锚点 id。

    规则：转小写 → 去掉标点（保留中日韩文字、下划线、连字符、空格）→ 空格转换连字符。
    目录里的链接必须用同一个函数算，否则标题一改链接就断。
    """
    s = heading.strip().lower()
    s = re.sub(r"[^\w\u4e00-\u9fff\s-]", "", s)
    return re.sub(r"\s+", "-", s)


def render(notes: dict, index: dict[str, dict]) -> str:
    out: list[str] = []
    out.append("# CP2K 常用参数速查")
    out.append("")
    out.append(
        "覆盖：单点能 · SCF 详细控制 · 基础设置（基组/泛函）· 离子与单胞弛豫 · "
        "AIMD · NEB · 输出控制 · 自旋磁矩 · Hubbard(+U) · 多重态"
    )
    out.append("")
    out.append(
        "本文件由 [`tools/make_cheatsheet.py`](../tools/make_cheatsheet.py) 生成；"
        "**参数的类型与默认值自动取自** "
        "[`CP2K_INPUT_REFERENCE.json`](CP2K_INPUT_REFERENCE.json)（源自 CP2K 官方手册），"
        "说明文字在生成脚本里维护。"
    )
    out.append("")
    out.append("> 全量层级树见 [`CP2K_INPUT_REFERENCE.txt`](CP2K_INPUT_REFERENCE.txt)；"
               "本文件只挑日常最常改的部分，方便照着写输入。")
    out.append("> 想知道「某个段里到底该关心哪几个参数」，看 "
               "[`USER_PARAMETERS.md`](USER_PARAMETERS.md)（手册标 ⭐ 的参数清单）。")
    out.append("> 表格里 `&XXX` 是**子段**，不带 `&` 的才是参数。")
    out.append("")
    out.append("## 目录")
    out.append("")
    for i, (_key, spec) in enumerate(notes.items(), 1):
        # 标题实际写成 "## {i}. {title}"，锚点必须用同一个 slug 规则算出来
        title = spec["title"]
        out.append(f"{i}. [{title}](#{gh_slug(f'{i}. {title}')})")
    out.append("")

    for i, (_key, spec) in enumerate(notes.items(), 1):
        out.append(f"## {i}. {spec['title']}")
        out.append("")
        out.append(spec["intro"])
        out.append("")
        for block in spec["blocks"]:
            heading, path, params = block[0], block[1], block[2]
            # 第 4 个元素（可选）显式指定子段的完整路径，避免重名歧义
            sub_paths: dict[str, str] = block[3] if len(block) > 3 else {}
            out.append(f"### `{heading}`")
            out.append("")
            out.append("| 参数 | 类型/默认值 | 说明 |")
            out.append("|---|---|---|")
            if path is None:
                # 只有通用规则、没有具体段可查
                for name, note in params:
                    out.append(f"| `{name}` | （见各子段） | {note} |")
                out.append("")
                continue
            section = index.get(path)
            if section is None:
                out.append(f"| — | ⚠️ 层级树里没有 `{path}` | — |")
                out.append("")
                continue
            lookup = kw_lookup(section)
            subs = {s["name"] for s in section.get("sections", [])}
            for name, note in params:
                if name.startswith("&"):
                    child = name[1:]
                    if name in GENERIC_MARKERS:
                        # 只是提示"这里能挂这类子段"，不校验存在性
                        out.append(f"| **`{name}`** | 子段 | {note} |")
                    elif child in subs:
                        kid = index.get(f"{path}.{child}")
                        n_kw = len(kid.get("keywords", [])) if kid else 0
                        out.append(f"| **`{name}`** | 子段（{n_kw} 个参数） | {note} |")
                    else:
                        out.append(f"| **`{name}`** | ⚠️ 该段下未找到 | {note} |")
                    continue
                kw = lookup.get(name)
                if kw is None:
                    out.append(f"| `{name}` | ⚠️ 该段下未找到 | {note} |")
                    continue
                out.append(f"| `{name}` | {fmt_meta(kw)} | {note} |")
            # 该段还有哪些没列出来的参数，给个提示
            listed = {n[1:] if n.startswith("&") else n for n, _ in params}
            rest = [k["name"] for k in section["keywords"] if k["name"] not in listed]
            rest = [r for r in rest if not r.startswith("__")]
            if rest:
                out.append("")
                out.append(f"<sub>该段其余参数：{', '.join(f'`{r}`' for r in rest)}</sub>")
            out.append("")
        out.append("### 最小可跑示例")
        out.append("")
        out.append("```text")
        out.append(spec["example"])
        out.append("```")
        out.append("")

    out.append("## 生成与校验")
    out.append("")
    out.append("```bash")
    out.append("python tools/make_cheatsheet.py          # 重新生成本文件")
    out.append("python tools/make_cheatsheet.py --check  # 只检查是否最新")
    out.append("```")
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成常用参数速查文档")
    parser.add_argument("--check", action="store_true", help="只校验产物是否最新")
    args = parser.parse_args(argv)

    text = render(NOTES, index_sections(load_tree()))
    target = ROOT / H.OUTDIR / OUTFILE

    if args.check:
        if not target.is_file():
            print(f"{target} 不存在")
            return 1
        if target.read_text(encoding="utf-8") != text:
            print(f"{target} 已过期，请跑 python tools/make_cheatsheet.py")
            return 1
        print(f"[OK] {target.name} 是最新的")
        return 0

    target.write_text(text, encoding="utf-8")
    print(f"已写入 {target}（{len(text)} 字符）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
