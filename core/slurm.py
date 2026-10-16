"""🖥 Slurm 提交脚本的统一改写层 + 作业层原语（纯标准库）。

改写层（Phase 3）：此前同一件事在 5 处各写了一遍，行为还互不一致：
  - restart.py  : 漏 append，INPUT_FILE 整行被吃掉
  - esc.py      : 正则强制要求引号，`INPUT_FILE=aimd.inp` 静默不替换
  - neb.py / aimd_single.py / aimd_grad.py: 缺 -t 时插到第 1 行后面

作业层（Phase 4）：
  - submit()      : 提交（支持 --dependency / --array），sbatch 不存在时给明确提示而不是抛异常
  - job_state()   : `squeue -h -j ID -o %T` 精确取值，不在队列时用 sacct 复核
  - wait_for()    : 取代 neb 里那个"字符串包含即算在跑 + 立刻判死"的守护循环
                    （连续 grace 次查不到才算结束，避免提交瞬间的竞态误判）
  - submit_many() : 目录批量提交，可选 --max-parallel 分波，避免一次灌爆队列
  - 队列命令可注入: sbatch/squeue/sacct 在**调用时**读 FLOW_SBATCH_CMD / FLOW_SQUEUE_CMD /
                    FLOW_SACCT_CMD（默认仍是同名二进制），离线回归可以把它们指向 stub，
                    从而走**真实提交路径**（断言 cwd / Job ID / 退出码 / 状态判定），
                    而不是把 slurm.submit 整个 mock 掉

用法::

    slurm.write_slurm_script("cp2k_slurm.sh", "sub/cp2k_slurm.sh",
                             input_file="aimd.inp", output_file="aimd.out",
                             walltime="48:00:00", job_name="cp2k_md")
    job = slurm.submit("sub")
    slurm.wait_for([job], poll_seconds=30, on_tick=print_status)
"""

import os
import re
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence

from .config import default_walltime

DEFAULT_SCRIPT = "cp2k_slurm.sh"
SBATCH_CMD = "sbatch"
SQUEUE_CMD = "squeue"
SACCT_CMD = "sacct"
SCANCEL_CMD = "scancel"

#: 队列命令注入钩子（仅供离线回归/离线样例使用，**不是**用户可见开关，也不进 CLI 帮助）：
#: 每次调用时才读环境变量，未设置或空串则回落到上面的同名默认值。
#: 把命令指向一个 stub，测试就能走**真实提交路径**并断言 cwd / Job ID / 退出码，
#: 而不是把 `slurm.submit` 整个 mock 掉（那样 `cwd=work_dir` 这类契约根本没被覆盖）。
ENV_SBATCH_CMD = "FLOW_SBATCH_CMD"
ENV_SQUEUE_CMD = "FLOW_SQUEUE_CMD"
ENV_SACCT_CMD = "FLOW_SACCT_CMD"

#: 仍在队列里（排队或运行）的状态
ACTIVE_STATES = {
    "PENDING", "RUNNING", "CONFIGURING", "COMPLETING", "RESIZING",
    "REQUEUED", "REQUEUE_HOLD", "SUSPENDED", "STOPPED",
}
#: 已明确结束的状态
FINISHED_STATES = {
    "COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "NODE_FAIL",
    "OUT_OF_MEMORY", "PREEMPTED", "BOOT_FAIL", "DEADLINE", "SPECIAL_EXIT",
}
SUCCESS_STATES = {"COMPLETED"}
UNKNOWN_STATE = "UNKNOWN"

_TIME_RE = re.compile(r'^\s*#SBATCH\s+(?:-t|--time=)\s*(\S+)')
_JOB_RE = re.compile(r'^\s*#SBATCH\s+(?:-J|--job-name=)\s*(\S+)')
_SBATCH_RE = re.compile(r'^\s*#SBATCH\b')


def read_walltime(lines, default=None):
    """从脚本行里读出 #SBATCH -t/--time= 的值。"""
    for line in lines:
        m = _TIME_RE.match(line)
        if m:
            return m.group(1)
    return default if default is not None else default_walltime()


def read_task_count(lines, default=1):
    """推断提交脚本申请的 MPI 进程总数。

    优先 `--ntasks`/`-n`；否则 `--ntasks-per-node × (--nodes 或 -N)`；都没有则用 default。
    （旧实现只看 --ntasks-per-node，多节点或 --ntasks 写法会把 NPROC_REP 算错。）
    """
    text = "".join(lines)
    m = re.search(r'^\s*#SBATCH\s+(?:--ntasks=|--ntasks\s+|-n\s+)(\d+)', text, re.M)
    if m:
        return int(m.group(1))
    per_node = re.search(r'^\s*#SBATCH\s+--ntasks-per-node=(\d+)', text, re.M)
    if per_node:
        nodes = re.search(r'^\s*#SBATCH\s+(?:--nodes=|-N\s+)(\d+)', text, re.M)
        return int(per_node.group(1)) * (int(nodes.group(1)) if nodes else 1)
    return default


def normalize_walltime(raw, default=None):
    """'48' → '48:00:00'；空串 → 默认值；其它原样返回（如 '2-00:00:00'）。"""
    default = default or default_walltime()
    raw = (raw or "").strip()
    if not raw:
        return default
    if raw.isdigit():
        return f"{raw}:00:00"
    return raw


def _indent_of(line):
    return " " * (len(line) - len(line.lstrip()))


def rewrite_slurm_script(lines, input_file=None, output_file=None, walltime=None,
                         job_name=None):
    """改写提交脚本行，返回新行列表。

    - INPUT_FILE / OUTPUT_FILE：命中 `VAR=` 则整行替换（保留缩进），否则补插。
    - walltime / job_name：命中 `#SBATCH -t|--time=` / `#SBATCH -J|--job-name=` 则替换，否则补插。
    - walltime 会先经 normalize_walltime（"48" → "48:00:00"），避免写出 Slurm 解释成 48 分钟的值。
    - 补插位置：
        · #SBATCH 指令 → 追加在 #SBATCH 段末尾（Slurm 要求指令在首个命令之前）
        · 变量声明     → 紧贴模板中已有的 INPUT_FILE/OUTPUT_FILE（保持两者相邻且 INPUT 在前）；
                         模板里一个都没有时才跟在 #SBATCH 段之后
    """
    if walltime is not None:
        walltime = normalize_walltime(walltime)

    new_lines = []
    seen = {"input": False, "output": False, "time": False, "job": False}

    for line in lines:
        if input_file is not None and re.match(r'^\s*INPUT_FILE\s*=', line):
            new_lines.append(f'{_indent_of(line)}INPUT_FILE="{input_file}"\n')
            seen["input"] = True
            continue
        if output_file is not None and re.match(r'^\s*OUTPUT_FILE\s*=', line):
            new_lines.append(f'{_indent_of(line)}OUTPUT_FILE="{output_file}"\n')
            seen["output"] = True
            continue
        if walltime is not None and _TIME_RE.match(line):
            new_lines.append(f'#SBATCH -t {walltime}\n')
            seen["time"] = True
            continue
        if job_name is not None and _JOB_RE.match(line):
            new_lines.append(f'#SBATCH -J {job_name}\n')
            seen["job"] = True
            continue
        new_lines.append(line)

    def _after_sbatch(rows):
        pos = 0
        for i, row in enumerate(rows):
            if row.startswith("#!") or _SBATCH_RE.match(row):
                pos = i + 1
        return pos

    batch_inject = []
    if walltime is not None and not seen["time"]:
        batch_inject.append(f'#SBATCH -t {walltime}\n')
    if job_name is not None and not seen["job"]:
        batch_inject.append(f'#SBATCH -J {job_name}\n')
    if batch_inject:
        pos = _after_sbatch(new_lines)
        new_lines[pos:pos] = batch_inject

    var_inject = []
    if input_file is not None and not seen["input"]:
        var_inject.append(f'INPUT_FILE="{input_file}"\n')
    if output_file is not None and not seen["output"]:
        var_inject.append(f'OUTPUT_FILE="{output_file}"\n')
    if var_inject:
        var_index = [i for i, row in enumerate(new_lines)
                     if re.match(r'^\s*(INPUT_FILE|OUTPUT_FILE)\s*=', row)]
        if var_index:
            # 只缺一个时：缺 INPUT 就插到已有 OUTPUT 之前，缺 OUTPUT 就插到已有 INPUT 之后
            pos = var_index[0] if not seen["input"] else var_index[-1] + 1
        else:
            pos = _after_sbatch(new_lines)
        new_lines[pos:pos] = var_inject

    return new_lines


def write_slurm_script(src_path, dst_path, *, input_file=None, output_file=None,
                       walltime=None, job_name=None, dry_run=False):
    """读 src_path → 改写 → 写 dst_path；返回 (dst_path, lines)。"""
    with open(src_path, "r", encoding="utf-8", errors="ignore") as fh:
        lines = fh.readlines()
    new_lines = rewrite_slurm_script(lines, input_file=input_file, output_file=output_file,
                                    walltime=walltime, job_name=job_name)
    if not dry_run:
        with open(dst_path, "w", encoding="utf-8") as fh:
            fh.writelines(new_lines)
    return dst_path, new_lines


# =========================================================================
# 🖥 作业层
# =========================================================================
@dataclass
class WaitResult:
    states: Dict[str, str] = field(default_factory=dict)
    timed_out: bool = False
    elapsed: float = 0.0

    @property
    def unfinished(self) -> List[str]:
        return [jid for jid, st in self.states.items() if st in ACTIVE_STATES]

    @property
    def failed(self) -> List[str]:
        return [jid for jid, st in self.states.items()
                if st in FINISHED_STATES and st not in SUCCESS_STATES]

    def all_successful(self) -> bool:
        return bool(self.states) and all(st in SUCCESS_STATES for st in self.states.values())


def _run(cmd, cwd=None):
    """执行外部命令；命令不存在/无法执行时返回 None（不抛异常）。"""
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    except (FileNotFoundError, PermissionError, OSError):
        return None


def _strip_outer_quotes(token):
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
        return token[1:-1]
    return token


def _split_command(command, posix=None):
    """把命令字符串拆成 argv（注入的命令允许带参数，如 `python -c "..."`）。

    POSIX 直接用标准 `shlex.split`；Windows 上不能用 POSIX 语义——它会把
    `D:\\anaconda\\envs\\ml\\python.exe` 的反斜杠当转义吃掉——改为保留原样，
    再剥掉成对的外层引号。默认按平台选择，`posix=` 供测试显式验证另一条分支
    （Linux CI 上走的就是 POSIX 分支）。
    """
    if posix is None:
        posix = os.name != "nt"
    if posix:
        return shlex.split(command, posix=True)
    return [_strip_outer_quotes(token) for token in shlex.split(command, posix=False)]


def _command_from_env(env_var, default):
    """读一处队列命令：环境变量优先，未设置/空串时用默认值。"""
    return os.environ.get(env_var) or default


def sbatch_command():
    """当前的 sbatch 命令（调用时读 `FLOW_SBATCH_CMD`，默认 `sbatch`）。"""
    return _command_from_env(ENV_SBATCH_CMD, SBATCH_CMD)


def squeue_command():
    """当前的 squeue 命令（调用时读 `FLOW_SQUEUE_CMD`，默认 `squeue`）。"""
    return _command_from_env(ENV_SQUEUE_CMD, SQUEUE_CMD)


def sacct_command():
    """当前的 sacct 命令（调用时读 `FLOW_SACCT_CMD`，默认 `sacct`）。"""
    return _command_from_env(ENV_SACCT_CMD, SACCT_CMD)


def available():
    """sbatch 是否可用（按注入后的命令名探测）。"""
    argv = _split_command(sbatch_command())
    return bool(argv) and shutil.which(argv[0]) is not None


def build_submit_args(script_name=DEFAULT_SCRIPT, dependency=None, array=None):
    args = _split_command(sbatch_command())
    if dependency:
        deps = dependency if isinstance(dependency, (list, tuple)) else [dependency]
        deps = [str(d) for d in deps if d]
        if deps:
            args.append(f"--dependency=afterok:{':'.join(deps)}")
    if array:
        args.append(f"--array={array}")
    args.append(script_name)
    return args


def submit(work_dir=".", script_name=DEFAULT_SCRIPT, *, dependency=None, array=None,
           dry_run=False):
    """提交作业，返回 Job ID；失败返回 None（并打印可照做的原因）。"""
    script_path = os.path.join(work_dir, script_name)
    if not os.path.exists(script_path):
        print(f"❌ [{work_dir}] 未找到提交脚本 {script_name}，已跳过。")
        return None

    args = build_submit_args(script_name, dependency=dependency, array=array)
    if dry_run:
        # 命令行上只剩 --no-submit（旧 --dry-run 已取消），因此这里也按用户的说法回显
        print(f"  [只生成] (cd {os.path.abspath(work_dir)} && {' '.join(args)})")
        return None

    res = _run(args, cwd=work_dir)
    if res is None:
        print(f"❌ 无法执行 {sbatch_command()}（当前环境不是 Slurm 集群或未加载作业系统）。")
        print("   如只想生成输入文件，请加 --no-submit；或在登录节点执行本命令。")
        return None
    if res.returncode != 0:
        print(f"❌ 任务提交失败 [{work_dir}]: {(res.stderr or res.stdout).strip()}")
        return None

    match = re.search(r'Submitted batch job (\d+)', res.stdout or "")
    if not match:
        print(f"⚠️  无法从 sbatch 输出解析 Job ID: {(res.stdout or '').strip()!r}")
        return None
    job_id = match.group(1)
    print(f"  -> 成功提交任务 [{work_dir}] | Job ID: {job_id}")
    return job_id


def submit_many(work_dirs, script_name=DEFAULT_SCRIPT, *, max_parallel=0,
                dry_run=False, poll_seconds=30, timeout=None):
    """按目录批量提交；max_parallel>1 时分波提交，避免一次灌爆队列。

    返回 {目录: Job ID 或 None}。
    """
    dirs = [str(d) for d in work_dirs]
    submitted: Dict[str, Optional[str]] = {}

    if dry_run:
        for work_dir in dirs:
            submit(work_dir, script_name, dry_run=True)
        return {d: None for d in dirs}

    if max_parallel and max_parallel > 0:
        waves = [dirs[i:i + max_parallel] for i in range(0, len(dirs), max_parallel)]
    else:
        waves = [dirs]

    for wave_idx, wave in enumerate(waves, 1):
        if len(waves) > 1:
            print(f"\n  🌊 第 {wave_idx}/{len(waves)} 波提交（{len(wave)} 个）...")
        job_ids = []
        for work_dir in wave:
            job_id = submit(work_dir, script_name)
            submitted[work_dir] = job_id
            if job_id:
                job_ids.append(job_id)
        if len(waves) > 1 and job_ids:
            result = wait_for(job_ids, poll_seconds=poll_seconds, timeout=timeout)
            print(f"     -> 第 {wave_idx} 波结束: "
                  f"{ {jid: st for jid, st in result.states.items()} }")

    return submitted


def job_state(job_id):
    """返回作业状态（大写）；查不到返回 'UNKNOWN'。

    先问 squeue（精确到该 Job ID），不在队列里再用 sacct 复核是否已结束。
    """
    if job_id in (None, "", "UNKNOWN"):
        return UNKNOWN_STATE
    job_id = str(job_id)

    res = _run(_split_command(squeue_command()) + ["-h", "-j", job_id, "-o", "%T"])
    if res is not None and res.returncode == 0:
        text = (res.stdout or "").strip()
        if text:
            return text.splitlines()[0].strip().upper()

    res = _run(_split_command(sacct_command()) + ["-n", "-X", "-j", job_id, "-o", "State"])
    if res is not None and res.returncode == 0:
        text = (res.stdout or "").strip()
        if text:
            state = text.splitlines()[0].strip().upper()
            return state.split()[0].rstrip("+")
    return UNKNOWN_STATE


def job_is_active(job_id):
    return job_state(job_id) in ACTIVE_STATES


def job_is_finished(job_id):
    return job_state(job_id) in FINISHED_STATES


def job_report(job_id):
    """给出一行人类可读的作业结局（用于失败诊断）。"""
    if job_id in (None, "", "UNKNOWN"):
        return f"Job {job_id}: 无有效 Job ID"
    res = _run(_split_command(sacct_command()) + ["-n", "-X", "-j", str(job_id),
                                                  "-o", "JobID%18,State%12,ExitCode%10,Elapsed%12"])
    if res is None or not (res.stdout or "").strip():
        state = job_state(job_id)
        return f"Job {job_id}: {state}（sacct 无记录，可能是本地脚本或记录已过期）"
    return "Job " + (res.stdout or "").strip().splitlines()[0].strip()


def cancel(job_id):
    res = _run([SCANCEL_CMD, str(job_id)])
    return bool(res is not None and res.returncode == 0)


def wait_for(job_ids, *, poll_seconds=30, timeout=None, grace_cycles=2,
             on_tick=None, sleep=time.sleep):
    """等待一组作业离开队列。

    - 连续 grace_cycles 次都查不到状态（既不在队列也无 sacct 记录）才判定结束，
      避免"刚提交、Slurm 还没登记"被误判为已完成（旧实现立刻判死并 sys.exit(1)）。
    - timeout 为 None 表示不限时（排队拥堵是正常现象）；超时返回 timed_out=True。
    - on_tick(states, elapsed) 用于打印进度。
    """
    ids = [str(j) for j in job_ids if j]
    start = time.monotonic()
    unknown_streak = 0

    while True:
        states = {jid: job_state(jid) for jid in ids}
        elapsed = time.monotonic() - start
        if on_tick:
            on_tick(states, elapsed)

        active = [jid for jid, st in states.items() if st in ACTIVE_STATES]
        unknown = [jid for jid, st in states.items()
                   if st not in ACTIVE_STATES and st not in FINISHED_STATES]

        if not active:
            if not unknown:
                return WaitResult(states=states, timed_out=False, elapsed=elapsed)
            unknown_streak += 1
            if unknown_streak >= max(1, grace_cycles):
                return WaitResult(states=states, timed_out=False, elapsed=elapsed)
        else:
            unknown_streak = 0

        if timeout is not None and elapsed >= timeout:
            return WaitResult(states=states, timed_out=True, elapsed=elapsed)

        sleep(poll_seconds)

