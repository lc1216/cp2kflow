"""SLURM 提交脚本生成子包。

用法：
- CLI：`python cp2kflow.py slurm` 交互式生成当前目录的 cp2k_slurm.sh
- 代码：
    from slurm import write_cp2k_slurm
    write_cp2k_slurm("cp2k_slurm.sh", overwrite=True, INPUT_FILE="geo_opt.inp",
                     OUTPUT_FILE="geo_opt.out", JOB_NAME="cp2k_geo")
"""

from slurm.nodes import print_node_table, query_nodes
from slurm.generator import (
    DEFAULTS,
    INP_PRIORITY,
    detect_inp_files,
    pick_default_input,
    render_cp2k_slurm,
    write_cp2k_slurm,
    run_slurm_workflow,
)

__all__ = [
    "DEFAULTS",
    "INP_PRIORITY",
    "detect_inp_files",
    "pick_default_input",
    "render_cp2k_slurm",
    "write_cp2k_slurm",
    "run_slurm_workflow",
    "query_nodes",
    "print_node_table",
]
