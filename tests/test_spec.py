"""非交互任务规格（spec）的回归：参数校验、答案序列、模板生成。"""

import json
import os
import unittest
from unittest import mock

from helpers import (
    MULTIWFN_CP2K_TEMPLATE,
    fake_cp2k_data,
    fake_multiwfn,
    captured,
    read,
    run_silently,
    write,
    workdir,
    write_multiwfn_output,
    write_poscar,
)

import cp2kflow
from core import spec


def _multiwfn_writer(cmd, stream, cwd):
    write_multiwfn_output(stream, MULTIWFN_CP2K_TEMPLATE)


class LoadSpecTests(unittest.TestCase):
    def test_missing_file(self):
        with workdir("spec-missing"):
            with self.assertRaises(spec.SpecError) as ctx:
                spec.load_spec("nope.json")

            self.assertIn("找不到 spec 文件", str(ctx.exception))

    def test_broken_json_reports_clearly(self):
        with workdir("spec-broken"):
            write("bad.json", "{ not json")

            with self.assertRaises(spec.SpecError) as ctx:
                spec.load_spec("bad.json")

            self.assertIn("JSON 解析失败", str(ctx.exception))

    def test_yaml_without_pyyaml_is_explained(self):
        with workdir("spec-yaml"):
            write("spec.yaml", "workflow: cell\n")
            try:
                import yaml  # noqa: F401
                has_yaml = True
            except ImportError:
                has_yaml = False

            if has_yaml:
                self.assertEqual(spec.load_spec("spec.yaml"), {"workflow": "cell"})
            else:
                with self.assertRaises(spec.SpecError) as ctx:
                    spec.load_spec("spec.yaml")
                self.assertIn("PyYAML", str(ctx.exception))

    def test_json_roundtrip(self):
        with workdir("spec-json"):
            write("spec.json", json.dumps({"workflow": "geo", "answers": []}))

            self.assertEqual(spec.load_spec("spec.json")["workflow"], "geo")


class ValidationTests(unittest.TestCase):
    def test_unknown_workflow_lists_choices(self):
        with self.assertRaises(spec.SpecError) as ctx:
            spec.run_spec({"workflow": "nope"})

        message = str(ctx.exception)
        self.assertIn("未支持的 workflow", message)
        self.assertIn("cell", message)

    def test_unknown_option_names_accepted_params(self):
        with self.assertRaises(spec.SpecError) as ctx:
            spec.run_spec({"workflow": "cell", "options": {"spinn": True}})

        message = str(ctx.exception)
        self.assertIn("不接受这些参数", message)
        self.assertIn("spin", message)

    def test_unknown_top_level_field(self):
        with self.assertRaises(spec.SpecError) as ctx:
            spec.run_spec({"workflow": "cell", "answer": []})

        self.assertIn("未知字段", str(ctx.exception))

    def test_insufficient_answers_names_the_prompt(self):
        with workdir("spec-short"):
            with fake_cp2k_data(), fake_multiwfn(_multiwfn_writer):
                write_poscar("POSCAR", cell=5.0)
                with self.assertRaises(spec.SpecError) as ctx:
                    # 前三条（协议集 / 净电荷 CHARGE / 自旋多重度）给了答案，
                    # 第 4 条"是否直接沿用 MAG/U 默认值"故意不给 → 报错必须点出这一条
                    run_silently(spec.run_spec, {"workflow": "cell", "options": {"spin": True},
                                                 "answers": ["1", "", ""]})

                self.assertIn("answers 不足", str(ctx.exception))
                self.assertIn("是否直接沿用", str(ctx.exception))   # 第 4 条提问原文


class RunSpecTests(unittest.TestCase):
    #: cell 的提问序列：协议集 / 净电荷 CHARGE（回车）/ 自旋多重度 MULTIPLICITY（回车）
    #: / MAG-U / MAX_ITER / TRUST_RADIUS / EPS_SCF / MAX_SCF / SCF 算法 / OT 加速器 / 收敛力
    #: （spin 由 options 锁定，故少一条提问）
    CELL_ANSWERS = ["1", "", "", "", "", "", "", "", "1", "1", ""]

    def test_cell_runs_non_interactively(self):
        with workdir("spec-cell"):
            with fake_cp2k_data(), fake_multiwfn(_multiwfn_writer):
                write_poscar("POSCAR", cell=5.0)
                _, output = run_silently(
                    spec.run_spec,
                    {"workflow": "cell", "options": {"spin": True},
                     "answers": self.CELL_ANSWERS})

            self.assertIn("workflow = cell", output)
            self.assertIn("[spec]", output)                 # 每条应答都回显，便于审计
            inp = read("cell_opt.inp")
            self.assertIn("RUN_TYPE CELL_OPT", inp)
            self.assertIn("CELL_OPT", inp)

    def test_spec_file_end_to_end(self):
        with workdir("spec-file"):
            with fake_cp2k_data(), fake_multiwfn(_multiwfn_writer):
                write_poscar("POSCAR", cell=5.0)
                write("job.json", json.dumps({
                    "workflow": "cell",
                    "description": "测试用",
                    "options": {"spin": True},
                    "answers": self.CELL_ANSWERS,
                }))
                run_silently(spec.run_spec_file, "job.json")

            self.assertTrue(os.path.exists("cell_opt.inp"))

    def test_absent_workflow_key_is_reported(self):
        with self.assertRaises(spec.SpecError) as ctx:
            spec.run_spec({"options": {}, "answers": []})

        self.assertIn("未支持的 workflow", str(ctx.exception))

    def test_no_submit_injects_dry_run_only_where_supported(self):
        """`spec <规格> --no-submit` 把 dry_run=True 注入接受它的 workflow。

        接受不了 `dry_run` 的 workflow（如 cell，本来就不提交作业）不受影响；
        规格文件里显式写了的 `dry_run` 优先，不被命令行覆盖。
        """
        seen = []

        def fake_workflow(**kwargs):
            seen.append(kwargs)

        def fake_resolve(workflow):
            accepted = {"target_dir", "dry_run"} if workflow == "with_dry" else {"target_dir"}
            return fake_workflow, accepted

        with mock.patch.object(spec, "resolve_workflow", fake_resolve), captured():
            spec.run_spec({"workflow": "with_dry", "answers": []}, dry_run=True)
            spec.run_spec({"workflow": "without_dry", "answers": []}, dry_run=True)
            spec.run_spec({"workflow": "with_dry", "answers": []})
            spec.run_spec({"workflow": "with_dry", "options": {"dry_run": False},
                           "answers": []}, dry_run=True)

        self.assertIs(seen[0]["dry_run"], True)
        self.assertNotIn("dry_run", seen[1])
        self.assertNotIn("dry_run", seen[2])
        self.assertIs(seen[3]["dry_run"], False, "规格里显式写的 dry_run 优先")


class TemplateTests(unittest.TestCase):
    def test_template_lists_params_and_prompt_order(self):
        template = spec.build_template("neb")

        self.assertEqual(template["workflow"], "neb")
        self.assertIn("base_dir", template["options"])
        self.assertIn("ci_neb", template["options"])
        self.assertTrue(any("CI-NEB" in line for line in template["_prompt_order"]))

    def test_template_covers_every_documented_workflow(self):
        for workflow in spec.WORKFLOW_TARGETS:
            template = spec.build_template(workflow)
            self.assertEqual(template["workflow"], workflow)
            self.assertIn("_prompt_order", template)
            # 提问顺序说明必须真的由该 workflow 声明（不许靠"未收录"兜底文案）
            self.assertTrue(template["_prompt_order"],
                            f"{workflow} 没声明提问顺序说明")
            for line in template["_prompt_order"]:
                self.assertIsInstance(line, str)
                self.assertTrue(line.strip())

    def test_workflow_tables_are_derived_from_the_command_registry(self):
        """`WORKFLOW_TARGETS` / `PROMPT_ORDERS` 从命令注册表派生，不另抄一份。

        这条是"加一条命令不必改 spec"的判据：注册表那一行改了，spec 立刻跟着变。
        """
        from core import registry

        self.assertEqual(spec.WORKFLOW_TARGETS, registry.workflow_targets())
        self.assertEqual(spec.PROMPT_ORDERS, registry.prompt_orders())
        self.assertEqual(set(spec.WORKFLOW_TARGETS), set(registry.workflow_names()))

    def test_cli_prints_template(self):
        with captured() as buf:
            # main() 的 argv 不含程序名（与 sys.argv[1:] 一致）
            code = cp2kflow.main(["spec", "--template", "cell"])

        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["workflow"], "cell")


if __name__ == "__main__":
    unittest.main()
