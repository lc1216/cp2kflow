"""集群节点概览：调用 Slurm 的 sinfo/scontrol 读取每个节点的 CPU / GPU / 内存 / 状态。

仅用于生成 cp2k_slurm.sh 前的信息展示；读取失败不会阻断向导。
"""

import shutil
import subprocess

# 节点状态的中文说明（Slurm 原始状态可能带 * / ~ 等后缀）
STATE_HINTS = {
    "idle": "空闲",
    "alloc": "全占用",
    "mix": "部分占用",
    "down": "宕机",
    "drain": "排干",
    "drng": "排干中",
    "fail": "故障",
    "maint": "维护",
    "comp": "完成",
    "pow": "关机",
}


def _run_sinfo(fmt):
    """执行 sinfo，返回 stdout 或 None。"""
    res = subprocess.run(
        ["sinfo", "-N", "-h", "-o", fmt],
        capture_output=True, text=True, check=False,
    )
    if res.returncode != 0:
        return None
    return res.stdout


def _to_gb(value):
    """Slurm 的内存字段单位是 MB，转成 GB 字符串。"""
    try:
        mb = int(float(value))
    except (TypeError, ValueError):
        return "?"
    if mb <= 0:
        return "?"
    return f"{mb / 1024:.0f}G"


def query_nodes():
    """返回 (rows, error)。

    rows 里每项包含 node / partition / state / cpu_alloc / cpu_total /
    mem_free / mem_total / gpu；error 为 None 表示成功。
    """
    if shutil.which("sinfo") is None:
        return [], "未找到 sinfo 命令（不在 Slurm 登录节点？）"

    # %P 分区 %N 节点 %t 状态 %C CPU(A/I/O/T) %m 总内存 %e 空闲内存 %G GPU
    fmt = "%P|%N|%t|%C|%m|%e|%G"
    out = _run_sinfo(fmt)
    if out is None:
        # 老版本 Slurm 可能不支持 %e，退化为不带空闲内存
        fmt = "%P|%N|%t|%C|%m|%G"
        out = _run_sinfo(fmt)
    if out is None:
        return [], "sinfo 执行失败（权限或版本不兼容）"

    has_free = "%e" in fmt
    rows = []
    for line in out.splitlines():
        parts = line.strip().split("|")
        if len(parts) < (7 if has_free else 6):
            continue
        partition = parts[0].rstrip("*")
        node = parts[1]
        state = parts[2]
        cpu_state = parts[3].split("/")
        mem_total = parts[4]
        if has_free:
            mem_free = parts[5]
            gpu = parts[6]
        else:
            mem_free = "?"
            gpu = parts[5]

        cpu_alloc = cpu_state[0] if len(cpu_state) >= 1 else "?"
        cpu_total = cpu_state[3] if len(cpu_state) >= 4 else "?"
        gpu = "-" if gpu in ("", "(null)", "N/A") else gpu
        state_cn = STATE_HINTS.get(state.split("*")[0].split("~")[0], "")
        rows.append({
            "node": node,
            "partition": partition,
            "state": state,
            "state_cn": state_cn,
            "cpu_alloc": cpu_alloc,
            "cpu_total": cpu_total,
            "mem_free": _to_gb(mem_free) if has_free else "?",
            "mem_total": _to_gb(mem_total),
            "gpu": gpu,
        })

    rows.sort(key=lambda r: (r["partition"], r["node"]))
    return rows, None


def print_node_table(rows, error=None, max_rows=None):
    """把节点信息打印成表；没有数据时打印原因。"""
    if error or not rows:
        print(f"  ⚠️  未能读取集群节点信息: {error or 'sinfo 无输出'}")
        print("     可直接回车使用默认资源参数，或手动填写。")
        return

    shown = rows if max_rows is None else rows[:max_rows]
    header = (f"{'Node':<20} {'Partition':<12} {'State':<10} "
              f"{'CPU(alloc/total)':<17} {'Mem(free/total)':<18} {'GPU'}")
    print("  " + header)
    print("  " + "-" * len(header))
    for r in shown:
        cpu = f"{r['cpu_alloc']}/{r['cpu_total']}"
        mem = f"{r['mem_free']}/{r['mem_total']}"
        print(f"  {r['node']:<20} {r['partition']:<12} {r['state']:<10} "
              f"{cpu:<17} {mem:<18} {r['gpu']}")
    if max_rows is not None and len(rows) > max_rows:
        print(f"  ... 其余 {len(rows) - max_rows} 个节点未显示")
    print(f"  共 {len(rows)} 个节点（数据来自 sinfo；CPU 为 allocated/total，Mem 为 free/total）")
    used_states = {r["state"].rstrip("*~") for r in rows}
    hints = [f"{k}={v}" for k, v in STATE_HINTS.items() if k in used_states]
    if hints:
        print("  状态说明: " + ", ".join(hints))
