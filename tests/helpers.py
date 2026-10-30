"""测试公共设施。

设计目标：**在没有 Linux / CP2K / Multiwfn / Slurm 的机器上也能回归全部"生成 inp"路径**。
- workdir()       : 在仓库内建临时工作目录并 chdir（避开系统临时区的权限限制）
- patched_inputs(): 把交互式 input() 变成可注入序列
- fake_multiwfn() : 替换 subprocess.run，模拟 Multiwfn 写出 CP2K 输入文件
- 夹具常量        : Multiwfn 风格模板、POSCAR、CP2K 轨迹(.cell/.xyz)、PDB 轨迹
"""

import builtins
import contextlib
import io
import itertools
import os
import re
import shutil
import subprocess
import sys
import time
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

TMP_ROOT = os.path.join(REPO_ROOT, "tests", "_tmp")
_counter = itertools.count()


# --------------------------------------------------------------------------
# 临时工作区
# --------------------------------------------------------------------------
@contextlib.contextmanager
def workdir(name="case"):
    os.makedirs(TMP_ROOT, exist_ok=True)
    path = os.path.join(TMP_ROOT, "{}-{}-{}".format(name, os.getpid(), next(_counter)))
    os.makedirs(path, exist_ok=True)
    old_cwd = os.getcwd()
    os.chdir(path)
    try:
        yield path
    finally:
        os.chdir(old_cwd)
        if not os.environ.get("CP2KFLOW_KEEP_TMP"):
            shutil.rmtree(path, ignore_errors=True)


def cleanup_tmp_root(force=False):
    """清空整个测试临时工作区 tests/_tmp（跑完不留垃圾）。

    CP2KFLOW_KEEP_TMP=1 时保留现场便于排查；force=True 时无视该变量。
    返回是否已清理干净（受限环境下个别目录可能删不掉）。
    """
TMP_STALE_SECONDS = 30 * 60


def _tmp_owner_pid(name):
    """从工作目录名 `<标签>-<pid>-<序号>` 取属主进程号；取不到返回 None。"""
    match = re.match(r"^.*?-(\d+)-\d+$", name)
    return int(match.group(1)) if match else None


def cleanup_tmp_root(force=False, stale_seconds=TMP_STALE_SECONDS):
    """回收 tests/_tmp 里**过期**的残留工作目录。

    并行/嵌套跑测试（CI 分片、多个终端、多个代理）时，任何一次 sessionfinish 都
    不许删别人正在用的目录，因此这里只回收"属主不是自己、且超过 stale_seconds
    没被改动"的目录；本次运行自己的目录交给 cleanup_session_tmp()。

    CP2KFLOW_KEEP_TMP=1 时保留现场；force=True 时无视该变量并忽略新鲜度。
    返回是否已清干净（受限环境下个别目录可能删不掉）。
    """
    if os.environ.get("CP2KFLOW_KEEP_TMP") and not force:
        return False
    if not os.path.isdir(TMP_ROOT):
        return True
    now = time.time()
    for name in os.listdir(TMP_ROOT):
        path = os.path.join(TMP_ROOT, name)
        if not force and _tmp_owner_pid(name) != os.getpid():
            try:
                if now - os.path.getmtime(path) < stale_seconds:
                    continue        # 可能是别的进程正在用（含 cp2k-data 等共享夹具）
            except OSError:
                continue
        shutil.rmtree(path, ignore_errors=True)
    try:
        os.rmdir(TMP_ROOT)          # 只有真空了才会删掉根目录
    except OSError:
        pass
    return not os.path.exists(TMP_ROOT)


def cleanup_session_tmp(force=False):
    """只清**本进程**（本次运行）名下的工作目录，返回是否清干净。

    并发场景下这是安全的收尾动作：别人的目录、以及 cp2k-data 这类无属主
    共享夹具一律不碰（它们由 cleanup_tmp_root 的过期回收处理）。
    """
    if os.environ.get("CP2KFLOW_KEEP_TMP") and not force:
        return False
    if not os.path.isdir(TMP_ROOT):
        return True
    clean = True
    for name in os.listdir(TMP_ROOT):
        if _tmp_owner_pid(name) != os.getpid():
            continue
        path = os.path.join(TMP_ROOT, name)
        shutil.rmtree(path, ignore_errors=True)
        if os.path.exists(path):
            clean = False
    try:
        os.rmdir(TMP_ROOT)
    except OSError:
        pass
    return clean


@contextlib.contextmanager
def captured():
    """捕获 print 输出，便于断言提示信息。"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        yield buf


def run_silently(func, *args, **kwargs):
    """执行工作流并返回 (返回值, 捕获到的 stdout)。"""
    with captured() as buf:
        result = func(*args, **kwargs)
    return result, buf.getvalue()


class RuntimeOptionIsolationMixin:
    """给会动运行时选项的测试类混入：每个用例前后自动快照/恢复运行时选项。

    运行时选项是 `core.config` 里的模块级全局状态（取代了环境变量的角色），
    任何用例设过都必须还原，否则会顺着测试顺序泄漏到后面的用例里。
    用法：`class X(RuntimeOptionIsolationMixin, unittest.TestCase)`。
    """

    def setUp(self):
        from core import config

        self._runtime_snapshot = config.runtime_options_snapshot()
        super().setUp()

    def tearDown(self):
        from core import config

        config.restore_runtime_options(self._runtime_snapshot)
        super().tearDown()


@contextlib.contextmanager
def isolated_user_profiles(path=None):
    """把"用户级 profile 文件"路径钉到 `tests/_tmp` 下（默认指向一个不存在的文件）。

    用户级 profile 是 `<配置目录>/cp2kflow/profiles.json`：测试绝不能读写真实
    `$XDG_CONFIG_HOME` / `%APPDATA%` / `~/.config`，否则"本机恰好有一份配置"就会
    让整个套件的结果随机器变化。pytest（conftest）与 `run_tests.py` 都在会话级套上它；
    需要自己写用户级文件时，直接 `mock.patch.object(slurmgen, "user_profiles_path", ...)`
    覆盖本上下文即可。
    """
    import slurmgen

    target = path or os.path.join(TMP_ROOT, "no-user-profiles.json")
    with mock.patch.object(slurmgen, "user_profiles_path", return_value=target):
        yield target


@contextlib.contextmanager
def patched_inputs(answers):
    it = iter(answers)
    original = builtins.input

    def fake_input(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise AssertionError("测试未预期到的 input() 调用: {!r}".format(prompt))

    builtins.input = fake_input
    try:
        yield
    finally:
        builtins.input = original


class FakeCompletedProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def fake_multiwfn(writer, returncode=0):
    """替换 subprocess.run：把喂给 Multiwfn 的 stdin 交给 writer(cmd, stream, cwd)。

    writer 负责（或故意不）写出目标 .inp 文件。
    非 Multiwfn 的调用（sbatch/squeue 等）返回成功桩，便于端到端跑完整工作流。
    返回上下文管理器，yield 出调用记录列表 [(cmd, stream, cwd), ...]。
    """

    @contextlib.contextmanager
    def _cm():
        original = subprocess.run
        calls = []

        def fake_run(cmd, **kwargs):
            stream = kwargs.get("input", "") or ""
            cwd = kwargs.get("cwd")
            calls.append((cmd, stream, cwd))
            is_multiwfn = isinstance(cmd, (list, tuple)) and list(cmd[:2]) == ["bash", "-ic"]
            if is_multiwfn:
                writer(cmd, stream, cwd)
                return FakeCompletedProcess(returncode)
            return FakeCompletedProcess(0, stdout="Submitted batch job 12345\n")

        subprocess.run = fake_run
        try:
            yield calls
        finally:
            subprocess.run = original

    return _cm()


def stream_target_path(stream):
    """Multiwfn 命令行约定：第 1 行结构文件、第 2 行 cp2k、第 3 行目标 .inp 路径。"""
    lines = [l for l in stream.splitlines() if l.strip()]
    return lines[2], lines[0]


def write_multiwfn_output(stream, content):
    """把 content 写到 Multiwfn 约定的目标路径上。"""
    target, _ = stream_target_path(stream)
    target = os.path.abspath(target)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(content)
    return target


# --------------------------------------------------------------------------
# 文件小工具
# --------------------------------------------------------------------------
def write(path, content):
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(content)
    return path


def read(path):
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return fh.read()


CLI_PATH = os.path.join(REPO_ROOT, "cp2kflow.py")


def find_bash():
    """返回一个真正可用的 bash 路径（Windows 上 system32\\bash.exe 是 WSL 存根，不可用）。"""
    candidates = []
    which = shutil.which("bash")
    if which:
        candidates.append(which)
    git = shutil.which("git")
    if git:
        root = os.path.dirname(os.path.dirname(os.path.abspath(git)))
        candidates += [os.path.join(root, "bin", "bash.exe"),
                       os.path.join(root, "usr", "bin", "bash.exe")]
    candidates += ["/bin/bash", "/usr/bin/bash"]
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        try:
            res = subprocess.run([path, "-c", "exit 0"], capture_output=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            continue
        if res.returncode == 0:
            return path
    return None


def run_cli(*args, cwd=None, extra_env=None, stdin_text=None):
    """在子进程里跑真实 CLI，返回 CompletedProcess（utf-8 解码，跨平台一致）。

    stdin_text 给定时逐行喂给子进程（回答"执行过程中提问"）；不给时把子进程 stdin
    接到 /dev/null——提问一律走"回车 = 默认值"，绝不会阻塞在真实终端上等输入。
    """
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    # 子进程版 CLI 测试同样不许读真实用户配置目录：把最高优先级的 $XDG_CONFIG_HOME
    # 指向一个不存在的 tests/_tmp 子目录（调用方显式给的 extra_env 仍可覆盖）。
    env["XDG_CONFIG_HOME"] = os.path.join(TMP_ROOT, "no-user-config")
    if extra_env:
        env.update(extra_env)
    common = dict(cwd=cwd or REPO_ROOT, env=env, capture_output=True, text=True,
                  encoding="utf-8", errors="replace")
    if stdin_text is None:
        return subprocess.run([sys.executable, CLI_PATH, *args],
                              stdin=subprocess.DEVNULL, **common)
    return subprocess.run([sys.executable, CLI_PATH, *args], input=stdin_text, **common)


def blocked_ase_env():
    """返回一个让 `import ase` 必定失败的 extra_env（用前置假模块实现）。"""
    blocker = os.path.join(TMP_ROOT, "no-ase")
    os.makedirs(blocker, exist_ok=True)
    with open(os.path.join(blocker, "ase.py"), "w", encoding="utf-8") as fh:
        fh.write("raise ImportError('ASE blocked by test')\n")
    return {"PYTHONPATH": blocker}


# --------------------------------------------------------------------------
# 假 CP2K data 目录（cell / dos 现在会自动探测数据目录，测试不该依赖真安装）
# --------------------------------------------------------------------------
@contextlib.contextmanager
def fake_cp2k_data(option="data_dir"):
    """给测试一份假的 CP2K data 目录，走**运行时选项**而不是已取消的环境变量。

    进入时把 `core.config` 的 `data_dir` 运行时选项指向 `tests/_tmp/cp2k-data`
    （该目录含 BASIS_MOLOPT / POTENTIAL 等占位文件），退出时恢复原值；
    yield 出目录绝对路径——与旧的"设 CP2KFLOW_DATA_DIR"版本用法完全一致。

    环境变量版本已随本次改动取消：`CP2KFLOW_DATA_DIR` / `CP2K_DATA_DIR` 一律不再被读取。
    """
    from core import config

    os.makedirs(TMP_ROOT, exist_ok=True)
    root = os.path.join(TMP_ROOT, "cp2k-data")
    os.makedirs(root, exist_ok=True)
    for name in ("BASIS_MOLOPT", "POTENTIAL", "BASIS_MOLOPT_UZH", "POTENTIAL_UZH"):
        path = os.path.join(root, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("# fake data file for tests\n")
    previous = config.set_runtime_option(option, root)
    try:
        yield root
    finally:
        config.set_runtime_option(option, previous)


# --------------------------------------------------------------------------
# 夹具
# --------------------------------------------------------------------------
SLURM_TEMPLATE = """#!/bin/bash
#SBATCH -J cp2k_md
#SBATCH -t 48:00:00
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=64
INPUT_FILE="aimd.inp"
OUTPUT_FILE="aimd.out"
srun cp2k.psmp -i $INPUT_FILE > $OUTPUT_FILE
"""

SLURM_TEMPLATE_NO_INPUT = """#!/bin/bash
#SBATCH -J cp2k_md
#SBATCH -t 48:00:00
OUTPUT_FILE="aimd.out"
srun cp2k.psmp -i $INPUT_FILE > $OUTPUT_FILE
"""

SLURM_TEMPLATE_NO_OUTPUT = """#!/bin/bash
#SBATCH -J cp2k_md
#SBATCH -t 48:00:00
srun cp2k.psmp -i $INPUT_FILE > run.log
"""


#: Multiwfn 生成的 CP2K 输入（FeCl 玩具体系）。刻意保留 GTH 标准命名：
#: BASIS_SET 带 -qN 后缀、POTENTIAL 也带 -qN 后缀（真实 Multiwfn 行为）。
MULTIWFN_CP2K_TEMPLATE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE CELL_OPT
&END GLOBAL
&FORCE_EVAL
  METHOD Quickstep
  &DFT
    BASIS_SET_FILE_NAME  BASIS_MOLOPT
    POTENTIAL_FILE_NAME  POTENTIAL
    CHARGE 0
    MULTIPLICITY 1
    UKS F
    &MGRID
      CUTOFF 400
      REL_CUTOFF 40
    &END MGRID
    &SCF
      SCF_GUESS ATOMIC
      EPS_SCF 1.0E-5
      MAX_SCF 100
      &OT ON
      &END OT
      &OUTER_SCF
        MAX_SCF 10
        EPS_SCF 1.0E-5
      &END OUTER_SCF
    &END SCF
    &XC
      &XC_FUNCTIONAL PBE
      &END XC_FUNCTIONAL
    &END XC
  &END DFT
  &SUBSYS
    &CELL
      A 5.00000000 0.00000000 0.00000000
      B 0.00000000 5.00000000 0.00000000
      C 0.00000000 0.00000000 5.00000000
    &END CELL
    &COORD
      Fe       0.00000000       0.00000000       0.00000000
      Cl       1.00000000       0.00000000       0.00000000
    &END COORD
    &KIND Fe
      BASIS_SET DZVP-MOLOPT-SR-GTH-q16
      POTENTIAL GTH-PBE-q16
    &END KIND
    &KIND Cl
      BASIS_SET DZVP-MOLOPT-SR-GTH-q7
      POTENTIAL GTH-PBE-q7
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
&MOTION
  &CELL_OPT
    MAX_ITER 200
    OPTIMIZER BFGS
    MAX_DR 3.0E-03
    RMS_DR 1.5E-03
    MAX_FORCE 4.5E-04
    RMS_FORCE 3.0E-04
    &BFGS
      TRUST_RADIUS 0.1
    &END BFGS
  &END CELL_OPT
&END MOTION
"""

#: 只有 &GLOBAL/&FORCE_EVAL（无 &MOTION），用来测"缺段时报清晰错误"。
MULTIWFN_TEMPLATE_NO_MOTION = MULTIWFN_CP2K_TEMPLATE.split("&MOTION")[0]


def multiwfn_cp2k_template(run_type="CELL_OPT"):
    """Multiwfn 风格模板的变体：可覆盖 RUN_TYPE，用于验证"任务锁定"是否生效。"""
    return MULTIWFN_CP2K_TEMPLATE.replace("RUN_TYPE CELL_OPT", "RUN_TYPE " + run_type)


#: Multiwfn 生成的 NEB(&BAND) 输入骨架，用于端到端验证 neb 工作流的缝合与改写。
MULTIWFN_NEB_TEMPLATE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE BAND
&END GLOBAL
&FORCE_EVAL
  METHOD Quickstep
  &DFT
    BASIS_SET_FILE_NAME  BASIS_MOLOPT
    POTENTIAL_FILE_NAME  POTENTIAL
    CHARGE 0
    MULTIPLICITY 1
    UKS F
    &MGRID
      CUTOFF 400
      REL_CUTOFF 40
    &END MGRID
    &SCF
      EPS_SCF 1.0E-5
      MAX_SCF 100
      &OT ON
      &END OT
    &END SCF
  &END DFT
  &SUBSYS
    &CELL
      A 6.00000000 0.00000000 0.00000000
      B 0.00000000 6.00000000 0.00000000
      C 0.00000000 0.00000000 6.00000000
    &END CELL
    &COORD
      Fe       0.00000000       0.00000000       0.00000000
      Cl       2.00000000       0.00000000       0.00000000
    &END COORD
    &KIND Fe
      BASIS_SET DZVP-MOLOPT-SR-GTH-q16
      POTENTIAL GTH-PBE-q16
    &END KIND
    &KIND Cl
      BASIS_SET DZVP-MOLOPT-SR-GTH-q7
      POTENTIAL GTH-PBE-q7
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
&MOTION
  &BAND
    NUMBER_OF_REPLICA 3
    K_SPRING 0.05
    NSTEPS_IT 3
    &OPTIMIZE_BAND
      OPT_TYPE MD
      &MD
        TIMESTEP [fs] 0.5
      &END MD
    &END OPTIMIZE_BAND
    &REPLICA
      COORD_FILE_NAME old_replica_1.xyz
    &END REPLICA
  &END BAND
&END MOTION
"""


#: cell 的完整交互答案（含 UKS 提问）：
#: 协议集 / UKS y-n / 净电荷 CHARGE / 自旋多重度 MULTIPLICITY / 沿用默认 MAG-U y-n /
#: MAX_ITER / TRUST_RADIUS / EPS_SCF / MAX_SCF / SCF 算法 / OT 加速器 / 收敛力
#: （后两项是 CHARGE / MULTIPLICITY 的回车 = 继承母版 0 / 由 MAG 推导，与改动前等价）
CELL_OPT_ANSWERS_UZH = ["1", "y", "", "", "y", "", "", "", "", "1", "1", ""]
CELL_OPT_ANSWERS_GTH = ["2", "y", "", "", "y", "", "", "", "", "1", "1", ""]


def write_poscar(path="POSCAR", symbols=("Fe", "Cl"), positions=((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)), cell=5.0):
    """用 ASE 生成一份保证可读的 POSCAR。"""
    import numpy as np
    from ase import Atoms
    from ase.io import write as ase_write

    atoms = Atoms(list(symbols), positions=positions, cell=cell * np.eye(3), pbc=True)
    ase_write(path, atoms, format="vasp", direct=True)
    return path


def write_cp2k_trajectory(prefix, cells, frames):
    """写出 CP2K 风格的 <prefix>-1.cell 与 <prefix>-pos-1.xyz。

    cells : [(step, time, 9 个数)]   frames: [[(symbol, x, y, z), ...], ...]
    """
    cell_lines = ["#   Step   Time [fs]       Ax [Angstrom]       Ay [Angstrom]       Az [Angstrom]"
                  "       Bx [Angstrom]       By [Angstrom]       Bz [Angstrom]"
                  "       Cx [Angstrom]       Cy [Angstrom]       Cz [Angstrom]       Volume [Angstrom^3]\n"]
    for step, time, vec in cells:
        ax, ay, az, bx, by, bz, cx, cy, cz = vec
        volume = (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx))
        cell_lines.append(
            "{:>8d} {:>12.3f} {:>20.10f} {:>20.10f} {:>20.10f} {:>20.10f} {:>20.10f} {:>20.10f}"
            " {:>20.10f} {:>20.10f} {:>20.10f} {:>25.10f}\n".format(
                step, time, ax, ay, az, bx, by, bz, cx, cy, cz, abs(volume))
        )
    write(prefix + "-1.cell", "".join(cell_lines))

    xyz_lines = []
    for idx, atoms in enumerate(frames):
        xyz_lines.append("{:>8d}\n".format(len(atoms)))
        xyz_lines.append(" i = {:>8d}, time = {:>12.3f}, E = {:>20.10f}\n".format(idx + 1, float(idx), -1.0 - idx))
        for sym, x, y, z in atoms:
            xyz_lines.append(" {:<2s}        {:>14.10f}        {:>14.10f}        {:>14.10f}\n".format(sym, x, y, z))
    write(prefix + "-pos-1.xyz", "".join(xyz_lines))


def pdb_atom_line(serial, name, element, x, y, z):
    """严格按 PDB 列宽生成 ATOM 行（元素在第 77-78 列）。"""
    return (
        "ATOM  {:>5d} {:<4s} MOL A{:>4d}    {:>8.3f}{:>8.3f}{:>8.3f}  1.00  0.00          {:>2s}\n".format(
            serial, name, 1, x, y, z, element)
    )


def write_pdb(prefix, frames, cell=(10.0, 10.0, 10.0, 90.0, 90.0, 90.0)):
    """frames: [[(element, x, y, z), ...], ...] → 多帧 PDB 轨迹。"""
    lines = []
    for idx, atoms in enumerate(frames):
        lines.append("TITLE     Step {} Time = {:.3f} E = {:.6f}\n".format(idx + 1, float(idx), -1.0 - idx))
        lines.append("REMARK   1  Step {}  Time = {:.3f}  E = {:.6f}\n".format(idx + 1, float(idx), -1.0 - idx))
        lines.append("CRYST1 {:>9.3f} {:>9.3f} {:>9.3f} {:>7.2f} {:>7.2f} {:>7.2f} P 1\n".format(*cell))
        for serial, (el, x, y, z) in enumerate(atoms, start=1):
            lines.append(pdb_atom_line(serial, el, el, x, y, z))
        lines.append("END\n")
    return write(prefix + ".pdb", "".join(lines))
