#!/usr/bin/env python3
"""自动检测当前服务器并生成 cp2kflow 环境配置。

用法：
    python cp2kflow.py setup [环境名]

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


HOME = os.path.expanduser("~")


def _run(cmd, **kwargs):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    except OSError:
        return None


def _version_key(path):
    m = re.search(r"cp2k[-_](\d{4})\.(\d+)", path, re.IGNORECASE)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _cp2k_candidates():
    pats = [
        os.path.join(HOME, "dft_software", "cp2k-*", "build", "bin", "cp2k.psmp"),
        os.path.join(HOME, "dft_software", "cp2k-*", "exe", "local", "cp2k.psmp"),
        os.path.join(HOME, "cp2k-*", "build", "bin", "cp2k.psmp"),
        os.path.join(HOME, "cp2k-*", "exe", "local", "cp2k.psmp"),
        "/home/user/conda3/cp2k-*/exe/local/cp2k.psmp",
        "/home/zyn/dft_software/cp2k-*/build/bin/cp2k.psmp",
    ]
    found = []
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


def _setup_script(binary):
    root = os.path.dirname(os.path.dirname(os.path.dirname(binary)))
    p = os.path.join(root, "tools", "toolchain", "install", "setup")
    return p if os.path.isfile(p) else ""


def _mpirun():
    for name in ("mpirun",):
        p = shutil.which(name)
        if p:
            return p
    for cand in (
        os.path.join(HOME, "anaconda3", "bin", "mpirun"),
        os.path.join(HOME, "conda3", "bin", "mpirun"),
        "/home/user/conda3/bin/mpirun",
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
        "/home/user/Multiwfn_*",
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


def _conda():
    for p in (
        shutil.which("conda"),
        os.path.join(HOME, "anaconda3", "bin", "conda"),
        os.path.join(HOME, "conda3", "bin", "conda"),
        "/home/user/conda3/bin/conda",
    ):
        if p and os.path.isfile(p):
            return p
    return ""


def _conda_env_exists(conda, name):
    res = _run([conda, "env", "list"])
    if not res or res.returncode != 0:
        return False
    return bool(re.search(rf"^\s*{re.escape(name)}\s", res.stdout, re.MULTILINE))


def _ensure_conda_env(name):
    conda = _conda()
    if not conda:
        print("  ⚠️  找不到 conda，跳过虚拟环境创建。")
        return
    if _conda_env_exists(conda, name):
        print(f"  conda 环境已存在: {name}")
        check = _run([conda, "run", "-n", name, "python", "-c", "import numpy, scipy, ase"])
        if check and check.returncode == 0:
            return
        print("  环境存在但缺少 numpy/scipy/ase，尝试安装...")
        subprocess.run([conda, "install", "-n", name, "-c", "conda-forge",
                        "numpy", "scipy", "ase", "-y"], check=False)
        return

    print(f"  创建 conda 环境: {name}")
    res = subprocess.run(
        [conda, "create", "-n", name, "-c", "conda-forge",
         "python=3.11", "numpy", "scipy", "ase", "-y"],
        check=False,
    )
    if res.returncode == 0:
        print(f"  conda 环境创建完成: {name}")
    else:
        print(f"  ⚠️  conda 环境创建失败，退出码 {res.returncode}; 可手动创建。")


def _ask(prompt, default=""):
    val = input(f"{prompt} [默认 {default}]: ").strip()
    return val or default


def run_setup_workflow(env_name=None):
    print("\n" + "=" * 64)
    print("cp2kflow 环境自动配置")
    print("=" * 64)

    if env_name is None:
        try:
            env_name = input("conda 环境名（直接回车跳过创建）: ").strip()
        except EOFError:
            env_name = ""
    if env_name:
        _ensure_conda_env(env_name)

    binary = os.environ.get("CP2KFLOW_CP2K_BIN", "").strip()
    candidates = _cp2k_candidates()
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
        setup = _setup_script(binary) if _needs_setup(binary) else ""
    setup = setup.strip()

    mpirun = os.environ.get("CP2KFLOW_MPI_LAUNCHER", "").strip() or _mpirun()
    partition = os.environ.get("CP2KFLOW_PARTITION", "").strip() or _partition()
    account = os.environ.get("CP2KFLOW_ACCOUNT", "").strip() or _account()
    cpus = int(os.cpu_count() or 8)
    ntasks = os.environ.get("CP2KFLOW_NTASKS_PER_NODE", "").strip() or str(max(1, cpus // 2))
    memory = os.environ.get("CP2KFLOW_MEMORY", "").strip() or _memory_gb()
    time_limit = os.environ.get("CP2KFLOW_TIME", "").strip() or "120:00:00"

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
    print(f"  CPUS/TASK : 2")
    print(f"  MEMORY    : {memory}")
    print(f"  TIME      : {time_limit}")
    if mw_dir:
        print(f"  Multiwfnpath: {mw_dir}")

    env_dir = os.path.join(HOME, ".cp2kflow")
    os.makedirs(env_dir, exist_ok=True)
    env_path = os.path.join(env_dir, "env.sh")
    if os.path.exists(env_path):
        shutil.copy2(env_path, env_path + ".bak")
        print(f"  已备份旧配置: {env_path}.bak")
    lines = [
        "# generated by python cp2kflow.py setup",
        f"export CP2KFLOW_CP2K_BIN={shlex.quote(binary)}",
        f"export CP2KFLOW_CP2K_DATA={shlex.quote(data_dir)}",
        f"export CP2KFLOW_CP2K_SETUP={shlex.quote(setup)}",
        f"export CP2KFLOW_MPI_LAUNCHER={shlex.quote(mpirun)}",
        f"export CP2KFLOW_PARTITION={shlex.quote(partition)}",
        f"export CP2KFLOW_ACCOUNT={shlex.quote(account)}",
        f"export CP2KFLOW_NTASKS_PER_NODE={shlex.quote(ntasks)}",
        "export CP2KFLOW_CPUS_PER_TASK=2",
        f"export CP2KFLOW_MEMORY={shlex.quote(memory)}",
        f"export CP2KFLOW_TIME={shlex.quote(time_limit)}",
        'export PATH="$HOME/bin:$PATH"',
        "export OMP_STACKSIZE=512M",
    ]
    if mw_dir:
        lines.append(f"export Multiwfnpath={shlex.quote(mw_dir)}")
    with open(env_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print(f"\n已生成: {env_path}")
    if env_name:
        print(f"\n虚拟环境: conda activate {env_name}")
    print("下一步：")
    print(f"  source {env_path}")
    print("  python cp2kflow.py slurm")

    try:
        add = input("是否把 source 这行追加到 ~/.bashrc？[y/N]: ").strip().lower()
    except EOFError:
        add = "n"
    if add in ("y", "yes"):
        bashrc = os.path.join(HOME, ".bashrc")
        line = f'source "{env_path}"'
        try:
            text = open(bashrc, "r", encoding="utf-8", errors="ignore").read() if os.path.exists(bashrc) else ""
            if line not in text:
                with open(bashrc, "a", encoding="utf-8", newline="\n") as f:
                    f.write(("\n" if text and not text.endswith("\n") else "") + line + "\n")
                print(f"已追加到 {bashrc}")
            else:
                print(f"{bashrc} 已包含 source 行，未重复追加")
        except OSError as exc:
            print(f"追加失败: {exc}")
    else:
        print("未修改 ~/.bashrc；需要时手动执行：")
        print(f"  echo 'source \"{env_path}\"' >> ~/.bashrc")


if __name__ == "__main__":
    run_setup_workflow(sys.argv[1] if len(sys.argv) > 1 else None)
