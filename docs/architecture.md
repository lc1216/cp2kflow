# 目录结构与模块职责

根目录只保留**入口文件**，实现全部收进两个包：

```
cp2kflow-ui/
├── cp2kflow.py          # CLI 入口：解析开关 → 路由到工作流（唯一入口）
├── ui.py                # 交互层：提问 / 面板 / **任务提交的单一出口**
├── clihelp.py           # 命令注册表 + 帮助菜单渲染
├── core/                # 基础设施（纯标准库，不依赖 ASE）
│   ├── config.py        #   CP2K data 目录探测、基组/势解析、TM 的 MAG/U 表、默认墙钟
│   ├── cp2kinp.py       #   CP2K 输入的结构化编辑（往返无损的段/关键字树）
│   ├── fsutil.py        #   安全归档、文件选择、结构兜底优先级、参数落盘
│   ├── slurm.py         #   提交脚本改写的唯一实现 + 作业层（submit/state/wait/submit_many）
│   ├── slurmgen.py      #   内置 CPU/GPU profile 的提交脚本生成器
│   ├── scf_guard.py     #   SCF 失败诊断 → &SCF 升级阶梯
│   └── spec.py          #   非交互任务规格（workflow + options + answers）
├── flows/               # 工作流（需要 ASE/numpy/scipy）
│   ├── common.py        #   ASE 依赖 + 电荷/自旋裁决 + CP2K 输入解析
│   ├── esc.py           #   dos：GW-DOS 建档（含 GW/PDOS 面板）
│   ├── conv.py          #   收敛/能带监控（neb_energy / neb_force / neb_traj）
│   ├── convert.py       #   PDB 逆向提取
│   ├── restart.py       #   断点接力 + 轨迹缝合
│   ├── opt/             #   cell / geo 几何优化
│   ├── aimd/            #   aimd_single / aimd_grad（共同用 aimd/utils.py 改写输入）
│   └── neb/             #   neb / neb3 能带寻径
├── docs/                # 文档（索引见 docs/README.md）
└── tests/               # 测试（跑法与覆盖清单见 docs/testing.md）
```

## 分层规则

1. **`core/` 不许 import `flows/`**，也不许 import ASE——这样 `help` / `slurm` /
   `restart` / `scf` / `spec` 在没装 ASE 的机器上照样能跑（有测试钉住）。
2. **`flows/` 之间不互相 import**：需要共用的逻辑下沉到 `flows/common.py`
   或 `core/`，避免工作流彼此耦合。
3. **只有一个地方能提交作业**：`ui.submit_task()`。dry-run、交互确认、
   非 tty 保护、Job ID 解析都在那里，新工作流不要自己拼 `sbatch`。
4. **只有一个地方能改 &SCF**：`flows/aimd/utils.py` 的 SCF 重建、
   `core/scf_guard.py` 的升级阶梯——两边用的段体写法保持一致。

## 新增一个工作流要动哪些文件

1. 在 `flows/` 下新建模块，函数签名统一为
   `run_xxx_workflow(target_dir="xxx", spin=None, charge=None, mult=None, dry_run=False, profile="cpu", **其他)`；
2. 交互提问走 `ui.ask*()`，提交走 `ui.submit_task()`；
3. 在 `cp2kflow.py` 的 `_dispatch` 里加一个分支（惰性 import，别放到模块顶部）；
4. 在 `clihelp.py` 的命令表里加一行（否则帮助菜单里看不到，防漂移测试会失败）；
5. 在 `core/spec.py` 的 `WORKFLOW_TARGETS` 与 `PROMPT_ORDERS` 里登记
   （这样 `spec` 非交互模式与 `spec --template` 立刻可用）；
6. 在 `tests/` 加回归测试（照抄同类工作流的测试骨架：`workdir` + `fake_multiwfn`
   + `patched_inputs`）。

## 环境变量（都可选）

| 变量 | 作用 |
|---|---|
| `CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` | CP2K data 目录（基组/势文件），默认自动探测 |
| `CP2KFLOW_MULTIWFN` | Multiwfn 可执行名或绝对路径 |
| `CP2KFLOW_WALLTIME` | Slurm 默认墙钟时间（默认 120:00:00） |
| `CP2KFLOW_TM_TABLE` | 覆盖过渡金属 MAG/U 默认值的 JSON |
| `CP2KFLOW_CP2K_BIN` | 覆盖提交脚本里的 CP2K 可执行文件路径 |
| `CP2KFLOW_SLURM_PROFILES` | 覆盖/新增提交脚本 profile（JSON） |
| `CP2KFLOW_KEEP_TMP` | 测试跑完保留 `tests/_tmp` 现场 |
| `CP2KFLOW_DEBUG=1` | 打印完整异常堆栈 |
