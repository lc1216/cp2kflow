"""🖥 交互层：提问、面板与**任务提交**的单一入口。

为什么单独一层
--------------
此前每个工作流各写各的 `input(...)`、各自拼 `sbatch` 命令、各自判断 dry-run，
导致提问风格/默认值处理/提交提示四处不一致，新工作流又要抄一遍。集中到这里后：

- **提问**：`ask / ask_int / ask_float / ask_choice / ask_yes_no`
  统一"回车取默认值"、非法输入重问、并回显最终取值；
- **提交**：`submit_task()` 是唯一的提交出口，统一处理
  **默认提交**（`--no-submit` / `dry_run=True` 时不提交并回显手动 `sbatch` 命令）、
  Job ID 解析与提示；不再有任何交互确认或非 tty 特判，脚本/CI 行为与手工敲完全相同。
- **作业层**（本模块自持，原 `core/slurm.py` 的调度半边）：`submit()` / `submit_many()` /
  `build_submit_args()` / `available()` / `job_state()` / `query_job_state()` / `job_check()` /
  `job_report()` / `job_is_active()` / `job_is_finished()` / `wait_for()` / `JobVerdict` /
  `WaitResult`，以及可注入的队列命令访问器。**本模块是唯一允许执行 sbatch/squeue/sacct
  的地方**——`core/` 里不许出现它们（契约由 `tests/test_layering.py` 常驻守着）。
  脚本生成/改写（唯一写作业脚本的地方）在 `slurmgen.py`；本模块只从它取默认脚本名。

约定：本模块只依赖标准库与 `slurmgen`（后者只依赖 `core.config`），因此 `help` / `restart`
这类不需要 ASE 的命令也能安全导入它。

后台守护（daemonize）
---------------------
"提交完就该返回"的等待型流程（NEB 端点 → 插值 → 路径作业、AIMD 波次）把
"等待 + 后处理"写成**一个回调**，交给 `daemonize()`：

- POSIX：经典 double-fork + `setsid()`，stdin/stdout/stderr 全部重定向到日志文件，
  回调整个跑在孙进程里，**调用方立刻返回**（返回守护进程 PID）；
- 没有 `os.fork` 的平台（Windows 开发机）：**降级为前台阻塞调用**，并打印一行说明。
  这是刻意的——本机没有集群，前台跑才能保住既有回归与交互行为，绝不假装已分离；
- `--no-submit`（= 全局提交开关关闭）：**连守护都不起**，只写一行日志并**在当轮前台同步执行**，
  这样演练模式照样能把整条编排跑完并留下完整目录（skill Common Mistake 2）。

三种语义（POSIX 分离 / Windows 前台降级 / 演练同步）**都调用同一个回调**，
因此"等待 + 后处理"只有一份实现，不存在两条会漂移的代码路径。
"""

import inspect
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import slurmgen

#: fork 原语（可注入：测试用假函数即可断言精确调用序列，不用真的 fork）
_fork = getattr(os, "fork", None)
_setsid = getattr(os, "setsid", None)
_exit = os._exit

#: 无 fork 平台上前台执行时的轮询间隔（秒），仅用于"进程活着"的心跳
_FOREGROUND_HEARTBEAT_SECONDS = 60.0

#: 全局提交开关：默认提交；`--no-submit` 时由 CLI 在启动处关掉（见 set_submit_enabled）。
#: 与每个调用点的 `dry_run=` / `submit=` 是**互补**的两道闸门，两者都必须成立。
_submit_enabled = True


def set_submit_enabled(enabled):
    """设置全局提交开关；关闭时打印 DRY-RUN 横幅（与 skill 的契约一致）。

    CLI 只需在启动时调用一次：只要原始参数里出现 `--no-submit` 就置 False，
    于是所有工作流（含 `daemonize`）自动继承演练能力，不必逐个改签名。
    """
    global _submit_enabled
    _submit_enabled = bool(enabled)
    if not _submit_enabled:
        print("\n" + "=" * 60)
        print(" 🧪 DRY-RUN 演练模式已启用（--no-submit）：不提交、不起守护进程")
        print("=" * 60)


def submission_enabled():
    """当前全局提交开关（默认 True）。"""
    return _submit_enabled


# --------------------------------------------------------------------------
# 后台守护
# --------------------------------------------------------------------------
#: 回调形参里被视为"工作目录"的名字（默认守护日志文件由它派生）
_DIRECTORY_PARAM_NAMES = ("work_dir", "target_dir", "base_dir", "directory", "workdir")


def _callback_accepts_log_file_path(callback):
    """回调是否接受 `log_file_path=`：用 `inspect.signature(...).bind_partial` 真实试绑一次。

    用 `bind_partial` 而不是 `bind`：回调还有别的必填参数（如 `work_dir` / `log`），
    这里只关心 `log_file_path` 这一项能不能按关键字传进去。注意签名里带 `**kwargs` 时
    实参会落在那个 VARIADIC_KEYWORD 形参下（`bound.arguments['kwargs']`），两种形态都要认。

    返回值 `(ok, error)`；`error` 是给人看的说明（ok=True 时为 None）。
    """
    try:
        signature = inspect.signature(callback)
    except (TypeError, ValueError) as exc:      # 有些内建/可调用对象没有签名
        return False, f"无法读取回调签名（{exc}）"
    try:
        bound = signature.bind_partial(log_file_path="/tmp/x.daemon.log")
    except TypeError as exc:
        return False, str(exc)

    if "log_file_path" in bound.arguments:
        return True, None
    for parameter in signature.parameters.values():
        if parameter.kind is inspect.Parameter.VAR_KEYWORD and parameter.name in bound.arguments:
            return True, None
    return False, "签名里没有 log_file_path（也没有 **kwargs 能接住它）"


def _first_dir_argument(callback, args, kwargs):
    """从回调的实参里找出"工作目录"（默认日志文件由它派生）。

    规则：按回调签名的形参顺序找第一个落在 `_DIRECTORY_PARAM_NAMES` 里的参数，
    位置参数与关键字参数都能命中；找不到时用当前工作目录。
    """
    try:
        parameters = list(inspect.signature(callback).parameters)
    except (TypeError, ValueError):
        parameters = []

    for name in parameters:
        if name not in _DIRECTORY_PARAM_NAMES:
            continue
        try:
            index = parameters.index(name)
        except ValueError:
            continue
        if index < len(args) and isinstance(args[index], (str, os.PathLike)):
            return os.fspath(args[index])
        if name in kwargs and isinstance(kwargs[name], (str, os.PathLike)):
            return os.fspath(kwargs[name])

    for name in _DIRECTORY_PARAM_NAMES:
        if name in kwargs and isinstance(kwargs[name], (str, os.PathLike)):
            return os.fspath(kwargs[name])
    return "."


def default_daemon_log(directory, callback=None):
    """默认守护日志路径：`<directory>/<directory 名>.<回调名>.daemon.log`。

    规则（缺 `log_file=` 时生效）：
    - 目录取回调实参里第一个"目录名参数"（`work_dir` / `target_dir` / `base_dir` /
      `directory` / `workdir`），找不到就用当前工作目录 `.`；
    - 文件名 = `<目录最后一段>.<回调函数名>.daemon.log`，目录最后一段取不到（`.` / `..` /
      盘符根）时退化成 `workflow`；回调名缺失时退化成 `callback`。
    带双 callback 名是为了区分同一目录下的多个守护（如 `…_endpoints` 与 `…_path`）。
    """
    directory = os.path.abspath(os.fspath(directory) or ".")
    leaf = os.path.basename(os.path.normpath(directory))
    if not leaf or leaf in (".", "..") or leaf.endswith(":"):
        leaf = "workflow"
    name = getattr(callback, "__name__", None) or "callback"
    return os.path.join(directory, f"{leaf}.{name}.daemon.log")


def _make_logger(path, *, to_stdout=False):
    """返回一个 `log(msg)` 可调用对象：默认写日志文件，`to_stdout=True` 时同时回显。"""
    handle = open(path, "a", encoding="utf-8", buffering=1)

    def log(message=""):
        text = str(message)
        handle.write(text if text.endswith("\n") else text + "\n")
        if to_stdout:
            print(text, flush=True)

    log.handle = handle
    log.close = handle.close
    return log


def _invoke(callback, args, kwargs, log_file_path, log):
    """调用回调，注入 `log_file_path=`（必需）与 `log=`（仅当签名声明了才注入）。

    两种注入都走关键字，因此回调可以把它俩放在参数表任意位置（含 keyword-only）。
    """
    call_kwargs = dict(kwargs)
    call_kwargs["log_file_path"] = log_file_path
    try:
        if "log" in inspect.signature(callback).parameters:
            call_kwargs["log"] = log
    except (TypeError, ValueError):
        pass
    return callback(*args, **call_kwargs)


def _run_callback_in_process(callback, args, kwargs, log_file_path, log):
    """在当前进程里同步跑回调（前台降级 / 无 fork 平台 / 演练模式共用这一条）。"""
    try:
        return _invoke(callback, args, kwargs, log_file_path, log)
    except SystemExit:
        # 工作流用 sys.exit(1) 报致命错误：这里是"唯一入口"，留一行日志后继续向上抛，
        # 让调用方（或前台进程）按原语义结束，不吞掉退出码。
        try:
            log("[守护] 工作流以 SystemExit 结束")
        except Exception:
            pass
        raise
    except Exception as exc:                     # noqa: BLE001 —— 守护进程绝不能带崩调用方
        log(f"[守护] 工作流异常终止: {type(exc).__name__}: {exc}")
        return None
    finally:
        try:
            log.close()
        except Exception:
            pass


def daemonize(callback, *args, log_file=None, **kwargs):
    """把 `callback(*args, log_file_path=<abs>, log=<logger>, **kwargs)` 放到后台跑。

    契约（skill 调度层）：
    - **POSIX**：double-fork + `setsid()`，stdin/stdout/stderr 重定向到 `log_file`，
      回调在孙进程里执行，调用方**立刻返回**（返回守护进程 PID）；
    - **无 `os.fork` 的平台**：降级为**前台阻塞调用**，打印一行说明（本机=Windows 开发机）；
    - `log_file=None`：按 `default_daemon_log()` 的规则从回调的目录实参派生；
    - 回调必须能接受 `log_file_path=`，否则抛清晰的 `TypeError`（在 fork 之前校验）；
    - **提交开关关闭时（`--no-submit`）：不 fork、不守护**，只写一行日志并当轮同步执行，
      保证演练模式一条命令跑完并留下完整目录（skill Common Mistake 2）。

    fork 原语是本模块的 `_fork` / `_setsid` / `_exit`，测试可注入假函数来断言精确调用序列。
    """
    ok, error = _callback_accepts_log_file_path(callback)
    if not ok:
        raise TypeError(
            "daemonize() 的回调必须能接受 log_file_path= 关键字参数"
            f"（{getattr(callback, '__name__', callback)!r} 不满足：{error}）"
        )

    directory = _first_dir_argument(callback, args, kwargs)
    if log_file is None:
        log_file = default_daemon_log(directory, callback)
    log_file_path = os.path.abspath(os.fspath(log_file))
    log_dir = os.path.dirname(log_file_path)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)

    if not _submit_enabled:
        log = _make_logger(log_file_path, to_stdout=True)
        log(f"[守护] 提交开关已关闭（--no-submit）→ 不注入后台守护，本轮回调同步执行: {log_file_path}")
        return _run_callback_in_process(callback, args, kwargs, log_file_path, log)

    if _fork is None:
        # 没有 os.fork（Windows）：**不假装已分离**，如实降级为前台阻塞调用。
        print(f"[守护] 当前平台没有 os.fork，无法真正后台分离 → 改为前台阻塞执行"
              f"（日志: {log_file_path}）")
        log = _make_logger(log_file_path, to_stdout=True)
        log(f"[守护] 前台阻塞执行（平台无法分离进程）: {log_file_path}")
        return _run_callback_in_process(callback, args, kwargs, log_file_path, log)

    # ---------- POSIX：double-fork ----------
    read_fd, write_fd = os.pipe()
    pid = _fork()
    if pid:
        # 父进程（调用方）：从管道读孙进程 PID 后立刻返回，不等待、不 join。
        os.close(write_fd)
        try:
            with os.fdopen(read_fd, "rb") as handle:
                raw = handle.read().strip()
        except OSError:
            raw = b""
        print(f"[守护] 已后台分离（PID {raw.decode(errors='replace')}），"
              f"日志: {log_file_path}")
        return pid

    # 子进程：脱离控制终端后立刻再 fork，让孙进程被 init 收养（真正的孤儿守护）。
    try:
        os.close(read_fd)
        _setsid()
        if _fork():
            _exit(0)
    except Exception:                            # 任何一步失败都不能把调用方留在半途
        _exit(1)

    # ---------- 孙进程 ----------
    logger = _make_logger(log_file_path)
    try:
        try:
            sys.stdin.flush()
        except Exception:
            pass
        devnull = os.open(os.devnull, os.O_RDONLY)
        os.dup2(devnull, 0)
        os.close(devnull)
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.flush()
            except Exception:
                pass
        log_fd = os.open(log_file_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
        os.dup2(log_fd, 1)
        os.dup2(log_fd, 2)
        os.close(log_fd)
        try:
            os.write(write_fd, str(os.getpid()).encode())
        except OSError:
            pass
        os.close(write_fd)
        logger(f"[守护] 后台守护已启动（PID {os.getpid()}）")
        _invoke(callback, args, kwargs, log_file_path, logger)
        logger(f"[守护] 后处理完成，守护退出（PID {os.getpid()}）")
        code = 0
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    except Exception as exc:                     # noqa: BLE001
        # 守护进程没有终端可看：把 traceback 一并写进日志，否则现场无从排查。
        logger(f"[守护] 工作流异常终止: {type(exc).__name__}: {exc}")
        logger(traceback.format_exc())
        code = 1
    finally:
        try:
            logger.close()
        except Exception:
            pass
    _exit(code)


# =========================================================================
# 🖥 作业层（调度层）：**唯一允许碰 sbatch/squeue/sacct 的地方**
# =========================================================================
# 原先这些原语在 `core/slurm.py` 里，与"脚本生成/改写"混在一个模块；
# 拆分后调度归本模块、脚本归 `slurmgen.py`，`core/` 里只剩纯解析/改写/配置。
#
#   - submit()      : 提交（支持 --dependency / --array），sbatch 不存在时给明确提示而不是抛异常
#   - query_job_state() : `squeue -h -j ID -o %T` 精确取值，不在队列时用 sacct 复核，
#                     并**分开三种情形**：拿到有效状态 / 查询成功但查不到（已出队）/
#                     查询本身失败（控制节点抖动）→ 返回 JobVerdict
#   - job_state()   : 上面那层的字符串视图（查不到与查询失败都是 UNKNOWN，仅供展示/分类）
#   - wait_for()    : 取代 neb 里那个"字符串包含即算在跑 + 立刻判死"的守护循环
#                     （连续 grace 次**查询成功但查不到**才算结束，避免提交瞬间的竞态误判；
#                     **查询失败 ≠ 作业结束**：不消耗宽限次数，只告警并继续等）
#   - submit_many() : 目录批量提交，可选 --max-parallel 分波，避免一次灌爆队列
#   - 队列命令可注入: sbatch/squeue/sacct 在**调用时**读 FLOW_SBATCH_CMD / FLOW_SQUEUE_CMD /
#                     FLOW_SACCT_CMD（默认仍是同名二进制），离线回归可以把它们指向 stub，
#                     从而走**真实提交路径**（断言 cwd / Job ID / 退出码 / 状态判定），
#                     而不是把 ui.submit 整个 mock 掉
SBATCH_CMD = "sbatch"
SQUEUE_CMD = "squeue"
SACCT_CMD = "sacct"
SCANCEL_CMD = "scancel"

#: 队列命令注入钩子（仅供离线回归/离线样例使用，**不是**用户可见开关，也不进 CLI 帮助）：
#: 每次调用时才读环境变量，未设置或空串则回落到上面的同名默认值。
#: 把命令指向一个 stub，测试就能走**真实提交路径**并断言 cwd / Job ID / 退出码，
#: 而不是把 `ui.submit` 整个 mock 掉（那样 `cwd=work_dir` 这类契约根本没被覆盖）。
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


def build_submit_args(script_name=slurmgen.DEFAULT_SCRIPT, dependency=None, array=None):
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


def submit(work_dir=".", script_name=slurmgen.DEFAULT_SCRIPT, *, dependency=None, array=None,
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


def submit_many(work_dirs, script_name=slurmgen.DEFAULT_SCRIPT, *, max_parallel=0,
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


#: 合并说明：`job_is_finished` 这个名字在合并前**两边都有**——脚本/调度原语那份是
#: "单次字符串视图"（`job_state(job_id) in FINISHED_STATES`），`ui` 那份是"重试后保守"
#: 的版本。合进同一个模块后只能留一个定义（否则后来者会**静默覆盖**前者），
#: 因此保留 `ui` 既有的公开签名与语义（`tests/test_ui.py` 钉着它，见下方
#: `job_is_finished(job_id, retries, interval, sleep)`）。
#: 两者对同一作业号的返回值在所有分支上一致（RUNNING/PENDING → False，
#: COMPLETED/FAILED/TIMEOUT… → True，查不到 → False），差别只在"查询失败时是否按
#: `retries` 重试并告警"。需要"不重试的单次判定"请直接用 `job_check()` / `query_job_state()`。
def job_is_active(job_id):
    """单次字符串视图：状态落在 ACTIVE_STATES 里才算"在跑"（不重试、不告警）。"""
    return job_state(job_id) in ACTIVE_STATES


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


# --------------------------------------------------------------------------
# 队列存活判定：重试策略（原语见上面的作业层）
# --------------------------------------------------------------------------
def job_is_running(job_id, retries=5, interval=5.0, sleep=time.sleep):
    """队列存活判定（skill 三态语义）：返回 True 表示"还在跑，必须继续等"。

    决策表：

    ==========================================  =======
    情形                                         返回值
    ==========================================  =======
    `job_id` 为空 / `None` / `"?"`               False
    输出含 `Invalid job id`                       False（作业已出队）
    查询成功且队列/账本里都没有该作业             False（作业已离开队列）
    **查询本身失败**（命令缺失 / 非 0 退出 /
    输出无法解析 = 控制节点抖动）                 重试 `retries` 次后**保守 True** + 告警
    ==========================================  =======

    第三与第四种情形必须分开：混为一谈会把控制节点抖动误判成"作业跑完了"，
    进而让 `wait_for` 提前返回、后处理读到半成品（本仓库已验证过的隐患）。
    """
    if job_id in (None, "", "?"):
        return False
    job_id = str(job_id)

    attempts = max(1, int(retries) + 1)
    last = None
    for attempt in range(1, attempts + 1):
        last = job_check(job_id)
        if last.kind != "error":
            return last.running
        if attempt < attempts:
            sleep(interval)

    print(f"  ⚠️  [守护] 队列查询连续 {attempts} 次失败（{last.detail}），"
          f"保守判定 Job {job_id} **仍在运行**；不会据此结束等待。")
    return True


def job_is_finished(job_id, retries=5, interval=5.0, sleep=time.sleep):
    """作业是否**已确定**结束（含失败）；查询失败时保守返回 False（= 当作还在跑）。

    与 `job_is_running` 共用同一个三态判定，因此"控制节点抖动"不会被读成"跑完了"。
    这是本模块**唯一**的 `job_is_finished`（合并说明见上面的 `job_is_active`）：
    单次调用（`retries=0`）的返回值与原作业层那份单次字符串视图逐条一致。
    """
    if job_id in (None, "", "?"):
        return True
    job_id = str(job_id)

    attempts = max(1, int(retries) + 1)
    last = None
    for attempt in range(1, attempts + 1):
        last = job_check(job_id)
        if last.kind != "error":
            return last.finished
        if attempt < attempts:
            sleep(interval)

    print(f"  ⚠️  [守护] 队列查询连续 {attempts} 次失败（{last.detail}），"
          f"保守判定 Job {job_id} **仍在运行**（不视为已结束）。")
    return False


def banner(title, width=68):
    print("\n" + "=" * width)
    print(f" {title}")
    print("=" * width)


def _read(prompt):
    """读一行；stdin 提前关闭（管道/CI）时按"回车"处理，绝不中断整个工作流。"""
    try:
        return input(prompt)
    except EOFError:
        print()
        return ""


def ask(prompt, default=None, echo=True):
    """通用提问：回车取默认值。default 为 None 时回车返回空串。"""
    suffix = f" [默认 {default}]" if default not in (None, "") else ""
    value = _read(f"{prompt}{suffix}: ").strip()
    result = value or (default if default is not None else "")
    if echo and value:
        print(f"     -> {result}")
    return result


def ask_int(prompt, default, minimum=None, maximum=None):
    """整数提问：非法输入重新问，越界也会重新问。"""
    while True:
        raw = ask(prompt, default)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            print(f"     ⚠️  需要整数，收到 {raw!r}，请重新输入")
            continue
        if minimum is not None and value < minimum:
            print(f"     ⚠️  不能小于 {minimum}，请重新输入")
            continue
        if maximum is not None and value > maximum:
            print(f"     ⚠️  不能大于 {maximum}，请重新输入")
            continue
        return value


def ask_float(prompt, default, minimum=None, maximum=None):
    while True:
        raw = ask(prompt, default)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            print(f"     ⚠️  需要数字，收到 {raw!r}，请重新输入")
            continue
        if minimum is not None and value < minimum:
            print(f"     ⚠️  不能小于 {minimum}，请重新输入")
            continue
        if maximum is not None and value > maximum:
            print(f"     ⚠️  不能大于 {maximum}，请重新输入")
            continue
        return value


def ask_choice(prompt, options, default):
    """选项提问：options 为 {按键: 说明}，返回选中的**值**（按键本身或默认值）。

    例：ask_choice("自洽层级", {"1": "G0W0", "2": "evGW0"}, "2") -> "evGW0"
    """
    for key, text in options.items():
        print(f"     [{key}] {text}")
    while True:
        raw = ask(prompt, default)
        if raw in options:
            return options[raw]
        if raw == default or raw not in options and raw.isdigit() is False and raw == "":
            return default
        print(f"     ⚠️  没有这个选项: {raw!r}")


def ask_yes_no(prompt, default=False):
    hint = "y/N" if not default else "Y/n"
    raw = _read(f"{prompt} [{hint}]: ").strip().lower()
    if not raw:
        return default
    return raw in ("y", "yes", "是", "t", "true", "1")


def plan_submission(directory=".", dry_run=False, submit=None, script=None):
    """决定是否提交，返回 (should_submit, script_path, reason)。

    提交控制只有一个开关（`--no-submit`），决策表因此只有三行：

    - `dry_run=True`（= 命令行 `--no-submit`）→ 永不提交，只回显手动 `sbatch`；
    - `submit=False` → 调用方程序化地明确"不提交"（供工作流/测试按需短路）；
    - `submit=None` / `submit=True`（默认）→ **提交**：不问、不看 tty，
      交互与非交互（CI/管道）行为完全一致。
    """
    script_path = os.path.join(directory, script or slurmgen.DEFAULT_SCRIPT)
    if dry_run:
        return False, script_path, "只生成不提交（--no-submit）"
    if submit is False:
        return False, script_path, "调用方指定不提交"
    return True, script_path, "默认提交作业"


def _call_submit(work_dir, script_name):
    """按 `ui.submit` **当前**的值派发一次提交（返回 Job ID 或 None）。

    为什么需要这一层：`submit_task(directory, dry_run, submit=...)` 的形参 `submit`
    与作业层函数 `submit` **同名**，函数体里直接写 `submit(...)` 会调到那个形参
    （None/False），而不是函数——这正是"把两半合进同一模块"时最容易踩的名字撞车。
    这一层没有同名形参，因此：既读到模块级函数，又让
    `mock.patch.object(ui, "submit", ...)` 照旧生效（补丁不会变成静默无效的空操作）。
    """
    return submit(work_dir, script_name=script_name)


def submit_task(directory=".", dry_run=False, submit=None, script=None, job_name=None):
    """统一提交出口：返回 Job ID（未提交返回 None）。

    所有会提交作业的地方都应走这里，保证"默认提交 / --no-submit 不提交"行为一致。
    """
    should_submit, script_path, reason = plan_submission(directory, dry_run, submit, script)
    if not os.path.exists(script_path):
        print(f"  ⚠️  找不到提交脚本 {script_path}，已跳过提交（{reason}）")
        return None
    if not should_submit:
        print(f"  ➔ 未提交（{reason}）")
        print(f"     手动提交: cd {directory} && sbatch {os.path.basename(script_path)}")
        return None

    job_id = _call_submit(directory, os.path.basename(script_path))
    if job_id:
        print(f"  🚀 已提交 {os.path.basename(script_path)} → Job ID {job_id}（{reason}）")
    else:
        print(f"  ⚠️  {os.path.basename(script_path)} 提交未返回 Job ID，请用 squeue 确认")
    return job_id
