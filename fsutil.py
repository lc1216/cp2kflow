"""🛡 纯标准库的文件工具（不依赖 ASE / numpy）。

单独成模块的目的：`restart` / `convert` 这类纯文本工作流不应因为
"没装 ASE" 而无法使用（cp2kflow 现已按命令惰性导入）。

- backup_file()          : 安全归档（用户数据带时间戳，生成物固定 .bak）
- select_file()          : 候选唯一时直取，多个时列号选择
- find_structure_file()  : 结构兜底优先级 CONTCAR > POSCAR.relaxed > POSCAR
- write_job_params()     : 落盘 job 参数 JSON，便于事后追责
"""

import json
import os
import shutil
import time

#: 结构兜底优先级：CONTCAR（外部/convert 产出）> POSCAR.relaxed（geo 产出）> POSCAR（用户原始输入）
DEFAULT_STRUCTURE_ORDER = ("CONTCAR", "POSCAR.relaxed", "POSCAR")


def backup_file(path, suffix=".bak", overwrite=False):
    """把已存在的文件安全归档，返回归档路径；文件不存在则返回 None。

    overwrite=True  → 固定写成 <path><suffix>（覆盖旧归档，适合"自动生成的产物"）
    overwrite=False → 写成带时间戳的 <path>.<YYYYmmdd-HHMMSS><suffix>（绝不覆盖，适合用户数据）
    """
    if not os.path.exists(path):
        return None
    if overwrite:
        target = path + suffix
        if os.path.exists(target):
            os.remove(target)
        shutil.move(path, target)
        return target
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = f"{path}.{stamp}{suffix}"
    seq = 1
    while os.path.exists(target):
        target = f"{path}.{stamp}-{seq}{suffix}"
        seq += 1
    shutil.move(path, target)
    return target


def find_structure_file(candidates=DEFAULT_STRUCTURE_ORDER):
    """按优先级返回第一个存在的结构文件路径；都不存在返回 None。

    注意 POSCAR.relaxed 的位置：geo 不再覆盖 POSCAR，若不在这里优先取用松弛结构，
    下游（dos/aimd 的兜底路径）会静默退回未松弛的原始晶胞。
    """
    for name in candidates:
        if os.path.exists(name):
            return name
    return None


def select_file(candidates, prompt="请选择要处理的文件", default=1):
    """候选唯一时直接返回；多个候选时列出编号让用户选择。"""
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    print(f"\n  {prompt}:")
    for i, name in enumerate(candidates, 1):
        print(f"    [{i}] {name}")
    while True:
        raw = input(f"  -> 请输入序号 (1-{len(candidates)}, 默认 {default}): ").strip()
        if not raw:
            return candidates[default - 1]
        try:
            idx = int(raw)
            if 1 <= idx <= len(candidates):
                return candidates[idx - 1]
        except ValueError:
            pass
        print("     [错误] 输入无效，请重新输入！")


def write_job_params(path, payload):
    """把本次决策与来源落盘成 JSON，便于事后追责/复现。"""
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
        return path
    except OSError as exc:
        print(f"  ⚠️  作业参数记录写入失败: {exc}")
        return None
