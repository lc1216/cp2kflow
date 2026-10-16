"""🖥 CLI 层：仓库根入口 `cp2kflow.py` 的**全部支撑模块**。

这一层拥有什么
--------------
* `clihelp.py` —— 帮助层：菜单渲染（菜单那一行来自 `core/registry.py`，不手写清单）；
* `cli_args.py` —— 命令行开关表面：放行清单、已取消开关的响亮报错、已取消环境变量点名；
* `wizard.py` —— 命令开始前的配置向导 + 执行过程中的编排提问（回车 = 保持现状）；
* `handlers.py` —— 需要专门编排的具名处理器（slurm / scf / recover / spec / restart / …）；
* `spec.py` —— 非交互任务规格：读规格 → 从注册表解析 workflow → 运行它。

入口仍是仓库根的 `cp2kflow.py`（`main()` + 路由）：本包不提供 `python -m cli.…`
式的调用约定，用户可见的调用方式恒为
`python cp2kflow.py <命令> [目录] [--no-submit]`。

依赖方向（**单向**，不许倒过来）
--------------------------------
    cli/  →  flows/  ·  ui  ·  slurmgen  ·  core/

即：本包可以 import `flows.*`（`handlers.py` / `wizard.py` 会用到，且都在函数内惰性导入）、
可以 import 顶层共享模块 `ui`（调度层）与 `slurmgen`（脚本层）、可以 import `core.*`。
反过来**任何一层都不许 import `cli`**：`core/` 不许、`flows/` 不许，`ui.py` /
`slurmgen.py` 同样不许。`tests/test_layering.py` 常驻守着这条红线（`core/` 的禁止
清单里点名了 `cli`）。

为什么 `ui.py` / `slurmgen.py` **不在**本包内
--------------------------------------------
它们是 Level 1 的共享层（`flows/*` 也 import 它们），不是 CLI 专属。把它们收进 `cli/`
会让 `flows → cli` 变成必需，上面那条单向依赖立刻破掉。因此二者留在仓库根。

包内导入约定：同包模块用**绝对**形式 `from cli import wizard` / `from cli.clihelp import …`
（不用 `from . import …`）。理由与补丁生效位置有关：调用点必须走**模块对象**
（`wizard._prepare_command(...)`），`mock.patch.object(wizard, "_prepare_command")`
才打得中；把函数在 import 期按值绑进来会让测试补丁变成**静默空操作**。
根层模块（`ui` / `slurmgen` / `core.*`）一律保持绝对导入。
"""
