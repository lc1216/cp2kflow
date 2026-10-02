"""🖥 交互层：提问、面板与**任务提交**的单一入口。

为什么单独一层
--------------
此前每个工作流各写各的 `input(...)`、各自拼 `sbatch` 命令、各自判断 dry-run，
导致提问风格/默认值处理/提交提示四处不一致，新工作流又要抄一遍。集中到这里后：

- **提问**：`ask / ask_int / ask_float / ask_choice / ask_yes_no`
  统一"回车取默认值"、非法输入重问、并回显最终取值；
- **提交**：`submit_task()` 是唯一的提交出口，统一处理 dry-run、
  交互确认（非 tty 一律不提交，避免 CI/脚本里卡住）、Job ID 解析与提示；
- **非交互兼容**：spec 模式只是替换了 `builtins.input`，这里无需特殊分支。

约定：本模块只依赖标准库与 `core.slurm`，因此 `help` / `restart` 这类
不需要 ASE 的命令也能安全导入它。
"""

import os
import sys

from core import slurm


def interactive():
    """是否处于可交互终端（CI / 管道里为 False，用于避免卡在提问上）。"""
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, ValueError):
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

    - `dry_run=True` → 永不提交；
    - `submit=True/False` → 调用方已明确；
    - `submit=None` → 交互确认；**非 tty 环境一律不提交**（宁可让用户手动 sbatch，
      也不要在 CI/管道里挂住或误提交）。
    """
    script_path = os.path.join(directory, script or slurm.DEFAULT_SCRIPT)
    if dry_run:
        return False, script_path, "dry-run：只生成不提交"
    if submit is True:
        return True, script_path, "调用方指定提交"
    if submit is False:
        return False, script_path, "调用方指定不提交"
    if not interactive():
        return False, script_path, "非交互环境：默认不提交"
    if ask_yes_no(f"  -> 现在就提交 {os.path.basename(script_path)} 吗?", default=False):
        return True, script_path, "用户确认提交"
    return False, script_path, "用户选择暂不提交"


def submit_task(directory=".", dry_run=False, submit=None, script=None, job_name=None):
    """统一提交出口：返回 Job ID（未提交返回 None）。

    所有会提交作业的地方都应走这里，保证 dry-run/确认/提示行为一致。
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
