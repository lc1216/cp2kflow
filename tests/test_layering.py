"""分层红线常驻守卫（skill `vaspflow-architecture` 的两条红牌）。

逐字引用（`.dsh/skills/vaspflow-architecture/SKILL.md`）：

    > `core` 不知道 Slurm 存在；`ui` 不知道 VASP/CP2K 存在
    > `ui.py` 是唯一允许碰 `sbatch` 的地方

九组机械断言（每组都写明"为什么这样写"与已知例外）：

1. `core/` 里没有任何队列命令（sbatch/squeue/sacct）——红线第一句的文本形态；
2. 作业层公开函数只在 `ui.py` 里定义（`ast` 扫全仓），且各**只有一处**定义；
3. `core/` 不 import `flows` / `ase` / `ui` / `slurmgen`，也不把本次拆分移出去的
   `slurm` / `scf_guard` / `recovery` 再 import 回来（那等于把红线撤销），
   也不 import 入口层（`cli` 包，或它里面那几个模块名 `spec` / `handlers` / `wizard` /
   `cli_args` / `clihelp`）与 `cp2kflow`——那同样是向上依赖；
4. `core/` 里**一个 `import_module` 都没有**（连 `importlib` 都不许 import）：
   动态加载 `flows.*` 的非交互 spec 编排属于入口层，留在 `core/` 会让静态上干净的
   `core/` 在运行期照样依赖 `flows`，而第 3 条的 `ast` 扫描看不到那条通路；
5. `core/` 里剩下的 `flows` 字样只能是**注册表的数据字符串**
   （`Command.target` / `SpecWorkflow.target` 里的 `"flows.xxx"`）、注册表字段名
   `spec_workflows` 或文档措辞——任何 import / 动态加载都是 bug，不是例外；
6. 动态加载的落点断言：`importlib.import_module` 必须出现在**入口层的 `cli/spec.py`**
   （"spec 运行器"的职责），且 `cli/spec.py` 只许静态 import `core`，不许静态 import `flows`；
7. `ui.py` 里不出现 CP2K/VASP 领域词（**大小写敏感**，词表见 `UI_DOMAIN_WORDS`）；
8. 除 `ui.py` 外，产品代码里不出现"要执行的队列命令"字符串常量——红线第二句
   （**生成** `#SBATCH` 是脚本层的事，**执行** sbatch 才是 `ui` 的事，两者用
   "字符串常量"这个判据分开：`slurmgen._sbatch()` 是函数名，不是命令字符串）；
9. 脚本层（`slurmgen.py`）不 import `ui` / `subprocess`：它只产出脚本，不提交作业。

已知例外（刻意写在这里，而不是靠放宽断言掩盖）：

* `core/registry.py` 被任务约束冻结（"Do not change ... the registry"），其中 323 行的
  **注释**里有字面量 `sbatch`。因此第 1 条的豁免**只对 `registry.py` 的注释行**生效：
  它的任何代码行、以及其它任何 `core/` 文件的注释行出现这三个词，都会立刻变红。
* `ui.py` 里 `NEB` / `AIMD` 各出现一次，且只在**既有的 `daemonize` 文档字符串**里
  点名"哪些调用方用得上守护"，既不是领域逻辑、也不是用户可见文案，故第 7 条不含
  这两个词；`OT` 只是 Slurm 状态 `OUT_OF_MEMORY` 的子串，同理不入表。

（历史：`core/spec.py` 曾经用 `importlib.import_module("flows.…")` 动态加载工作流，
是唯一一条静态扫描看不见的 `core → flows` 通路，当时只能写成"已知例外"。该文件先搬到
仓库根 `spec.py`，再随 CLI 支撑一起收进 `cli/spec.py`，例外随之删除——第 4/5/6 条现在
把这层意思写成了断言。）
"""

import ast
import io
import pathlib
import re
import tokenize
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


def _docstring_nodes(tree):
    """模块/类/函数 docstring 对应的字符串常量节点 id 集合。

    判据要区分"数据字符串"（`target=("flows.opt", …)`，注册表唯一真相源）与
    "文档措辞"（docstring 里解释分层时提到的 `flows/`）——前者受管，后者只是散文。
    """
    ids = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                 ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", None)
        if body and isinstance(body[0], ast.Expr) \
                and isinstance(body[0].value, ast.Constant) \
                and isinstance(body[0].value.value, str):
            ids.add(id(body[0].value))
    return ids


def _core_flows_report():
    """`grep -rni flows core/` 的落点分类：返回 (可解释的落点报告, 说不通的落点)。

    每一处落点都必须能归入下面某一类（报告里逐条回显判据）：
    * 注册表**数据字符串** `"flows.xxx"`（命令落点声明，唯一真相源）；
    * 注册表字段/函数名 `spec_workflows`（标识符里恰好含 `flows`）；
    * docstring 或注释里的文档措辞。
    其余（import 语句、非注册表的字符串、别的标识符）都是 bug。
    """
    allowed_identifiers = {"spec_workflows"}
    report = []
    offenders = []

    for path in sorted(CORE.rglob("*.py")):
        rel = _rel(path)
        text = path.read_text(encoding="utf-8")
        tree = _parse(path)
        docstrings = _docstring_nodes(tree)

        # (1) 字符串常量：docstring 是措辞；其余只许是注册表里的 "flows.xxx"
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            if "flows" not in node.value.lower():
                continue
            if id(node) in docstrings:
                report.append(f"{rel}:{node.lineno}: docstring 措辞")
            elif rel == "core/registry.py" \
                    and re.fullmatch(r"flows(\.[A-Za-z_]\w*)+", node.value):
                report.append(f"{rel}:{node.lineno}: 注册表数据字符串 {node.value!r}")
            else:
                offenders.append(f"{rel}:{node.lineno}: 非注册表字符串 {node.value!r}")

        # (2) import 语句：静态依赖一律违规（红线第 3 条）
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = ([node.module] if node.module else []) \
                    + [alias.name for alias in node.names]
            else:
                continue
            for name in names:
                if "flows" in name.lower():
                    offenders.append(f"{rel}:{node.lineno}: import {name}")

        # (3) 代码正文与注释：注释是措辞；代码里剩下的只许是注册表字段名
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if "flows" not in token.string.lower():
                continue
            if token.type == tokenize.COMMENT:
                report.append(f"{rel}:{token.start[0]}: 注释措辞")
            elif token.type == tokenize.NAME:
                if token.string in allowed_identifiers:
                    report.append(f"{rel}:{token.start[0]}: 注册表字段名 {token.string!r}")
                else:
                    offenders.append(f"{rel}:{token.start[0]}: 标识符 {token.string!r}")

    return report, offenders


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

    #: `core/` 不许 import 的上层模块（红线 + skill 的分层规则 1）。
    #: `cli` 是入口层包：`core/` 反向依赖它同样是向上依赖（`cli/` 里必须引用 `flows.*`，
    #: 所以那条通路一旦打通，"core 不依赖 flows"就只是字面上成立）。
    CORE_FORBIDDEN_IMPORT_ROOTS = ("flows", "ase", "ui", "slurmgen", "cli")

    #: 入口层模块名：`core/` 也不许 import 它们（旧落点在仓库根，现已收进 `cli/`，
    #: 模块名本身仍是禁词——`from cli import spec` 由上面的 `cli` 根挡下，
    #: 这里挡住任何**绕过包名**的残留写法）。
    #: `spec` 就是从 `core/` 搬出来的那个（它动态加载 `flows.*`），
    #: 这条把"反向依赖入口层"也钉死——否则那条通路可以换个方向回来。
    CORE_FORBIDDEN_ENTRY_MODULES = ("spec", "handlers", "wizard", "cli_args",
                                    "clihelp", "cp2kflow")

    #: 本次拆分从 `core/` 移出去的模块：`core/` 再 import 回来就是把红线撤销
    CORE_FORBIDDEN_SUBMODULES = ("slurm", "slurmgen", "scf_guard", "recovery")

    #: 动态加载 workflow 的落点：入口层的 `cli/spec.py`（不是 `core/`）。
    DYNAMIC_LOADER_MODULE = "cli/spec.py"

    #: `ui.py` 里不许出现的领域词（**大小写敏感**：默认脚本名 `cp2k_slurm.sh` 是小写，
    #: 用大小写不敏感的方式检查会误报——skill 验收清单里专门点了这条）
    UI_DOMAIN_WORDS = ("CP2K", "VASP", "SCF", "CONTCAR", "POSCAR", "POTCAR",
                       "INCAR", "KPOINTS", "WAVECAR", "CHGCAR", "MULTIWFN")

    #: "要执行的队列命令"的字符串常量（生成 `#SBATCH` 不算，执行才算）
    SLURM_COMMAND_STRINGS = {"sbatch", "squeue", "sacct", "scancel"}

    #: `core/` 里允许提到 `slurm` 字样的文件——全是**冻结的用户可见名字**：
    #: `core/registry.py` 的命令名 `slurm` 与菜单行 `cp2k_slurm.sh`（帮助菜单文本被冻结）、
    #: `core/config.py` 的运行时选项名 `slurm_profiles`（spec 的用户可见键）、
    #: `core/__init__.py` 的分层说明。spec 运行器搬去入口层后，这里不再包含任何
    #: `core/spec.py`（该文件已不存在）。
    CORE_SLURM_WORD_ALLOWLIST = {
        "core/__init__.py",
        "core/config.py",
        "core/registry.py",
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
                    elif root in self.CORE_FORBIDDEN_ENTRY_MODULES:
                        offenders.append(
                            f"{rel}:{node.lineno}: import {module}"
                            f"（入口层模块，core 不许反向依赖）")
        self.assertEqual(
            offenders, [],
            "core/ 的依赖方向被破坏（只许向下：core 不 import flows/ase/ui/slurmgen，"
            "也不 import 入口层 cli/ 与它的模块名）:\n  "
            + "\n  ".join(offenders))

    # ------------------------------------------------------------------
    # 红线 1（续）：core 里没有动态加载 —— 那条通路搬去了入口层 cli/spec.py
    # ------------------------------------------------------------------
    def test_core_has_no_import_module(self):
        """`core/` 里一个 `import_module` 都没有（连注释里都不许出现）。

        为什么必须红：`importlib.import_module("flows.xxx")` 是静态 import 扫描看不见的
        依赖，会让"core 不依赖 flows"变成一句只在字面上成立的话。动态加载 workflow 是
        **编排**（读规格 → 解析注册表 → 运行），不是基础设施，故落点在入口层 `cli/spec.py`。
        """
        offenders = []
        for path in sorted(CORE.rglob("*.py")):
            rel = _rel(path)
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "import_module" in line:
                    offenders.append(f"{rel}:{lineno}: {line.strip()}")
        self.assertEqual(
            offenders, [],
            "core/ 里出现了 import_module（动态加载 workflow 的落点是入口层 cli/spec.py）:\n  "
            + "\n  ".join(offenders))

    def test_core_has_no_importlib(self):
        """`importlib` 在 `core/` 里没有别的用途：出现即说明有人绕路做动态加载。"""
        offenders = []
        for path in sorted(CORE.rglob("*.py")):
            rel = _rel(path)
            for node in ast.walk(_parse(path)):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                else:
                    continue
                for name in names:
                    if name.split(".")[0] == "importlib":
                        offenders.append(f"{rel}:{node.lineno}: import {name}")
        self.assertEqual(
            offenders, [],
            "core/ 里 import 了 importlib（动态加载属于入口层 cli/spec.py）:\n  "
            + "\n  ".join(offenders))

    def test_dynamic_workflow_loader_lives_in_the_cli_spec_module(self):
        """动态加载 workflow 的落点：**入口层 `cli/spec.py`**（不是 `core/`）。

        这是把 `core/spec.py` 搬出来、再随 CLI 支撑一起收进 `cli/` 的目的本身：
        `core/` 从此既没有静态 import、也没有动态 import 通向 `flows`，
        那条静态守卫扫不到的通路彻底消失。
        """
        loader = ROOT / self.DYNAMIC_LOADER_MODULE
        self.assertTrue(loader.is_file(),
                        "spec 运行器必须在入口层 cli/spec.py（core/spec.py 已删除）")
        source = loader.read_text(encoding="utf-8")
        self.assertIn("importlib.import_module(", source,
                      "cli/spec.py 必须是动态加载 workflow 的那一处")

        imported = set()
        for node in ast.walk(_parse(loader)):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        # 注册表仍是落点的唯一真相源：cli/spec.py 只许**向下**静态依赖 core
        self.assertIn("core", imported, "cli/spec.py 的 workflow 落点必须来自 core.registry")
        self.assertNotIn("flows", imported,
                         "cli/spec.py 只许动态加载 flows.*，不许静态 import")

    def test_core_flows_mentions_are_registry_data_strings_only(self):
        """`grep -rni flows core/` 的每一处落点都必须能解释（判据逐条回显在报告里）。

        `flows` 在 `core/` **不可能为 0**：注册表把"命令落到哪个工作流模块"写成数据
        字符串（`target=("flows.opt", …)`），字段名 `spec_workflows` 里也含 `flows`。
        这条不假装 grep 为 0，而是把每一处落点分类：注册表数据字符串 / 注册表字段名 /
        文档措辞都算可解释；**import 语句、非注册表的字符串、别的标识符都是 bug**。
        """
        report, offenders = _core_flows_report()

        # 非空断言：判据一旦失效（比如扫描路径写错），这条守卫不许静默通过
        self.assertTrue(report, "flows 落点报告为空——守卫的扫描判据失效了")
        self.assertEqual(
            offenders, [],
            "core/ 里出现了说不通的 `flows` 落点（只许注册表数据字符串 / 字段名 / 文档）:\n  "
            + "\n  ".join(offenders)
            + "\n\n已解释的落点（grep -rni flows core/ 的逐条判据）:\n  "
            + "\n  ".join(report))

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
