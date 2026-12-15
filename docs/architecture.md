# cp2kflow 架构说明

## 1. 总体结构

```text
cp2kflow.py
  └─ main(argv)                  CLI 路由与 profile 选择
       ├─ setup_env.py           环境检测/生成 env 文件
       ├─ opt/                   cell_opt / geo_opt
       ├─ aimd/                  AIMD、批量扣原子、续算、合并
       ├─ neb/                   NEB 端点/插值/接力
       ├─ slurm/                 Slurm 模板与渲染
       ├─ packer/                文件打包
       └─ common/basis_sets     共享解析与基组协议
```

入口只有在 `main()` 执行时才加载依赖和读取环境，因此 `import cp2kflow`
不会修改当前进程的 `sys.path`、`CP2K_DATA_DIR` 或其他环境变量。

## 2. 配置层

- `config.py`：统一 `~/.cp2kflow/` 路径约定；
- `setup_env.py`：检测 CP2K、Multiwfn、MPI、分区/账户、GPU 资源；
- `~/.cp2kflow/env.sh`：CPU profile；
- `~/.cp2kflow/env_gpu.sh`：GPU profile；
- `slurm/generator.py`：从环境变量/构造参数渲染 `cp2k_slurm.sh`。

关键配置约定：

```text
CP2KFLOW_CP2K_BIN        CP2K 可执行文件
CP2KFLOW_CP2K_DATA       CP2K 数据目录
CP2KFLOW_CP2K_SETUP      显式配置的 toolchain setup（默认为空）
CP2KFLOW_MPI_LAUNCHER    mpirun 或 srun
CP2KFLOW_GRES            gpu:N 或空
```

`slurm` 不再使用旧服务器的硬编码 CP2K 路径；如果尚未执行 `setup`，
会直接提示先配置，而不是静默使用 `/home/user/...`。

## 3. 工作流状态

### manifest.json

`aimd_single`、`aimd_restart`、`aimd_grad_opt`、`aimd_grad_aimd` 在任务目录写入
`manifest.json`，记录：

```json
{
  "workflow": "aimd_single",
  "input": "aimd.inp",
  "total_steps": 15000,
  "status": "created"
}
```

`aimd_restart` 优先读取 manifest 的 `total_steps`，其次才读取
`aimd.inp` / restart 文件。这样即使 restart 中的 `STEPS` 是剩余步数，
也不会把目标总步数算错。

manifest 只是元数据；阶段是否真正完成仍以 CP2K 输出和实际文件为准。

### 阶段 1/2 的轨迹契约

`aimd_grad_opt` 生成 `cell_opt.inp` 时会调用 `ensure_geo_outputs()`：

- 强制 `&MOTION &PRINT &TRAJECTORY FORMAT xyz`；
- 补充 `&MOTION &PRINT &CELL`。

因此阶段 2 可以读取：

```text
cell_opt-pos-1.xyz
cell_opt-1.cell
```

阶段 2 也保留对旧目录 `.pdb` 的兼容回退，但新任务应使用 xyz + cell。

## 4. 外部依赖的边界

- `common.py` 依赖 `numpy`、`scipy`、`ase`；
- `opt/` 的 `cell`/`geo` 会调用 Multiwfn（通过 `setup` 寻找入口）；
- 实际 CP2K 执行由 Slurm 脚本完成，工作流主要生成输入和提交脚本；
- 单元测试不启动真实 CP2K，使用临时目录、文本输入和 mock 输出。

## 5. 测试与扩展建议

新增工作流时优先遵守：

1. 输入改写逻辑写成纯函数，便于做 golden-file 测试；
2. 阶段间文件契约写进文档和测试，不依赖隐式 stdout；
3. 任务状态写 manifest，而不是只靠“文件是否存在”；
4. 环境路径走 profile/env，不写死 `/home/user` 或 `/home/zyn`；
5. 所有交互参数都应有非交互入口（至少提供 `--force`、`--no-submit` 一类的开关）。
