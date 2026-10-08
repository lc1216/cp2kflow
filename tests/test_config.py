"""配置层回归：CP2K data 目录自动探测、基组解析、TM 表、价电子补全、Multiwfn 命令。

⚠️ 用户可见的 8 个环境变量已取消：这里的覆盖测试一律改用新的运行时选项 API
（`config.set_runtime_option` / `runtime_option` / `clear_runtime_options`），
并额外守住"设了已取消的环境变量也不再被读取"这条底线。
"""

import json
import os
import unittest
from unittest import mock

from core import config

from helpers import RuntimeOptionIsolationMixin, TMP_ROOT, workdir, write


def _make_data_dir(name, files=("BASIS_MOLOPT", "POTENTIAL", "BASIS_MOLOPT_UZH", "POTENTIAL_UZH")):
    root = os.path.join(TMP_ROOT, name)
    os.makedirs(root, exist_ok=True)
    for fname in files:
        with open(os.path.join(root, fname), "w", encoding="utf-8") as fh:
            fh.write("# fake\n")
    return root


class RuntimeOptionTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    """取代环境变量的运行时选项 API：设置/读取/清除/未知名字。"""

    def test_set_read_clear_roundtrip(self):
        self.assertIsNone(config.runtime_option("data_dir"))

        previous = config.set_runtime_option("data_dir", "/opt/cp2k/data")
        self.assertIsNone(previous)
        self.assertEqual(config.runtime_option("data_dir"), "/opt/cp2k/data")

        # 返回值就是"原值"，调用方据此恢复现场
        self.assertEqual(config.set_runtime_option("data_dir", "/other"), "/opt/cp2k/data")

        config.clear_runtime_options()
        self.assertIsNone(config.runtime_option("data_dir"))

    def test_option_names_are_exactly_the_migrated_controls(self):
        self.assertEqual(
            set(config.RUNTIME_OPTION_NAMES),
            {"data_dir", "multiwfn", "walltime", "tm_table", "slurm_profiles", "cp2k_bin"},
            "运行时选项必须与'取消环境变量'迁移清单一一对应（CP2KFLOW_DEBUG 已彻底取消，"
            "legacy_poscar 走 spec 的 options）")

    def test_unknown_option_name_is_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            config.set_runtime_option("data_dirr", "/x")

        self.assertIn("data_dirr", str(ctx.exception))
        with self.assertRaises(ValueError):
            config.runtime_option("nope")

    def test_snapshot_restore(self):
        config.set_runtime_option("multiwfn", "/opt/Multiwfn")
        snapshot = config.runtime_options_snapshot()
        config.clear_runtime_options()
        config.restore_runtime_options(snapshot)

        self.assertEqual(config.runtime_option("multiwfn"), "/opt/Multiwfn")

    def test_cancelled_env_vars_are_listed_for_the_loud_notice(self):
        """8 个已取消的变量都必须在那张"大声点名"的对照表里（一个都不能漏）。"""
        self.assertEqual(
            set(config.CANCELLED_ENV_VARS),
            {"CP2KFLOW_DATA_DIR", "CP2K_DATA_DIR", "CP2KFLOW_MULTIWFN", "CP2KFLOW_WALLTIME",
             "CP2KFLOW_TM_TABLE", "CP2KFLOW_SLURM_PROFILES", "CP2KFLOW_DEBUG",
             "CP2KFLOW_LEGACY_POSCAR", "CP2KFLOW_CP2K_BIN"})
        for name, hint in config.CANCELLED_ENV_VARS.items():
            self.assertTrue(hint.strip(), f"{name} 的迁移提示不能为空")


class DataDirDiscoveryTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    def test_explicit_candidates(self):
        root = _make_data_dir("cfg-explicit")

        self.assertEqual(config.find_cp2k_data_dir(candidates=[root]), root)
        self.assertIsNone(config.find_cp2k_data_dir(candidates=[os.path.join(TMP_ROOT, "nope")]))

    def test_runtime_option_has_priority(self):
        root = _make_data_dir("cfg-env")
        config.set_runtime_option("data_dir", root)

        self.assertEqual(config.find_cp2k_data_dir(), root)
        self.assertEqual(config.data_dir_candidates()[0], root)

    def test_cancelled_env_var_is_ignored(self):
        """CP2KFLOW_DATA_DIR / CP2K_DATA_DIR 已取消：设了也不生效（只在大声点名里出现）。"""
        root = _make_data_dir("cfg-cancelled-env")
        with mock.patch.dict(os.environ, {"CP2KFLOW_DATA_DIR": root, "CP2K_DATA_DIR": root}):
            self.assertNotIn(root, config.data_dir_candidates())
            self.assertNotEqual(config.find_cp2k_data_dir(), root)


class BasisResolutionTests(unittest.TestCase):
    def test_uzh_and_gth_names(self):
        root = _make_data_dir("cfg-basis")

        basis, potential = config.resolve_basis_files("uzh", data_dir=root)
        self.assertTrue(basis.endswith("BASIS_MOLOPT_UZH"))
        self.assertTrue(potential.endswith("POTENTIAL_UZH"))

        basis, potential = config.resolve_basis_files("gth", data_dir=root)
        self.assertTrue(basis.endswith(os.sep + "BASIS_MOLOPT"))
        self.assertTrue(potential.endswith(os.sep + "POTENTIAL"))

    def test_missing_directory_gives_actionable_error(self):
        with self.assertRaises(config.ConfigError) as ctx:
            config.resolve_basis_files("uzh", candidates=[os.path.join(TMP_ROOT, "absent")])

        message = str(ctx.exception)
        # 新通道：交互提问 / spec options / 运行时选项 API
        self.assertIn("options.data_dir", message)
        self.assertIn("set_runtime_option", message)
        # 已取消的环境变量必须被点名为"不再被读取"（而不是继续被广告成修法）
        self.assertIn("CP2KFLOW_DATA_DIR", message)
        self.assertIn("CP2K_DATA_DIR", message)
        self.assertIn("不再被读取", message)

    def test_partial_directory_reports_missing_file(self):
        root = _make_data_dir("cfg-partial", files=("BASIS_MOLOPT_UZH",))

        with self.assertRaises(config.ConfigError) as ctx:
            config.resolve_basis_files("uzh", data_dir=root)

        self.assertIn("POTENTIAL_UZH", str(ctx.exception))


class TransitionMetalTableTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    def test_defaults_are_copied_not_shared(self):
        table = config.transition_metal_table()
        table["FE"]["MAG"] = 99.0

        self.assertEqual(config.DEFAULT_TM_TABLE["FE"]["MAG"], 4.0)
        self.assertEqual(config.transition_metal_table()["FE"]["MAG"], 4.0)

    def test_json_override_merges(self):
        with workdir("cfg-tm"):
            write("tm.json", json.dumps({"Fe": {"U": 4.2}, "Nb": {"MAG": 1.0, "U": 1.0}}))
            config.set_runtime_option("tm_table", os.path.abspath("tm.json"))
            table = config.transition_metal_table()

            self.assertEqual(table["FE"]["U"], 4.2)
            self.assertEqual(table["FE"]["MAG"], 4.0)      # 未覆盖的字段保留默认
            self.assertEqual(table["NB"]["MAG"], 1.0)

    def test_broken_json_falls_back(self):
        with workdir("cfg-tm-bad"):
            write("tm.json", "{not json")
            config.set_runtime_option("tm_table", os.path.abspath("tm.json"))
            table = config.transition_metal_table()

            self.assertEqual(table["FE"]["MAG"], 4.0)

    def test_cancelled_env_var_is_ignored(self):
        """CP2KFLOW_TM_TABLE 已取消：设了也不生效，仍用内置默认表。"""
        with workdir("cfg-tm-cancelled"):
            write("tm.json", json.dumps({"Fe": {"U": 9.9}}))
            with mock.patch.dict(os.environ, {"CP2KFLOW_TM_TABLE": os.path.abspath("tm.json")}):
                table = config.transition_metal_table()

            self.assertEqual(table["FE"]["U"], 3.0)        # 内置默认值，未被 JSON 覆盖


class PotentialValenceTests(unittest.TestCase):
    POTENTIAL = """# fake POTENTIAL
Fe GTH-PBE-q16
Fe GTH-PBE-q16 GTH-PBE-q8
Cl GTH-PBE-q7
Na GTH-PBE-q9  GTH-PBE-q1
# comment only
"""

    def test_parse_takes_first_q_per_element(self):
        with workdir("cfg-pot"):
            write("POTENTIAL", self.POTENTIAL)
            table = config.parse_potential_valence(os.path.abspath("POTENTIAL"))

        self.assertEqual(table["FE"], 16)
        self.assertEqual(table["CL"], 7)
        self.assertEqual(table["NA"], 9)

    def test_fill_missing_valence_only_touches_unknown(self):
        from flows.common import KindInfo

        with workdir("cfg-pot-fill"):
            write("POTENTIAL", self.POTENTIAL)
            kinds = {"FE": KindInfo("FE"), "CL": KindInfo("CL", q=7), "XX": KindInfo("XX")}
            filled = config.fill_missing_valence(kinds, os.path.abspath("POTENTIAL"))

        self.assertEqual(filled, ["FE"])            # XX 不在 POTENTIAL 里
        self.assertEqual(kinds["FE"].q, 16)
        self.assertEqual(kinds["CL"].q, 7)

    def test_nonexistent_file_is_safe(self):
        self.assertEqual(config.parse_potential_valence(os.path.join(TMP_ROOT, "nope")), {})


class MiscConfigTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    def test_multiwfn_command_override(self):
        config.set_runtime_option("multiwfn", "/opt/Multiwfn/bin/Multiwfn")

        self.assertEqual(config.multiwfn_command(), "/opt/Multiwfn/bin/Multiwfn")
        config.set_runtime_option("multiwfn", None)
        self.assertEqual(config.multiwfn_command(), "Multiwfn")

    def test_default_walltime_override(self):
        config.set_runtime_option("walltime", "24:00:00")

        self.assertEqual(config.default_walltime(), "24:00:00")
        config.set_runtime_option("walltime", None)
        self.assertEqual(config.default_walltime(), "120:00:00")

    def test_cancelled_env_vars_do_not_change_defaults(self):
        """CP2KFLOW_MULTIWFN / CP2KFLOW_WALLTIME 已取消：设了也不生效。"""
        env = {"CP2KFLOW_MULTIWFN": "/opt/Multiwfn/bin/Multiwfn",
               "CP2KFLOW_WALLTIME": "24:00:00"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(config.multiwfn_command(), "Multiwfn")
            self.assertEqual(config.default_walltime(), "120:00:00")

    def test_load_inherited_config_uses_potential_file_for_valence(self):
        """BASIS_SET 缺 -qN 时，load_inherited_config 应回落到 POTENTIAL 文件。"""
        from flows.common import load_inherited_config

        with workdir("cfg-inherit"):
            write("POTENTIAL", "Fe GTH-PBE-q16\nCl GTH-PBE-q7\n")
            inp = [
                "&DFT\n",
                "  POTENTIAL_FILE_NAME  %s\n" % os.path.abspath("POTENTIAL"),
                "&END DFT\n",
                "&KIND Fe\n", "  BASIS_SET DZVP-MOLOPT-PBE-GTH\n", "&END KIND\n",
                "&KIND Cl\n", "  BASIS_SET DZVP-MOLOPT-PBE-GTH-q7\n", "&END KIND\n",
            ]
            cfg = load_inherited_config(inp)

        self.assertEqual(cfg.kinds["FE"].q, 16)     # 由 POTENTIAL 补上
        self.assertEqual(cfg.kinds["CL"].q, 7)      # 由 BASIS_SET 直接读到


if __name__ == "__main__":
    unittest.main()
