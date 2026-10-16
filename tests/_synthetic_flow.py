"""探针工作流：只服务于"加一条命令 = 注册表一行 + 一个新模块"这条架构判据。

它**不是**给用户使用的命令：`tests/test_command_registry.py` 会在运行时把一条
指向本模块的 `registry.Command` 挂进注册表，然后走**真实**的 CLI 分派
（`cp2kflow.main`），证明：

* 路由不需要为它改一行（没有 `elif cmd_arg == ...`，全靠查表）；
* 菜单、向导、spec 也一样认得它。

模块名以 `_` 开头，且只导出 `run_<name>_workflow`：与 `flows/` 里每个真实
计算类型的对外约定完全一致（`run_*_workflow(args)` / `**kwargs`）。
"""


def run_synthetic_probe_workflow(target_dir="probe_dir", **kwargs):
    """假工作流：什么都不做，只让调用方（测试）能观察到收到了什么。"""
    return {"target_dir": target_dir, "kwargs": kwargs}
