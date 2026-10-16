"""分层红线常驻守卫（skill `vaspflow-architecture` 的两条红牌）。

逐字引用（`.dsh/skills/vaspflow-architecture/SKILL.md`）：

    > `core` 不知道 Slurm 存在；`ui` 不知道 VASP/CP2K 存在
    > `ui.py` 是唯一允许碰 `sbatch` 的地方

六组机械断言（每组都写明"为什么这样写"与已知例外）：

1. `core/` 里没有任何队列命令（sbatch/squeue/sacct）——红线第一句的文本形态；
2. 作业层公开函数只在 `ui.py` 里定义（`ast` 扫全仓），且各**只有一处**定义；
3. `core/` 不 import `flows` / `ase` / `ui` / `slurmgen`，也不把本次拆分移出去的
   `slurm` / `scf_guard` / `recovery` 再 import 回来（那等于把红线撤销）；
4. `ui.py` 里不出现 CP2K/VASP 领域词（**大小写敏感**，词表见 `UI_DOMAIN_WORDS`）；
5. 除 `ui.py` 外，产品代码里不出现"要执行的队列命令"字符串常量——红线第二句
   （**生成** `#SBATCH` 是脚本层的事，**执行** sbatch 才是 `ui` 的事，两者用
   "字符串常量"这个判据分开：`slurmgen._sbatch()` 是函数名，不是命令字符串）；
6. 脚本层（`slurmgen.py`）不 import `ui` / `subprocess`：它只产出脚本，不提交作业。

已知例外（刻意写在这里，而不是靠放宽断言掩盖）：

* `core/registry.py` 被任务约束冻结（"Do not change ... the registry"），其中 323 行的
  **注释**里有字面量 `sbatch`。因此第 1 条的豁免**只对 `registry.py` 的注释行**生效：
  它的任何代码行、以及其它任何 `core/` 文件的注释行出现这三个词，都会立刻变红。
* `core/spec.py` 用 `importlib.import_module(<注册表里的模块名>)` 动态加载工作流
  （如 `flows.opt`）：这是注册表驱动的**运行期**派发，不是静态 import，第 3 条的
  `ast` 扫描看不到它。这是本次重构前就有的设计（`core/registry.py` 是命令落点的
  单一真相源），本次不动，也不假装它不存在。
* `ui.py` 里 `NEB` / `AIMD` 各出现一次，且只在**既有的 `daemonize` 文档字符串**里
  点名"哪些调用方用得上守护"，既不是领域逻辑、也不是用户可见文案，故第 4 条不含
  这两个词；`OT` 只是 Slurm 状态 `OUT_OF_MEMORY` 的子串，同理不入表。
"""

import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORE = ROOT / "core"

#: 不参与扫描的目录：版本控制/技能目录、字节码缓存、运行期夹具（`tests/_tmp` 里
#: 甚至有测试专用的假 `ase.py` 桩，扫它会把守卫变成假阳性）。
_SKIP_DIRS = {".git", ".dsh", "__pycache__", "_tmp", "build", "dist", ".pytest_cache"}


def _iter_python_files(*, include_tests=True):
    """仓库里的 .py 文件（稳定排序，跳过 `_SKIP_DIRS`）。"""
    for path in sorted(ROOT.rglob("*.py")):
        parts = set(path.relative_to(ROOT).parts)
        if parts & _SKIP_DIRS:
            continue
        if not include_tests and "tests" in parts:
            continue
        yield path


def _rel(path):
    return path.relative_to(ROOT).as_posix()


def _parse(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


class RedLineTests(unittest.TestCase):
    """两条红线的机械形态（有意写成"扫源码"，不依赖任何模块的运行时状态）。"""

    #: `core/` 里绝不允许出现的队列命令（小写后做子串比较）
    SLURM_JOB_COMMANDS = ("sbatch", "squeue", "sacct")

    #: 唯一的注释豁免文件（被冻结的注册表；理由见模块 docstring）
    COMMENT_EXEMPT = {"core/registry.py"}

    #: 作业层公开函数：只能在 ui.py 里定义，且各只有一处。
    #: `job_is_finished` 是**特意加进来**的：合并前 `ui`（重试版）与 `slurm`（单次版）
    #: 同名，合进同一模块后重复定义会**静默覆盖**，必须靠这条守住"只留一处"。
    JOB_LAYER_FUNCTIONS = ("submit", "submit_many", "wait_for", "job_state",
                           "job_check", "query_job_state", "job_is_finished")

    #: `core/` 不许 import 的上层模块（红线 + skill 的分层规则 1）
    CORE_FORBIDDEN_IMPORT_ROOTS = ("flows", "ase", "ui", "slurmgen")

    #: 本次拆分从 `core/` 移出去的模块：`core/` 再 import 回来就是把红线撤销
    CORE_FORBIDDEN_SUBMODULES = ("slurm", "slurmgen", "scf_guard", "recovery")

    #: `ui.py` 里不许出现的领域词（**大小写敏感**：默认脚本名 `cp2k_slurm.sh` 是小写，
    #: 用大小写不敏感的方式检查会误报——skill 验收清单里专门点了这条）
    UI_DOMAIN_WORDS = ("CP2K", "VASP", "SCF", "CONTCAR", "POSCAR", "POTCAR",
                       "INCAR", "KPOINTS", "WAVECAR", "CHGCAR", "MULTIWFN")

    #: "要执行的队列命令"的字符串常量（生成 `#SBATCH` 不算，执行才算）
    SLURM_COMMAND_STRINGS = {"sbatch", "squeue", "sacct", "scancel"}

    #: `core/` 里允许提到 `slurm` 字样的文件——全是**冻结的用户可见名字**：
    #: `core/registry.py` 的命令名 `slurm` 与菜单行 `cp2k_slurm.sh`（帮助菜单文本被冻结）、
    #: `core/config.py` / `core/spec.py` 的运行时选项名 `slurm_profiles`（spec 的用户可见键）、
    #: `core/__init__.py` 的分层说明。
    CORE_SLURM_WORD_ALLOWLIST = {
        "core/__init__.py",
        "core/config.py",
        "core/registry.py",
        "core/spec.py",
    }

    # ------------------------------------------------------------------
    # 红线 1：core 不知道 Slurm 存在
    # ------------------------------------------------------------------
    def test_core_contains_no_slurm_job_commands(self):
        offenders = []
        for path in sorted(CORE.rglob("*.py")):
            rel = _rel(path)
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if not any(word in line.lower() for word in self.SLURM_JOB_COMMANDS):
                    continue
                if rel in self.COMMENT_EXEMPT and line.lstrip().startswith("#"):
                    continue                      # 冻结文件的注释（见模块 docstring）
                offenders.append(f"{rel}:{lineno}: {line.strip()}")
        self.assertEqual(
            offenders, [],
            "core/ 里出现了队列命令（红线：core 不知道 Slurm 存在）:\n  "
            + "\n  ".join(offenders))

    def test_job_layer_functions_are_defined_only_in_ui(self):
        sites = {}
        for path in _iter_python_files():
            for node in ast.walk(_parse(path)):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and node.name in self.JOB_LAYER_FUNCTIONS:
                    sites.setdefault(node.name, []).append(f"{_rel(path)}:{node.lineno}")
        for name in self.JOB_LAYER_FUNCTIONS:
            found = sites.get(name, [])
            self.assertTrue(found, f"作业层函数 {name} 不见了（ui.py 是它唯一的家）")
            self.assertEqual([site.split(":")[0] for site in found], ["ui.py"],
                             f"{name} 只允许在 ui.py 里定义一次，实际: {found}")

    def test_only_ui_holds_queue_command_strings(self):
        """红线第二句：`ui.py` 是唯一允许碰 `sbatch` 的地方。

        判据是"把队列命令名写成字符串常量"（那才是拿去执行的命令）；
        测试文件有意排除——离线回归正是靠把这些命令指向 stub 来走真实提交路径。
        """
        offenders = []
        for path in _iter_python_files(include_tests=False):
            rel = _rel(path)
            if rel == "ui.py":
                continue
            for node in ast.walk(_parse(path)):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                        and node.value.strip() in self.SLURM_COMMAND_STRINGS:
                    offenders.append(f"{rel}:{node.lineno}: {node.value.strip()!r}")
        self.assertEqual(
            offenders, [],
            "除 ui.py 外还有模块持有队列命令字符串（红线：ui.py 是唯一允许碰 sbatch 的地方）:\n  "
            + "\n  ".join(offenders))

    # ------------------------------------------------------------------
    # 红线 1：core 的依赖方向（不许向上 import）
    # ------------------------------------------------------------------
    def test_core_does_not_import_upward_layers(self):
        offenders = []
        for path in sorted(CORE.rglob("*.py")):
            rel = _rel(path)
            for node in ast.walk(_parse(path)):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = ([node.module] if node.module else []) \
                        + [alias.name for alias in node.names]
                else:
                    continue
                for module in modules:
                    root = module.split(".")[0]
                    if root in self.CORE_FORBIDDEN_IMPORT_ROOTS:
                        offenders.append(f"{rel}:{node.lineno}: import {module}（向上依赖）")
                    elif root in self.CORE_FORBIDDEN_SUBMODULES:
                        offenders.append(
                            f"{rel}:{node.lineno}: import {module}（本次拆分已移出 core）")
        self.assertEqual(
            offenders, [],
            "core/ 的依赖方向被破坏（只许向下：core 不 import flows/ase/ui/slurmgen）:\n  "
            + "\n  ".join(offenders))

    # ------------------------------------------------------------------
    # 红线 2：ui 不知道 VASP/CP2K 存在
    # ------------------------------------------------------------------
    def test_ui_has_no_domain_words(self):
        hits = []
        for lineno, line in enumerate(
                (ROOT / "ui.py").read_text(encoding="utf-8").splitlines(), 1):
            for word in self.UI_DOMAIN_WORDS:
                if word in line:
                    hits.append(f"ui.py:{lineno}: {word} | {line.strip()}")
        self.assertEqual(
            hits, [],
            f"ui.py 里出现了领域词 {self.UI_DOMAIN_WORDS}（红线：ui 不知道 VASP/CP2K 存在）:\n  "
            + "\n  ".join(hits))

    def test_core_slurm_word_is_confined_to_the_frozen_user_facing_names(self):
        """`core/` 里出现 `slurm` 字样，只允许在那几个**冻结**文件里。

        `grep -ri slurm core/` **不可能为 0**：`slurm` 是 CLI 命令名（帮助菜单文本被约束冻结）、
        `cp2k_slurm.sh` 是菜单行里的默认脚本名、`slurm_profiles` 是 spec 的用户可见选项键。
        这条断言因此不假装那个 grep 是 0，而是守住真正有用的那半句：
        **新模块一旦带上 Slurm 字样就变红**（新的 Slurm 知识不许再长进 `core/`）。
        """
        mentioned = sorted(_rel(path) for path in sorted(CORE.rglob("*.py"))
                           if "slurm" in path.read_text(encoding="utf-8").lower())
        unexpected = sorted(set(mentioned) - self.CORE_SLURM_WORD_ALLOWLIST)
        self.assertEqual(
            unexpected, [],
            "core/ 里出现了新的 `slurm` 字样（只允许冻结的用户可见名字所在的那几个文件）:\n  "
            + "\n  ".join(unexpected))

    def test_script_layer_never_submits(self):
        """脚本层只产出脚本：不 import `ui`（提交出口）也不 import `subprocess`（执行命令）。"""
        imported = set()
        for node in ast.walk(_parse(ROOT / "slurmgen.py")):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module.split(".")[0])
        forbidden = sorted(imported & {"ui", "subprocess"})
        self.assertEqual(forbidden, [],
                         f"slurmgen.py 不该 import {forbidden}（提交是 ui 的事）")


if __name__ == "__main__":
    unittest.main()
