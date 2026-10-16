"""基础设施层：纯标准库工具（配置 / 输入解析 / 文件）。

分层红线：本包**不知道 Slurm 存在**（作业提交与队列命令全在 `ui.py`）、
**不知道任何计算类型存在**（SCF 阶梯 / 失败处置在 `flows/`），也不 import
`cli/`、`flows/`、`ase`、`ui`、`slurmgen`。这里也**不做任何动态加载**（连 `importlib` 都不
import）：动态加载 `flows.*` 的编排（非交互 spec 通道）在入口层 `cli/spec.py`，不在本包内。
这些契约由 `tests/test_layering.py` 常驻守着。
"""
