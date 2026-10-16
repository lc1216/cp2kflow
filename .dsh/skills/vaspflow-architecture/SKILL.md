---
name: vaspflow-architecture
description: Use when restructuring or extending a DFT workflow CLI (cp2kflow, vaspflow, any job-submitting simulation pipeline) — especially when a flat single-file script must be split into a layered, per-calculation-type package tree, or when adding a new calculation type and it is unclear which files must change.
---

# vaspflow-architecture — 分层 DFT 工作流 CLI 的架构与移植

## Overview

`vaspflow-ui` 把「跑 DFT 的重复劳动」拆成了四层：**纯计算内核 → 统一作业调度 → 命令行路由 → 领域计算包**。
每条 CLI 命令最终只做一件事：**组装目录 → 改写输入 → 生成作业脚本 → 提交 → 后台守护 + 后处理**。

**核心原则：换一种计算类型时，只允许改「路由表一行 + 一个新模块」；除此之外不该动任何已有文件。**

若新增 `cp2kflow cell_opt` 需要改 `core.py`、改 `ui.py`、再复制粘贴 40 行提交流程，
说明层次没切开——这正是重构要消灭的状态。

**目标读者**：要把 `cp2kflow`（或其他 DFT/量化工作流脚本）重构成同款架构的 agent 或人。
CP2K 的具体对照、每层精确函数签名、输入改写的重设计方案，见
[REFERENCE.md](REFERENCE.md)（本 skill 的配套参考，需要细节时再读）。

---

## When to Use

- 手里是**一个扁平大脚本**（所有命令 + 提交逻辑 + 输入改写都在一个文件里），要拆成可维护的包；
- 要**新增一种计算类型**，但不确定该动哪些文件（说明架构边界不清）；
- 提交逻辑被复制粘贴在多处，`--dry-run`/`--no-submit` 演练模式漏掉某条路径；
- 作业脚本里的二进制路径、分区名散落多处，换机器要满仓搜索替换；
- 想在**没有集群的机器上**做回归测试（判定"编排是否正确"而不真的算）。

**不适用**：单次性脚本、不需要提交作业的纯分析工具、已有成熟框架（ASE/aiida/fireworks）且不该自造轮子的场景。

---

## 四层结构

```
Level 0  基础设施层   core.py           纯计算：结构解析、参数表、输入改写（唯一能改输入文件的地方）
Level 1  调度层       ui.py             统一提交/级联/批量/后台守护 + 队列存活查询
         脚本层       slurm_gen.py      探测集群 + 生成作业脚本（唯一写作业脚本的地方）
Level 2  入口层       <tool>.py         命令行路由（扁 if/elif，只做分派）
         帮助层       help.py + docs/help.md   命令字典与渲染（文档与代码分离）
Level 3  领域层       <pkg>/            每种计算类型一个包，对外只暴露 run_<name>_workflow(args)
                      <pkg>/<shared>.py 包内共享内核（跨任务复用的解析/落盘）
```

**依赖方向只能向下**：领域层 →（core / ui / slurm_gen），永远不反向。
`core` 不知道 Slurm 存在；`ui` 不知道 VASP/CP2K 存在；`slurm_gen` 不提交作业（提交是 `ui` 的事）。

**槽位三选一（放错就会长出兄弟包互相 import）**：一段逻辑该放哪，按这个顺序问——

1. 只有一类任务用 → 放**该任务自己的模块**里；
2. 多类任务用，且是"领域无关的机械动作"（组装目录、拷贝资产、写报告）→ 放**顶层扁平共享模块**
   （原项目的 `cont.py` 就在层级图之外；CP2K 侧常见的是 `workflow_common.py` / `cli_args.py`）；
3. 多类任务用，且是"某领域内的解析/计算"→ 放**该包的 `<pkg>/common.py`**。

绝不允许的第四种做法是「`opt/` 去 import `md/` 里的工具函数」——兄弟包互引会让依赖图退化，
也让"新加一类任务只改一行"这条判据失效。

### 落地时必须存在的文件（先照这张单子建，缺一个都会在验收时暴露）

| 文件 | 存在理由（缺了会怎样） |
| --- | --- |
| `<tool>.py` | 没有它就只剩一堆互不相干的模块，用户无法使用 |
| `core.py` | 没有它，每个任务各自解析结构/改写输入 → 输入格式悄悄漂移 |
| `ui.py` | 没有它，提交与守护被复制到每个任务 → 演练模式必然漏路径 |
| `<scripts>.py`（脚本生成） | 没有它，作业脚本内容散落在各任务里 → 换机器要满仓改；二进制路径必须集中在这里（或单独的配置模块） |
| `help.py` + `docs/help.md` | 没有它，用户只能读源码才知道有哪些命令 |
| `<pkg>/__init__.py` | 没有它，路由要 `from pkg.mod import ...` → 包边界形同虚设 |
| `README.md`/架构文档 | 没有它，下一个人会重新发明一套分层 |

---

## 每层的硬契约

### 1. 入口层（`<tool>.py`）

```python
try:
    import pkg_a, pkg_b, help, slurm_gen
    from ui import TaskSubmitter
except ImportError as e:
    print(f"[-] 核心初始化失败: 缺失必要的子模块 ({e})")
    sys.exit(1)

def main():
    raw = sys.argv[1:]
    if not raw: help.show_help(); sys.exit(0)
    # 全局开关：先扫出来并下推给 ui，再从参数里剔除
    no_submit = any(a.lower() in ('--no-submit', '-no-submit') for a in raw)
    args = [a for a in raw if a.lower() not in ('--no-submit', '-no-submit')]
    if no_submit: TaskSubmitter.set_submit_enabled(False)
    cmd, rest = args[0].lower(), args[1:]
    if   cmd in ('help', '-h', '--help'):        help.show_help()
    elif cmd in ('geo', 'relax'):                pkg_a.run_geo_workflow(rest)
    elif cmd in ('cell', 'i'):                   pkg_a.run_cell_workflow(rest)
    ...
    else:
        print(f"[-] 路由错误: 未能识别的指令 '{cmd}'！"); help.show_help(); sys.exit(1)
```

* 命令名**大小写不敏感**；一个命令允许**多个别名**；别名写在同一个 `in (...)` 里；
* 二级子命令（`md dp`、`neb multi`）在路由处就地 `if` 分派，其余交给子模块自己解析 `rest`；
* 子模块入口签名统一 `run_<name>_workflow(args: list[str])`（可为空列表，**永不为 None**），
  返回值被忽略；**子模块不得读 `sys.argv`**；
* 顺带更新 `docs/help.md`——**代码与帮助文档没有自动校验**，漏一处就出现"能跑但不在帮助里"。

### 2. 调度层（`ui.py`）—— 唯一允许碰 `sbatch` 的地方

必须提供（照抄语义，不照抄实现）：

| 名字 | 契约 |
| --- | --- |
| `TaskSubmitter.SUBMIT_ENABLED` | 类属性，全局提交开关；`set_submit_enabled(False)` 打印 DRY-RUN 横幅 |
| `submit_job(work_dir, script_name, desc="", verbose=True) -> str \| None` | 以 `cwd=work_dir` 提交；返回 Job ID 或 `None`（演练/失败） |
| `submit_batch(job_queue) -> list` | 队列元素 `(name, c_dir, tag)`；返回**只含成功项**的 `[(name, c_dir, jid)]` |
| `submit_dependent_job(work_dir, parent_jid, ...)` | 级联：`--dependency=afterok:<jid>` |
| `daemonize(callback, *args, log_file=..., **kwargs)` | double-fork + setsid；**回调必须接受 `log_file_path=`**；无 `os.fork` 平台降级为前台阻塞 |
| `job_is_running(job_id, retries, interval) -> bool` | 队列存活判定：**按作业号列精确比对**（禁用子串匹配）。**必须分开三种情形**：输出含 `Invalid job id` → `False`（作业已出队）；正常返回但列表里没有 → `False`；查询本身失败（控制节点抖动）→ 重试后**保守返回 `True`** 并告警。把后两种混为一谈会**死锁**——作业算完了也永远判成在跑。`job_id` 为空/`None`/`"?"` → 直接 `False` |

**`--no-submit` 必须贯穿到底**：`submit_*` 拦截真实派发，`daemonize` 直接不注入守护。
这样在无集群环境下能跑完全部编排并留下完整目录，才能做回归测试。

**把调度命令做成可注入（强烈建议）**：不要硬写 `"sbatch"`，而是

```python
SBATCH_CMD = os.environ.get("FLOW_SBATCH_CMD", "sbatch")   # 队列查询同理
```

这样离线样例可以指向一个 **stub**（`echo Submitted batch job 4242`），从而让测试**走真实的提交代码路径**
（连 `cwd=work_dir` 这类契约都能断言），而不是因为"没有集群"跳过整条路径。
`--no-submit` 与"stub 替换"是两个互补手段：前者验证编排，后者验证提交契约本身。

### 3. 脚本层（`slurm_gen.py`）—— 唯一写作业脚本的地方

* 拆成**探测**（读 `sinfo/scontrol/lscpu/nvidia-smi` → 节点/资源表）与**渲染**（每种变体一个
  `_render_*_template(...)`，统一签名）+ **交互入口**（选节点/核数 → 写出脚本文件）；
* 生成的是**给人看也能手工改**的 bash：SBATCH 头、`ulimit`、必需输入文件存在性检查、
  `trap` 清理子进程、起止时间戳、结果重定向到日志；
* 允许把「任务相关的硬约束」写进生成的 bash（例如 NEB 要求 `核数 % IMAGES == 0`，否则 `exit 1`），
  但**二进制路径/模块加载/分区名必须外置成配置**（见 Common Mistakes 第 3 条）。

### 4. 领域层（`<pkg>/`）

```
pkg/
  __init__.py        # 只做导出：from .mod import run_x_workflow  +  __all__
  <shared>.py        # 包内共享内核：解析输出、落盘报告、公共前置判断
  <task_a>.py        # 单个任务：run_a_workflow(args)
  <task_b>.py
```

每个任务模块的**流水线相位**（顺序固定，便于审查与复制）：

```
1  锁定母版结构   CONTCAR 优先且必须非空，否则回退 POSCAR
2  解析/变形结构  parse_*() 只读解析；建模用 ase 复制/删原子/写回
3  建立目标目录   target.mkdir(parents=True, exist_ok=True)
4  拷贝模板资产   弛豫类拷 POTCAR/INCAR/脚本；分析类再拷 WAVECAR/CHGCAR/KPOINTS（非空才拷）
5  生成赝势/K点   调外部工具（交互式输入走 subprocess input=）
6  改写输入       FFT 网格互锁 + smart_modify_*(target, overrides, to_disable=[...])
7  作业脚本       默认继承母版脚本；需要时改写（按镜像数对齐 ntasks）
8  提交           submit_job / submit_batch / submit_dependent_job
9  注入守护       daemonize(listener, *args, log_file=...)
10 完成判定       Slurm 出队 **且** 产物非空（双条件；另有收敛串/能垒波动判据）
11 后处理归集     写 REPORT 大表 → 归集到独立 collect 目录 → 打包 → rmtree(collect)
```

两条容易漏的架构约定：

* **双模式入口**：能"在已有结果上再算一步"的命令要同时支持
  「当前目录就是算完的目录」与「当前目录是母容器、扫子目录批量」——判定**只看磁盘状态**
  （必需文件是否齐全且非空），不看用户口头声明；批量模式产出 `[(name, dir, tag)]` 交给 `submit_batch`。
* **归集目录另起名**：`collect_dir_name` 必须与作业目录不同名，否则归档后的 `rmtree` 会把原始输出一起删掉（原项目踩过）。

---

## 重构配方（8 步，按顺序做）

1. **清点**：把现脚本里所有"命令"列出来（每个命令 = 一种计算类型），标出它们**已经重复**的段落
   （复制粘贴 ≥2 次的就是要下沉的共享逻辑）。
2. **先写 `core.py`**：抽两个东西——① 纯粹的解析/查询函数（读结构、读输出反演参数）；
   ② **输入改写函数**（非破坏性、幂等）。这一步先写测试或至少写一个"改前/改后 diff"样例。
3. **写 `ui.py`**：搬提交与守护。此时**立刻加上 `--no-submit` 开关并贯穿**，
   后面所有模块自动继承演练能力——不要等到最后再补。
4. **写 `slurm_gen.py`**：先探测再渲染；把二进制路径、模块、分区名集中到**一个配置块/文件**。
5. **建第一个领域包**，按上面六段式写一个任务，跑通"生成目录 → 提交（演练）→ 守护 → 报告"。
6. **抽出包内共享内核**：第二个任务出现重复时，下沉到 `<pkg>/<shared>.py`，而不是复制。
7. **写入口 `<tool>.py` + `docs/help.md`**：路由表与帮助同时落地，保证"每条命令都两边都有"。
8. **加离线回归**：造最小样例输入（`make_samples.py`）+ 断言脚本（`run_samples.py`），
   只跑分析与编排、不提交作业，断言报告里的关键数值。

---

## 一致性护栏（红牌）

| 红牌 | 后果 |
| --- | --- |
| 领域模块自己 `open(inp,'w')` 写输入文件 | "非破坏性/幂等"立刻失效，母版被污染 |
| 领域模块直接 `subprocess.run(["sbatch", ...])` | 绕过 `--no-submit`，演练模式产生真实作业 |
| 二进制路径/分区名写在领域模块里 | 换机器要满仓改；应集中在 `slurm_gen`/配置 |
| 包内互相 `import` 兄弟包 | 依赖图退化成网状；共享逻辑应下沉 `core` 或包内 shared |
| 提交前不检查返回值 `None` | 演练模式下后续 `job_is_running(None)` 静默错乱 |
| 新增命令只改代码不改 `docs/help.md` | 用户看不到，或帮助里有但报路由错误 |

---

## Common Mistakes

1. **把交互层做成一个"ui helper 大杂烩"**。原项目刻意**没有**统一的 prompt 层——
   提问就在用到它的地方（问 U 值、问节点），输出风格靠约定（`[+] [-] [!] [*] [?] [~] [√]`）。
   移植时不要凭空发明一层 `prompt_yes_no()` 全家桶，除非确实有 ≥3 处重复。
2. **`--no-submit` 只挡了 `submit_job`，没挡 `daemonize`**。后台守护进程照样起来轮询不存在的作业。
   两个入口都要判开关。
3. **环境/路径硬编码进模板**。原项目 `slurm_gen.py` 把
   `VASP_EXE="/home/user/conda3/vasp.6.5.1/bin_cpu/vasp_std"` 写在模板字符串里——
   这是它**已知的债**，搬的时候要外置成一处配置，不要原样继承。
4. **输入改写用"全局替换键名"**。在扁平 `KEY = value`（INCAR）里可行；
   在**分节嵌套**格式（CP2K `&SECTION ... &END`）里会把不同节下的同名键一起改掉。
   必须按**路径寻址**改写——见 REFERENCE.md §5 的 `smart_modify_cp2k` 契约。
5. **归档目录 == 作业目录**。后处理把结果归集后 `rmtree`，会把刚算完的原始输出一起删掉；
   原项目的做法是 `collect_dir_name` 与作业目录**分离**。
6. **把"收敛判定"塞进守护循环的 `while True`**。判定逻辑要能单独调用（喂一个输出文件就能判），
   否则无法离线回归。

---

## 验收清单 / 自检问题（写完逐条打勾）

- [ ] 新加一种计算类型，只需改 `<tool>.py` 一行 + 新建一个模块？（**这是架构是否成立的唯一判据**）
- [ ] `--no-submit` 下跑完整条命令：目录、输入、脚本全部生成，**零 sbatch、零守护进程**？
- [ ] 提交命令可注入（`os.environ` 覆盖）→ 离线样例能走**真实提交路径**并断言 `cwd`/返回值？
- [ ] 输入改写函数满足：幂等（连跑两次结果一致）、非破坏性（只动被点名的键/节）、可 diff 审查？
- [ ] `core` 里能 `grep -n sbatch` 到 0 处？`ui` 里除默认脚本名外不出现领域词（注意默认脚本名如
      `cp2k.slurm` 是小写的，用**大小写敏感**的方式检查领域关键词，否则会误报）？
- [ ] 二进制路径/分区名/模块加载是否只有**一处**定义（配置块或配置文件）？
- [ ] 每条命令在 `<tool>.py` 与 `docs/help.md` 里都存在且名字一致？（可写成断言，别靠人眼）
- [ ] 未知命令 → 打印路由错误 + 帮助 + **退出码 1**；缺母版输入 → **一行人话 + 退出码 1**，不吐 traceback？
- [ ] 无集群环境下能否跑样例并断言结果（`make_samples.py` + `run_samples.py`）？
- [ ] 归集目录名是否与作业目录名不同（有断言守着）？

> 把上面能自动化的条目**直接写成 `run_samples.py` 里的断言**（路由↔帮助一致性、`--no-submit` 零提交、
> 幂等 diff、退出码、归集目录不同名）。这类断言一次写好，之后每次重构都替你守契约。

---

## 在 cp2kflow 上落地

最小可行顺序（先跑通再扩）：

1. `core_cp2k.py`：`parse_xyz/cell`、`smart_modify_cp2k(path-addressed)`、`read_cp2k_out` 参数反演；
2. `ui.py`：直接沿用原语义（提交/批量/守护/`--no-submit`），只改默认脚本名 `cp2k.slurm`；
3. `slurm_gen_cp2k.py`：探测 + `_render_{ssmp,psmp,gpu}_template`，二进制路径进配置；
4. `opt/`、`md/`、`scf/` 三个包，各写 `run_*_workflow(args)` 六段式；
5. `cp2kflow.py` 路由 + `docs/help.md`；
6. `samples/` 三个最小样例 + `run_samples.py` 断言。

CP2K 与 VASP 的逐项对照（输入格式、文件职责、输出解析、任务类型映射）见
[REFERENCE.md §4](REFERENCE.md)。
