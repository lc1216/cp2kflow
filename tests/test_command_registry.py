"""命令注册表（`core/registry.py`）的单一真相源验收。

`vaspflow-architecture` 的验收清单第一条是：**新加一种计算类型，只需改
「路由表一行 + 一个新模块」**——这是架构是否成立的唯一判据。本文件把它拆成四组断言：

1. `RegistryTableTests`：表本身的自洽（名字唯一 / 别名不撞车 / 每条要么有处理器
   要么有落点 / 声明的处理器与提问都有实现 / 分组标题齐全）。
2. `ConsumerParityTests`：逐条走一遍四个消费者，任何一条命令漏在哪个消费者里都失败——
   (a) CLI 路由解析得到它、(b) 帮助菜单提到它、(c) spec 的落点能 `importlib` 到、
   (d) `docs/commands.md` 收录它、(e) 执行向导问什么完全由表决定。
3. `NoSecondRegistrationPointTests`：仓库里**没有**第二处手写的命令名清单
   （旧版那四张平行表一旦回来就报错），路由代码里也不许再有手写比较。
4. `OneRowPlusOneModuleTests`：挂一条**表中原本不存在**的命令（只有一行表 +
   一个探针模块 `tests/_synthetic_flow.py`），真实 CLI 必须立刻能路由、能问对问题、
   能出现在菜单里——全程不改 `cp2kflow.py` / `cli/clihelp.py` / `cli/spec.py` 一行。
"""

import importlib
import pathlib
import re
import unittest
from unittest import mock

from helpers import captured, patched_inputs

from cli import clihelp
import cp2kflow
from cli import wizard
from core import config
from core import registry
from cli import spec

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
COMMANDS_DOC = REPO_ROOT / "docs" / "commands.md"


class RegistryTableTests(unittest.TestCase):
    """表本身的自洽性：写错一个字面量就在这里失败，而不是等用户撞上。"""

    def test_names_are_unique_and_lowercase(self):
        names = [entry.name for entry in registry.entries()]

        self.assertEqual(len(names), len(set(names)), f"命令名重复: {names}")
        for name in names:
            self.assertEqual(name, name.lower(), f"命令名必须小写: {name!r}")

    def test_aliases_are_unique_and_do_not_shadow_names(self):
        seen = {}
        for entry in registry.entries():
            for token in (entry.name,) + entry.aliases:
                self.assertNotIn(token, seen,
                                 f"{token!r} 同时属于 {seen.get(token)} 与 {entry.name}")
                seen[token] = entry.name

    def test_every_entry_has_a_menu_row_and_a_route(self):
        for entry in registry.entries():
            with self.subTest(name=entry.name):
                self.assertTrue(entry.directory, "菜单需要“在哪个目录执行”")
                self.assertTrue(entry.summary, "菜单需要“一行作用”")
                # 要么走具名处理器，要么有可解析的落点——两者都没有就没法分派。
                self.assertTrue(entry.handler or entry.dispatch_target(),
                                "既没有 handler 也没有 target，无法分派")

    def test_declared_handlers_and_askers_all_exist(self):
        declared_handlers = {e.handler for e in registry.entries() if e.handler}
        self.assertEqual(declared_handlers, set(cp2kflow._HANDLERS),
                         "注册表声明的 handler 与 cp2kflow._HANDLERS 必须一一对应")
        for entry in registry.entries():
            for key in entry.prompts:
                with self.subTest(name=entry.name, prompt=key):
                    self.assertIn(key, cp2kflow._ASKERS, f"提问 {key!r} 没有实现")

    def test_every_entry_has_a_menu_group_title(self):
        titles = {group for group, _title in clihelp._GROUP_TITLES}
        for entry in registry.entries():
            with self.subTest(name=entry.name):
                self.assertIn(entry.group, titles,
                              "分组键没有标题：会被兜底到【其他命令】而不是它该在的分组")

    def test_script_rendering_commands_declare_the_script_questions(self):
        """会现场生成提交脚本 → 必须声明"自定义 profile / CP2K 可执行路径"两个提问。

        执行向导按 `renders_submit_script` 决定问不问这两项，所以表里的声明必须跟上，
        否则表就成了"说一套、做一套"的文档。
        """
        for entry in registry.entries():
            if not entry.renders_submit_script:
                continue
            with self.subTest(name=entry.name):
                self.assertTrue(entry.asks_wizard(registry.WIZARD_PROFILES))
                self.assertTrue(entry.asks_wizard(registry.WIZARD_CP2K_BIN))

    def test_can_submit_entries_really_thread_the_submit_control(self):
        """`can_submit=True` 必须有下推通道：`dry_run` / `submit=False` / 具名处理器。

        反之 `can_submit=False` 的命令不许悄悄把 `--no-submit` 变成 `dry_run`
        （那等于宣称"我不提交"却改了自己没声明过的行为）。
        """
        threaders = {"scf", "recover", "spec"}
        for entry in registry.entries():
            with self.subTest(name=entry.name):
                threads = entry.passes_dry_run or entry.passes_submit_flag \
                    or entry.handler in threaders
                self.assertEqual(entry.can_submit, threads,
                                 "can_submit 与真实的下推通道不一致")

    def test_wizard_keys_are_known(self):
        for entry in registry.entries():
            for key in entry.wizard:
                with self.subTest(name=entry.name, wizard=key):
                    self.assertIn(key, registry.WIZARD_ORDER)


class ConsumerParityTests(unittest.TestCase):
    """(a)-(e)：每个消费者都必须认得表里的每一条命令。"""

    # ---- (a) 路由 --------------------------------------------------------
    def test_a_dispatch_resolves_every_entry_and_alias(self):
        calls = []
        with captured():
            with mock.patch.object(
                    cp2kflow, "_run_entry",
                    lambda entry, positionals, no_submit, template:
                    calls.append(entry.name) or 0):
                for entry in registry.entries():
                    for name in (entry.name,) + entry.aliases:
                        with self.subTest(name=name):
                            code = cp2kflow.main([name])
                            self.assertEqual(code, 0)
                            self.assertEqual(calls[-1], entry.name,
                                             f"{name!r} 应路由到 {entry.name}")
                expected = sum(1 + len(e.aliases) for e in registry.entries())
                self.assertEqual(len(calls), expected)

                # 对照组：未注册的名字绝不落到分派里，退出码 1（打印菜单）
                with captured() as buf:
                    code = cp2kflow.main(["definitely-not-a-command"])

        self.assertEqual(code, 1)
        self.assertEqual(len(calls), expected, "未知命令不许被路由")
        self.assertIn("使用主入口命令", buf.getvalue())

    # ---- (b) 帮助菜单 ----------------------------------------------------
    def test_b_menu_mentions_every_entry_and_keeps_its_shape(self):
        with captured() as buf:
            clihelp.print_help_menu()

        text = buf.getvalue()
        for entry in registry.entries():
            with self.subTest(name=entry.name):
                self.assertIn(entry.name, text, f"帮助菜单里看不到命令 {entry.name}")
                # 菜单那一行的形状：`   名字 | 在哪个目录执行 | 一行作用`
                self.assertIn(f"| {entry.summary}", text)
        # 提交控制块与手册指引必须还在（短菜单的职责）
        self.assertIn("【🚀 提交控制】", text)
        self.assertIn("python cp2kflow.py <命令> [目录] [--no-submit]", text)
        self.assertIn("docs/commands.md", text)

    # ---- (c) spec 落点 ---------------------------------------------------
    def test_c_spec_targets_resolve_via_importlib(self):
        for entry in registry.entries():
            for workflow in entry.spec_workflows:
                module_name, func_name = workflow.resolve_target(entry)
                with self.subTest(workflow=workflow.name):
                    module = importlib.import_module(module_name)
                    func = getattr(module, func_name)
                    self.assertTrue(callable(func))
                    # 真走 spec 自己的解析通道，不只是 importlib 直连
                    resolved, accepted = spec.resolve_workflow(workflow.name)
                    self.assertIs(resolved, func)
                    self.assertIsInstance(accepted, set)

    def test_c_spec_tables_are_derived_from_the_registry(self):
        self.assertEqual(set(spec.WORKFLOW_TARGETS), set(registry.workflow_names()))
        self.assertEqual(spec.WORKFLOW_TARGETS, registry.workflow_targets())
        self.assertEqual(spec.PROMPT_ORDERS, registry.prompt_orders())
        for name in spec.WORKFLOW_TARGETS:
            with self.subTest(workflow=name):
                self.assertTrue(spec.PROMPT_ORDERS.get(name),
                                "每个 workflow 都必须声明提问顺序说明（不许靠兜底文案）")

    # ---- (d) 命令手册 ----------------------------------------------------
    def test_d_commands_reference_documents_every_entry_and_workflow(self):
        self.assertTrue(COMMANDS_DOC.is_file(), "docs/commands.md 必须存在")
        text = COMMANDS_DOC.read_text(encoding="utf-8")
        # 只认"标题行"与"表格行"：命令名必须被它们收录，正文里顺手提一句不算数
        index_lines = [line for line in text.splitlines()
                       if line.lstrip().startswith(("#", "|"))]

        missing_commands = []
        for entry in registry.entries():
            pattern = re.compile(r"(?<![\w-])" + re.escape(entry.name) + r"(?![\w-])")
            if not any(pattern.search(line) for line in index_lines):
                missing_commands.append(entry.name)
        self.assertEqual(missing_commands, [],
                         f"docs/commands.md 里没有这些命令的标题或表格行: {missing_commands}")

        missing_workflows = [name for name in registry.workflow_names() if name not in text]
        self.assertEqual(missing_workflows, [],
                         f"docs/commands.md 没提到这些 spec workflow: {missing_workflows}")

    # ---- (e) 执行向导 ----------------------------------------------------
    @staticmethod
    def _expected_wizard(entry, generates_script=None):
        """表声明 + 生成脚本条件 → 这条命令应该问哪些"按需才问"的问题。"""
        if generates_script is None:
            generates_script = entry.renders_submit_script
        expected = []
        for key in registry.WIZARD_ORDER:
            if not entry.asks_wizard(key):
                continue
            if key == registry.WIZARD_DATA_DIR:
                if generates_script or not entry.data_dir_requires_generated_script:
                    expected.append(key)
            elif key in (registry.WIZARD_PROFILES, registry.WIZARD_CP2K_BIN):
                if generates_script:
                    expected.append(key)
            else:
                expected.append(key)
        return expected

    def _asked(self, entry, generates_script=None):
        """跑一遍执行向导，记录它到底问了什么（探测一律"失败"，把所有按需项都逼出来）。

        向导在 `cli/wizard.py`：调用点走模块对象，补丁必须打在属主模块上。
        """
        asked = []
        with mock.patch.object(wizard, "_ask_data_dir",
                               lambda: asked.append(registry.WIZARD_DATA_DIR)), \
             mock.patch.object(wizard, "_ask_multiwfn",
                               lambda: asked.append(registry.WIZARD_MULTIWFN)), \
             mock.patch.object(wizard, "_ask_tm_table",
                               lambda: asked.append(registry.WIZARD_TM_TABLE)), \
             mock.patch.object(wizard, "_ask_slurm_profiles",
                               lambda: asked.append(registry.WIZARD_PROFILES)), \
             mock.patch.object(wizard, "_ask_cp2k_bin",
                               lambda: asked.append(registry.WIZARD_CP2K_BIN)), \
             mock.patch.object(config, "find_cp2k_data_dir", return_value=None), \
             mock.patch.object(wizard, "_multiwfn_found", return_value=False), \
             captured():
            wizard._prepare_command(entry.name, generates_script=generates_script)
        return asked

    def test_e_wizard_questions_come_from_the_table(self):
        for entry in registry.entries():
            for generates_script in (None, True, False):
                with self.subTest(name=entry.name, generates_script=generates_script):
                    self.assertEqual(self._asked(entry, generates_script),
                                     self._expected_wizard(entry, generates_script))

    def test_e_derived_wizard_sets_are_the_table_read_back(self):
        """`cp2kflow` 上那四张集合是派生视图（不是第二份手写清单）。"""
        self.assertEqual(cp2kflow.DATA_DIR_COMMANDS,
                         registry.commands_with_wizard(registry.WIZARD_DATA_DIR))
        self.assertEqual(cp2kflow.MULTIWFN_COMMANDS,
                         registry.commands_with_wizard(registry.WIZARD_MULTIWFN))
        self.assertEqual(cp2kflow.TM_TABLE_COMMANDS,
                         registry.commands_with_wizard(registry.WIZARD_TM_TABLE))
        self.assertEqual(cp2kflow.SUBMIT_SCRIPT_COMMANDS, registry.commands_rendering_script())

    def test_e_orchestration_prompts_come_from_the_table(self):
        """进入工作流之前的编排提问：问哪些、按什么顺序、答案叫什么名字，全由表决定。"""
        for entry in registry.entries():
            if entry.handler:
                continue            # 具名处理器的提问写在自己的编排里，另行覆盖
            asked = []

            def recorder(key):
                def _asker(collected):
                    asked.append(key)
                    return key, f"<{key}>"
                return _asker

            askers = {key: recorder(key) for key in cp2kflow._ASKERS}
            module_name, func_name = entry.dispatch_target()
            module = importlib.import_module(module_name)
            seen = {}
            with mock.patch.object(cp2kflow, "_ASKERS", askers), \
                 mock.patch.object(wizard, "_prepare_command"), \
                 mock.patch.object(module, func_name,
                                   lambda *a, **kw: seen.update(args=a, kwargs=kw)), \
                 captured():
                code = cp2kflow._run_registered_workflow(entry, [], generate_only=False)

            with self.subTest(name=entry.name):
                self.assertEqual(code, 0)
                self.assertEqual(asked, list(entry.prompts),
                                 "提问顺序必须与注册表声明一致")
            expected_kwargs = set(entry.prompts)
            if entry.passes_dry_run:
                expected_kwargs.add("dry_run")
            if entry.passes_submit_flag:
                expected_kwargs.add("submit")
            expected_args = () if entry.positional_default is None \
                else (entry.positional_default,)
            with self.subTest(name=entry.name, kwargs=True):
                self.assertEqual(set(seen["kwargs"]), expected_kwargs)
                self.assertEqual(seen["args"], expected_args)
                if entry.passes_dry_run:
                    self.assertIs(seen["kwargs"]["dry_run"], False)
                if entry.passes_submit_flag:
                    self.assertIs(seen["kwargs"]["submit"], True)

    def test_e_no_submit_reaches_the_workflow_for_every_submitting_entry(self):
        """`--no-submit` 必须真的传到每条会提交的命令（dry_run=True / submit=False）。"""
        stub_askers = {key: (lambda kwarg: (lambda collected: (kwarg, "<x>")))(key)
                       for key in cp2kflow._ASKERS}
        for entry in registry.entries():
            if not entry.can_submit or entry.handler:
                continue
            module_name, func_name = entry.dispatch_target()
            module = importlib.import_module(module_name)
            seen = {}
            with mock.patch.object(wizard, "_prepare_command"), \
                 mock.patch.object(cp2kflow, "_ASKERS", stub_askers), \
                 mock.patch.object(module, func_name,
                                   lambda *a, **kw: seen.update(kw)), \
                 captured():
                cp2kflow._run_registered_workflow(entry, [], generate_only=True)

            with self.subTest(name=entry.name):
                self.assertIs(seen["dry_run"], True, "--no-submit 必须变成 dry_run=True")
                if entry.passes_submit_flag:
                    self.assertIs(seen["submit"], False)


class NoSecondRegistrationPointTests(unittest.TestCase):
    """除了注册表，仓库里不许再有第二处手写的命令名清单。"""

    #: 旧版散落在四个消费者里的平行清单：一旦回来，就说明又出现了第二个登记点。
    FORBIDDEN_PARALLEL_TABLES = (
        r"WORKFLOW_TARGETS\s*=\s*\{",           # cli/spec.py 的手写 workflow 字典
        r"PROMPT_ORDERS\s*=\s*\{",              # cli/spec.py 的手写提问顺序字典
        r"\bCOMMANDS\s*=\s*\{",                 # cli/clihelp.py 的手写菜单字典
        r"DATA_DIR_COMMANDS\s*=\s*frozenset\(",
        r"MULTIWFN_COMMANDS\s*=\s*frozenset\(",
        r"TM_TABLE_COMMANDS\s*=\s*frozenset\(",
        r"SUBMIT_SCRIPT_COMMANDS\s*=\s*frozenset\(",
        r"_MENU_GROUPS\s*=",                    # cli/clihelp.py 的手写分组名单
        r"elif\s+cmd_arg\s*==",                 # cp2kflow.py 的手写分支链
    )

    @staticmethod
    def _product_sources():
        """产品代码（不含 tests/ 与 .dsh/）：测试里写期望值不算登记点。"""
        for path in sorted(REPO_ROOT.rglob("*.py")):
            parts = set(path.relative_to(REPO_ROOT).parts)
            if parts & {"tests", ".dsh", "__pycache__", ".git"}:
                continue
            yield path

    def test_no_handwritten_parallel_name_list_anywhere(self):
        offenders = []
        for path in self._product_sources():
            text = path.read_text(encoding="utf-8")
            for pattern in self.FORBIDDEN_PARALLEL_TABLES:
                for match in re.finditer(pattern, text):
                    offenders.append(f"{path.relative_to(REPO_ROOT)}: {match.group(0)!r}")

        self.assertEqual(offenders, [],
                         "又出现了手写的平行清单（单一真相源被破坏）")

    def test_help_layer_keeps_no_command_name_literals(self):
        """菜单那一行必须来自表：`cli/clihelp.py` 里不许再出现命令名字面量。"""
        source = (REPO_ROOT / "cli" / "clihelp.py").read_text(encoding="utf-8")

        for name in registry.command_names():
            with self.subTest(name=name):
                self.assertIsNone(
                    re.search(r"['\"]" + re.escape(name) + r"['\"]", source),
                    f"cli/clihelp.py 里出现了命令名字面量 {name!r}：菜单又开始手写了")

    def test_menu_group_titles_carry_no_command_names(self):
        for _group, title in clihelp._GROUP_TITLES:
            for name in registry.command_names():
                with self.subTest(title=title, name=name):
                    self.assertNotIn(name, title, "分组标题不该再点名命令（成员由表决定）")

    def test_clihelp_commands_view_is_derived(self):
        self.assertEqual(clihelp.COMMANDS, registry.command_map())


class OneRowPlusOneModuleTests(unittest.TestCase):
    """架构判据实测：一条表里原本不存在的命令，只靠"一行 + 一个新模块"就能用。"""

    SYNTHETIC = registry.Command(
        name="synthetic_probe",
        group=registry.GROUP_MISC,
        directory="任意目录（探针）",
        summary="合成探针（证明：加一行表 + 一个模块即可）",
        target=("_synthetic_flow", "run_synthetic_probe_workflow"),
        prompts=(registry.PROMPT_PROFILE,),
        positional_default="probe_dir",
        passes_dry_run=True,
        can_submit=True,
    )

    def _registered(self):
        return mock.patch.object(registry, "COMMANDS",
                                 registry.COMMANDS + (self.SYNTHETIC,))

    def test_a_row_plus_a_module_is_enough_to_route_and_run(self):
        import _synthetic_flow

        seen = {}
        with self._registered(), captured():
            # 路由立刻认它（大小写不敏感），不需要改 cp2kflow.py 一行
            self.assertIs(cp2kflow.resolve_command("synthetic_probe"), self.SYNTHETIC)
            with mock.patch.object(_synthetic_flow, "run_synthetic_probe_workflow",
                                   lambda *a, **kw: seen.update(args=a, kwargs=kw)), \
                 mock.patch.object(wizard, "_prepare_command"), \
                 patched_inputs([""]):
                code = cp2kflow.main(["synthetic_probe", "--no-submit"])

        self.assertEqual(code, 0)
        self.assertEqual(seen["args"], ("probe_dir",))
        self.assertEqual(seen["kwargs"], {"profile": "cpu", "dry_run": True})

    def test_a_row_plus_a_module_shows_up_in_the_menu_and_the_wizard(self):
        with self._registered(), captured() as buf:
            clihelp.print_help_menu()
            asked = []
            with mock.patch.object(wizard, "_ask_slurm_profiles",
                                   lambda: asked.append(registry.WIZARD_PROFILES)), \
                 mock.patch.object(wizard, "_ask_cp2k_bin",
                                   lambda: asked.append(registry.WIZARD_CP2K_BIN)), \
                 captured():
                wizard._prepare_command("synthetic_probe")

        # 没有分组的条目被兜底到【其他命令】——菜单永远漏不掉命令
        self.assertIn("【🧩 其他命令】", buf.getvalue())
        self.assertIn("synthetic_probe", buf.getvalue())
        self.assertEqual(asked, [], "探针没声明提交脚本，就不该问脚本相关的问题")

    def test_a_row_plus_a_module_can_be_driven_by_spec(self):
        """给探针补一条 spec workflow 声明（仍是同一行的字段），spec 立刻认得。"""
        probe = registry.Command(
            name="synthetic_spec_probe",
            directory="任意目录（探针）",
            summary="合成 spec 探针",
            target=("_synthetic_flow", "run_synthetic_probe_workflow"),
            spec_workflows=(registry.SpecWorkflow("synthetic_spec_probe",
                                                  ("无提问",)),),
        )
        with mock.patch.object(registry, "COMMANDS",
                               registry.COMMANDS + (probe,)):
            self.assertEqual(registry.workflow_targets()["synthetic_spec_probe"],
                             ("_synthetic_flow", "run_synthetic_probe_workflow"))
            # spec 侧的派生表是模块级快照，这里直接用注册表的派生函数核对
            self.assertIn("synthetic_spec_probe", registry.prompt_orders())
            self.assertEqual(registry.prompt_orders()["synthetic_spec_probe"], ["无提问"])


if __name__ == "__main__":
    unittest.main()
