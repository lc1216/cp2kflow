"""基础设施层：纯标准库工具（配置 / 输入解析 / 文件 / spec）。

分层红线：本包**不知道 Slurm 存在**（作业提交与队列命令全在 `ui.py`）、
**不知道任何计算类型存在**（SCF 阶梯 / 失败处置在 `flows/`），也不 import
`flows/`、`ase`、`ui`、`slurmgen`。这些契约由 `tests/test_layering.py` 常驻守着。
"""
