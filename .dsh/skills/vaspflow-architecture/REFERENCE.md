# vaspflow-ui 架构参考（照抄与移植手册）

本文件是 `SKILL.md` 的配套参考。它记录 **vaspflow-ui 真实的架构事实**（读源码与官方
`docs/README.md` 得到），以及把同一套结构搬到 CP2K 时的逐项对照。

## 这份 skill 是怎么验证的（如实记录）

按 `writing-skills` 的要求做过一次对照实验：同一个扁平 CP2K 脚本（121 行，
`geo|md|energy` 三个命令 + 硬编码 `cp2k.ssmp` 路径 + 全局键名正则改输入），
交给两个 agent 各自重构，**唯一差别是有没有读这份 skill**。

| | 基线（不看 skill） | 读 skill 后 |
| --- | --- | --- |
| 分层 | 四层齐全（`cp2kflow/core/ui/slurm_gen/help` + `cp2k/`） | 四层齐全，且**每类任务一个包**（`opt/ md/ scf/`），复杂到需要顶层扁平共享模块时也照做了（`workflow_common.py` / `cli_args.py`） |
| 二进制/分区路径 | 仍写在 `slurm_gen` 模板里 | **外置成 `cp2kflow.conf.json`**（`executables` / `partitions` 集中一份） |
| 输入改写 | 自研 `Cp2kInput` 分节解析器（按路径寻址）✅ | 同样按路径寻址，另加 `set_flags` / `remove_paths` / 整段切除 |
| `--no-submit` | 贯穿 ✅ | 贯穿 ✅，且断言了 `daemonize(...) is None`、`submit_batch(...) == []` |
| 离线验证 | `samples/` 25 个文件 + **35 项断言全过**（已复现） | `samples/` 含 **stub 版 sbatch/squeue** + **135 项断言全过**（已复现，退出码 0） |
| 额外守住 | — | 路由↔`docs/help.md` 双向一致性、每类退出码、归集目录不同名、提交命令可注入、7 条红牌护栏的**静态 grep 自检** |

**结论（不夸大）**：一个有能力的 agent **本来就做得出来**——分层架构、`--no-submit`、
按路径寻址的输入改写，基线都独立做到了（35 项断言全过）。
这份 skill 的真实增量是三点：
① 把 vaspflow-ui 的**精确契约**（`submit_batch` 的 `(name,dir,tag)`、`daemonize` 要求
`log_file_path=`、`job_is_running` 的三分支语义）**前置**，省掉通读 20 KB 源码；
② 把**踩过的坑**写成红牌（配置外置、归集目录另起名、整段切除而非注释一行）；
③ 把**可自动化的验收项**列成断言清单——基线只做了"编排与解析"的断言，
读过 skill 的那次把红牌护栏也变成了 grep 断言。
基线唯一没做到的"配置外置成文件"，恰好是 skill 里明确点名的红牌。

> 复现方式：`_skilltest/baseline` 与 `_skilltest/with_skill` 是两个实验产物目录，
> `python samples/run_samples.py` 可各自跑通（Windows 控制台请先
> `$env:PYTHONIOENCODING='utf-8'`，否则 GBK 编码会导致打印 Unicode 箭头时报错）。
> 它们只是验证用的一次性产物，不属于交付物。

## 实验反馈已回灌到本参考（5 处实证修正）

读 skill 的那次重构反过来暴露了本文档的模糊与错误，已全部修正：

1. **`job_is_running` 的三分支语义**（原文只写了"查询失败保守返回 True"）——
   漏掉"`Invalid job id` 要判为已出队"，照着原文实现会**死锁**；
2. **重复兄弟节需要标签选择器**（`KIND:H`）——路径寻址本身不足以区分 `&KIND H` 与 `&KIND O`；
3. **CP2K 输入不回显**——"从输出反演参数"没有直接对应，改为读母版 `cp2k.inp`（且更易离线测试）；
4. **CP2K 收敛措辞随版本变化**——结束标记要集中成常量表，且 `EXIT CODE: 0` 是正常结束；
5. **Windows GBK 控制台陷阱**——`subprocess(..., text=True)` 可能返回 `stdout=None`，
   必须 `res.stdout or ""` + 显式 `encoding="utf-8", errors="replace"`。

另外确认了两条**只能靠选择、无法靠规则**的设计点，已在 `SKILL.md` 里写成"槽位三选一"：
共享逻辑放"任务模块 / 顶层扁平共享模块 / 包内 common"三者之一，
**绝不允许兄弟包互引**。

---

## 1. 官方分层（源码 `docs/README.md` §六 的原文结构）

```
[Level 0: 基础设施层]
  core.py                 # 结构解析、初态磁矩配置、DFT+U 数组注入、INCAR 非破坏性覆写

[Level 1: CLI 入口层]
  vaspflow.py             # 统一命令行调度中枢与子系统路由
  help.py                 # 命令字典与动态帮助系统

[Level 2: 领域计算与高阶分析层]
  opt/                    # 结构优化（完全变胞 ISIF=3 / 固胞 ISIF=2 / 缺陷阵列生成）
  aimd/                   # 动力学采样（NVT 退火守护 / 梯度脱出 / DP-GEN 力场构造）
  neb/                    # 过渡态寻径（MIC 差分插值 / 链式续算 / 多阶段早停）
  conv/                   # 收敛性监测（能量大表 / 受力解析 / 轨迹熔炼）
  esc/                    # 电子结构分析引擎（bader/cohp/cfs/dbc/pbc/bca/rsh/dos/parchg/wf/...）
  cont.py                 # 无损接续计算
  voltage.py              # 电池多相脱嵌自由能与理论开路电压
```

外加**平级共享模块**（不在上面的层级图里，但被 Level 2 普遍依赖）：

| 文件 | 职责 |
| --- | --- |
| `ui.py` | **统一作业提交与守护中心**：`TaskSubmitter`（提交/级联/批量/后台守护）+ `job_is_running`（队列查询）。注意：它**不含**任何菜单/prompt/颜色 helper（全文没有 `input()`） |
| `slurm_gen.py` | 探测集群硬件并交互式生成 5 种 Slurm 脚本（cpu/sol/gpu/vtst/w90） |
| `freq.py` | 有限差分声子频率工作流 |

> 交互式提问散落在**用到它的地方**（`core.setup_magmom_and_u` 问 U 值、
> `slurm_gen.generate_slurm_script` 问节点/核数、`opt/defect_opt.py` 问缺陷元素），
> 没有统一的 prompt 层——这是该架构里一个**刻意保留的简化**（少一层抽象）。
> 输出风格靠**约定**而非函数：`[+]` 成功、`[-]` 失败、`[!]` 警告（走 stderr）、
> `[*]` 进行中、`[?]` 提问、`[~]` dry-run 跳过、`[√]` 完成、`👉` 下一步指引、
> `⚠️/🚀/📄/💡` 点缀、`【】` 包目录名，全部是内联 `print`。

---

## 2. 每个模块的精确契约

### 2.1 `vaspflow.py`（CLI 入口，182 行）

```python
try:
    import opt, neb, conv, esc, help, cont, voltage, aimd, freq, slurm_gen
    from ui import TaskSubmitter          # 统一调度器
except ImportError as e:
    print(f"[-] VASPFLOW 核心初始化失败: 缺失必要的子模块变体 ({e})")
    sys.exit(1)

def main():
    raw_args = sys.argv[1:]
    ...                                    # 扫描并剔除 --no-submit
    if no_submit_mode:
        TaskSubmitter.set_submit_enabled(False)
    cmd  = filtered_args[0].lower()
    args = filtered_args[1:]
    if   cmd in ['help', '-h', '--help']:  help.show_help()
    elif cmd in ['cpu','sol','gpu','vtst','w90','script']: slurm_gen.generate_slurm_script(...)
    elif cmd in ['cell','i']:              opt.run_cell_workflow(args)
    ...
    else:
        print(f"[-] VASPFLOW 路由错误: 未能识别的计算行为指令 '{cmd}'！")
        help.show_help(); sys.exit(1)
```

要点：
* 顶部**一次性导入**所有子包（`ImportError` 即“安装不完整”，直接退出并给出路径提示）
  —— 这是**饿汉式**导入，不是惰性导入：任一子模块缺失就不能启动；
* 路由是**扁平的 if/elif 链**（没有字典分派表），一个命令可挂多个别名（`['cell','i']`）；
* **二级子命令**在路由处就地分派：`aimd dp|grad|arrhenius`、`neb multi|chain`、
  `voltage calc`；其余子命令（`dos batch`、`bader batch`、`parchg batch`）由子模块自己解析 `args`；
* **全局开关**在路由之前统一处理并下推给 `ui`：`--no-submit`（大小写不敏感、可出现在任意位置）
  → `TaskSubmitter.set_submit_enabled(False)`；
* 未知命令：打印路由错误 + 帮助 + `sys.exit(1)`；
* 调用约定：`run_x_workflow(args)`，位置传一个 `list[str]`（可能为空，永不为 `None`），
  **返回值被忽略**；dispatcher 不捕获子模块输出。

### 2.2 `core.py`（Level 0，292 行）

| 导出 | 签名 | 语义 |
| --- | --- | --- |
| `parse_poscar` | `(poscar_path="POSCAR")` | 返回 `(elements, counts, has_tm, total_atoms, only_metals)`；兼容 VASP4/5 与表头混入空行 |
| `setup_magmom_and_u` | `(elements, counts, has_tm, context_name="体系", u_dict=None)` | 返回 4 个字符串：`MAGMOM / LDAUL / LDAUU / LDAUJ`；`has_tm=False` 时返回 4 个空串（调用方依赖该语义：“绝不能写出无值的 MAGMOM 行”）。U 值优先取 `u_dict[el]`，否则**在 core 内直接 `input()` 询问**并回写 `u_dict`；调用方普遍传入全表 `shared_u_dict` 来**抑制交互**并让同批目录共享同一 U 值 |
| `get_fft_grid_from_outcar` | `(source_dir=".")` | 从 OUTCAR 抓 `NGXF/NGYF/NGZF`，返回 dict 或 None |
| `get_kspacing_from_kpoints` | `(kpoints_path="KPOINTS")` | 从 KPOINTS 首行抓 K-Spacing |
| `smart_modify_incar` | `(filepath, overrides, to_disable=None)` | **非破坏性**改写 INCAR，见下 |
| `TM_DATA` / `TRANSITION_METALS` | 常量 | **29** 个过渡金属的 `{mag, u_default, u_range}`（3d/4d/5d 全序列 + Zn/Cd/Hg；`u_range` 只用于交互提示，不做校验） |
| `ase_*` / `NEB` / `find_mic` | 转发名 | `core` 里替 ase 做了一次 try/except 并转发，但**全仓没有模块使用这些转发名**（各模块自己 `try: from ase…`）。属于可清理的死转发 |

**错误契约（移植时要照抄的取舍）**：`parse_poscar` 有 **5 处 `sys.exit(1)`**（文件缺失/行数不足/缺计数行/计数行格式错/无法解析）。
`SystemExit` 不属于 `Exception`，调用方的 `except Exception` **拦不住**——原项目两处注释显式记录了这一点。
移植选择：要么保持"解析失败即退出"（简单、但库化时是坑），要么改成抛自定义异常并让 CLI 层统一兜底。

`smart_modify_incar` 的关键语义（这是全仓最值得复制的“输入改写”范式）：

1. `local_overrides = dict(overrides)` —— **先浅拷贝**，`pop` 不污染调用方字典；
2. 用 `key_pattern = ^\s*#?\s*([A-Za-z0-9_]+)\s*=\s*([^#\n(]+)?(.*)?` 扫描每一行，按
   “同键优先取**未被注释**的那次出现”选出 `best_occ`（每个键只认一行）；
3. 输出阶段三分支：`to_disable` → 写成 `#KEY = ... # Disabled by VASPFLOW`；
   `overrides` → 原地改值；其余**原样保留**（重复键的旧行也保留，不静默删除）；
4. 剩余 `overrides` 中的新键**追加**到文件尾；
5. `ALGO` 特例：显式覆盖时删除所有旧 ALGO 行并插到 `NGZF` 之后（无 NGZF 则追加）；
   未覆盖时**严格继承**母版已有的 ALGO，只有母版确实没有才补安全默认值；
6. 清理自家标记 `desc.replace('# Disabled by VASPFLOW','')`，避免“重新启用”后残留标记；
7. 末尾按 `headers = ["Calculation","Parameters","Relaxation","Settings"]` 做**空段裁剪**：
   段标题下若没有任何生效键，就连标题一起删掉。

调用契约（踩过的坑）：
* `overrides` / `to_disable` 的键**必须大写**（内部比较用 `.upper()`），否则匹配不上、还会在末尾追加一行小写重复键；
* 同一个键**不要同时**出现在 `overrides` 和 `to_disable` 里（当前实现会先命中禁用分支且不 pop，
  结果文件里同时留下一条禁用行和一条新追加的活动行）；
* `to_disable` 只能禁用文件里**已存在**的键；
* 判定 `'ALGO' in local_overrides` 看的是**键存在性**，传 `ALGO=None` 会字面写出 `ALGO = None`；
* 函数**原地覆盖、不备份**，返回 `None`。

### 2.3 `ui.py`（交互 + 调度统一入口，224 行）

```python
def job_is_running(job_id, retries=3, retry_interval=5): ...   # squeue 精确匹配 JOBID 列
class TaskSubmitter:
    SUBMIT_ENABLED = True
    @classmethod set_submit_enabled(enabled)                  # --no-submit 全局开关
    @staticmethod extract_job_id(stdout_text)                 # 从 "Submitted batch job N" 解析
    @staticmethod _log_submission(...)                        # 追加写 SUBMISSION_LOG.txt
    @classmethod submit_job(work_dir, script_name="vasp_slurm.sh", desc="", verbose=True) -> str
    @classmethod submit_dependent_job(work_dir, parent_job_id, script_name="lobster_slurm.sh", desc="")
    @classmethod submit_batch(job_queue, script_name="vasp_slurm.sh") -> list[(name, dir, jid)]
    @staticmethod daemonize(listener_callback, *args, log_file=Path("vaspflow_daemon.log"), **kwargs)
```

设计要点：
* `job_is_running` **只认 JOBID 列精确相等**（旧实现用子串匹配，`120` 会被 `1120` 误判）。
  **三条分支必须分开，否则会死锁**（实测踩过：把"非零退出"一律当基础设施故障，
  作业算完也永远判成在跑）：

  | 观测 | 判定 | 理由 |
  | --- | --- | --- |
  | 输出含 `Invalid job id` | `False`（**已出队**） | `squeue -j <已结束作业>` 正是非零退出 + 这句话 |
  | `returncode == 0` 但列表里没有该作业号 | `False` | 正常查询、确实不在队列 |
  | `subprocess` 抛异常 / 其它非零返回 | 重试后**保守返回 `True`** 并告警 | 控制节点抖动，不能误判为算完 |
  | `job_id` 为 `None` / `""` / `"?"`（演练模式无 Job ID） | 直接 `False` | 否则会拿空 ID 去轮询 |

  也就是说："作业已消失"与"查询失败"是两件事，必须从输出里区分开。
* `submit_job` 在 `--no-submit` 下**不执行 sbatch**，但目录与脚本已全部就绪，返回 `None`；
  它以 `cwd=work_dir` 执行 `sbatch <script_name>`，返回 **Job ID 字符串或 `None`**（调用方必须处理 `None`）；
* `submit_batch(job_queue)` 的队列元素是 **3 元组 `(name, c_dir, tag)`**，返回只含成功项的
  `[(name, c_dir, jid), ...]`——这个返回值正是守护监听的输入；
* `daemonize` 用 double-fork + `setsid` 把监听循环丢到后台，日志重定向到文件；
  无 `os.fork` 的平台（Windows）**自动降级为前台阻塞监听**（`hasattr(os,'fork')` 显式判断而非捕获 `OSError`）；
* **守护回调契约**：`listener_callback(*args, log_file_path=<Path>, **kwargs)` ——
  回调必须接受 `log_file_path` 关键字参数（`daemonize` 会无条件传入）；
* `--no-submit` 时 `daemonize` 直接跳过——演练模式不产生幽灵守护进程；
* `_log_submission` 把每次提交追加写入**当前工作目录**的 `SUBMISSION_LOG.txt`（异常全部吞掉）。
* **Windows 编码陷阱**：`subprocess.run(..., text=True)` 在 GBK 控制台遇到子进程输出 UTF-8 时，
  读取线程会死掉，`stdout` 变成 `None`（不是空串）。凡是解析 `sbatch`/`squeue` 输出的地方都要
  `res.stdout or ""` 兜底，并显式 `encoding="utf-8", errors="replace"`（原项目在 Linux 上跑，
  没有这个问题；移植到 Windows 就会踩）。

### 2.4 `help.py`（98 行）

* `render_markdown_to_terminal(md_text)`：把 Markdown 渲染成 ANSI 彩色终端文本
  （`# ` → 框线标题，`## ` → `【小节】`，`> ` → 暗色说明，`* ` → `•` 列表，
  `` `code` `` → 加粗绿色）；
* `show_help()`：优先读 `docs/help.md`（回退同级 `help.md`）；内容超过终端高度且
  `less` 可用时，自动用 `less -RFX` 分页。
* **帮助文档与代码分离**：命令清单写在 Markdown 里，改命令不用改 Python。

### 2.5 `slurm_gen.py`（25 KB）

* 探测层：`_parse_scontrol_node()` / `_parse_native_system()` / `get_cluster_hardware_summary()`
  —— 用 `scontrol show node`、`lscpu`、`nvidia-smi` 拼出节点表（分区/空闲 CPU/GPU/内存/状态）；
* 渲染层：`_render_cpu_template / _render_sol_template / _render_gpu_template /
  _render_vtst_template / _render_w90_template`，统一签名
  `(partition, account, node_name, cpus, mem, walltime, job_name)`（GPU 版多 `gpus, cpus_per_gpu`）；
* 入口：`generate_slurm_script(script_type="cpu")` —— 打印节点表 → 交互选节点/核数/时长 →
  写 `vasp_slurm.sh`。模板里含运行前的资产检查（如 `grep -iq "LSOL" INCAR` 提示、
  `LWANNIER90=.TRUE.` 时检查 `wannier90.win` 是否存在）。
* **硬编码点**：`VASP_EXE="/home/user/conda3/vasp.6.x.y/bin/vasp_std"` 等路径写死在模板里
  ——这是搬到新机器/新项目时**必须外置成配置**的部分。

### 2.6 子包结构（以 `esc/` 为例）

```python
# esc/__init__.py —— 包只做“导出 + 契约声明”
from .bader import run_bader_workflow, run_bader_vtst_workflow
from .esc_core import (run_post_workflow, run_chgspin, run_mag_workflow,
                       run_cdd_workflow, get_inherited_algo)
from .dos import run_dos_workflow, run_dos_90_workflow
...
__all__ = ['run_bader_workflow', ...]
```

* 每个包在 `__init__.py` 里**只导出 `run_*_workflow(args)`**（`args` 是 CLI 剩下的参数列表），
  外加少量可复用类/函数（如 `LobsterinGenerator`、`get_inherited_algo`）；
* 包内再拆“共享内核 + 具体任务”：`esc/esc_core.py`、`esc/pdos_common.py`、`opt/common.py`
  放跨任务复用的解析/落盘逻辑；
* 子包内部的私有函数以 `_` 前缀（`_daemon_dos_listener`、`_execute_single_dos`、
  `_extract_del_count`）。

---

## 3. 一个领域任务模块的标准骨架

全仓 20+ 个任务模块共享同一套 **11 相位流水线**（顺序固定）：

1. **锁定母版结构**：
   `src = base_dir/"CONTCAR" if (base_dir/"CONTCAR").exists() and stat().st_size > 0 else base_dir/"POSCAR"`
   —— "CONTCAR 优先、且必须非空"是全仓统一写法（空文件不回退会静默算出垃圾）。
2. **解析/变形结构**：`parse_poscar()`（5 元组，只要前三项时写 `el, cnt, has_tm, _, only_metals = ...`）；
   建模类用 `ase_read` → `atoms.copy()/del atoms[i]` → `ase_write(..., format="vasp", direct=True)`。
3. **建立目标目录**：`target.mkdir(parents=True, exist_ok=True)`。
4. **拷贝模板资产**：弛豫类 `["POTCAR","INCAR","vasp_slurm.sh"]`；
   静态后处理类 `["KPOINTS","WAVECAR","CHGCAR","INCAR","vasp_slurm.sh","POTCAR"]`，且常写
   `if src.exists() and src.stat().st_size > 0`（**非空才拷**）。
5. **生成/更新赝势与 K 点**：调外部工具（VASP 侧是 `vaspkit`，交互式输入用
   `subprocess.run([...], cwd=dir, input="103\n", capture_output=True)`）。
6. **改写输入**：先 `grid = get_fft_grid_from_outcar(".")` 做 **FFT 网格互锁**（`overrides.update(grid)`），
   再 `smart_modify_incar(target, overrides, to_disable=[...])`；
   `to_disable` 用来**剥离上一阶段的标签**（如分析类剥 `["NSW","ISIF","IBRION","EDIFFG"]`、
   NEB 剥 `["IMAGES","SPRING","IBRION","POTIM","LCLIMB","ICHAIN","IOPT","LWAVE","LCHARG"]`）。
7. **作业脚本**：默认 `shutil.copy2(base_dir/"vasp_slurm.sh", target/"vasp_slurm.sh")`（继承母版）；
   少数模块改写它（NEB 按镜像数对齐 `--ntasks-per-node`，LOBSTER 另写 `lobster_slurm.sh`）。
8. **提交**：`TaskSubmitter.submit_job(target, "vasp_slurm.sh", desc="...")`；
   批量 `submit_batch(job_queue)`；级联 `submit_dependent_job(tp, parent_jid, "lobster_slurm.sh")`。
9. **注入守护**：`TaskSubmitter.daemonize(listener, *args, log_file=Path("x_daemon.log"))`。
10. **完成判定**：**Slurm 出队 + 产物非空**双条件——`job_is_running()` 返回 False 之后，
    还要检查 `CONTCAR`/`DOSCAR`/`PARCHG` 等非空；VASP 侧另看 OUTCAR 里的
    `"reached required accuracy"`；NEB 早期停止看能垒波动 `max(last10) - min(last10) < 0.002` 再 `scancel`。
11. **后处理与归集**：搬运结果到 `<容器>/<collect>/`、写 `*_REPORT_TOTAL.txt` 大表，
    最后 `tar -I pigz -cf` 打包并 `rmtree(collect_dir)`（**归集目录必须与作业目录不同名**，否则把原始输出删掉）。

### 3.1 双模式入口：单任务 vs 容器批处理

每个"能在现有结果上再算一步"的命令（DOS/Bader/ELF/PARCHG/自旋密度…）都支持两种模式，
由**前置状态判定**决定走哪条：

```python
def run_dos_workflow(args):
    if is_batch_args(args):                 # 显式 `dos batch [容器]`
        return _run_dos_batch(_resolve_dos_container(args[1:]), 'dos', explicit=True)
    if _is_calc_finished(Path(".")):        # 模式 A：当前目录就是算完的计算目录
        jid = _execute_single_dos(Path("."), 'dos')
        TaskSubmitter.daemonize(_daemon_dos_listener, ..., collect_dir_name="dos_collected")
        return
    _run_dos_batch(Path("."), 'dos', explicit=False)   # 模式 B：当前目录是母容器，扫子目录
```

* 模式判定完全靠**磁盘状态**（`_is_calc_finished()` 检查必需文件是否齐全且非空），不靠用户声明；
* 批量模式把"扫到的就绪子目录"变成 `job_queue = [(name, c_dir, tag)]` 交给 `submit_batch`；
* 归集目录（`collect_dir_name`）与作业目录**显式分开命名**，避免归档时误删原始输出。

### 3.2 测试夹具模式：假外部工具 + 真产物

原项目用 `samples/` 做**离线回归**：`samples/cases/<case>/` 里放**伪造的分析产物**
（如 `DOSCAR`、`LOBSTER` 哈密顿量、`OUTCAR` 片段），`samples/run_samples.py` 直接调用各
`run_*_workflow` 的**纯分析分支**，然后用 `check()/has_value()/row_floats()` 断言报告里的数值。
`make_samples.py` 负责生成这些夹具，`samples/cases/` 被 `.gitignore` 忽略（可随时重建）。

这套模式的价值：**在没有集群、没有外部程序的机器上验证"解析与报告"是否正确**，
把"编排正确性"和"外部程序可用性"解耦。

### 3.3 打破循环依赖的写法

`esc/batch.py` 需要调用 `esc/bader.py` 与 `esc/esc_core.py`，而后者又反向使用 batch 的
`is_batch_args`/`run_*_batch` —— 解法是**在函数体内惰性 import**：

```python
def _daemon_local_loop(...):
    from .bader import run_bader_workflow      # 函数内导入，避免模块级循环
    from .esc_core import run_chgspin
```

移植时若发现两个模块互相 import，优先用这个手法，而不是把共享逻辑硬塞进其中一个。

### 3.4 已知的重复（照搬时不要继承）

* `get_inherited_algo()` 在 `esc/esc_core.py` 定义，`dos.py`、`bader.py`、`parchg.py` **各复制了一份**；
* `aimd/anneal.py` 与 `aimd/arrhenius.py` 各自复制了 `wait_slurm_jobs` 与 `setup_aimd_incar*`；
* `cfs.py`、`rsh.py` 各自重复实现 `parse_incar_hubbard` / `parse_outcar_last_magnetic_moments`
  （而 `esc/pdos_common.py` 里已有同名实现）；
* `slurm_gen.py` 把二进制路径硬编码在模板里（见 §2.5）。

这些是**演进过程中长出来的重复**，不是架构要求；重构 cp2kflow 时应在**第二次出现重复时**就下沉到
包内 shared 模块（`<pkg>/common.py`），而不是等到第四份。

---

## 4. 搬到 CP2K（cp2kflow）的逐项对照

| VASP 概念 | CP2K 对应 | 备注 |
| --- | --- | --- |
| `INCAR`（扁平 `KEY = value`） | `cp2k.inp`（`&SECTION ... &END` 嵌套） | ⚠️ 最大差异：`smart_modify_incar` 的正则方案**不能直接照抄**，见下 §5 |
| `POSCAR` | `cp2k.xyz` / `*.cell` / `&COORD` 段 | 结构可能内嵌在 inp 里，需要同时支持外部坐标文件 |
| `POTCAR` / `KPOINTS` | `BASIS_MOLOPT` / `POTENTIAL` / `&KPOINTS` 段 | CP2K 的基组/赝势由 `GLOBAL` 段引用，通常作为共享数据文件 |
| `INCAR` 里的 `ISIF/IBRION/NSW` | `RUN_TYPE`（ENERGY/GEO_OPT/MD/CELL_OPT…）+ `&MOTION` 段 | 任务类型是 CP2K 的第一分类维度，路由可直接对齐 |
| `ISPIN/MAGMOM/LDAU*` | `&KIND ... MAGNETIZATION` / `&DFT +U` | 过渡金属表 `TM_DATA` 可原样复用（磁矩/U 值与代码无关） |
| `OUTCAR` 解析 | `cp2k.out` 解析（`ENERGY|`, `GEO_OPT|`, `MD|` 前缀行、`PROGRAM ENDED AT`） | 对应 `get_fft_grid_from_outcar` 之类的“从输出反演参数”函数 |
| **FFT 网格互锁**：从 `OUTCAR` 抓 `NGXF/NGYF/NGZF` 写回 INCAR | **没有直接对应**：CP2K 的 `cp2k.out` **不回显输入**，网格由 `&MGRID CUTOFF` 决定 | 于是"继承数值设置"要改成**读母版 `cp2k.inp`**（如 `inherit_numerics()`），而不是读输出；这样也天然可离线测试 |
| 收敛串 `"reached required accuracy"` | `PROGRAM ENDED AT` + 任务专属结束标记 | ⚠️ CP2K 的收敛/结束措辞随版本变化，把标记集中成常量表（如 `*_DONE_MARKERS`）便于一处维护；注意 `EXIT CODE: 0` 是**正常**结束，只有非零才算异常终止 |
| `vasp_std` 二进制 | `cp2k.ssmp` / `cp2k.psmp` / `cp2k.popt` | 需外部化为配置（见 `slurm_gen.py` 的硬编码问题） |
| `vasp_slurm.sh` | `cp2k.slurm` | 同一套 `TaskSubmitter` 可直接复用，只改脚本名默认值 |
| VASP 专有后处理（Bader/LOBSTER/COHP/DOS） | CP2K 对应工具（Multiwfn、CP2K 自带 `&PRINT`、 cube 输出等） | 分析层按需重建，架构位置照搬 `esc/` |

---

## 5. ⚠️ 必须重新设计的部分：CP2K 输入改写

CP2K 的 `cp2k.inp` 是**嵌套分节**结构，不能像 INCAR 那样按行 `KEY = value` 处理：

```text
&GLOBAL
  PROJECT water
  RUN_TYPE GEO_OPT
&END GLOBAL
&FORCE_EVAL
  METHOD Quickstep
  &DFT
    &SCF
      MAX_SCF 50
    &END SCF
  &END DFT
&END FORCE_EVAL
&MOTION
  &GEO_OPT
    MAX_ITER 200
  &END GEO_OPT
&END MOTION
```

正确的做法是**按路径寻址（section path）**，而不是全局键名：

```python
# 目标契约（与 smart_modify_incar 同构：非破坏性 + 幂等 + 只动点名的键）
smart_modify_cp2k(
    inp_path,
    set_values={("GLOBAL", "RUN_TYPE"): "GEO_OPT",
                ("MOTION", "GEO_OPT", "MAX_ITER"): "200"},
    set_flags={("FORCE_EVAL", "DFT", "SCF", "OT"): True},   # 只要出现 &OT 节即可
    remove_paths={("MOTION", "MD", "STEPS")},               # 切换到 GEO_OPT 时剥离 MD 段
    append_missing=True,
)
```

实现要点：
* **栈式扫描**：遇 `&NAME` 压栈、遇 `&END NAME` 出栈，得到每个键的完整路径；
* 值可能**带单位/多值**（`TEMPERATURE 330` / `CUTOFF 400` / `ABC 1.0 1.0 1.0`），
  所以要保留行尾注释并整行替换，而不是只替换第一个 token；
* 同名键在不同节里含义不同（`MAX_ITER` 在 `&GEO_OPT` 与 `&CELL_OPT` 下都存在，
  `&MD` 在 `&MOTION` 与 `&DFT`（打印段）下都存在），**路径是唯一标识**
  —— 这正是"全局键名正则"会出错的地方；
* **重复的兄弟节需要标签选择器**：路径寻址区分不了 `&KIND H` 与 `&KIND O`
  （两者路径都是 `&FORCE_EVAL/&SUBSYS/&KIND`）。做法是给路径加**标签段**
  （如 `("FORCE_EVAL","SUBSYS","KIND:H")`）按节标题里的元素/名称筛选；
  未带标签的重复路径按"作用于全部命中项"处理，并在文档里写明；
* **幂等性**：连续调用两次结果一致（与 `smart_modify_incar` 一样）；
* 剥离任务专属段时，用**整段删除**（`&MD ... &END MD`）而不是只注释一行，
  否则 CP2K 会报 “section not allowed here”；
* 保留原始缩进与注释，输出 diff 应当**只包含被点名改动**的那几行；
* **解析失败策略要定下来**：原项目在 `core.parse_poscar` 里直接 `sys.exit(1)`（5 处），
  而 `SystemExit` 不被 `except Exception` 捕获。库化移植时更好的做法是抛自定义异常
  （如 `Cp2kInputError`）并在**入口层**统一捕获成"一行人话 + 退出码 1"，
  既保留 CLI 体验又让函数可被测试与复用。

**任务切换 = 整段切除（实务要点）**：CP2K 对"不该出现的段"是**报错**而不是忽略，
所以从母版派生新任务时必须删掉冲突的整节，而不是注释掉某一行：

| 目标任务 | 必须从母版切除的段 |
| --- | --- |
| `ENERGY`（单点） | `&MOTION`（含其下 `&GEO_OPT`/`&MD`/`&CELL_OPT` 全部子节） |
| `MD` | `&MOTION/&GEO_OPT`、`&MOTION/&CELL_OPT` |
| `GEO_OPT` | `&MOTION/&MD`、`&MOTION/&CELL_OPT`（`&MD` 的残留参数会被 CP2K 拒绝） |

删除要**递归**（连子节一起），并保证 `&END` 与开头缩进一致。

**续算（cont）在 CP2K 里的形态**：VASP 靠 `ISTART/ICHARG` 读 `WAVECAR/CHGCAR`；
CP2K 对应的是 `WFN_RESTART_FILE_NAME`（或 `&EXT_RESTART`），并且"上一步的末帧结构"
要从轨迹文件（`*-pos-1.xyz`）**取最后一帧**当作新的坐标——没有 `CONTCAR` 这种天然产物。

**离线可判定的收尾函数**：把"作业是否算完"做成**只吃一个文本文件**的纯函数
（如 `cp2k_job_finished(out_text) -> bool`，判据是 `PROGRAM ENDED AT` 出现、
或 `ENERGY|` 行存在、或异常终止串），这样离线样例测试就能覆盖它，不必连集群。
原项目对应的就是 `check_vasp_convergence()`（CONTCAR 非空 + OUTCAR 里
`"reached required accuracy"`）。

---

## 6. 一致性护栏（照搬时最容易破的几条）

1. **只有 `core.py` 能碰原始输入文件**；子包一律通过 `core` 的改写函数，
   禁止自己 `open(...,'w')` 覆写 inp/INCAR——否则“非破坏性”与幂等性立刻失效。
2. **只有 `ui.TaskSubmitter` 能提交作业**；禁止子包直接 `subprocess.run(["sbatch", ...])`，
   否则 `--no-submit` 演练模式会被绕过。
3. **只有 `slurm_gen` 能写作业脚本模板**；二进制路径与分区名集中在一处，
   换机器只改一个文件。
4. **包内的 `run_*_workflow(args)` 是唯一入口**，签名统一，CLI 只认识它；
   子包之间不互相 import（共享逻辑下沉到 `core` 或包内 `*_common.py`）。
5. **每个动作可离线演练**：`--no-submit` 必须能跑完全部编排并留下完整目录，
   这样才能在没有集群的机器上做回归测试（vaspflow-ui 的 `samples/` 就是靠这个）。
