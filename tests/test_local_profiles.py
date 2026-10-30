"""本地 profile 文件（自动读取）回归：用户级 / 目录级 / 显式 JSON 的字段级合并。

现场需求：集群的 `debug` 分区跑在登录节点、限制与内置默认不同；每次重跑 `slurm`
都会覆盖手工 `vim` 过的 `cp2k_slurm.sh`。因此设置必须能写进**工具会自动读取**的 JSON：
  - 用户级 `<配置目录>/cp2kflow/profiles.json`（全局）；
  - 目录级 `<目标目录>/cp2kflow.profiles.json`（只影响这个算例）。

本文件同时钉死三件事：
  1. 优先级：内置 < 用户级 < 目录级 < 显式 `slurm_profiles`；合并且**按字段**；
  2. 来源可见：每个加载的文件打印一行 `➔ [profile] 已加载 <绝对路径>（覆盖/新增: ...）`；
  3. 严格校验：未知字段 / 未知结构 / 坏 JSON 一律报错（消息带路径 + 合法字段），
     绝不静默回退到内置值。

所有用例都在 `tests/_tmp` 的临时工作目录里跑；用户级路径由
`slurmgen.user_profiles_path` 打补丁，绝不读写真实配置目录。
"""

import json
import os
import unittest
from dataclasses import replace
from unittest import mock

import slurmgen
from cli import handlers, wizard
from core import config

from helpers import (TMP_ROOT, RuntimeOptionIsolationMixin, captured, fake_cp2k_data,
                     patched_inputs, read, workdir, write)


#: `slurm` 生成器的五个提问（profile / 输入 / 输出 / 作业名 / 只打印）全回车。
SLURM_ENTER_ANSWERS = ["", "", "", "", ""]


def _user_file(root, data):
    """在 root 下写一份用户级 profile 文件并返回绝对路径（不触碰真实配置目录）。"""
    path = os.path.join(root, "config", "cp2kflow", "profiles.json")
    write(path, json.dumps(data))
    return os.path.abspath(path)


def _dir_file(target_dir, data):
    """在目标目录下写 `cp2kflow.profiles.json` 并返回绝对路径。"""
    path = os.path.join(target_dir, slurmgen.LOCAL_PROFILES_NAME)
    write(path, json.dumps(data))
    return os.path.abspath(path)


class LocalProfileTestCase(RuntimeOptionIsolationMixin, unittest.TestCase):
    """公共夹具：用户级路径默认指向不存在的文件；运行时选项用例间自动恢复。"""

    def setUp(self):
        # 先起补丁再 super()：混入类的 setUp 只做运行时选项快照，顺序不影响。
        self._user_patch = mock.patch.object(
            slurmgen, "user_profiles_path",
            return_value=os.path.join(TMP_ROOT, "no-user-profiles.json"))
        self._user_patch.start()
        super().setUp()

    def tearDown(self):
        try:
            super().tearDown()
        finally:
            self._user_patch.stop()

    @staticmethod
    def use_user_file(path):
        return mock.patch.object(slurmgen, "user_profiles_path", return_value=path)


class LocationRuleTests(unittest.TestCase):
    """两处自动位置：用户级（$XDG_CONFIG_HOME → %APPDATA% → ~/.config）+ 目录级。"""

    def test_user_level_lives_under_cp2kflow_in_the_config_dir(self):
        xdg = os.path.join(TMP_ROOT, "xdg-config-home")
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": xdg}):
            # 用 user_config_dir（未被套件级 fixture 打补丁）验证规则本身；
            # user_profiles_path = <配置目录>/cp2kflow/profiles.json。
            self.assertEqual(slurmgen.user_config_dir(), os.path.abspath(xdg))
            self.assertEqual(slurmgen.USER_PROFILES_SUBPATH,
                             os.path.join("cp2kflow", "profiles.json"))

    def test_directory_level_is_cp2kflow_profiles_json_in_the_target_dir(self):
        with workdir("localprof-location") as root:
            target = os.path.join(root, "calc")
            self.assertEqual(slurmgen.local_profiles_path(target),
                             os.path.join(os.path.abspath(target),
                                          "cp2kflow.profiles.json"))


class NoLocalFileTests(LocalProfileTestCase):
    def test_builtin_values_and_script_are_unchanged_and_nothing_is_printed(self):
        with workdir("localprof-none") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)

            with captured() as buf:
                slurmgen.announce_profile_sources(target)
                table = slurmgen.profiles(target)
            self.assertEqual(buf.getvalue(), "", "没有本地文件时必须零输出")

        self.assertEqual(sorted(table), ["cpu", "gpu"])
        for name in ("cpu", "gpu"):
            for field in slurmgen.SlurmProfile.__dataclass_fields__:
                self.assertEqual(getattr(table[name], field),
                                 getattr(slurmgen.DEFAULT_PROFILES[name], field))
        self.assertEqual(table["cpu"].partition, "debug")
        self.assertEqual(table["cpu"].account, "admin")
        self.assertEqual(table["cpu"].ntasks_per_node, 64)
        self.assertEqual(table["cpu"].cpus_per_task, 2)
        self.assertEqual(table["cpu"].mem, "440G")
        self.assertEqual(table["cpu"].walltime, "120:00:00")

        # 没有本地文件时，生成的脚本必须逐字节等于内置默认。
        with fake_cp2k_data(), workdir("localprof-none-render"):
            builtin = slurmgen.render(replace(slurmgen.DEFAULT_PROFILES["cpu"]),
                                      "a.inp", "a.out")
            from_profile = slurmgen.render(slurmgen.get_profile("cpu"),
                                           "a.inp", "a.out")
        self.assertEqual(from_profile, builtin,
                         "没有本地文件时脚本必须逐字节等于内置默认")


class UserLevelFileTests(LocalProfileTestCase):
    def test_single_field_override_keeps_siblings_from_builtins(self):
        with workdir("localprof-user") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            user = _user_file(root, {"cpu": {"mem": "128G"}})

            with self.use_user_file(user):
                cpu = slurmgen.get_profile("cpu", target_dir=target)
                gpu = slurmgen.get_profile("gpu", target_dir=target)

        self.assertEqual(cpu.mem, "128G")
        self.assertEqual(cpu.partition, "debug")        # 未覆盖字段继承内置
        self.assertEqual(cpu.account, "admin")
        self.assertEqual(cpu.ntasks_per_node, 64)
        self.assertEqual(cpu.cpus_per_task, 2)
        self.assertEqual(cpu.walltime, "120:00:00")
        self.assertEqual(gpu.mem, "440G", "只覆盖 cpu，gpu 不受影响")


class Utf8BomTests(LocalProfileTestCase):
    def test_windows_bom_file_is_read_like_any_other(self):
        """Windows 记事本 / PowerShell 5.1 写出的 UTF-8 BOM 不该让本地 profile 失效。"""
        with workdir("localprof-bom") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            path = os.path.join(target, slurmgen.LOCAL_PROFILES_NAME)
            with open(path, "wb") as fh:
                fh.write(b"\xef\xbb\xbf" + json.dumps({"cpu": {"mem": "96G"}}).encode("utf-8"))

            cpu = slurmgen.get_profile("cpu", target_dir=target)

        self.assertEqual(cpu.mem, "96G")
        self.assertEqual(cpu.partition, "debug")


class DirectoryLevelFileTests(LocalProfileTestCase):
    def test_directory_file_is_honoured_and_beats_user_file_per_field(self):
        with workdir("localprof-dir") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            user = _user_file(root, {"cpu": {"partition": "userq", "mem": "200G"}})
            local = _dir_file(target, {"cpu": {"partition": "dirq"}})

            with self.use_user_file(user):
                cpu = slurmgen.get_profile("cpu", target_dir=target)

            self.assertEqual(cpu.partition, "dirq", "目录级必须压过用户级")
            self.assertEqual(cpu.mem, "200G", "目录级没写的字段继续继承用户级")
            self.assertEqual(cpu.account, "admin", "两者都没写的字段继承内置")
            self.assertTrue(local.endswith(slurmgen.LOCAL_PROFILES_NAME))


class ExplicitRuntimeOptionTests(LocalProfileTestCase):
    def test_explicit_slurm_profiles_beats_both_local_files(self):
        with workdir("localprof-explicit") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            user = _user_file(root, {"cpu": {"partition": "userq", "mem": "200G"}})
            _dir_file(target, {"cpu": {"partition": "dirq", "walltime": "06:00:00"}})
            explicit = os.path.join(root, "explicit.json")
            write(explicit, json.dumps({"cpu": {"partition": "explicitq",
                                                "ntasks_per_node": 8}}))

            with self.use_user_file(user):
                config.set_runtime_option("slurm_profiles", explicit)
                cpu = slurmgen.get_profile("cpu", target_dir=target)

            self.assertEqual(cpu.partition, "explicitq", "显式 JSON 优先级最高")
            self.assertEqual(cpu.ntasks_per_node, 8)
            self.assertEqual(cpu.walltime, "06:00:00", "显式没写的字段继承目录级")
            self.assertEqual(cpu.mem, "200G", "再下一层是用户级")
            self.assertEqual(cpu.account, "admin", "最后才是内置默认")


class NewProfileTests(LocalProfileTestCase):
    def test_new_profile_from_a_file_is_listed_and_selectable(self):
        with workdir("localprof-new") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            _dir_file(target, {"gpu_h200": {"partition": "gpu",
                                            "gres": "gpu:2",
                                            "ntasks_per_node": 1,
                                            "cpus_per_task": 32,
                                            "mem": "0"}})

            with patched_inputs(["gpu_h200"]):
                with captured() as buf:
                    chosen = wizard._ask_profile(target)

            self.assertEqual(chosen, "gpu_h200")
            self.assertIn("gpu_h200", buf.getvalue(), "新增 profile 必须出现在配方列表里")
            profile = slurmgen.get_profile(chosen, target_dir=target)
            self.assertEqual(profile.partition, "gpu")
            self.assertEqual(profile.gres, "gpu:2")


class StrictValidationTests(LocalProfileTestCase):
    def test_unknown_field_fails_with_path_and_legal_fields(self):
        with workdir("localprof-unknown") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            path = _dir_file(target, {"cpu": {"partition": "login", "not_a_field": 1}})

            with self.assertRaises(slurmgen.ProfileError) as ctx:
                slurmgen.profiles(target)

        message = str(ctx.exception)
        self.assertIn("not_a_field", message)
        self.assertIn(path, message, "报错必须点名文件路径")
        self.assertIn("合法字段", message)
        for field in slurmgen.SlurmProfile.__dataclass_fields__:
            self.assertIn(field, message, f"合法字段清单里缺少 {field}")

    def test_unknown_profile_shape_fails_loudly(self):
        with workdir("localprof-shape") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            path = _dir_file(target, {"cpu": ["partition", "login"]})

            with self.assertRaises(slurmgen.ProfileError) as ctx:
                slurmgen.profiles(target)

        message = str(ctx.exception)
        self.assertIn(path, message)
        self.assertIn("[cpu]", message)
        self.assertIn("合法字段", message)

    def test_malformed_json_names_the_path(self):
        with workdir("localprof-badjson") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            path = os.path.join(target, slurmgen.LOCAL_PROFILES_NAME)
            write(path, "{ 这不是 JSON")

            with self.assertRaises(slurmgen.ProfileError) as ctx:
                slurmgen.profiles(target)

        message = str(ctx.exception)
        self.assertIn(path, message)
        self.assertIn("读取失败", message)


class ProvenanceTests(LocalProfileTestCase):
    def test_both_files_print_with_winning_path_and_effect(self):
        with workdir("localprof-provenance") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            user = _user_file(root, {"cpu": {"mem": "200G"}})
            local = _dir_file(target, {"cpu": {"partition": "login"},
                                       "gpu_h200": {"partition": "gpu"}})

            with self.use_user_file(user):
                with captured() as buf:
                    slurmgen.announce_profile_sources(target)

        self.assertEqual(buf.getvalue().splitlines(), [
            f"  ➔ [profile] 已加载 {user}（覆盖: cpu）",
            f"  ➔ [profile] 已加载 {local}（覆盖: cpu；新增: gpu_h200）",
        ])


class SlurmHandlerEndToEndTests(LocalProfileTestCase):
    """端到端：目录级文件真的传到 `slurm` 生成的 `cp2k_slurm.sh` 的 #SBATCH 行。"""

    def _generate(self, target):
        with mock.patch.object(wizard, "_prepare_command"), \
             patched_inputs(list(SLURM_ENTER_ANSWERS)), captured() as buf:
            code = handlers._generate_slurm_script([target] if target else [])
        self.assertEqual(code, 0)
        return buf.getvalue()

    def test_rendered_script_contains_overridden_sbatch_values(self):
        with workdir("localprof-e2e") as root:
            target = os.path.join(root, "calc")
            os.makedirs(target, exist_ok=True)
            path = _dir_file(target, {"cpu": {"partition": "login",
                                              "mem": "64G",
                                              "walltime": "06:00:00"}})

            # 位置参数给子目录：证明"目录级文件跟着命令操作的目标目录走"。
            output = self._generate("calc")

            script = read(os.path.join(target, slurmgen.DEFAULT_SCRIPT))
            self.assertIn("#SBATCH -p login", script)
            self.assertIn("#SBATCH --mem=64G", script)
            self.assertIn("#SBATCH -t 06:00:00", script)
            # 没覆盖的字段仍是内置默认
            self.assertIn("#SBATCH -A admin", script)
            self.assertIn("#SBATCH --ntasks-per-node=64", script)
            self.assertNotIn("#SBATCH -p debug", script)

            self.assertIn(f"  ➔ [profile] 已加载 {path}（覆盖: cpu）", output)
            self.assertIn(
                "   资源       = 分区 login | 账户 admin | 1 节点 × 64 MPI × 2 线程"
                " | 64G | 06:00:00", output)

    def test_removing_the_file_restores_the_builtin_script_byte_for_byte(self):
        with fake_cp2k_data():
            with workdir("localprof-e2e-restore") as root:
                target = os.path.join(root, "calc")
                os.makedirs(target, exist_ok=True)
                path = _dir_file(target, {"cpu": {"partition": "login", "mem": "64G"}})

                self._generate("calc")
                overridden = read(os.path.join(target, slurmgen.DEFAULT_SCRIPT))
                self.assertIn("#SBATCH -p login", overridden)

                os.remove(path)                       # 删掉目录级文件 → 回到内置默认
                self._generate("calc")
                restored = read(os.path.join(target, slurmgen.DEFAULT_SCRIPT))

            with workdir("localprof-e2e-clean") as clean:
                os.makedirs(os.path.join(clean, "calc"), exist_ok=True)
                self._generate("calc")
                builtin = read(os.path.join(clean, "calc", slurmgen.DEFAULT_SCRIPT))

        self.assertEqual(restored, builtin,
                         "删掉本地 profile 后脚本必须逐字节回到内置默认")
        self.assertIn("#SBATCH -p debug", restored)
        self.assertIn("#SBATCH --mem=440G", restored)


if __name__ == "__main__":
    unittest.main()
