"""🖥 Slurm 提交脚本的统一改写层 + 作业层原语（纯标准库）。

改写层（Phase 3）：此前同一件事在 5 处各写了一遍，行为还互不一致：
  - restart.py  : 漏 append，INPUT_FILE 整行被吃掉
  - esc.py      : 正则强制要求引号，`INPUT_FILE=aimd.inp` 静默不替换
  - neb.py / aimd_single.py / aimd_grad.py: 缺 -t 时插到第 1 行后面

作业层（Phase 4）：
  - submit()      : 提交（支持 --dependency / --array），sbatch 不存在时给明确提示而不是抛异常
  - query_job_state() : `squeue -h -j ID -o %T` 精确取值，不在队列时用 sacct 复核，
                    并**分开三种情形**：拿到有效状态 / 查询成功但查不到（已出队）/
                    查询本身失败（控制节点抖动）→ 返回 JobVerdict
  - job_state()   : 上面那层的字符串视图（查不到与查询失败都是 UNKNOWN，仅供展示/分类）
  - wait_for()    : 取代 neb 里那个"字符串包含即算在跑 + 立刻判死"的守护循环
                    （连续 grace 次**查询成功但查不到**才算结束，避免提交瞬间的竞态误判；
                    **查询失败 ≠ 作业结束**：不消耗宽限次数，只告警并继续等）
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


def job_is_active(job_id):
    return job_state(job_id) in ACTIVE_STATES


def job_is_finished(job_id):
    return job_state(job_id) in FINISHED_STATES


# =========================================================================
# 🔎 队列存活判定：**必须区分"查不到"与"查不动"**
# =========================================================================
#: 查询成功、且队列/账本里都没有该作业（= 作业已离开队列）
JOB_ABSENT = "absent"
#: 查询成功、拿到一个有效状态（可能与结果无关，交调用方按 ACTIVE/FINISHED 分类）
JOB_STATE = "state"
#: 查询**本身失败**：命令缺失 / 非 0 退出 / 输出无法解析（控制节点抖动）
JOB_QUERY_FAILED = "error"

#: 真实 slurm 用这句话表示作业号无效（此时 squeue 仍是 0 退出，只是 stdout 是错误文本）
INVALID_JOB_ID_RE = re.compile(r"invalid\s+job\s+id", re.IGNORECASE)

#: 解析出一行状态时的清洗：去空白、大写、行尾 `+` 表示被截断的 `CANCELLED+`
_STATE_TOKEN_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)")


@dataclass
class JobVerdict:
    """一次存活判定的完整结论（"查不到"与"查不动"分开表达）。

    - `kind == JOB_STATE` ：`state` 是有效状态，按 `ACTIVE_STATES` / `FINISHED_STATES` 分类；
    - `kind == JOB_ABSENT`：查询**成功**但队列与账本里都没有该作业 → 作业已离开队列；
    - `kind == JOB_QUERY_FAILED`：查询本身失败 → **不知道**作业死活，保守当作"还在跑"。
    """

    job_id: str
    state: str
    kind: str
    detail: str = ""

    @property
    def running(self) -> bool:
        """保守判据：只有"确证不在"才返回 False；查询失败一律算"还在跑"。"""
        if self.kind == JOB_STATE:
            return self.state in ACTIVE_STATES
        if self.kind == JOB_ABSENT:
            return False
        return True

    @property
    def finished(self) -> bool:
        """保守判据：只有"拿到明确的结束状态"才算结束；其余（含查询失败）都不算。"""
        return self.kind == JOB_STATE and self.state in FINISHED_STATES


def _clean_state(text):
    """从一行输出里解析状态；解析不出返回 None（= 输出不可用，算查询失败）。"""
    first = (text or "").strip().splitlines()
    if not first:
        return None
    token = _STATE_TOKEN_RE.match(first[0])
    return token.group(1).upper() if token else None


def _probe_squeue(job_id):
    return _run(_split_command(squeue_command()) + ["-h", "-j", str(job_id), "-o", "%T"])


def _probe_sacct(job_id):
    return _run(_split_command(sacct_command()) + ["-n", "-X", "-j", str(job_id), "-o", "State"])


def _probe_text(result):
    """一次探测的可见文本（stdout 首行优先，其次 stderr），用于错误识别与告警。"""
    if result is None:
        return ""
    for stream in (result.stdout, result.stderr):
        text = (stream or "").strip()
        if text:
            return text.splitlines()[0].strip()
    return ""


def _probe_failed(result):
    """这次探测是不是"查询本身失败"（没跑起来 / 非 0 退出）。"""
    return result is None or result.returncode != 0


def _verdict_from_probe(job_id, result, state, detail):
    """把"实际探测到的原始输出" + "字符串状态" 合成为一次 `JobVerdict`。

    这是三态判定的**唯一决策点**（`query_job_state()` 是唯一调用方），顺序刻意如下：

    1. `Invalid job id`（原始输出或字符串状态里）→ `JOB_ABSENT`（作业号已无效）；
    2. 拿到**已知**状态（ACTIVE_STATES / FINISHED_STATES 里认得的状态）→ `JOB_STATE`；
    3. 字符串状态非空但**不认识**（例如打了桩的 `job_state`）→ `JOB_STATE`，
       交给 ACTIVE/FINISHED 分类，**绝不**退化成"查询失败"（否则守护循环会永远等下去）；
    4. 状态是 UNKNOWN 且探测**成功** → `JOB_ABSENT`（队列与账本都没有该作业）；
    5. 其余（探测失败 = 命令缺失 / 非 0 退出 / 输出无法解析）→ `JOB_QUERY_FAILED`，
       由 `ui.job_is_running()` 保守当"还在跑"。
    """
    text = _probe_text(result)
    if INVALID_JOB_ID_RE.search(text) or INVALID_JOB_ID_RE.search(state or ""):
        return JobVerdict(str(job_id), UNKNOWN_STATE, JOB_ABSENT, detail or "输出含 Invalid job id")
    if state and state != UNKNOWN_STATE:
        return JobVerdict(str(job_id), state, JOB_STATE)
    if not _probe_failed(result):
        return JobVerdict(str(job_id), UNKNOWN_STATE, JOB_ABSENT, detail or "队列与账本均无该作业")
    if text and _clean_state(text) is None:
        return JobVerdict(str(job_id), UNKNOWN_STATE, JOB_QUERY_FAILED,
                          f"输出无法解析: {text!r}")
    return JobVerdict(str(job_id), UNKNOWN_STATE, JOB_QUERY_FAILED,
                      detail or f"查询失败: {text or '命令不存在或无法执行'}")


def _probe_queries(job_id):
    """一次探测（`squeue` 精确到该 Job ID，未命中再 `sacct` 复核），返回 `(state, result)`。

    `state` 是与改动前**逐字一致**的状态字符串视图：squeue 命中就用它的首行原文，
    否则用 sacct 的首行并按旧规则掐掉 `+` 后缀，两者都没给出可用输出才是 `UNKNOWN`；
    `result` 是产出该状态（或最后一次）的探测结果。`job_state()` 用它产出字符串视图。
    """
    squeue_result = _probe_squeue(job_id)
    if squeue_result is not None and squeue_result.returncode == 0:
        text = (squeue_result.stdout or "").strip()
        if text:
            return text.splitlines()[0].strip().upper(), squeue_result

    sacct_result = _probe_sacct(job_id)
    if sacct_result is not None and sacct_result.returncode == 0:
        text = (sacct_result.stdout or "").strip()
        if text:
            state = text.splitlines()[0].strip().upper()
            return state.split()[0].rstrip("+"), sacct_result

    fallback = sacct_result if sacct_result is not None else squeue_result
    return UNKNOWN_STATE, fallback


def query_job_state(job_id):
    """查一次作业状态，返回 `JobVerdict`（**唯一**的查询实现，不做重试、不打印）。

    与 `job_check()` 是同一个判定，保留这个名字是给"只想知道三态、不该我重试"的调用方
    一个明确的出口；需要"重试后保守返回布尔值"就用 `ui.job_is_running()`。

    三条出路：

    1. 拿到可用状态 → `JOB_STATE`；
    2. 两个查询**都成功**且**都没有记录**（或输出含 `Invalid job id`）→ `JOB_ABSENT`；
    3. 查询本身失败（命令缺失 / 非 0 退出 / 输出无法解析）→ `JOB_QUERY_FAILED`
       （**不能**据此断定作业已结束）。
    """
    if job_id in (None, "", "?", "UNKNOWN"):
        return JobVerdict(str(job_id), UNKNOWN_STATE, JOB_ABSENT, "无有效 Job ID")
    job_id = str(job_id)

    # 状态字符串只取一次（走公开的 job_state()，因此它仍是唯一分类点）；
    # 只有它是 UNKNOWN 时才需要再看原始输出，区分"查不到"与"查不动"。
    state = job_state(job_id)
    if state != UNKNOWN_STATE:
        # 无效作业号时 squeue 会把报错原文当"状态"吐出来（退出码仍是 0），
        # 这一行必须单独识别，否则它会被当成一个有效状态。
        if INVALID_JOB_ID_RE.search(state):
            return JobVerdict(job_id, UNKNOWN_STATE, JOB_ABSENT, "squeue: Invalid job id")
        return JobVerdict(job_id, state, JOB_STATE)

    result, detail = _probe_for_absence(job_id)
    return _verdict_from_probe(job_id, result, UNKNOWN_STATE, detail)


def _probe_for_absence(job_id):
    """状态为 UNKNOWN 时再探一次原始输出，返回 `(result, 组合 detail)`。

    两条都失败时把两侧原因都写进 detail（日志里才能看清是"没装命令"还是"控制节点抖动"）。
    """
    squeue_result = _probe_squeue(job_id)
    if not _probe_failed(squeue_result):
        return squeue_result, ""
    sacct_result = _probe_sacct(job_id)
    if not _probe_failed(sacct_result):
        return sacct_result, ""
    return (sacct_result if sacct_result is not None else squeue_result,
            f"squeue: {_probe_text(squeue_result) or '命令不存在或无法执行'}；"
            f"sacct: {_probe_text(sacct_result) or '命令不存在或无法执行'}")


def job_check(job_id):
    """单次存活判定（**查询失败保守当作在跑**）——`wait_for` 与 `ui.job_is_running` 共用。

    与 `query_job_state()` 判定完全一致，名字表达的是"守护循环里的一拍"。

    注意它**不做重试**：重试策略归 `ui.job_is_running`；守护循环的重试策略归
    `wait_for` 的 `timeout` / `query_failure_limit`。两条策略互不叠加，
    否则一个抖动会变成 N×M 次子进程调用。
    """
    return query_job_state(job_id)


def job_state(job_id):
    """返回作业状态字符串（大写）；查不到 / 查询失败都返回 'UNKNOWN'。

    先问 squeue（精确到该 Job ID），不在队列里再用 sacct 复核。

    .. note::
       "查不到" 与 "查询失败" 在**字符串层面**都是 UNKNOWN（这个返回值是既有契约，
       调用方只做展示/分类）。要区分三态请用 `query_job_state()` / `job_check()`
       或 `ui.job_is_running()`——把两者混为一谈正是"控制节点抖动被误判成作业已完成"的根因。
    """
    if job_id in (None, "", "UNKNOWN"):
        return UNKNOWN_STATE
    return _probe_queries(str(job_id))[0]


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
             query_failure_limit=10, on_tick=None, sleep=time.sleep):
    """等待一组作业离开队列。

    - **查询失败 ≠ 作业结束**（本次语义变更）：查询本身失败（命令缺失 / 非 0 退出 /
      输出无法解析 = 控制节点抖动）时**不消耗宽限次数**，只告警并继续等，
      绝不因为"查不动"就认为作业跑完了（旧行为会误判，已验证的隐患）。
    - 但"继续等"必须有界：连续 `query_failure_limit` 轮查询都失败时返回
      `timed_out=True`（**"查不动"不能永远挂着**，也不能被读成"已完成"）。
      守护进程因此始终会在有限的轮数内退出，不会变成僵尸。
    - 连续 grace_cycles 次**查询成功但查不到**（队列无记录、sacct 也无记录）才判定结束，
      避免"刚提交、Slurm 还没登记"被误判为已完成（旧实现立刻判死并 sys.exit(1)）。
    - timeout 为 None 表示不限时（排队拥堵是正常现象）；超时返回 timed_out=True。
    - on_tick(states, elapsed) 用于打印进度。
    """
    ids = [str(j) for j in job_ids if j]
    start = time.monotonic()
    unknown_streak = 0
    failure_streak = 0
    warned = False

    while True:
        verdicts = {jid: job_check(jid) for jid in ids}
        states = {jid: verdict.state for jid, verdict in verdicts.items()}
        elapsed = time.monotonic() - start
        if on_tick:
            on_tick(states, elapsed)

        # 查询失败：保守当作"还在跑"，宽限次数一动不动，也不参与结束判定。
        failed = {jid for jid, verdict in verdicts.items() if verdict.kind == JOB_QUERY_FAILED}
        if failed:
            failure_streak += 1
            if not warned:
                first = sorted(failed)[0]
                print(f"  ⚠️  [守护] 队列查询失败（{verdicts[first].detail}），"
                      f"保守判定 Job {first} 仍在运行，继续等待")
                warned = True
        else:
            failure_streak = 0
            warned = False

        active = [jid for jid, verdict in verdicts.items() if verdict.running]
        unknown = [jid for jid, verdict in verdicts.items()
                   if not verdict.running and not verdict.finished]

        if not active:
            if not unknown:
                return WaitResult(states=states, timed_out=False, elapsed=elapsed)
            unknown_streak += 1
            if unknown_streak >= max(1, grace_cycles):
                return WaitResult(states=states, timed_out=False, elapsed=elapsed)
        else:
            unknown_streak = 0

        # 顺序刻意如此：**查询失败**先于 timeout 收尾，失败预算才有确定性的轮数
        # （否则一个很大的 poll_seconds 会让 timeout 先触发，失败预算形同虚设）。
        if query_failure_limit and failure_streak >= max(1, query_failure_limit):
            print(f"  ⚠️  [守护] 队列查询连续 {failure_streak} 轮失败，"
                  f"停止等待（**不能据此认为作业已完成**，请人工确认队列状态）")
            return WaitResult(states=states, timed_out=True, elapsed=elapsed)
        if timeout is not None and elapsed >= timeout:
            return WaitResult(states=states, timed_out=True, elapsed=elapsed)

        sleep(poll_seconds)

