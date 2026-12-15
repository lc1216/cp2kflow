"""轻量的任务 manifest 读写工具。

manifest 只记录元数据，不替代 CP2K 输出。阶段判断仍应结合 CP2K 输出，
但总步数、参数和任务状态不再只能依赖 stdout 文本猜测。
"""

import json
import os
import tempfile
from datetime import datetime


def manifest_path(directory):
    return os.path.join(os.fspath(directory), "manifest.json")


def read_manifest(directory):
    path = manifest_path(directory)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_manifest(directory, **fields):
    path = manifest_path(directory)
    data = read_manifest(directory)
    data.update(fields)
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".manifest-", suffix=".json",
                               dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return data
