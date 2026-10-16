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

约定：本模块只依赖标准库与 `core.slurm`，因此 `help` / `restart` 这类
不需要 ASE 的命令也能安全导入它。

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
import sys
import time
import traceback

from core import slurm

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


# --------------------------------------------------------------------------
# 队列存活判定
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
        last = slurm.job_check(job_id)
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
    """
    if job_id in (None, "", "?"):
        return True
    job_id = str(job_id)

    attempts = max(1, int(retries) + 1)
    last = None
    for attempt in range(1, attempts + 1):
        last = slurm.job_check(job_id)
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
    script_path = os.path.join(directory, script or slurm.DEFAULT_SCRIPT)
    if dry_run:
        return False, script_path, "只生成不提交（--no-submit）"
    if submit is False:
        return False, script_path, "调用方指定不提交"
    return True, script_path, "默认提交作业"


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

    job_id = slurm.submit(directory, script_name=os.path.basename(script_path))
    if job_id:
        print(f"  🚀 已提交 {os.path.basename(script_path)} → Job ID {job_id}（{reason}）")
    else:
        print(f"  ⚠️  {os.path.basename(script_path)} 提交未返回 Job ID，请用 squeue 确认")
    return job_id
