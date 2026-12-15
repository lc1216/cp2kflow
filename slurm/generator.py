"""cp2k_slurm.sh 生成器。

把 HPC 环境路径与作业参数渲染进 `slurm/template.sh`，产出可直接 `sbatch` 的
`cp2k_slurm.sh`。既可通过 `python cp2kflow.py slurm` 交互生成，也可在代码里调用
`write_cp2k_slurm(...)` 静默生成。
"""

import glob
import os
import re
import stat

from setup_env import load_env_file
from slurm.nodes import print_node_table, query_nodes

# =========================================================================
# 默认参数：资源默认值可被 setup 生成的 env 覆盖；CP2K 路径必须显式配置。
# =========================================================================
DEFAULTS = {
    "PARTITION": "",
    "ACCOUNT": "",
    "NODES": "1",
    "NTASKS_PER_NODE": "1",
    "CPUS_PER_TASK": "1",
    "MEMORY": "4G",
    "GRES": "",
    "TIME": "01:00:00",
    "JOB_NAME": "cp2k_job",
    "CP2K_SETUP": "",
    "CP2K_BIN": "",
    "CP2K_DATA_DIR": "",
    "OMP_STACKSIZE": "512M",
    "MPI_LAUNCHER": "mpirun",
    "INPUT_FILE": "cell_opt.inp",
    "OUTPUT_FILE": "cell_opt.out",
}

ENV_PREFIX = "CP2KFLOW_"


def _default(key):
    """环境变量优先，便于在不同服务器复用同一份代码。"""
    if key == "CP2K_DATA_DIR":
        for name in ("CP2KFLOW_CP2K_DATA", "CP2KFLOW_CP2K_DATA_DIR", "CP2K_DATA_DIR"):
            value = os.environ.get(name)
            if value:
                return value
    return os.environ.get(ENV_PREFIX + key, DEFAULTS[key])


TEMPLATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "template.sh")
PLACEHOLDER_RE = re.compile(r"\{\{([A-Z0-9_]+)\}\}")


def render_cp2k_slurm(**overrides):
    """渲染模板并返回脚本文本（不落盘）。未知键或空值会直接报错。"""
    unknown = set(overrides) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"未知的 Slurm 参数: {sorted(unknown)}")

    values = {k: _default(k) for k in DEFAULTS}
    for key, val in overrides.items():
        if val is None:
            continue
        text = str(val).strip()
        if not text and key not in ("CP2K_SETUP", "PARTITION", "ACCOUNT", "GRES"):
            raise ValueError(f"参数 {key} 不能为空")
        values[key] = text

    values["PARTITION_LINE"] = (
        f"#SBATCH -p {values['PARTITION']}                 # 分区（队列）"
        if values["PARTITION"] else "# 未指定分区，使用集群默认分区"
    )
    gres = values["GRES"].strip()
    if gres.isdigit():
        gres = f"gpu:{gres}"
    elif gres and ":" not in gres:
        gres = f"gpu:{gres}"
    values["GRES"] = gres
    values["GRES_LINE"] = (
        f"#SBATCH --gres={gres}                 # GPU 申请"
        if gres else "# 未指定 GPU GRES（CPU 作业）"
    )
    launcher_name = os.path.basename(
        values["MPI_LAUNCHER"].split()[0]
    ).lower()
    values["MPI_ARGS"] = "-n" if launcher_name == "srun" else "-np"
    values["ACCOUNT_LINE"] = (
        f"#SBATCH -A {values['ACCOUNT']}                 # 账户/项目名"
        if values["ACCOUNT"] else "# 未指定账户，使用默认账户"
    )
    if values["CP2K_SETUP"]:
        values["CP2K_SETUP_BLOCK"] = f'source "{values["CP2K_SETUP"]}"'
    else:
        values["CP2K_SETUP_BLOCK"] = "# 未配置 CP2K setup（直接使用当前 conda/系统环境）"

    from config import env_file as default_env_file
    env_file = os.environ.get("CP2KFLOW_ENV_FILE", default_env_file())
    if os.path.isfile(env_file):
        values["ENV_FILE_BLOCK"] = (
            f'# 加载 cp2kflow 服务器配置\n'
            f'if [ -f "{env_file}" ]; then\n'
            f'    source "{env_file}"\n'
            f'fi'
        )
    else:
        values["ENV_FILE_BLOCK"] = f"# 未找到 {env_file}，跳过服务器配置加载"

    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        template = f.read()

    rendered = PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), m.group(0)), template)
    leftovers = sorted(set(PLACEHOLDER_RE.findall(rendered)))
    if leftovers:
        raise ValueError(f"模板中存在未填充的占位符: {leftovers}")
    return rendered


def write_cp2k_slurm(target_path="cp2k_slurm.sh", overwrite=False, **overrides):
    """渲染并写出 cp2k_slurm.sh，返回绝对路径。

    - `overwrite=False` 时若目标已存在会抛 FileExistsError；
    - 统一按 LF 写出（避免 Windows 换行导致 `#!/bin/bash` 在 Linux 上失效）；
    - 尽力补上可执行权限（Windows 上失败也不影响）。
    """
    text = render_cp2k_slurm(**overrides)

    if os.path.exists(target_path) and not overwrite:
        raise FileExistsError(f"目标已存在: {os.path.abspath(target_path)}")

    with open(target_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)

    try:
        mode = os.stat(target_path).st_mode
        os.chmod(target_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass

    return os.path.abspath(target_path)


# 自动探测输入文件：同一个任务目录里通常只会放一个 CP2K 输入
INP_PRIORITY = ("cell_opt.inp", "geo_opt.inp", "aimd.inp", "dos.inp", "neb.inp")


def detect_inp_files(directory="."):
    """扫描目录下的 *.inp（排除临时文件），返回排序后的文件名列表。"""
    files = [os.path.basename(p) for p in glob.glob(os.path.join(directory, "*.inp"))]
    files = [f for f in files if not f.startswith("tmp_") and not f.endswith(".restart.inp")]
    return sorted(files)


def pick_default_input(candidates):
    """按阶段优先级挑选默认输入：cell_opt > geo_opt > aimd > dos > neb，否则取第一个。"""
    for name in INP_PRIORITY:
        if name in candidates:
            return name
    return candidates[0] if candidates else _default("INPUT_FILE")


def _ask(prompt, default):
    answer = input(f"{prompt} [直接回车默认 {default}]: ").strip()
    return answer or default


_MEMORY_RE = re.compile(r"^\d+(?:\.\d+)?[KMGT]$", re.IGNORECASE)


def _ask_memory(prompt, default):
    """内存输入：纯数字默认按 GB 处理（350 -> 350G），也接受 350G/128000M。"""
    while True:
        answer = input(f"{prompt} [直接回车默认 {default}]: ").strip() or default
        if answer.isdigit():
            normalized = f"{answer}G"
            print(f"     -> 纯数字内存已补全为 {normalized}")
            return normalized
        if _MEMORY_RE.match(answer):
            return answer.upper()
        print("     ⚠️  内存格式无效，请输入如 440G、350G、128000M")


def run_slurm_workflow(gpu=False):
    if gpu:
        from config import env_file
        gpu_env = env_file(gpu=True)
        load_env_file(gpu_env, override=True)
        os.environ["CP2KFLOW_ENV_FILE"] = gpu_env
        os.environ.setdefault("CP2KFLOW_GRES", "gpu:1")

    """交互式向导：逐项确认参数后在当前目录生成 cp2k_slurm.sh。"""
    print("\n======================================================================================")
    print(" 🧾 Slurm 提交脚本生成器 (slurm): 为当前目录生成 cp2k_slurm.sh")
    print("======================================================================================")

    if not _default("CP2K_BIN") or not _default("CP2K_DATA_DIR"):
        print("\n[错误] 尚未配置 CP2K 可执行文件和 CP2K_DATA_DIR。")
        print("       请先运行 `python cp2kflow.py setup` 或 `setup gpu`。")
        return

    print("\n  [集群节点概览]")
    node_rows, node_error = query_nodes()
    print_node_table(node_rows, node_error)
    print()

    target = os.path.join(os.getcwd(), "cp2k_slurm.sh")
    if os.path.exists(target):
        print(f"  ⚠️  当前目录已存在 cp2k_slurm.sh: {target}")
        if input("     是否覆盖？[y/N]: ").strip().lower() != "y":
            print("  -> 已取消，未做任何修改。")
            return
        overwrite = True
    else:
        overwrite = False

    default_ntasks = _default("NTASKS_PER_NODE")
    default_cpus = _default("CPUS_PER_TASK")
    print(
        f"\n  [1/2] 调度资源参数（沿用默认将得到 1 节点 × "
        f"{default_ntasks} MPI × {default_cpus} OpenMP = "
        f"{int(default_ntasks) * int(default_cpus)} 线程）:"
    )
    partition = _ask("  -> 分区 PARTITION", _default("PARTITION"))
    account = _ask("  -> 账户 ACCOUNT", _default("ACCOUNT"))
    nodes = _ask("  -> 节点数 NODES", _default("NODES"))
    ntasks = _ask("  -> 每节点 MPI 进程数 NTASKS_PER_NODE", _default("NTASKS_PER_NODE"))
    cpus = _ask("  -> 每进程 OpenMP 线程数 CPUS_PER_TASK", _default("CPUS_PER_TASK"))
    memory = _ask_memory("  -> 内存申请 MEMORY (如 440G)", _default("MEMORY"))
    gres = _ask("  -> GPU GRES (如 gpu:1；无则回车)", _default("GRES"))
    walltime = _ask("  -> 时间限制 TIME", _default("TIME"))
    if walltime.isdigit():
        walltime = f"{walltime}:00:00"
        print(f"     -> 纯数字时间已补全为: {walltime}")

    print("\n  [2/2] CP2K 环境与任务文件:")
    job_name = _ask("  -> 作业名称 JOB_NAME (建议与输入文件对应)", _default("JOB_NAME"))
    cp2k_setup = _ask("  -> CP2K 环境 setup 脚本", _default("CP2K_SETUP"))
    cp2k_bin = _ask("  -> CP2K 可执行文件 (.psmp)", _default("CP2K_BIN"))
    cp2k_data = _ask("  -> CP2K_DATA_DIR", _default("CP2K_DATA_DIR"))
    omp_stack = _ask("  -> OMP_STACKSIZE", _default("OMP_STACKSIZE"))
    mpi_launcher = _ask("  -> MPI 启动器 (mpirun / srun)", _default("MPI_LAUNCHER"))

    # 自动探测当前目录的 .inp：有 cell_opt.inp 就默认执行它，输出 cell_opt.out
    candidates = detect_inp_files()
    if candidates:
        default_input = pick_default_input(candidates)
        default_output = os.path.splitext(default_input)[0] + ".out"
        print(f"\n  [自动探测] 当前目录 .inp 文件: {', '.join(candidates)}")
        print(f"     默认任务: {default_input}  →  {default_output}")
        if input("  -> 是否使用该默认任务设置？[Y/n]: ").strip().lower() not in ("n", "no"):
            input_file, output_file = default_input, default_output
        else:
            input_file = _ask("  -> INPUT_FILE", default_input)
            output_file = _ask("  -> OUTPUT_FILE", os.path.splitext(input_file)[0] + ".out")
    else:
        print("\n  [自动探测] 当前目录未发现 .inp 文件，沿用默认 cell_opt.inp / cell_opt.out")
        input_file = _ask("  -> INPUT_FILE", _default("INPUT_FILE"))
        output_file = _ask("  -> OUTPUT_FILE", os.path.splitext(input_file)[0] + ".out")

    # 4f-in-core/LnPP2 + 64 MPI 在 CP2K 2025.1 可能触发 calculate_rho_core CPASSERT
    try:
        with open(input_file, "r", encoding="utf-8", errors="ignore") as f:
            _inp_text = f.read()
        if ("GTH-PBE-q11" in _inp_text or "LnPP2" in _inp_text) and ntasks.isdigit() and int(ntasks) >= 64:
            print("\n  ⚠️  检测到 LnPP2/4f-in-core，且 MPI 进程数为 64。")
            print("      CP2K 2025.1 在 64 进程下可能在 calculate_rho_core 触发 CPASSERT；")
            print("      建议先用 8/16/32/48 进程测试，稳定后再提高并行数。")
    except OSError:
        pass

    if not os.path.exists(input_file):
        print(f"     ⚠️  输入文件 {input_file} 目前不存在，生成后请先确认文件名/路径。")

    try:
        path = write_cp2k_slurm(
            target_path=target,
            overwrite=overwrite,
            PARTITION=partition,
            ACCOUNT=account,
            NODES=nodes,
            NTASKS_PER_NODE=ntasks,
            CPUS_PER_TASK=cpus,
            MEMORY=memory,
            GRES=gres,
            TIME=walltime,
            JOB_NAME=job_name,
            CP2K_SETUP=cp2k_setup,
            CP2K_BIN=cp2k_bin,
            CP2K_DATA_DIR=cp2k_data,
            OMP_STACKSIZE=omp_stack,
            MPI_LAUNCHER=mpi_launcher,
            INPUT_FILE=input_file,
            OUTPUT_FILE=output_file,
        )
    except (ValueError, FileExistsError) as exc:
        print(f"\n❌ [生成失败] {exc}")
        return

    print("\n" + "=" * 60)
    print(f"🎉 cp2k_slurm.sh 生成成功: {path}")
    print(f"  -> 资源: {nodes} 节点 × {ntasks} MPI × {cpus} OpenMP，内存 {memory}，时限 {walltime}")
    print(f"  -> 任务: {input_file} ➔ {output_file}")
    print("  -> 后续: 可先按需修改脚本；确认后执行 `sbatch cp2k_slurm.sh`")
    print("=" * 60 + "\n")
