#!/usr/bin/env python3
"""自动检测当前服务器并生成 cp2kflow 环境配置。

用法：
    python cp2kflow.py setup

产物：
    ~/.cp2kflow/env.sh
    ~/bin/Multiwfn（若找到 Multiwfn_noGUI）

只写用户目录，不修改仓库默认值，因此旧服务器、新服务器各自运行一次即可。
"""

import glob
import os
import re
import shlex
import shutil
import subprocess
import sys

from config import config_dir, env_file


HOME = os.path.expanduser("~")


def _run(cmd, **kwargs):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    except OSError:
        return None


def _version_key(path):
    m = re.search(r"cp2k[-_](\d{4})\.(\d+)", path, re.IGNORECASE)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _cp2k_candidates(gpu=False):
    pats = []
    env_bin = os.environ.get("CP2KFLOW_CP2K_BIN") or os.environ.get("CP2K_BIN")
    if gpu:
        pats.extend([
            os.path.join(HOME, "dft_software", "cp2k-*", "build-gpu", "bin", "cp2k.psmp"),
            os.path.join(HOME, "cp2k-*", "build-gpu", "bin", "cp2k.psmp"),
        ])
    pats.extend([
        os.path.join(HOME, "dft_software", "cp2k-*", "build", "bin", "cp2k.psmp"),
        os.path.join(HOME, "dft_software", "cp2k-*", "exe", "local", "cp2k.psmp"),
        os.path.join(HOME, "cp2k-*", "build", "bin", "cp2k.psmp"),
        os.path.join(HOME, "cp2k-*", "exe", "local", "cp2k.psmp"),
        os.path.join(HOME, "conda3", "cp2k-*", "exe", "local", "cp2k.psmp"),
        os.path.join(HOME, "anaconda3", "cp2k-*", "exe", "local", "cp2k.psmp"),
    ])
    found = []
    if env_bin and os.path.isfile(env_bin):
        found.append(env_bin)
    for pat in pats:
        found.extend(glob.glob(pat))
    for name in ("cp2k.psmp", "cp2k"):
        p = shutil.which(name)
        if p:
            found.append(p)
    # 去重并按版本从新到旧
    seen = set()
    uniq = []
    for p in found:
        rp = os.path.realpath(p)
        if rp not in seen and os.path.isfile(rp):
            seen.add(rp)
            uniq.append(rp)
    return sorted(uniq, key=_version_key, reverse=True)


def _data_dir(binary):
    root = os.path.dirname(os.path.dirname(os.path.dirname(binary)))
    for cand in (
        os.path.join(root, "data"),
        os.path.join(os.path.dirname(root), "data"),
        os.path.join(root, "..", "share", "cp2k", "data"),
    ):
        cand = os.path.abspath(cand)
        if os.path.isdir(cand) and os.path.exists(os.path.join(cand, "BASIS_MOLOPT")):
            return cand
    return ""


def _needs_setup(binary):
    res = _run(["ldd", binary])
    return bool(res and "not found" in res.stdout)


def _cuda_runtime_lib_dirs(binary=None):
    """找与 CP2K 链接的 nvrtc 匹配的 CUDA 库目录。

    优先用 ldd 解析 libnvrtc 的真实路径；找不到时再扫描本机安装，
    并只保留 libnvrtc-builtins 版本最高的一组目录，避免把 12.9/13.0
    等多个 CUDA 版本同时放进 LD_LIBRARY_PATH。
    """
    if binary:
        res = _run(["ldd", binary])
        dirs = set()
        for line in (res.stdout if res else "").splitlines():
            if "libnvrtc" not in line or "not found" in line or "=>" not in line:
                continue
            path = line.split("=>", 1)[1].strip().split(" (0x", 1)[0].strip()
            if path and os.path.isabs(path) and os.path.exists(path):
                d = os.path.dirname(path)
                if glob.glob(os.path.join(d, "libnvrtc-builtins.so*")):
                    dirs.add(d)
        if dirs:
            return sorted(dirs)

    cuda_home = os.environ.get("CUDA_HOME", "").strip()
    cuda_home_dirs = []
    if cuda_home:
        for d in (
            os.path.join(cuda_home, "targets", "x86_64-linux", "lib"),
            os.path.join(cuda_home, "lib64"),
        ):
            if os.path.isdir(d) and glob.glob(os.path.join(d, "libnvrtc-builtins.so*")):
                cuda_home_dirs.append(d)
    if cuda_home_dirs:
        return cuda_home_dirs

    pats = [
        "/opt/nvidia/hpc_sdk/*/*/cuda/*/targets/x86_64-linux/lib",
        "/opt/nvidia/hpc_sdk/*/*/cuda/*/lib64",
        "/usr/local/cuda*/targets/x86_64-linux/lib",
        "/usr/local/cuda*/lib64",
    ]
    candidates = []
    for pat in pats:
        for d in glob.glob(pat):
            builtins = glob.glob(os.path.join(d, "libnvrtc-builtins.so*"))
            if not builtins:
                continue
            versions = []
            for f in builtins:
                m = re.search(r"libnvrtc-builtins\.so\.(\d+)(?:\.(\d+))?", os.path.basename(f))
                if m:
                    versions.append((int(m.group(1)), int(m.group(2) or 0)))
            candidates.append((max(versions) if versions else (0, 0), d))
    if not candidates:
        return []
    best = max(v for v, _ in candidates)
    return sorted({d for v, d in candidates if v == best})


def _mpirun():
    for name in ("mpirun",):
        p = shutil.which(name)
        if p:
            return p
    for cand in (
        os.path.join(HOME, "anaconda3", "bin", "mpirun"),
        os.path.join(HOME, "conda3", "bin", "mpirun"),
        os.path.join(HOME, "miniconda3", "bin", "mpirun"),
        "/usr/lib64/openmpi/bin/mpirun",
        "/usr/lib/x86_64-linux-gnu/openmpi/bin/mpirun",
        "/usr/bin/mpirun",
    ):
        if os.path.isfile(cand):
            return cand
    return "mpirun"


def _partition():
    res = _run(["sinfo", "-h", "-o", "%P"])
    if res and res.returncode == 0 and res.stdout.strip():
        first = res.stdout.splitlines()[0].strip().rstrip("*")
        return first
    return ""


def _account():
    user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
    if not user:
        return ""
    res = _run(["sacctmgr", "-n", "-P", "show", "assoc", f"user={user}", "format=Account"])
    if res and res.returncode == 0:
        for line in res.stdout.splitlines():
            line = line.strip()
            if line:
                return line.split("|")[0].strip()
    return ""


def _memory_gb():
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    total = kb / 1024 / 1024
                    return "440G" if total >= 512 else f"{int(total * 0.8)}G"
    except OSError:
        pass
    return "440G"


def _multiwfn_dirs():
    pats = [
        os.path.join(HOME, "dft_software", "Multiwfn_*"),
        os.path.join(HOME, "Multiwfn_*"),
    ]
    dirs = []
    for pat in pats:
        for d in glob.glob(pat):
            for exe in ("Multiwfn_noGUI", "Multiwfn"):
                p = os.path.join(d, exe)
                if os.path.isfile(p):
                    dirs.append((d, p))
                    break
    return dirs


def load_env_file(path=None, override=False):
    """把 ~/.cp2kflow/env.sh 读入当前 Python 进程。

    这样即使没有在 shell 里 source，cp2kflow 的 slurm/cell 也能拿到服务器配置。
    已存在的环境变量优先，不覆盖。
    """
    if path is None:
        path = os.environ.get("CP2KFLOW_ENV_FILE") or os.path.join(HOME, ".cp2kflow", "env.sh")
    if not os.path.isfile(path):
        return
    allowed = {"CP2K_DATA_DIR", "PATH", "OMP_STACKSIZE", "Multiwfnpath"}
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip().lstrip("\ufeff")
            if s.startswith("export "):
                s = s[7:].strip()
            if "=" not in s:
                continue
            key, val = s.split("=", 1)
            key = key.strip()
            val = val.strip()
            if not (key in allowed or key.startswith("CP2KFLOW_")):
                continue
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            val = val.replace("$HOME", HOME)
            val = os.path.expandvars(val)
            if key == "PATH":
                os.environ["PATH"] = val
            elif override:
                os.environ[key] = val
            else:
                os.environ.setdefault(key, val)


def _ask(prompt, default=""):
    val = input(f"{prompt} [默认 {default}]: ").strip()
    return val or default


def run_setup_workflow(mode="cpu"):
    is_gpu = str(mode).lower() == "gpu"
    print("\n" + "=" * 64)
    print("cp2kflow 环境自动配置" + ("（GPU）" if is_gpu else "（CPU）"))
    print("=" * 64)


    binary = os.environ.get("CP2KFLOW_CP2K_BIN", "").strip()
    candidates = _cp2k_candidates(gpu=is_gpu)
    if not binary and candidates:
        print("\n检测到 CP2K:")
        for i, p in enumerate(candidates, 1):
            print(f"  [{i}] {p}")
        if len(candidates) > 1:
            choice = _ask("选择 CP2K 序号", "1")
            try:
                binary = candidates[int(choice) - 1]
            except (ValueError, IndexError):
                binary = candidates[0]
        else:
            binary = candidates[0]
    if not binary:
        print("\n[错误] 没找到 cp2k.psmp。")
        binary = _ask("请手动输入 CP2K 可执行文件路径", "")
    if not binary or not os.path.isfile(binary):
        print(f"[错误] CP2K 可执行文件不存在: {binary}")
        sys.exit(1)

    data_dir = os.environ.get("CP2KFLOW_CP2K_DATA", "").strip() or _data_dir(binary)
    if not data_dir:
        data_dir = _ask("CP2K_DATA_DIR", os.path.join(os.path.dirname(binary), "data"))

    setup = os.environ.get("CP2KFLOW_CP2K_SETUP")
    if setup is None:
        # 不自动 source toolchain setup：它可能覆盖系统 MPI 的 PMIx 环境。
        # 确实需要时由用户显式设置 CP2KFLOW_CP2K_SETUP。
        setup = ""
        if _needs_setup(binary):
            print("  ⚠️  ldd 检测到 CP2K 缺少运行库；未自动 source toolchain setup。")
            print("      如确认需要，请显式设置 CP2KFLOW_CP2K_SETUP 后重跑 setup。")
    setup = setup.strip()

    mpirun = os.environ.get("CP2KFLOW_MPI_LAUNCHER", "").strip() or _mpirun()
    partition = os.environ.get("CP2KFLOW_PARTITION", "").strip() or _partition()
    account = os.environ.get("CP2KFLOW_ACCOUNT", "").strip() or _account()
    cpus = int(os.cpu_count() or 8)
    default_ntasks = "8" if is_gpu else str(max(1, cpus // 2))
    ntasks = os.environ.get("CP2KFLOW_NTASKS_PER_NODE", "").strip() or default_ntasks
    cpus_per_task = os.environ.get("CP2KFLOW_CPUS_PER_TASK", "").strip() or ("4" if is_gpu else "2")
    memory = os.environ.get("CP2KFLOW_MEMORY", "").strip() or _memory_gb()
    time_limit = os.environ.get("CP2KFLOW_TIME", "").strip() or "120:00:00"
    gres = os.environ.get("CP2KFLOW_GRES", "").strip() or ("gpu:1" if is_gpu else "")

    mw = _multiwfn_dirs()
    mw_dir = mw[0][0] if mw else ""
    mw_exe = mw[0][1] if mw else ""
    if mw_exe:
        os.makedirs(os.path.join(HOME, "bin"), exist_ok=True)
        target = os.path.join(HOME, "bin", "Multiwfn")
        if os.path.lexists(target):
            os.remove(target)
        os.symlink(mw_exe, target)
        print(f"  Multiwfn 入口: {target} -> {mw_exe}")

    print("\n配置结果")
    print(f"  CP2K_BIN  : {binary}")
    print(f"  CP2K_DATA : {data_dir}")
    print(f"  CP2K_SETUP: {setup or '(空，直接使用当前环境)'}")
    print(f"  MPIRUN    : {mpirun}")
    print(f"  PARTITION : {partition or '(空，使用默认分区)'}")
    print(f"  ACCOUNT   : {account or '(空，不写 -A)'}")
    print(f"  NTASKS    : {ntasks}")
    print(f"  CPUS/TASK : {cpus_per_task}")
    print(f"  MEMORY    : {memory}")
    print(f"  TIME      : {time_limit}")
    print(f"  GRES      : {gres or '(空，CPU 作业)'}")
    if mw_dir:
        print(f"  Multiwfnpath: {mw_dir}")
    cuda_dirs = _cuda_runtime_lib_dirs(binary) if is_gpu else []
    if cuda_dirs:
        print(f"  CUDA libs : {':'.join(cuda_dirs)}")

    env_dir = config_dir()
    os.makedirs(env_dir, exist_ok=True)
    env_path = env_file(gpu=is_gpu)
    if os.path.exists(env_path):
        shutil.copy2(env_path, env_path + ".bak")
        print(f"  已备份旧配置: {env_path}.bak")
    lines = [
        "# generated by python cp2kflow.py setup",
        f"export CP2KFLOW_CP2K_BIN={shlex.quote(binary)}",
        f"export CP2KFLOW_CP2K_DATA={shlex.quote(data_dir)}",
        f"export CP2K_DATA_DIR={shlex.quote(data_dir)}",
        f"export CP2KFLOW_CP2K_SETUP={shlex.quote(setup)}",
        f"export CP2KFLOW_MPI_LAUNCHER={shlex.quote(mpirun)}",
        f"export CP2KFLOW_PARTITION={shlex.quote(partition)}",
        f"export CP2KFLOW_ACCOUNT={shlex.quote(account)}",
        f"export CP2KFLOW_NTASKS_PER_NODE={shlex.quote(ntasks)}",
        f"export CP2KFLOW_CPUS_PER_TASK={shlex.quote(cpus_per_task)}",
        f"export CP2KFLOW_MEMORY={shlex.quote(memory)}",
        f"export CP2KFLOW_TIME={shlex.quote(time_limit)}",
        f"export CP2KFLOW_GRES={shlex.quote(gres)}",
        'export PATH="$HOME/bin:$PATH"',
        "export OMP_STACKSIZE=512M",
    ]
    if mw_dir:
        lines.append(f"export Multiwfnpath={shlex.quote(mw_dir)}")
    cuda_dirs = _cuda_runtime_lib_dirs(binary) if is_gpu else []
    if cuda_dirs:
        # 系统 libgomp 必须排在 HPC SDK 的 libnvomp 前面
        lines.append(
            "export LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu:"
            + ":".join(cuda_dirs) + ':"$LD_LIBRARY_PATH"'
        )
    else:
        lines.append('export LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu:"$LD_LIBRARY_PATH"')
    with open(env_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print(f"\n已生成: {env_path}")
    print("生成的 cp2k_slurm.sh 会自动 source 这个文件。")
    print("当前 shell 如需立即生效，可执行：")
    print(f"  source {env_path}")
    print("然后：")
    print("  python cp2kflow.py slurm")
    print("\n未修改 ~/.bashrc（按你的要求，不在登录 shell 自动加载）。")


if __name__ == "__main__":
    run_setup_workflow()
