# CP2KFLOW 各模式执行逻辑说明

本文档逐条梳理 `cp2kflow.py` 全部子命令的触发条件、前置依赖、交互问答、内部处理步骤、产物与关键阈值，用于快速理解代码行为与排障。

> **状态说明（2026-12）**：本文档是历史行为快照，部分行号、默认路径和前置条件已经过时。
> 当前入口、配置目录、阶段契约和新增参数请以
> [`README.md`](../README.md)、[`docs/architecture.md`](architecture.md)、
> [`docs/hpc_setup.md`](hpc_setup.md) 为准。

- 对应版本：`help_menu.py` 中标注的 `v.2026.06.23`
- 代码范围：`cp2kflow.py`、`help_menu.py`、`common.py`、`opt/`、`aimd/`、`neb/`、`esc.py`、`restart.py`、`convert.py`、`conv.py`
- 行号引用格式：`文件:行号`（基于当前仓库快照）

---

## 0. 运行环境与共同前提

这套脚本本质上是 **“CP2K 输入文件流水线生成器”**，本身不做任何第一性原理计算，只负责：

1. 读取上一步的结构 / 日志；
2. 通过 `input()` 交互收集参数；
3. 用**逐行文本状态机**改写 CP2K `.inp`（而不是用模板引擎）；
4. 同步/改写 `cp2k_slurm.sh`（缺失时可用 `slurm` 子命令生成）；
5. 必要时调用 `sbatch` / `squeue` / 交互式 `Multiwfn`。

因此它带有很强的环境假设：

| 假设 | 具体表现 |
| --- | --- |
| 运行平台为 Linux 超算节点 | 依赖 `bash -ic` 启动 Multiwfn、`sbatch`、`squeue`；Windows 下除纯解析类命令（`conv`、`convert`、`slurm`）外均不可用 |
| 工作目录 = 任务目录 | 所有模式都用 `os.getcwd()` / `.` 作为数据源，不做参数化的目录遍历（NEB、AIMD 除外） |
| 提交脚本 `cp2k_slurm.sh` 由用户提供或生成 | 各模式靠它继承 `#SBATCH -t`、`--ntasks-per-node`，并改写 `INPUT_FILE=` / `OUTPUT_FILE=`；`python cp2kflow.py slurm` 可交互生成（见 §3.12） |
| CP2K 数据目录 | 默认 `/home/user/conda3/cp2k-2025.1/data`（`basis_sets.DATA_DIR`，可用 `CP2K_DATA_DIR` 覆盖）；`slurm/generator.py` 的 `DEFAULTS` 仍硬编码（README 记录的是 2026.1 编译版，版本号不一致） |
| 结构格式约定 | VASP `POSCAR` / `CONTCAR` 用 ASE 读写；轨迹用 CP2K 的 `*.xyz`（注释行含 `i = N`）、`*.cell`（首列 Step）、`*.ener`、`*.pdb` |
| 依赖库 | `numpy`、`scipy`、`ase`（`common.py` 导入失败会直接打印 traceback 并 `sys.exit(1)`） |

> ⚠️ 所有交互提示都依赖 `input()`，因此这些命令**必须在有 TTY 的终端**里跑；`stdout` 被重定向或通过管道喂入时会立刻 `EOFError`（`cell_opt` / `esc` / NEB 内部调用 Multiwfn 时是刻意用管道喂 stdin，属于例外）。

---

## 1. 入口路由（`cp2kflow.py:16-103`）

```text
python cp2kflow.py <命令> [参数]
```

| 命令 | 分支 | 目标函数 | 参数含义 / 默认值 |
| --- | --- | --- | --- |
| `cell` | `cp2kflow.py:28` | `opt.cell_opt.run_cell_opt_workflow` | 无 |
| `geo` | `cp2kflow.py:30` | `opt.geo_opt.run_geo_opt_workflow` | 无 |
| `dos` | `cp2kflow.py:32` | `esc.run_pdos_workflow` | 无 |
| `slurm` | `cp2kflow.py:34` | `slurm.run_slurm_workflow` | 无（交互式向导；自动探测 `.inp`，优先 `cell_opt.inp` → `cell_opt.out`） |
| `neb_endpoint` | `cp2kflow.py:37` | `neb.neb_endpoint.run_neb_endpoint_workflow` | `[文件夹]`，默认 `neb`；端点建模并提交 |
| `neb_interpolation` | `cp2kflow.py:39` | `neb.neb_interpolation.run_neb_interpolation_workflow` | `[文件夹]`，默认 `neb`；等待收敛、插值并提交 NEB |
| `neb` | `cp2kflow.py:41` | 依次调用 `run_neb_endpoint_workflow` + `run_neb_interpolation_workflow` | `[文件夹]`，默认 `neb`；一键连跑两个阶段 |
| `neb_relay` | `cp2kflow.py:45` | `neb.neb_relay.run_neb_relay_workflow` | `[帧序号]`，默认 `-1`（最后一帧）；别名 `neb_continue`，旧命令 `neb3` 已移除 |
| `aimd_single` | `cp2kflow.py:49` | `aimd.aimd_single.run_aimd_single_workflow` | `[文件夹]`，缺省为 `aimd_<温度>`（如 `aimd_300`） |
| `aimd_grad` | `cp2kflow.py:52` | `aimd.aimd_grad.run_aimd_grad_workflow` | `[文件夹]`，默认 `gradient_md` |
| `restart` | `cp2kflow.py:56` | `restart.run_restart_workflow` | 无参数 = 断点接力；`pos` / `frc` / `cell` / `ener` / `out` / `md` 为清洗子模式 |
| `convert` | `cp2kflow.py:77` | `convert.run_pdb_to_contcar_workflow`（`pdb`）/ `convert.run_pdb_to_cell_xyz_workflow`（`pdb_xyz`） | 必须带子参数，否则打印帮助并 `exit(1)` |
| `conv` | `cp2kflow.py:91` | 无子参数 → `conv.run_convergence_workflow`；`neb_energy`/`e` → `run_neb_energy_workflow`；`neb_force`/`f` → `run_neb_force_workflow`；`neb_traj`/`t` → `run_neb_traj_workflow` | `neb_energy` 可带 `[步数]`（默认 15，函数内部又读一次 `sys.argv[3]`）；`neb_traj` 可带 `[帧数]`（默认 `-1`） |
| `help` / `h` / `-h` / `--help` | `cp2kflow.py:104` | `help_menu.print_help_menu` | — |
| 其它 / 无参数 | `cp2kflow.py:17-19,106-108` | 打印帮助；无参数时 `exit(1)` | — |

补充细节：

- `cp2kflow.py:23` 计算了 `base_dir_arg`（默认 `md` 或 `neb`），但只有 `neb` 分支使用；`aimd_*` 分支重新读了一次 `sys.argv[2]`，该变量对 AIMD 实际是死代码。
- 命令名统一 `.lower()`，因此 `CELL`、`Geo` 均可识别；子参数（`pos`、`pdb`、`neb_energy`）同样做了小写化。
- `cmd_arg == 'dos'` 走的是 `esc.py`，模块名与命令名不一致是历史原因。

---

## 2. 公共底层（`common.py`）

所有模式都直接或间接依赖这里的 4 组能力。

### 2.1 依赖兼容补丁（`common.py:10-74`）

- `scipy.integrate.cumtrapz` ↔ `cumulative_trapezoid` 双向别名：兼容新旧 SciPy，供 ASE 内部使用。
- ASE NEB 路径兼容：先试 `ase.mep.neb`，失败退回 `ase.neb`。
- **Monkey-patch** `NEB.__ase_optimizable__`：给 `ase.mep.NEB` 和 `NEB` 类挂上 `NEBOptimizableWrapper`（`common.py:27-61`），把中间镜像打包成 ASE 优化器所需的 `Optimizable` 接口（`get_positions` / `set_positions` / `get_gradient` / `gradient_norm` / `converged`）。这样在较新 ASE 版本里也能用 `BFGS` 等优化器对 NEB 对象做插值/优化。
- 导入失败时打印醒目告警 + traceback 后 `exit(1)`，不会静默降级。

### 2.2 结构解析

| 函数 | 位置 | 逻辑 |
| --- | --- | --- |
| `parse_cell_from_inp(inp_path)` | `common.py:79` | 逐行找以 `A ` / `B ` / `C ` 开头的行（**先 `strip().upper()`，因此 `a 1 0 0` 也能命中**），取后 3 个浮点作为晶格矢量；必须凑满 3 组才返回，否则 `None` |
| `parse_last_frame(folder_path)` | `common.py:100` | 需要**同时**存在 `*.cell` 与 `*.xyz`；`.cell` 取最后一条 ≥11 列的有效行（列序：Step、Time、A(3)、B(3)、C(3)、Volume），`.xyz` 由 ASE 读最后一帧，然后把 `.cell` 的矢量塞回去，`pbc=True` |
| `parse_last_frame_with_explicit_cell(folder, cell_vectors)` | `common.py:130` | 不解析 `.cell`，直接用调用方从 `.inp` 里提取的晶胞矢量封装备份结构（NEB 端点专用快通道） |

⚠️ `parse_last_frame` 里 `glob("*-pos-1.xyz") + glob("*.xyz")` 之后只做了去重，**没有按修改时间排序**，取的是 `xyz_files[0]`。同一目录存在多个轨迹（如续跑前的旧轨迹）时可能读到非最新文件；`geo` 与 `aimd_*` 都受此影响。

---

## 3. 各模式执行逻辑

### 3.1 `cell` —— 全胞变胞优化初始化（`opt/cell_opt.py:7`）

**目标**：以 `POSCAR` 为起点，让 Multiwfn 生成一份 CP2K 变胞优化输入骨架，再整体重写成“高精自旋 + DFT+U + 严格收敛”的 `cell_opt.inp`；基组/赝势按 GTH 或 UZH 协议自动配对（含镧系 LnPP1/LnPP2 自动选择）。

**前置**：当前目录存在 `POSCAR`（否则 `exit(1)`）；`Multiwfn` 在 `bash -ic` 环境下可执行。

**执行链**

1. **元素统计**：ASE 读 `POSCAR`，得到 `符号 -> 数量` 映射与去重元素表。
2. **协议集选择（先于其他参数）**：
   - `2`（默认）**GTH**：主族/过渡金属用 `BASIS_MOLOPT` + `POTENTIAL`；若检测到镧系，按自旋追加：
     - 考虑自旋（UKS）：`BASIS_MOLOPT_LnPP1` + `LnPP1_POTENTIALS`（4f 在价层，q 随元素变化）；
     - 不考虑自旋：`BASIS_MOLOPT_LnPP2` + `LnPP2_POTENTIALS`（4f 在芯里，统一 q11）；
   - 若检测到**锕系**（Ac–Lr）：GTH 与 UZH 都会追加 `BASIS_MOLOPT_AcPP1` + `AcPP1_POTENTIALS`；
   - `1` **UZH**：`BASIS_MOLOPT_UZH` + `POTENTIAL_UZH`；
   - 数据目录默认 `/home/user/conda3/cp2k-2025.1/data`，可用环境变量 `CP2K_DATA_DIR` 覆盖（`basis_sets.py`）；
   - 有镧系/锕系时：把基础基组与 LnPP/AcPP 基组合并成任务目录的 `newbasis`，基础赝势与 LnPP/AcPP 赝势合并成 `newpotentials`；GTH 的基础赝势优先用 `GTH_POTENTIALS`（没有则退回 `POTENTIAL`）。输入只写一行 `BASIS_SET_FILE_NAME .../newbasis` 和一行 `POTENTIAL_FILE_NAME .../newpotentials`；
   - 合并时会**过滤掉基础库中的镧系/锕系条目**，避免同一元素出现两套赝势（例如基础库的 `Gd GTH-PBE-q18` 与 LnPP2 的 `Gd GTH-PBE-q11` 同时存在，CP2K 的核心密度计算可能取错）；
   - 无 f 元素时：`BASIS_MOLOPT` + `GTH_POTENTIALS`（没有则 `POTENTIAL`）；也可用 `CP2KFLOW_POTENTIAL_FILE` 指定现成的全集赝势文件；
   - 镧系/锕系的 `BASIS_SET` / `POTENTIAL` 会按所选库里的**真实条目名**重写（如 LnPP1 的 `DZV-MOLOPT-GTH` / `GTH-PBE-q18`、AcPP1 的 `DZVP-MOLOPT-SR-GTH-q14` / `GTH-PBE-q14`）。
3. **自旋与 +U**：
   - 询问是否 UKS（默认 y）；若含过渡金属，则按内置 30 元素表（`cell_opt.py:43-54`，Sc→Hg，含 `MAG` 与 `U_MINUS_J [eV]` 默认值）列出并允许逐元素覆写。
   - 镧系按三价 Hund 规则补 `MAGNETIZATION`（Ce 1 … Gd 7 … Yb 1），并计入 `MULTIPLICITY`；4f 的 +U 不会自动加。
   - 锕系的磁矩不自动猜测，交互式询问（默认 0），并计入 `MULTIPLICITY`。
   - 计算 `MULTIPLICITY = int(Σ 原子数 × MAG) + 1`，下限 1。
4. **色散校正**（`cell_opt.py:101-108`）：1 = DFT-D3（零阻尼）、2 = DFT-D3(BJ)、3 = DFT-D4、4 = 关闭；对应在 `&END XC` 前注入 `&VDW_POTENTIAL`（D3/D3(BJ) 用 `dftd3.dat`，D4 不带参数文件）。
5. **高精门禁**：
   - `MAX_ITER`（200）、`TRUST_RADIUS`（0.1 Å）；
   - `EPS_SCF` 支持 **eV 或 Ha** 输入：裸数字/`eV` 后缀按 eV 转 Hartree，`Ha`/`hartree` 后缀直接使用（`common.parse_eps_scf`）；
   - `MAX_SCF`（500）；
   - SCF 算法二选一：`OT ON`（DIIS，或 CG + `LINE_SEARCH 2PNT`，`PRECONDITIONER FULL_SINGLE_INVERSE`，带 `&OUTER_SCF` `MAX_SCF 10`）或 `OT OFF` + `ADDED_MOS -1` + `&SMEAR FERMI_DIRAC`（默认 580 K）+ `BROYDEN_MIXING ALPHA 0.03 NBROYDEN 8`；
   - 收敛标准按 **eV/Å 输入**，换算 `MAX_FORCE = 目标 / 51.422067`（Hartree/Bohr），其余三项按比例：`RMS_FORCE = MAX/1.5`、`MAX_DR = MAX/2.25`、`RMS_DR = MAX/4.5`；若目标恰为 0.05 则直接用预置经典四元组 `1.0E-3 / 6.5E-4 / 4.4E-4 / 2.2E-4`。
6. **调用 Multiwfn 生成骨架**：`subprocess.run(["bash","-ic","Multiwfn"], input="POSCAR\ncp2k\n<abs>/cell_opt.inp\n-1\n4\n[2\n<basis>\n]0\nq\n")`，stdout/stderr 全部丢弃（`cell_opt.py:170-176`）。随后只检查文件是否生成。
   - 这串 `-1 / 4 / [2 / <basis>] / 0 / q` 是**模拟人工点菜单的固定按键序列**；`2 / <basis>` 可选，用于显式指定 Multiwfn 基组（有镧系/锕系时默认选 `2` = `DZVP-MOLOPT-SR-GTH`，否则不发送、沿用 Multiwfn 原默认）（边界条件 → 任务模板 → 收尾），具体菜单语义随 Multiwfn 版本变化；脚本不做校验，若菜单顺序变了就会生成错误骨架而不报错，只能靠后续文本重写兜底。
7. **文本重写（核心）**：逐行扫描刚生成的 `cell_opt.inp`，维护 `skip_scf_block` / `skip_cell_opt_block` / `skip_kpoints_block` / `skip_vdw_block` 状态：
   - `&FORCE_EVAL` 后注入 `STRESS_TENSOR ANALYTICAL`，并删除旧的 `&STRESS_TENSOR`；
   - **整块删除 `&KPOINTS`**（锁死纯 Γ 点）；
   - **整块删除旧 `&VDW_POTENTIAL`**，在 `&END XC` 前按所选类型重写（`&END XC` 用 token 精确匹配，避免误伤 `&END XC_FUNCTIONAL`）；
   - 整块替换 `&SCF`（按第 5 步的两种模板）；
   - 整块替换 `&CELL_OPT`：`MAX_ITER`、`OPTIMIZER BFGS`、四项收敛门禁、`&BFGS TRUST_RADIUS`；
   - `&KIND` 内：镧系/锕系用解析出的真实基组/赝势名重写；非镧系在 UZH 协议下做 `MOLOPT-...` → `MOLOPT-PBE-GTH-qN` 规整；在 `&END KIND` 前注入过渡金属的 `MAGNETIZATION` 与 `&DFT_PLUS_U`，以及镧系的 `MAGNETIZATION`；
   - 覆写 `BASIS_SET_FILE_NAME`（可多行，来自协议解析）/ `POTENTIAL_FILE_NAME`（多库时指向合并后的 `POTENTIAL` 或 `POTENTIAL_local`）/ `CUTOFF 500` / `REL_CUTOFF 60` / `CHARGE 0`；
   - `MULTIPLICITY` 行后追加 `UKS .TRUE./.FALSE.`，并删除原有的 `UKS` 行（避免重复定义）。
8. **奇偶校验**：从骨架的 `&KIND` 解析每元素价电子数（`q_map`），镧系/锕系的 q 以**实际选中的赝势**名称为准（LnPP1 随元素变化、LnPP2 统一 q11、AcPP1 随元素变化），再计算全胞总价电子 `N`；若 `(N + MULTIPLICITY) % 2 != 1`，说明自旋多重度与电子数奇偶不匹配（CP2K LSD 会 Abort），自动把 `MULTIPLICITY` 加 1。

**产物**：覆盖写回的 `cell_opt.inp`（绝对路径打印）。

> CP2K 限制：`BASIS_SET_FILE_NAME` 可以重复多次（所以镧系/锕系基组能直接写各自路径），但 `POTENTIAL_FILE_NAME` 只能出现一次（参见 [CP2K-user: cannot use multiple Potential files](https://lists.cp2k.org/archives/cp2k-user/2024-August/020674.html)）；两套赝势必须落到同一个文件里。若你已有现成的全集赝势文件，可设 `CP2KFLOW_POTENTIAL_FILE=/path/to/file` 直接使用，不再生成合并文件。

**注意**：本模式**不生成/不提交** `cp2k_slurm.sh`，需要用户自行准备（或用 `python cp2kflow.py slurm` 生成）；多库时会在任务目录生成 `POTENTIAL`（或 `POTENTIAL_local`）；这是因为 CP2K 的 `POTENTIAL_FILE_NAME` 只能接受一个文件，无法像基组那样写多行。

---

### 3.2 `geo` —— 固定单胞离子弛豫（`opt/geo_opt.py:7`）

**目标**：把 `cell_opt.inp` 改造成固定晶格的 `geo_opt.inp`——只把 `&CELL_OPT` 门禁换名为 `&GEO_OPT`，并用 Multiwfn 重新生成 `&CELL` / `&COORD`，其余电子步、+U、基组全部原样继承。

**前置**：母版 `cell_opt.inp`（缺失时退而取 `*cell_opt*.inp` 或目录内任一非 `geo_opt`/`neb`/`dos` 的 `*.inp`）。运行时会打印从母版继承的协议（GTH / GTH+LnPP1 / GTH+LnPP2 / UZH）。

**结构来源**（`geo_opt.py:13-26`）：

1. `parse_last_frame(".")` —— 有 `*.cell` + `*.xyz` 时取轨迹最后一帧；
2. 回退 `CONTCAR`；
3. 再回退 `POSCAR`；
4. 都没有则 `exit(1)`。

> ⚠️ 无论来源如何，脚本都会用 ASE 以 `direct=True` **覆盖写当前目录的 `POSCAR`**（`geo_opt.py:25-26`）。

**执行链**

1. 结构落盘为 `POSCAR`，再读取母版 `cell_opt.inp` 全量行。
2. **Multiwfn 提取几何**：喂入 `POSCAR\ncp2k\n<abs>/tmp_multiwfn.inp\n-1\n3\n0\nq`（`geo_opt.py:42-49`），只保留产物中的 `&CELL` 与 `&COORD` 正文，随后删除 `tmp_multiwfn.inp`。
3. 逐行改写（`geo_opt.py:96-161`）：
   - `RUN_TYPE` → `RUN_TYPE GEO_OPT`（保留缩进）；
   - 删除 `STRESS_TENSOR` 行与整块 `&STRESS_TENSOR`（固胞不需要应力）；
   - `&CELL_OPT` / `&END CELL_OPT` **仅改名为** `&GEO_OPT` / `&END GEO_OPT`，块内 `MAX_ITER`、四项收敛门禁、`&BFGS TRUST_RADIUS` **全部原样继承**（默认是 cell 级的 200 步与 `1.0E-3` 力门禁）；
   - 在 `&SUBSYS` 处写入 Multiwfn 解析出的 `&CELL` / `&COORD`，并整块丢弃母版旧的同名块；
   - 其余内容（`&DFT`、`&KIND`、`&SCF`、`&VDW_POTENTIAL`）原样放行。
4. 写出 `geo_opt.inp`。
5. **同步提交脚本**：若目录内存在 `cp2k_slurm.sh`，把 `INPUT_FILE=` / `OUTPUT_FILE=` 改写为 `geo_opt.inp` / `geo_opt.out`（`l.strip().startswith` 匹配，缩进不敏感，`geo_opt.py:167-180`）；文件不存在时只打印提示，建议先运行 `python cp2kflow.py slurm`。

**产物**：`geo_opt.inp`、被覆盖的 `POSCAR`、改写后的 `cp2k_slurm.sh`。

**注意**：

- 收敛门槛继承自 cell 优化（`MAX_FORCE 1.0E-3` 等），不再是旧版硬编码的 500 步 / `1.0E-4`；需要更高精度请手改 `&GEO_OPT`。
- 本模式是后续 `aimd_single` / `aimd_grad` / `neb` 的**强制前置**——它们都直接读 `geo_opt.inp` 当母版。

---

### 3.3 `dos` —— 超胞 Γ 点 evGW0 态密度（`esc.py:8`）

**目标**：在独立 `dos/` 子目录里，基于优化后的结构生成一份 `RUN_TYPE ENERGY` + PBE + `RI_RPA`/`evGW0` + PDOS 的 `dos.inp`，并同步一份专属 Slurm 脚本。

**执行链**

1. **结构源**：`CONTCAR` 优先，缺失回退 `POSCAR`，都没有 `exit(1)`。
2. **建目录**：创建 `dos/`，把结构复制成 `dos/POSCAR`。
3. **Slurm 同步**：复制 `cp2k_slurm.sh` 到 `dos/`，用正则改写三处：`INPUT_FILE="dos.inp"`、`OUTPUT_FILE="dos.out"`、`#SBATCH -J cp2k_dos`；没有 `cp2k_slurm.sh` 时只提示、跳过（不阻断）。
4. **母版参数继承**：在**当前目录**找第一个含 `cell_opt`/`geo_opt` 的 `*.inp`（否则取任意非 `dos.inp` 的 `*.inp`），提取：
   **全部** `BASIS_SET_FILE_NAME`（父目录可能有多行，如 `BASIS_MOLOPT` + `BASIS_MOLOPT_LnPP1`）、`POTENTIAL_FILE_NAME`、`CHARGE`、`MULTIPLICITY`、`UKS`、`CUTOFF`、`REL_CUTOFF`、`EPS_SCF`、`EPS_DEFAULT`，以及**每个 `&KIND` 块的正文行**（保留 `MAGNETIZATION`、基组、`&DFT_PLUS_U`）。
   找不到母版时使用内置默认：UZH 基组/赝势、`charge 0`、`mult 1`、`UKS .FALSE.`、`cutoff 500`、`rel_cutoff 60`、`EPS_SCF 1.0E-6`、`EPS_DEFAULT 1.0E-11`。
5. **Multiwfn 生成骨架**：`chdir dos/` → 喂入 `POSCAR\ncp2k\ndos.inp\n0\nq`（`esc.py:124-139`），同样只校验文件存在。
6. **只提取几何**：从 Multiwfn 产物中抓 `&CELL` 与 `&COORD` 两块内容，其余全部丢弃。
7. **黄金顺序重组**（`esc.py:172-254`），最终文件结构固定为：
   `&GLOBAL(PROJECT dos, RUN_TYPE ENERGY, PRINT_LEVEL LOW)` → `&FORCE_EVAL(METHOD Quickstep)` → `&SUBSYS(&CELL, &COORD, &KIND×N)` → `&DFT(基组/赝势/CHARGE/MULTIPLICITY/UKS, &QS EPS_DEFAULT, &MGRID CUTOFF+REL_CUTOFF, &SCF OT DIIS FULL_SINGLE_INVERSE MAX_SCF 500, &XC PBE + &WF_CORRELATION &RI_RPA QUADRATURE_POINTS 30 + &GW SELF_CONSISTENCY EVGW0, &PRINT &PDOS APPEND F/COMPONENTS T/NLUMO 100)`。
8. `chdir` 回原目录并打印完成信息。

**产物**：`dos/POSCAR`、`dos/cp2k_slurm.sh`、`dos/dos.inp`。

**注意**：最终 `dos.inp` **没有 `&KPOINTS`**（纯 Γ 点）；本模式不自动提交作业。

---

### 3.4 `neb_endpoint` / `neb_interpolation` —— NEB 三阶段流程（`neb/neb_endpoint.py:9`、`neb/neb_interpolation.py:20`）

NEB 按阶段拆成三个文件 / 命令，避免一个函数里混着“造端点、等收敛、插值、提交”四种职责：

| 阶段 | 文件 | 命令 | 职责 |
| --- | --- | --- | --- |
| neb_endpoint | `neb/neb_endpoint.py` | `neb_endpoint [文件夹]` | 造 IS/FS 端点、写 `geo_opt.inp` 与 Slurm、提交端点优化 |
| neb_interpolation | `neb/neb_interpolation.py` | `neb_interpolation [文件夹]` | 等端点收敛 → 插值 → 组装 `neb.inp` → 提交 NEB |
| neb_relay | `neb/neb_relay.py` | `neb_relay [帧序号]` | 从历史帧接力重启（见 §3.5；别名 `neb_continue`） |
| 一键 | — | `neb [文件夹]` | 依次执行 `neb_endpoint` + `neb_interpolation`，等价旧版全自动流水线 |

阶段之间用 `<base>/neb_jobs.json` 交接（IS/FS 的 Job ID、Slurm 时限、电荷/多重度）；`neb_interpolation` 读到 Job ID 就用 `squeue` 判断终态，读不到则退化为轮询 `geo_opt.out` 里的收敛标记。

#### 3.4.1 `neb_endpoint` —— 端点建模与提交（`neb/neb_endpoint.py:9`）

**前置**：`geo_opt.inp`（母版）与 `CONTCAR` 都必须存在，否则 `exit(1)`。

**交互**（5 项）：迁移元素 → IS 起点局部序号 → FS 空位局部序号 → 是否 UKS → 端点优化 Slurm 时限（默认继承 `#SBATCH -t`，纯数字自动补 `:00:00`）。

**构建规则**：

- IS = 原结构删掉 **FS 目标原子**；
- FS = 在删除后的结构上把 **IS 起点原子**平移到被删原子原来的位置；
- 删除导致的索引位移用 `moving_idx_in_is = start - 1 if start > target else start` 修正；
- 电荷/多重度按删除后的总价电子 `N` 重算：UKS → `CHARGE 0`，`N` 偶 `MULT 1` / `N` 奇 `MULT 2`；非 UKS → `(0,1)` 或 `(1,1)`。

**产物**：

```text
<base>/IS/{geo_opt.inp, cp2k_slurm.sh}
<base>/FS/{geo_opt.inp, cp2k_slurm.sh}
<base>/neb_jobs.json      # is_job / fs_job / walltime / charge / multiplicity / uks
```

提交后打印下一阶段命令：`python cp2kflow.py neb_interpolation <base>`。

#### 3.4.2 `neb_interpolation` —— 路径生成与 NEB 提交（`neb/neb_interpolation.py:20`）

**前置**：`<base>/IS`、`<base>/FS` 且各有 `geo_opt.inp`；端点优化已收敛（否则等待或报错）。

**等待逻辑**：

- 读到 `neb_jobs.json` 的 Job ID：每 30 秒 `squeue` 查询；两个作业都退出队列后检查两侧 `geo_opt.out` 是否含 `GEOMETRY OPTIMIZATION COMPLETED`，未收敛则 `exit(1)`；
- 没读到交接文件（例如端点手动提交）：直接轮询两侧 `geo_opt.out` 的收敛标记，Ctrl-C 可中止。

**交互**（NEB 路径参数）：`NUMBER_OF_REPLICA`（9）、`NSTEPS_IT`（3）、`K_SPRING`（0.05）、插值算法（IDPP / Linear）、优化策略（MD / DIIS）、最大步数（300，仅 DIIS）、受力阈值（eV/Å，0.05 → `/51.422067` 派生四项）、NEB Slurm 时限（默认继承交接值）。

**处理链**：

1. 从 `IS/geo_opt.inp`、`FS/geo_opt.inp` 提晶胞；端点结构优先 `CONTCAR`，否则“显式晶胞 + 轨迹末帧”。
2. **MIC 对齐**：把 FS 平移到与 IS 同一镜像，避免跨周期边界插值断裂。
3. `NEB(images, method='improvedtangent')` + `interpolate(idpp/linear, mic=False)`。
4. **迁移离子识别**：逐原子 MIC 位移阈值 `max(1.8 Å, 0.65 × 最大位移)`；骨架取各帧平均，迁移离子逐帧追加 → `path/xyz/POSCAR_overlay`。
5. 每帧写 `reactant.xyz` / `replica_NN.xyz` / `product.xyz`。
6. Multiwfn 生成 `path/neb.inp` 骨架（`-1 8 0 q`）。
7. `NPROC_REP = max(1, --ntasks-per-node // n_replicas)`。
8. 逐段重写 `neb.inp`：
   - 删除旧 `&PRINT`，设定 `NPROC_REP` / `NUMBER_OF_REPLICA` / `K_SPRING` / `NSTEPS_IT`；
   - `&OPTIMIZE_BAND` 按 MD（`TIMESTEP 0.5 fs` + `ANNEALING 0.95`）或 DIIS（`MAX_STEPSIZE 0.05`、`N_DIIS 3`、`NO_LS T`、`MAX_SD_STEPS 5`）重写；
   - `&COORD` → `&TOPOLOGY COORD_FILE_NAME xyz/reactant.xyz`；
   - 删除旧 `&REPLICA`，在 `&END BAND` 前注入 `&CONVERGENCE_CONTROL`（四项阈值）与 `&CONVERGENCE_INFO ON`，并重建完整 REPLICA 链；
   - 追加 `&PRINT &RESTART_HISTORY OFF` + `&RESTART BACKUP_COPIES 1`。
9. 写 `path/cp2k_slurm.sh` 并提交，打印 NEB Job ID。

**产物**：`<base>/path/{neb.inp, cp2k_slurm.sh, POSCAR, xyz/*}`。

**注意**：等待循环本身没有超时上限；`is_job_running` 用子串匹配，作业号恰好是别的作业号前缀时可能误判。

### 3.5 `neb_relay` —— 从历史帧接力重启（`neb/neb_relay.py:8`）

**目标**：NEB 跑崩或拓扑恶化时，从已有 replica 轨迹的**指定帧**重建一套新的 NEB 工作区，从而“时空拦截”后继续跑。

**命名与挂载现状**

- `neb/neb_relay.py:8` 定义 `run_neb_relay_workflow`，由 `neb/__init__.py` 导出，`cp2kflow.py:45-47` 以命令 `neb_relay`（别名 `neb_continue`）路由。
- 旧命令 `neb3` 已不再注册；`neb_relay` / `neb_continue` 现在是本阶段的正式命令。

**执行链**

1. 解析帧序号 `int(sys.argv[2])`，失败或 `-1` → 取最后一帧。
2. 扫描 `*-pos-Replica_nr_*-1.xyz` 与 `*-pos-Replica_nr_*.xyz`，用 `Replica_nr_(\d+)` 建立 `序号 -> 文件` 映射并排序。
3. 新建工作区 `path_step_<帧号>`（`-1` 时叫 `path_step_last`），内含 `xyz/`。
4. 母版输入：`neb.inp`，否则目录内第一个 `*.inp`；从中提晶胞矢量（失败则 `exit(1)`）。
5. 逐 replica：`ase_read(file, index=帧号)` → 塞入晶胞 → 写 `xyz/reactant.xyz` / `replica_NN.xyz` / `product.xyz`（按排序后位置决定首末），首帧另存 `POSCAR`。
6. 交互询问：优化算法（MD / DIIS）、`MAX_STEPS`（300）、`BACKUP_COPIES`（1）。
7. 重写 `neb.inp`：
   - 删除 `&CONVERGENCE_INFO` 块与所有 `&REPLICA` 块；
   - `&OPTIMIZE_BAND` 整块按所选算法重写（与 §3.4 阶段 4 的 MD/DIIS 模板一致）；
   - `&PROGRAM_RUN_INFO` 替换为 `INITIAL_CONFIGURATION_INFO F`；
   - 在 `&END BAND` 处依次插入 `&REPLICA` 链与 `&CONVERGENCE_INFO ON`，随后追加 `&PRINT &RESTART_HISTORY OFF` 与带 `BACKUP_COPIES` 的 `&RESTART`。
8. 复制 `cp2k_slurm.sh` 到新目录。

**产物**：`path_step_<N>/{neb.inp, cp2k_slurm.sh, POSCAR, xyz/*.xyz}`。

**注意**：不自动提交，也不修改 `INPUT_FILE`（沿用母版已有的 `neb.inp`）；新工作区没有 `CONTCAR`，`conv neb_*` 需要进新目录后再跑。

---

### 3.6 `aimd_single` —— 单点缺陷 AIMD 造样（`aimd/aimd_single.py:9`）

**目标**：基于结构优化输入 + 优化后结构，构造一份（或删原子后的）AIMD 输入，写入 `aimd_<温度>/`（或指定目录）并**自动提交**。

**前置**：母版输入 `geo_opt.inp`，缺失时回退 `cell_opt.inp`（会打印 `⚠️ 母版回退`）；两者都没有则给出中文错误并 `exit(1)`。

**结构来源**：`parse_last_frame(".")`（需 `*.cell` + `*.xyz`）→ `CONTCAR` → `POSCAR` → 都缺失则报错退出。

**目录命名**：命令带文件夹参数时用参数；**不带参数时自动用 `aimd_<温度>`**（默认温度 300 → `aimd_300`，350 → `aimd_350`）。目录已存在时提示 `aimd.inp` 将被覆盖。

**执行链**

1. 从母版继承 `UKS`、`CHARGE`、`MULTIPLICITY`、是否开启 `&OT`；从 `&KIND` 的 `BASIS_SET ... -qN` 提取价电子 `q_map`。
2. **可选原子剔除**（默认 n）：
   - 选元素 → 选个数 → `[1] 随机`（可给 `RANDOM_SEED`，空则完全随机）或 `[2] 指定`（输入该元素内的局部编号，如 `1,2,7`）；
   - 用 `ase.Atoms` 切片保留其余原子；
   - **重新配平**：UKS 时 `CHARGE 0`、`MULT = 1 if 总价电子偶 else 2`；非 UKS 时 `N 偶 → (0,1)`、`N 奇 → (1,1)`。
3. **SCF 策略**（仅当母版开启 OT 时询问）：1 保持（继承 OT-CG）/ 2 换 `ot_diis` / 3 关 OT 走 `diis_diag`。
4. **MD 参数**：`STEPS 10000`、`TIMESTEP 1.0 fs`、`TEMPERATURE 300 K`、`ENSEMBLE NVT`、输出/重启频率（10 / 1000）、`BACKUP_COPIES 2`、CSVR `TIMECON 50.0`、`PRESSURE 1.0 bar`、控压 `TIMECON 100.0`、`print_forces` y/n。温度答完后若未指定目录，立即定名 `aimd_<温度>`。
5. **收敛门禁（eV/Ha 输入 → Ha 落盘）**：只问一个 `EPS_SCF`，默认 `1.0E-5 eV`（≈`3.675E-07 Ha`）；裸数字/`eV` 后缀用 `common.parse_eps_scf()` 换算，`Ha` 后缀直接使用；结果同时写进 `&SCF` 与 `&OUTER_SCF` 两层。`EPS_DEFAULT`（无量纲）与 `CUTOFF` / `REL_CUTOFF`（Ry）不是能量收敛量，继续继承母版；非法输入自动回退默认值。
6. **Slurm 时限**：从 `#SBATCH -t` 继承默认值（无则 `120:00:00`），纯数字补 `:00:00`。
7. **调用 `rebuild_inp_for_aimd`**（`aimd/utils.py:1`，见 §3.8）生成正文。
8. 写 `<目录>/aimd.inp`、`<目录>/cp2k_slurm.sh`（`INPUT_FILE="aimd.inp"` / `OUTPUT_FILE="aimd.out"`，插入或替换 `#SBATCH -t`）。
9. **无条件自动提交**：`sbatch cp2k_slurm.sh`（`cwd=<目录>`），成功/失败都只打印结果，不中断；若当前目录没有 `cp2k_slurm.sh`，则跳过提交并提示先用 `slurm` 命令生成。

**AIMD 里的“收敛参数”清单**

| 参数 | 交互单位 | .inp 中的单位 | 说明 |
| --- | --- | --- | --- |
| `&SCF EPS_SCF` | **eV 或 Ha** | Ha | 电子步总能量收敛；裸数字/`eV` 按 eV 换算，`Ha` 直接用；默认 1.0E-5 eV ≈ 3.675E-07 Ha |
| `&OUTER_SCF EPS_SCF` | **eV**（同一个值） | Ha | OT 外循环，与内层同值写入 |
| `&SCF MAX_SCF` | 步数 | 步数 | 最大迭代次数，不是能量判据 |
| `&QS EPS_DEFAULT` | 无量纲 | 无量纲 | 积分精度，继承母版，不能做 eV 换算 |
| `&MGRID CUTOFF / REL_CUTOFF` | Ry | Ry | 平面波截断能，继承母版 |
| `&SMEAR ELECTRONIC_TEMPERATURE` | K | K | 仅 `diis_diag` 模式，800 K |

**产物**：`aimd_<温度>/{aimd.inp, cp2k_slurm.sh}`，作业已入队。

**注意**：随机剔除时 `random.seed` 只影响 Python 侧选原子，CP2K 初始速度仍由 CP2K 的 `RANDOM_SEED` 控制（脚本未注入该关键字）；用 `cell_opt.inp` 兜底时结构只做过变胞优化、离子未必弛豫，建议先跑一次 `geo`。

---

### 3.7 `aimd_grad` —— 梯度扣取批量 AIMD（`aimd/aimd_grad.py:8`）

**目标**：按“每次扣 1~N 个原子”的阶梯，批量生成一串不同缺陷浓度的 AIMD 目录（`gradient_md/` 下若干子目录），**不自动提交**。

**前置**：`geo_opt.inp`（缺失会给出中文提示后 `exit(1)`）。

**执行链**

1. 继承 `UKS/CHARGE/MULTIPLICITY/OT` 状态、`q_map`，统计元素数量。
2. 交互：
   - 目标元素（不存在则 `exit(1)`）；
   - `step_del`（每次扣取数，1..该元素总数）；
   - 若 `step_del > 1`，选 **模式 0 / 模式 1**：
     - **模式 0**（默认）：扣除序列 `0, step, 2·step, …`（保留数从满配开始递减）；
     - **模式 1**：扣除序列 `1, 1+step, 1+2·step, …`（先扣 1 个改变奇偶性，再阶梯扣）；
     - `step_del == 1` 时两模式等价，直接用 `0,1,2,…`；
   - `max_del`（累计上限，默认全扣完并 clamp 到总数）；
   - `RANDOM_SEED`（默认 42）；
   - SCF 策略（同 §3.6）；
   - `TIMESTEP`、**总步数**或**总时长 ps**（`steps = int(ps × 1000 / timestep)`）、`TEMPERATURE`、`ENSEMBLE`；NVT/NPT 才问 CSVR `TIMECON`，NPT 才问 `PRESSURE` 与控压 `TIMECON`；
   - `EPS_SCF`（**eV 输入**，默认 `1.0E-5`，`ev_to_hartree()` 换算后保留 3 位有效数字写入 Ha；同时作用于 `&SCF` 与 `&OUTER_SCF`）；
   - 输出频率、重启频率、备份份数、是否写受力轨迹；
   - Slurm 时限（同 §3.6）。
3. **固定随机池**：`random.sample(elem_indices, len(elem_indices))` 生成一次全局乱序删除序列，保证所有阶段“同种子同顺序”，并且高浓度阶段天然包含低浓度阶段的删除集合。
4. 计算 `gradient_stages`（见上），为每个阶段：
   - 目录名 `grad_XX_delNN_leftMM`（阶段号、累计扣除数、剩余数）；
   - 保留 `base_atoms` 中未被 `pool[:num_del]` 命中的原子；
   - 按剩余价电子重算 `CHARGE/MULTIPLICITY`（UKS：`0` 与 `1/2`；非 UKS：`(0,1)` 或 `(1,1)`）；
   - 写 `aimd.inp` + `cp2k_slurm.sh`。
5. 写 `gradient_md/gradient_records.txt` 审计对账单（元素、总数、步长、模式、种子、EPS_SCF、时限、逐目录剔除序号与电荷）。

**产物**

```text
gradient_md/
├── gradient_records.txt
└── grad_00_del00_left12/{aimd.inp, cp2k_slurm.sh}
    grad_01_del01_left11/...
```

**注意**：与 `aimd_single` 不同，本模式**没有“不删原子”的交互**（模式 0 的第 0 阶段本身就是满配态）；提交需手动，脚本末尾给出 `for d in gradient_md/*/; do (cd "$d" && sbatch cp2k_slurm.sh); done` 提示。

---

### 3.8 AIMD 输入重编译器 `rebuild_inp_for_aimd`（`aimd/utils.py:1`）

`aimd_single` 与 `aimd_grad` 共用这一“文本状态机”，它决定了 AIMD 输入的最终形态：

| 区域 | 处理 |
| --- | --- |
| `&GLOBAL` | `RUN_TYPE MD`、`PROJECT aimd`，其余保留 |
| `&SUBSYS` | `&COORD` 整块替换为传入的当前原子坐标；其余保留 |
| `&QS` | 删除原有 `EXTRAPOLATION`，改为 `EXTRAPOLATION ASPC` + `EXTRAPOLATION_ORDER 3`（SCF 初猜外推，加速 MD） |
| `&DFT` | 紧接其后注入 `CHARGE` / `MULTIPLICITY` / `UKS`，并删除散落的旧同名行 |
| `&SCF` | `keep`：保留母版 OT 结构，仅覆写 `EPS_SCF`（含 `&OUTER_SCF` 内 `MAX_SCF 10` / `EPS_SCF`）；`ot_diis`：OT-DIIS + `&OUTER_SCF`；`diis_diag`：`&OT OFF` + `ADDED_MOS 200` + `FERMI_DIRAC 800 K` + `BROYDEN_MIXING ALPHA 0.03 NBROYDEN 8`；两条重写分支会删掉旧 `&SCF` 内容与其中的 `&PRINT` |
| `&MOTION` | **整块重建**：`&MD ENSEMBLE`（`NPT` → `NPT_I`）、`STEPS`、`TIMESTEP`、`TEMPERATURE`；NPT 追加 `&BAROSTAT`（`PRESSURE [bar]`、`TIMECON`）；NVT/NPT 追加 `&THERMOSTAT TYPE CSVR` + `&CSVR TIMECON`（NVE 不加恒温器）；随后 `&PRINT` 写 `&TRAJECTORY`（`FORMAT xyz`，`EACH MD print_freq`）、可选 `&FORCES`、`&CELL`、`&RESTART`（`BACKUP_COPIES` + `EACH MD restart_freq`）、`&RESTART_HISTORY OFF` |

**注意**：`&MOTION` 内**原有的 `&CONSTRAINT` / `&FREEZE` 等块会被一并丢弃**；`&QS` 之外的 `&MGRID`、`&XC`、`&KIND`、`&VDW_POTENTIAL` 完整继承。

### 3.8.1 已移除的历史模块 `aimd/aimd2.py`（变更记录）

`aimd2` 曾实现“按整除步长 `n` 做浓度格栅 + 逐级累加删除 + 批量自动 `sbatch`”的旧方案（目录名是纯数字 `00/01/...`，对账单是 `deleted_atoms.txt`）。它从未被 `aimd/__init__.py` 导出、也未在入口路由中出现，能力已由 §3.7 的 `aimd_grad` 覆盖；**文件现已删除**，历史版本可在 git 提交 `0c55400` 中找回。

---

### 3.9 `restart` —— 断点接力与轨迹清洗（`restart.py`）

#### 3.9.1 无子参数：原地接力（`restart.py:8`）

1. 找提交脚本：`cp2k_slurm.sh`，否则目录内第一个非 `cp2k_restart.sh` 的 `*.sh`，都没有则 `exit(1)`。
2. 找断点：`*.restart`（排除 `.bak`），按 `mtime` 取最新。
3. 解析“当前主日志” `current_out`：从脚本文本里匹配 `OUTPUT_FILE=`，若其 basename **是纯数字则跳过**（防止 `222.out` 这类作业号日志被误当主日志）；否则回退到目录内最新、非纯数字、非 `.bak`、非 `-restart.out` 的 `*.out`；再否则 `aimd.out`。
4. 归档：若 `current_out` 存在，先删除同名 `.bak`，再 `shutil.move` 成 `<out>.bak`。
5. 生成 `cp2k_restart.sh`：保留原脚本其余行与缩进，把 `INPUT_FILE=` 改成最新 `.restart`、`OUTPUT_FILE=` 改回 `current_out`。
6. **不自动提交**，打印 `sbatch cp2k_restart.sh` 引导。

**产物**：`<主日志>.bak`、`cp2k_restart.sh`。

#### 3.9.2 `restart pos` / `restart frc`（`restart.py:92` / `:105`）

- 文件集合：`*.xyz` 且文件名含 `pos`（或 `frc`），排除 `-restart`。
- 逐个文件按 XYZ 规则切块：首行原子数 `n` → 块长 `1 + 1 + n`（原子数行 + 注释行 + n 行坐标）；解析失败则逐行跳过。
- **去重算法**：读注释行的 `i = N`；若 `N` 已出现过，先记录 `已处理长度 - 首次出现位置` 为冗余数，再把列表截断到首次出现位置，然后追加当前块。效果是保留**最后一段连续递增序列**（续跑造成的回溯段被整体丢弃）。
- 另存为 `<原名>-restart.xyz`，**不覆盖原文件**。

#### 3.9.3 `restart cell`（`restart.py:186`）

- 文件集合：`*.cell`（排除 `-restart`）。
- 首列可 `int` 的行视为数据行，按 Step 去重（同样“截断到首次出现 + 追加”）；首列非整数（表头、注释）统一归入 `header_lines` 并**全部置顶**。
- 另存 `*-restart.cell`。

#### 3.9.4 `restart ener`（`restart.py:242`）

- 逻辑与 `cell` 完全一致，只是文件集合是 `*.ener`，去重键是首列 `Step Nr.`；另存 `*-restart.ener`。

#### 3.9.5 `restart out`（`restart.py:308`）

- 只处理**非纯数字**且非 `-restart.out`、非 `.bak` 的 `*.out`，并要求同名 `<out>.bak` 存在。
- 在新日志中找第一条 `MD| Step number N` 作为**合龙锚点**；在 `.bak` 中找同一 `N`。
- 拼接：`bak[:bak_idx] + out[out_idx:]` → `<base>-restart.out`。
- 找不到锚点（例如不是 MD 任务，日志里没有 `MD| Step number`）则跳过。

#### 3.9.6 `restart md` —— 五合一总控（`restart.py:464`）

1. 扫描 `pos`/`frc` 的 `*.xyz`、`*.cell`、`*.ener`、非纯数字 `*.out`。
2. 用四个静默探测器判断“是否真的需要清洗”：
   - `_internal_xyz_has_duplicates`：遍历块，`i = N` 出现重复即 True；
   - `_internal_cell_has_duplicates` / `_internal_ener_has_duplicates`：首列 Step 重复即 True；
   - `_internal_out_can_stitch`：新日志第一条 `MD| Step number` 的步号能在 `.bak` 中找到即 True。
3. 全部健康 → 打印“完美状态”并结束；否则**只调用**需要处理的那几个子流程（顺序：pos → frc → cell → ener → out）。

**注意**：所有清洗都是“另存新文件”而非原地覆盖，因此可重复执行；`restart md` 不会执行 §3.9.1 的接力动作，也不会自动提交。

---

### 3.10 `convert` —— PDB 逆向格式转换（`convert.py`）

#### 3.10.1 共用 PDB 解析器 `parse_pdb_to_frames_matrix`（`convert.py:7`）

单遍状态机，抗多帧间距变异：

- `END` / `ENDMDL`：结算当前帧（有原子才入列）并重置；
- `TITLE`：若当前帧已有原子则先结算；随后正则抓 `STEP`、`TIME =`、`E =`；
- `REMARK`：抓 `Step`、`E =`、`Time =`（CP2K PDB 的物理账本），并识别 `A =` / `B =` / `C =` 显式晶格矢量（取该行最后 3 个浮点，**注意会同时命中 `Step` / `E` 里的数字，故依赖 “最后 3 个” 这一约定**）；
- `CRYST1`：读 a, b, c, α, β, γ；
- `ATOM` / `HETATM`：元素优先取第 77–78 列，为空则从原子名第 13–16 列提取字母；坐标取固定列 31–38 / 39–46 / 47–54；解析失败静默跳过。

#### 3.10.2 `convert pdb` —— 最后一帧 → `CONTCAR`（`convert.py:187`）

1. 取第一个 `*-pos-1.pdb` 或 `*.pdb`（去重后取 `[0]`，**不问用户**）。
2. 解析全部帧，取最后一帧。
3. 晶格：若有 `REMARK` 矢量则直接用；否则由 `CRYST1` 的角度用标准晶体学公式转成 A/B/C 三矢量（`a` 沿 x，`b` 在 xy 面，`c` 用 β、γ 与 `sin γ` 反解）。
4. 原子按**首次出现顺序**分组（VASP 要求同元素聚集），写出标准 VASP `CONTCAR`：注释行标注来源 Step、缩放系数 `1.0`、三矢量、元素行、计数行、`Cartesian`、9 位小数坐标。

#### 3.10.3 `convert pdb_xyz` —— 全帧 → `.cell` + `.xyz`（`convert.py:109`）

1. 同样取第一个 PDB，解析全帧。
2. 写 `<base>.cell`：固定表头 + 每帧 `Step, Time, A(3), B(3), C(3), Volume`（体积用三矢量标量三重积；为 0 且 `a>0` 时退化用 `a·b·c`）。
3. 写 `<base>.xyz`：每帧 `原子数` + 注释 `i = <step>, E = <energy>` + 坐标（与 CP2K 轨迹格式兼容，可直接被 `restart pos` / `conv` 复用）。
4. 无 Step 的帧用帧序号 `idx+1` 兜底。

**注意**：`convert pdb` 生成的是 **Cartesian** 坐标且不做 wrap；若 CP2K PDB 的原子名列不是标准 PDB 命名，元素识别可能退化（会拿到空字符串）。

---

### 3.11 `conv` —— 多维数据监控（`conv.py`）

#### 3.11.1 `conv`（无子参数）—— 优化收敛总表（`conv.py:8`）

1. 选日志：`*.out` 中排除纯数字 basename 与含 `slurm` 的，按 `mtime` 取最新。
2. 按 `OPT|****…`（≥40 个 `*`）切块，每块要求含 `Step number`。
3. 每块提取：`Total energy [hartree]`、`Maximum/RMS step size`、`Maximum/RMS gradient` 及其 `is converged` 标记。
4. 打印六列表格；一条有效记录都没有时打印提示并 `exit(0)`（**不是错误退出**）。

#### 3.11.2 `conv neb_energy [步数]` —— 能垒滑动窗口（`conv.py:39`）

1. 主日志：优先 `neb.out`，否则第一个非纯数字、非 `slurm`、非 `-BAND`、非 `-r-` 的 `*.out`。
2. 主日志路径：正则抓 `STEP NUMBER = N` … `ENERGIES [au] = …`（直到 `BAND TOTAL ENERGY` / `DISTANCES REP` / 星号分隔），每条是一个优化步的全部 replica 能量。
3. 回退路径（无主日志结构）：逐个读 `*-BAND<n>.out`，用 `ENERGY| Total FORCE_EVAL ... energy [hartree]` 或 `Total energy:` 抓能量序列，按**最短长度**对齐成“步 × replica”矩阵。
4. 每个优化步：
   - 打印各 BAND 能量与 `Max-Min (eV)`（×27.211386）；
   - **拓扑诊断**：若某个内部镜像同时低于两个端点、或存在局部极小 → `Collapsed`；若能量差分符号变化 ≥2 次 → `Oscillated`；否则 `Single-Peak`。
5. **滑动窗口推荐**（窗口 = 参数，默认 15，实际 `min(15, 总步数)`）：
   - **Approach 1（纯数学）**：找 `Max-Min` 序列中**极差最小**的窗口，取窗口内最接近均值的步作为推荐 TS 帧；
   - **Approach 2（物理过滤）**：只在“窗口内全部为 `Single-Peak`”的窗口里找极差最小者；若不存在连续健康窗口，则退化为“全局最优孤立健康帧”（取势垒最低者）；若连健康帧都没有，打印拓扑警报并建议用 `neb_relay` 回溯 + 切 DIIS。
6. 输出平均值 ± 标准差、波动区间、方差与推荐帧。

#### 3.11.3 `conv neb_force` —— 四项力学门禁（`conv.py:199`）

1. 文件集合：优先 `*-BAND*.out`（可多副本聚合），否则非纯数字非 `slurm` 非 `-r-` 的 `*.out`。
2. 用 4 种正则识别步号（`STEP NUMBER: N` / `Band Step Nr.: N` / `STEP NUMBER = N` / `Step number N`）。
3. 遇到 `RMS DISPLACEMENT` 行时，在该行前后 ±(2,8) 行窗口内同时抓 `RMS/MAX DISPLACEMENT` 与 `RMS/MAX FORCE`，形如 `值 [ 目标值 ]`。
4. 按步聚合**所有 replica 的所有记录**，每项指标取**残差最大者**作为最严格全局判据（同时记录其所属 band）。
5. 用 `值 [ 目标 ] ( YES/NO )` 形式打印，`YES` 判据为 `值 <= 目标`。

#### 3.11.4 `conv neb_traj [帧数]` —— 迁移路径阴影叠加（`conv.py:294`）

1. 扫描 `*-pos-Replica_nr_*.xyz`，按 `Replica_nr` 排序。
2. 晶胞来自 `neb.inp`（否则第一个 `*.inp`），`parse_cell_from_inp` 失败即 `exit(1)`。
3. 每个 replica 读指定帧（默认 `-1`），塞入晶胞与 `pbc`。
4. 迁移离子识别（与 §3.4 完全一致的阈值规则）：`max(1.8, 0.65 × 最大 MIC 位移)`。
5. 叠加：骨架取所有帧平均位置，迁移离子逐帧追加 → 导出 `POSCAR_overlay_step_<N>`（指定帧）或 `POSCAR_overlay_relaxed`（`-1`），VASP `direct` 格式。

---

### 3.12 `slurm` —— 提交脚本生成器（`slurm/` 包）

**目标**：在没有现成 `cp2k_slurm.sh` 的新任务目录里，一步生成可直接 `sbatch` 的提交脚本；也支持在代码里静默生成。

**目录结构**

```text
slurm/
├── __init__.py        # 导出 DEFAULTS / detect_inp_files / pick_default_input / render / write / run
├── template.sh        # 带 {{占位符}} 的提交脚本模板（来源于生产环境 cp2k-2025.1）
└── generator.py       # 渲染、落盘、交互式向导
```

**模板覆盖的字段**（`generator.py` 中的 `DEFAULTS`）

| 占位符 | 默认值 | 含义 |
| --- | --- | --- |
| `PARTITION` / `ACCOUNT` | `debug` / `admin` | 队列与账户 |
| `NODES` / `NTASKS_PER_NODE` / `CPUS_PER_TASK` | `1` / `64` / `2` | 节点数、每节点 MPI 进程、每进程 OpenMP 线程 |
| `MEMORY` / `GRES` / `TIME` | `440G` / 空 / `120:00:00` | 内存与墙钟时限（纯数字内存按 GB 补全，如 `350` → `350G`；纯数字时间补 `:00:00`） |
| `JOB_NAME` | `cp2k_job` | `#SBATCH -J` |
| `CP2K_SETUP` | `.../tools/toolchain/install/setup` | 运行前 `source` 的环境脚本 |
| `CP2K_BIN` | `.../exe/local/cp2k.psmp` | 混合并行可执行文件 |
| `CP2K_DATA_DIR` | `.../cp2k-2025.1/data` | 数据目录 |
| `OMP_STACKSIZE` / `MPI_LAUNCHER` | `512M` / `mpirun` | 栈大小与 MPI 启动器 |
| `INPUT_FILE` / `OUTPUT_FILE` | 自动探测（优先 `cell_opt.inp`） / 按输入名派生 `.out` | 本次任务输入输出；目录里有 `.inp` 时自动填充，见下方“自动探测规则” |

**跨服务器配置（环境变量优先）**

`DEFAULTS` 里的每个键都可以用 `CP2KFLOW_<KEY>` 覆盖，换服务器不必改代码：

```bash
export CP2KFLOW_CP2K_BIN=/home/zyn/dft_software/cp2k-2026.1/build/bin/cp2k.psmp
export CP2KFLOW_CP2K_DATA=/home/zyn/dft_software/cp2k-2026.1/data
export CP2KFLOW_CP2K_SETUP=""          # 不用 toolchain setup 就设为空
export CP2KFLOW_PARTITION=debug
export CP2KFLOW_ACCOUNT=""             # 无账户要求就留空
export CP2KFLOW_NTASKS_PER_NODE=48
export CP2KFLOW_CPUS_PER_TASK=2
export CP2KFLOW_MEMORY=440G
python cp2kflow.py slurm
```

- `CP2K_SETUP`、`PARTITION`、`ACCOUNT` 允许为空：为空时模板分别写注释行，不生成 `source` / `#SBATCH -p` / `#SBATCH -A`。
- 其他键为空仍会报错，避免生成无效脚本。

**输入文件自动探测规则**

1. 扫描当前目录的 `*.inp`（排除 `tmp_*` 与 `*.restart.inp`）。
2. 按优先级选默认输入：`cell_opt.inp` → `geo_opt.inp` → `aimd.inp` → `dos.inp` → `neb.inp`；都不匹配时取列表第一个，列表为空则回退 `cell_opt.inp`。
3. 默认输出 = 输入文件名去掉 `.inp` 后加 `.out`（如 `cell_opt.inp` → `cell_opt.out`）。
4. 向导会打印“默认任务: <inp> → <out>”，回车即采用；输入 `n` 可手动改输入/输出。
5. 若选中的输入文件当前不存在，只提示、不阻断（方便先生成脚本再补输入）。

**节点概览**：向导一开始会调用 `sinfo` 打印集群节点表（`slurm/nodes.py`）：

- 列：Node / Partition / State / CPU(allocated/total) / Mem(free/total) / GPU；
- GPU 来自 `%G`（无 GPU 显示 `-`），状态附常见中文说明；
- 不在 Slurm 登录节点或 `sinfo` 不可用时只打印提示，不阻断向导；
- 数据仅用于你决定分区/核数/内存/时限。

**交互流程（`python cp2kflow.py slurm`）**

0. 先打印上面的集群节点概览。
1. 若当前目录已有 `cp2k_slurm.sh`，先询问是否覆盖（默认 N，取消则不做任何修改）。
2. 依次确认调度资源 8 项与 CP2K 环境 6 项；每次回车即取默认值；内存输入 `350` 会自动补成 `350G`，非法格式会重问。
3. 自动探测 `.inp` 并询问是否采用默认任务（默认 Y）；拒绝则手动输入 `INPUT_FILE` 并自动派生 `OUTPUT_FILE`。
4. 渲染模板 → 写出 `cp2k_slurm.sh`（**统一 LF 换行**，避免 Linux 上 shebang 失效；尽力补可执行位）。
5. 打印生成路径、资源汇总与 `sbatch cp2k_slurm.sh` 提示。

**程序化调用**

```python
from slurm import write_cp2k_slurm

write_cp2k_slurm("cp2k_slurm.sh", overwrite=True,
                 INPUT_FILE="geo_opt.inp", OUTPUT_FILE="geo_opt.out",
                 JOB_NAME="cp2k_geo", TIME="48:00:00")
```

- `render_cp2k_slurm(**overrides)` 只返回文本，不落盘；
- 未知参数、空值、模板残留占位符都会抛 `ValueError`；
- `overwrite=False` 时目标已存在会抛 `FileExistsError`。

**产物**：当前目录的 `cp2k_slurm.sh`。

**自动探测 API**：`detect_inp_files(directory=".")` 返回目录内 `.inp` 列表；`pick_default_input(candidates)` 按上面的优先级挑默认输入，供其他模式或脚本复用。

**注意**：模板里的 CP2K 路径默认值仍是 `cp2k-2025.1` 硬编码（与 `basis_sets.DATA_DIR` 的默认一致）；换机器时在向导里改路径，或直接改 `DEFAULTS` / 设置 `CP2K_DATA_DIR`。

---

## 4. 目录与产物一览

```text
<仓库根>/
├── cp2kflow.py                 # 入口路由
├── common.py                   # 结构解析 + ASE 兼容补丁
├── basis_sets.py               # GTH/UZH 协议、镧系 LnPP1/LnPP2、锕系 AcPP1 配对与赝势合并
├── slurm/                      # cp2k_slurm.sh 生成器（template.sh + generator.py）
├── neb/                        # NEB 包：neb_endpoint.py、neb_interpolation.py、neb_relay.py、utils.py（提交/轮询/交接）
├── opt/                        # cell_opt.py / geo_opt.py
├── aimd/                       # aimd_single.py / aimd_grad.py / utils.py
└── esc.py / restart.py / convert.py / conv.py / help_menu.py

<任务工作目录>/
├── POSCAR / CONTCAR            # 结构输入（VASP）；geo 会覆写 POSCAR
├── cp2k_slurm.sh               # 提交脚本（`slurm` 生成或用户提供；各模式改写/复制它，geo 也同步）
├── cell_opt.inp                # cell 产物，同时是 geo/dos/aimd 的母版
├── geo_opt.inp                 # geo 产物，同时是 neb/aimd 的母版
├── cp2k_restart.sh             # restart 产物
├── *.out / *.out.bak           # 主日志与备份（restart out 的输入）
├── *-pos-1.xyz / *-frc-1.xyz   # 轨迹（restart pos/frc、geo、aimd 的输入）
├── *.cell / *.ener             # 晶胞与能量轨迹（restart cell/ener、geo 的输入）
├── dos/                        # dos 产物目录
├── aimd_<温度>/                # aimd_single 产物目录（未指定文件夹时的默认名）
├── gradient_md/                # aimd_grad 产物目录
├── neb/IS|FS|path/             # neb 产物目录树
└── path_step_<N>/              # neb_relay 产物目录
```

---

## 5. 关键换算与判据汇总

| 项目 | 公式 / 规则 | 出现位置 |
| --- | --- | --- |
| eV → Hartree | `ev_to_hartree()`（`common.py`，1 Ha = 27.211386245988 eV）；`cell` 仍保留 `/ 27.2114` | `common.py`、`aimd_single.py`、`aimd_grad.py`、`cell_opt.py:123` |
| eV/Å → Hartree/Bohr | `MAX_FORCE = 目标 / 51.422067` | `cell_opt.py:167`、`neb/neb_interpolation.py:95` |
| 四项收敛门禁派生 | `RMS_FORCE = MAX/1.5`、`MAX_DR = MAX/2.25`、`RMS_DR = MAX/4.5` | 同上 |
| 自旋多重度 | `MULT = int(Σ 原子数×MAG) + 1`（≥1） | `cell_opt.py:95` |
| 奇偶校验 | 要求 `(总价电子 + MULT) % 2 == 1`，否则 MULT + 1 | `cell_opt.py:212` |
| 缺陷体系电荷 | UKS：`CHARGE 0`、`MULT = 1/2`（按价电子奇偶）；非 UKS：`CHARGE 0/1`、`MULT 1` | `aimd_single.py:77`、`aimd_grad.py:225-229`、`neb/neb_endpoint.py:107` |
| 迁移离子阈值 | `max(1.8 Å, 0.65 × 最大原子位移)` | `neb/neb_interpolation.py:136`、`conv.py:324` |
| NEB 每镜像核数 | `max(1, --ntasks-per-node // NUMBER_OF_REPLICA)` | `neb/neb_interpolation.py:174` |
| 轨迹去重 | 键为 `i = N` / 首列 Step；重复则截断到首次出现处 | `restart.py:148-181`、`:205-231` |

---

## 6. 已知问题与使用注意（排障清单）

> 已修复 / 已移除的事项见 §7；本节只列**当前工作区仍然存在**的问题。

1. **`geo` 会覆写 `POSCAR`**：结构无论来自轨迹、`CONTCAR` 还是 `POSCAR`，都会以 `direct=True` 重写当前目录的 `POSCAR`（`geo_opt.py:25-26`）。
2. **`geo` 收敛门槛继承自 cell**：现在只是把 `&CELL_OPT` 块改名为 `&GEO_OPT` 并沿用块内阈值（默认 `MAX_ITER 200`、`MAX_FORCE 1.0E-3`…），不再是旧版写入的 500 步 / `1.0E-4`；追求高精度需手改 `&GEO_OPT`。
3. **CP2K 数据路径**：基组/赝势默认目录来自 `basis_sets.DATA_DIR`（可用 `CP2K_DATA_DIR` 覆盖）；`slurm/generator.py` 的 `DEFAULTS` 仍写死 `cp2k-2025.1` 路径，换机器时两处都要改。
4. **`parse_last_frame` 取文件不排序**：`xyz_files[0]` 依赖 `glob` 返回顺序，多轨迹共存时可能选到旧文件，进而让 `geo` / `aimd_*` 用到过期结构。
5. **裸 `sys.exit(1)` 静默退出**：`aimd_single.py:14,17,52`、`aimd_grad.py:20,55` 等多处缺少提示信息（`neb_endpoint.py` / `neb_interpolation.py` / `neb_relay.py` 的同类检查有中文错误提示），排障时需结合上下文判断。
6. **`conv neb_energy` 的自参数耦合**：`window_size` 既由入口 `sys.argv[3]` 传参，函数内部又再读一次 `sys.argv[2]/[3]`（`conv.py:42-44`），直接以库方式调用时会行为不一致。
7. **Multiwfn 交互序列不校验**：`cell`（`-1 4 [2 <basis>] 0 q`）、`geo`（`-1 3 0 q`）、`dos`（`0 q`）、`neb_interpolation`（`-1 8 0 q`）都靠固定按键序列生成骨架，且 stdout/stderr 被丢弃；Multiwfn 版本菜单变化时会生成错误输入而不报错，只能靠人工检查产物。
8. **`restart out` 只适用于 MD 日志**：合龙锚点是 `MD| Step number`，几何优化日志没有该行，会直接跳过。
9. **纯数字日志保护**：`restart` 与 `conv` 都刻意排除 `222.out` 这类纯数字文件名；若你的主日志恰好是纯数字命名，将不会被识别。
10. **`aimd_single` 自动提交、`aimd_grad` 不自动提交**：两者行为不一致，批量场景请先确认队列策略。
11. **模型侧注意**：`cell` / `neb` 的 SCF 与力学阈值经过 eV 换算后写死为 CP2K 原生单位；若手改 `.inp` 请保持单位标注 `[eV]`、`[K]` 等不被删除，否则 CP2K 会按默认单位解释。

---

## 7. 变更记录

| 日期 | 变更 | 说明 |
| --- | --- | --- |
| 2026-11-02（第 1 轮） | 修复 `neb` 包导入中断 | 当时把 `neb/neb_restart.py` 的 `run_neb3_workflow` 改名为 `run_neb_restart_workflow` 并保留别名，使入口恢复启动。 |
| 2026-11-02（第 1 轮） | 删除死代码 `aimd/aimd2.py` | 该模块未被导出/路由，能力已由 `aimd_grad` 覆盖（历史版本见 `0c55400`）。 |
| 2026-11-02（第 2 轮） | 工作区结构变动（代码来源核对） | `opt/cell_opt.py`、`opt/geo_opt.py` 曾替换为提交 `50db90b` 的版本（逐行 `#[cite: 7]`、`cell` 丢失色散、`geo` 改为 Multiwfn 提取几何且不同步 Slurm）；根目录曾出现 `50db90b` 之前的单文件版 `neb.py`；新增 `neb/neb3.py` 并把入口切到 `run_neb3_workflow`；`aimd/aimd2.py` 曾被恢复。 |
| 2026-11-02（第 3 轮） | 清理死文件 | 删除根目录 `neb.py`（被 `neb/` 包遮蔽的历史单文件版）、`neb/neb_restart.py`（与 `neb3.py` 重复且无人导入）、`aimd/aimd2.py`；导入链现在只经 `neb/neb3.py`。 |
| 2026-11-02（第 3 轮） | 恢复 `cell` 色散校正 | 重新加入 DFT-D3 / D3(BJ) / D4 / NONE 面板（`cell_opt.py:101-108`）：整块删除旧 `&VDW_POTENTIAL`，在 `&END XC` 之前按所选类型注入；`&END XC` 改为 token 精确匹配，避免误伤 `&END XC_FUNCTIONAL`。 |
| 2026-11-02（第 3 轮） | 恢复 `geo` 的 Slurm 同步 | 写出 `geo_opt.inp` 后自动把 `cp2k_slurm.sh` 的 `INPUT_FILE` / `OUTPUT_FILE` 改为 `geo_opt.inp` / `geo_opt.out`；脚本缺失时提示先运行 `python cp2kflow.py slurm`。 |
| 2026-11-02（第 6 轮） | NEB 按阶段拆分命名 | `neb/neb.py` 拆成 `neb1.py`（端点建模+提交）、`neb2.py`（等待+插值+组装+提交），`neb3.py` 继续保持接力重启；共享逻辑抽到 `neb/utils.py`，阶段间用 `neb_jobs.json` 交接 Job ID 与时限。CLI 新增 `neb1`/`neb2`（第 7 轮已重命名为 `neb_endpoint`/`neb_interp`/`neb_restart`），`neb` 保留为一键连跑，`neb3` 不变。 |
| 2026-11-02（第 7 轮） | NEB 命令/模块改为语义化英文名 | `neb1` → `neb_endpoint`（`neb/neb_endpoint.py`）、`neb2` → `neb_interp`（`neb/interp.py`）、`neb3` → `neb_restart`（`neb/restart.py`）；函数统一为 `run_neb_endpoint_workflow` / `run_neb_interp_workflow` / `run_neb_restart_workflow`；`neb` 一键模式不变；旧命令 `neb1`/`neb2`/`neb3` 不再注册。 |
| 2026-11-02（第 8 轮） | NEB 名称按偏好细化 | `neb_interp` → `neb_interpolation`（`neb/neb_interpolation.py`）、`neb_restart` → `neb_relay`（`neb/neb_relay.py`，同时注册别名 `neb_continue`）；函数改为 `run_neb_interpolation_workflow` / `run_neb_relay_workflow`；`neb_endpoint` 与一键 `neb` 不变。 |
| 2026-11-02（第 9 轮） | NEB 文件名与命令名对齐 | `neb/endpoint.py` → `neb/neb_endpoint.py`、`neb/interpolation.py` → `neb/neb_interpolation.py`、`neb/relay.py` → `neb/neb_relay.py`；`neb/__init__.py` 的导入同步；命令名不变（`neb_continue` 仍是 `neb_relay` 的别名）。 |
| 2026-11-02（第 10 轮） | `slurm` 自动探测输入文件 | 新增 `detect_inp_files()` / `pick_default_input()`：扫描当前目录 `*.inp`，按 `cell_opt > geo_opt > aimd > dos > neb` 的优先级取默认输入并派生 `.out`；向导默认采用，输入 `n` 可改；无 `.inp` 时回退 `cell_opt.inp`/`cell_opt.out`。 |
| 2026-11-02（第 11 轮） | 基组/赝势按 GTH/UZH 协议自动配对 | 新增 `basis_sets.py`：GTH 默认 `BASIS_MOLOPT` + `POTENTIAL`，有镧系时按自旋选 `LnPP1`（4f 价层）或 `LnPP2`（4f 芯里），UZH 走 `BASIS_MOLOPT_UZH` + `POTENTIAL_UZH`；多基组写成多行 `BASIS_SET_FILE_NAME`，多赝势自动合并为 `POTENTIAL_merged`；镧系基组/赝势名与 q 按实际文件重写，并补 Hund 磁矩与多重度。
| 2026-11-02（第 12 轮） | 支持锕系 AcPP1 | 检测到 Ac–Lr 时自动追加 `BASIS_MOLOPT_AcPP1` + `AcPP1_POTENTIALS`（GTH 与 UZH 均生效）；锕系的 `&KIND` 基组/赝势与 q 按实际文件重写；磁矩改为交互式询问（默认 0）并计入 `MULTIPLICITY`。 |
| 2026-11-02（第 13 轮） | 清理 `#[cite: 7]` 尾注 | 删除 `opt/cell_opt.py`（350 处）与 `opt/geo_opt.py`（130 处）行尾的 `#[cite: 7]` 注释；代码逻辑不变，`py_compile` 通过。 |
| 2026-11-02（第 14 轮） | `slurm` 向导展示集群节点表 | 新增 `slurm/nodes.py`：调用 `sinfo` 打印每个节点的 Partition / State / CPU(已用/总) / Mem(空闲/总) / GPU；`sinfo` 不可用时提示并继续。同时内存输入纯数字按 GB 补全（`350` → `350G`），非法格式重问。 |
| 2026-11-02（第 15 轮） | 赝势合并文件名改为 `POTENTIAL` | 多库时不再生成 `POTENTIAL_merged`，改为任务目录的 `POTENTIAL`（已存在时 `POTENTIAL_local`）；新增环境变量 `CP2KFLOW_POTENTIAL_FILE` 可指定现成的全集赝势文件；基组仍用多行 `BASIS_SET_FILE_NAME` 直接指向各库。 |
| 2026-11-09（第 16 轮） | 合并赝势时过滤重复 f 元素 | 基础库与 LnPP/AcPP 合并时，先从基础库中删掉该体系的镧系/锕系条目，只保留 LnPP/AcPP 提供的那一套；避免 `Gd q18` 与 `q11` 同时存在导致 CP2K 核心密度（calculate_rho_core）断言。 |
| 2026-11-09（第 17 轮） | f 元素基组/赝势合并为 `newbasis` / `newpotentials` | 按集群实践：基础 `BASIS_MOLOPT` 与 LnPP/AcPP 基组合并成 `newbasis`，`GTH_POTENTIALS` 与 LnPP/AcPP 赝势合并成 `newpotentials`；合并时过滤基础库里的 f 元素块；输入只保留单行基组/赝势文件；`&KIND` 使用文件里的实际 q 名（如 `DZVP-MOLOPT-GTH-q11` / `GTH-PBE-q11`）。 |
| 2026-11-09（第 18 轮） | `cell` 增加 Multiwfn 基组选择 | 在调用 Multiwfn 前增加基组编号输入：直接回车时有镧系/锕系默认 `2`（`DZVP-MOLOPT-SR-GTH`），否则不发送基组命令、沿用 Multiwfn 原默认；显式输入编号则发送 `2 <编号>`。同时把 `BASIS_SET_FILE_NAME`/`POTENTIAL_FILE_NAME` 强制写在 `&DFT` 之后。 |
| 2026-11-09（第 19 轮） | `cell` 保证 `&DFT` 在 `&SUBSYS` 之前 | Multiwfn 2026 把 `&SUBSYS` 放在 `&DFT` 前面，CP2K 读 `&KIND` 时还没看到 `BASIS_SET_FILE_NAME`，会回退到默认 `BASIS_SET`。生成输入后自动把 `&DFT` 整块移到 `&SUBSYS` 之前。 |
| 2026-11-13（第 23 轮） | 新增 `aimd_restart` 续算 | 读 `aimd-1.restart`/`aimd.inp` 的 `&MD STEPS` 得总步数，优先读 `aimd-1.restart` 的 `STEP_START_VAL` 得断点步数，`aimd-1.ener`/`aimd.out` 仅作输出参考；新建 `<目录>_restart` 并复制 restart/wfn/基组/提交脚本；把 `STEPS` 写成**剩余步数**（CP2K 的 `STEPS` 从 `STEP_START_VAL` 起再跑，不是总步数），只补跑剩余步数，不覆盖原目录。 |
| 2026-11-13（第 24 轮） | 新增 `aimd_merge` 续算合并 | 读续算目录 `aimd-1.restart` 的 `STEP_START_VAL` 得起点；在 <主目录>_merged 中新生成 `aimd-1.ener`/`aimd-1.cell`/`aimd-pos-1.xyz`/`aimd.out`，主目录只取起点前、续算目录只取起点后，源目录只读。 |
| 2026-11-16（第 25 轮） | `aimd_merge` 支持重复更新与打包 | 输出目录已存在时进入更新模式，直接覆盖四个数据文件与 `merged.tar.gz`；按 `aimd-1.ener` 实际第一条数据步合并（不再用最新 `STEP_START_VAL`），避免 6001–11000 被丢弃；打包文件内含 ener/cell/xyz/out。 |
| 2026-11-17（第 26 轮） | `slurm` 生成器支持跨服务器环境变量 | `CP2KFLOW_<KEY>` 覆盖 `DEFAULTS`；`CP2K_SETUP`/`PARTITION`/`ACCOUNT` 可为空；模板把 `source`、`#SBATCH -p/-A` 改为条件行，适配另一台 CP2K 2026.1 的 `build/bin/cp2k.psmp`。 |
| 2026-11-18（第 27 轮） | 拆分 `aimd_grad` 为两阶段 | `aimd_grad_opt` 优先读 `CONTCAR` 批量扣原子，生成/提交 `cell_opt`（晶胞+原子全弛豫，自动移除约束）；`aimd_grad_aimd` 检查 `cell_opt.out` 完成标记，读取优化后晶胞与坐标生成 AIMD，未收敛或已有 `aimd.inp` 跳过；批量提交前确认，旧 `aimd_grad` 保留原行为。 |
| 2026-11-02（第 5 轮） | AIMD 收敛门禁改为 eV 输入 | `aimd_single` 与 `aimd_grad` 统一按 eV 提问 `EPS_SCF`，默认 1.0E-5 eV；经 `common.ev_to_hartree()` 换算后，仍以 Ha 写入 `&SCF` 与 `&OUTER_SCF`。`EPS_DEFAULT` / `CUTOFF` 等非能量量纲参数保持母版继承。 |
| 2026-11-02（第 4 轮） | `aimd_single` 支持默认目录与更稳的前置 | 不传文件夹时自动用 `aimd_<温度>`（默认 300 → `aimd_300`）；母版缺失时回退 `cell_opt.inp`，结构回退 `CONTCAR`/`POSCAR`；缺文件时给出中文错误而不是裸 `exit`；无 `cp2k_slurm.sh` 时提示先用 `slurm` 生成。 |
| 2026-11-02（第 3 轮） | 新增 `slurm` 生成器 | 新建 `slurm/` 包（`template.sh` + `generator.py` + `__init__.py`）：`python cp2kflow.py slurm` 交互式生成当前目录的 `cp2k_slurm.sh`，也可用 `write_cp2k_slurm(...)` 静默生成；统一 LF、带覆盖保护与占位符校验。 |

> 校验方式（第 19 轮）：用“`&SUBSYS` 在 `&DFT` 前”的 Multiwfn 风格骨架跑 `cell`，6 项断言通过——`&DFT` 行号小于 `&SUBSYS`、`&DFT` 只出现一次、文件行紧随 `&DFT`、`&KIND` 仍在 `&SUBSYS` 内、Gd q11 基组/赝势正确；`py_compile` 通过 23 个 `.py`。
>
> 校验方式（第 18 轮）：伪造 Na+Gd 数据与 Multiwfn 管道，6 项断言通过——输入流含 `2\n2\n0\nq`、`&DFT` 后紧跟 `newbasis`、`POTENTIAL_FILE_NAME` 指向 `newpotentials`、Gd q11 基组/赝势写对；无镧系时不发基组命令；`py_compile` 通过 23 个 `.py`。
>
> 校验方式（第 17 轮）：伪造 Na+Gd 与 Ac 两套数据，9 项断言通过——单行 `newbasis`、`newpotentials`、Gd 非自旋 q11 基组/赝势、输入无 q18、`newbasis`/`newpotentials` 已过滤基础库 Gd q18 且保留 Na、Ac 映射为 q11；`py_compile` 通过 23 个 `.py`。
>
> 校验方式（第 16 轮）：伪造“基础库 Gd q18 + LnPP2 Gd q11 + 基础库 U + AcPP1 U”的合并场景，5 项断言通过——合并后 Gd 只剩 q11、U 只剩 AcPP1 的 q14、Na 来自基础库、q18 被过滤、三个基组文件正常；`py_compile` 通过 23 个 `.py`。
>
> 校验方式（第 15 轮）：多赝势场景 5 项断言通过——生成 `POTENTIAL`（无 `_merged`）、内容含 Na+Gd、`POTENTIAL` 已存在时改用 `POTENTIAL_local`、`CP2KFLOW_POTENTIAL_FILE` 覆盖生效；`py_compile` 通过全部 23 个 `.py`。
>
> 校验方式（第 14 轮）：节点解析与向导 11 项断言通过——sinfo 三行样例解析、CPU/内存/GPU 字段、状态说明、无 `sinfo` 时降级、向导打印节点表、`350` → `350G`、非法内存重问、无 `sinfo` 仍能生成脚本；`py_compile` 通过全部 23 个 `.py`。
>
> 校验方式（第 13 轮）：`grep -r "\[cite: 7\]"` 在仓库 `.py` 中已无匹配；`py_compile` 通过全部 22 个 `.py`；删除的仅是行尾注释，缩进与代码未改动。
>
> 校验方式（第 12 轮）：伪造 AcPP1 数据文件后，13 项断言通过——仅锕系时加入 AcPP1、Ln+Ac 三套基组、UZH+Ac 同样追加 AcPP1、`cell` 写入 AcPP1 基组与 `U` 的 q14 条目、锕系磁矩 3 与 `MULTIPLICITY 4`、协议名与描述含 AcPP1；`py_compile` 仍通过全部 22 个 `.py`。
>
> 校验方式（第 11 轮）：用伪造的 CP2K 数据文件（BASIS_MOLOPT / POTENTIAL / LnPP1 / LnPP2 / UZH）跑通解析与 `cell` 重写，24 项断言全部通过：GTH 主族两件套、自旋镧系→LnPP1（`DZV-MOLOPT-GTH` / `GTH-PBE-q18`）、非自旋→LnPP2（q11）、UZH 映射、多赝势合并、`cell` 写入两行基组 + `POTENTIAL_merged`、Gd 磁矩 7 与 `MULTIPLICITY 8`、非自旋无磁矩；`py_compile` 通过全部 22 个 `.py`。真实 CP2K 数据目录下的名称仍需在集群上复核。
>
> 校验方式（第 10 轮）：`slurm` 自动探测 10 项断言通过——排序/排除 `tmp_*`、优先级、`cell_opt.inp` → `cell_opt.out`、`geo_opt.inp` 自动识别、两者都有时选 `cell_opt`、无 `.inp` 时回退、手动指定 `aimd.inp` 时输出派生为 `aimd.out`；`py_compile` 仍通过全部 21 个 `.py`。
>
> 校验方式（第 9 轮）：`py_compile` 通过全部 21 个 `.py`；`neb/__init__.py` 从 `neb.neb_endpoint` / `neb.neb_interpolation` / `neb.neb_relay` 导入；`import neb` 导出三个函数；`help` 与四个 NEB 命令路由不变，`neb_continue` 仍与 `neb_relay` 等价。
>
> 校验方式（第 8 轮）：`py_compile` 通过全部 21 个 `.py`；`import neb` 导出 `run_neb_endpoint_workflow` / `run_neb_interpolation_workflow` / `run_neb_relay_workflow`；`help` 列出 `neb_endpoint` / `neb_interpolation` / `neb_relay`（别名 `neb_continue`）/ `neb`；`neb_endpoint`、`neb_interpolation`、`neb_relay`、`neb_continue` 缺文件时均按预期退出 1。
>
> 校验方式（第 7 轮）：`py_compile` 通过全部 21 个 `.py`；`import neb` 导出的三个函数已改为 `run_neb_endpoint_workflow` / `run_neb_interp_workflow` / `run_neb_restart_workflow`；`help` 正确列出 `neb_endpoint` / `neb_interp` / `neb_restart` / `neb`；三个新命令在缺文件时均按预期退出 1，旧命令 `neb1`/`neb3` 落入帮助分支退出 1。
>
> 校验方式（第 6 轮）：`py_compile` 通过全部 21 个 `.py`；`neb1` 端点构建/电荷配平/FS 迁移/交接文件 13 项断言通过；`neb2` 的“缺少端点目录”“作业退出但未收敛”“无 Job ID 时进入文件轮询”3 个分支通过；`import neb` 正确导出 neb1/neb2/neb3，`help` 列出四个命令，`neb1`/`neb2`/`neb3` 路由在缺文件时均按预期退出 1。受本机无 numpy/ase/CP2K/Multiwfn 限制，未执行真实的插值与提交链路。
>
> 校验方式（第 5 轮）：`EPS_SCF` 桩测试 7/7 通过——`2.72E-5 eV → 9.996E-07 Ha`、默认 `1.0E-5 eV → 3.675E-07 Ha`、内外层同时写入且不残留旧值、非法输入回退默认、eV↔Ha 往返一致。
>
> 校验方式（第 4 轮）：`aimd_single` 桩模块测试 11/11 通过（默认 `aimd_300`、显式目录、温度 350 → `aimd_350`、RUN_TYPE MD / NVT / ASPC / CSVR、Slurm 输入输出与时限继承、缺母版报错退出）。
>
> 校验方式（第 3 轮）：`py_compile` 通过全部 19 个 `.py`；用桩模块（`ase`/`numpy`/`scipy` + 伪造 Multiwfn）跑通 `cell` 与 `geo` 的重写逻辑，18 项断言全部通过（D3 注入位置、旧 VDW 清除、KPOINTS 删除、UZH 基组改写、磁矩/+U 注入、MULT 奇偶修正、GEO_OPT 换名、VDW 继承、Slurm 输入输出同步）；`slurm` 生成器 14 项渲染/落盘断言通过，并端到端验证 `python cp2kflow.py slurm` 生成成功、已存在时拒绝覆盖。真实 CP2K/Multiwfn 环境下的完整计算未在本机执行。
