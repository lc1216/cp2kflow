"""内置 Slurm 脚本生成器回归：profile 渲染、路径推导、就地生成/改写。

关键验证：生成出来的脚本必须能被真实 bash 通过语法检查（`bash -n`）。
"""

import json
import os
import re
import subprocess
import unittest
from dataclasses import replace
from unittest import mock

from core import config
import slurmgen

from helpers import (TMP_ROOT, RuntimeOptionIsolationMixin, captured, fake_cp2k_data,
                     find_bash, run_silently, workdir, write)

BASH = find_bash()


def _sbatch_lines(text):
    return [l for l in text.splitlines() if l.startswith("#SBATCH")]


def _launcher_line(profile):
    if profile.launcher == "srun":
        return 'srun "$CP2K_BIN"'
    return 'mpirun -np $SLURM_NTASKS "$CP2K_BIN"'


def _assert_cleanup_contract(case, text, launcher):
    """提交脚本的清理契约：恰好一个 EXIT 陷阱、信号码真实、可重入保护。

    旧模板 `trap cleanup EXIT SIGINT SIGTERM` + 处理函数里 `exit` 会让 EXIT
    陷阱二次触发，且信号退出码被丢成 0；这里把新契约固化下来。
    """
    exit_traps = re.findall(r'^trap\s+\S+\s+EXIT\s*$', text, re.M)
    case.assertEqual(exit_traps, ["trap cleanup EXIT"],
                     "必须恰好一个 `trap ... EXIT`（不能把 EXIT 混进信号陷阱）")
    case.assertIn("CP2KFLOW_CLEANED=0", text)               # 重入标记
    case.assertIn('if [ "$CP2KFLOW_CLEANED" = "1" ]; then', text)
    case.assertIn("CP2KFLOW_CLEANED=1", text)
    case.assertIn("trap - EXIT SIGINT SIGTERM", text)       # 干活前先摘掉陷阱
    case.assertIn("trap 'exit 143' SIGTERM", text)          # scancel
    case.assertIn("trap 'exit 130' SIGINT", text)           # Ctrl-C
    case.assertIn("exit 143", text)
    case.assertIn("exit 130", text)
    case.assertNotIn("trap cleanup EXIT SIGINT SIGTERM", text)   # 旧的二次触发写法
    case.assertIn('if [ ! -f "$INPUT_FILE" ]; then', text)  # 输入存在性防呆仍在
    case.assertIn(launcher, text)                           # 启动器行未被改动


class RenderTests(unittest.TestCase):
    def setUp(self):
        self._data = fake_cp2k_data()
        self.data_dir = self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def test_cpu_profile_matches_original_layout(self):
        text = slurmgen.render(slurmgen.get_profile("cpu"), "aimd.inp", "aimd.out", "HMoO3_CellOpt")

        self.assertIn("#SBATCH -p debug                 # 分区（队列）", text)
        self.assertIn("#SBATCH --ntasks-per-node=64     #", text)
        self.assertIn("#SBATCH --cpus-per-task=2        #", text)
        self.assertIn("#SBATCH --mem=440G               # 内存申请", text)
        self.assertIn("#SBATCH -t 120:00:00             # 时间限制", text)
        self.assertIn("#SBATCH -J HMoO3_CellOpt", text)
        self.assertIn("ulimit -s unlimited", text)
        self.assertIn("trap cleanup EXIT\n", text)
        self.assertNotIn("trap cleanup EXIT SIGINT SIGTERM", text)
        self.assertIn('INPUT_FILE="aimd.inp"', text)
        self.assertIn('OUTPUT_FILE="aimd.out"', text)
        self.assertIn('mpirun -np $SLURM_NTASKS "$CP2K_BIN" -i "$INPUT_FILE" -o "$OUTPUT_FILE"', text)
        self.assertNotIn("--gres", text)

    def test_paths_are_derived_from_detected_data_dir(self):
        text = slurmgen.render(slurmgen.get_profile("cpu"), "a.inp", "a.out")

        self.assertIn(f'export CP2K_DATA_DIR="{self.data_dir}"', text)
        root = os.path.dirname(self.data_dir)
        self.assertIn(f"source {os.path.join(root, 'tools', 'toolchain', 'install', 'setup')}", text)
        self.assertIn('CP2K_BIN="', text)

    def test_gpu_profile_has_gres_and_mpi_switch(self):
        text = slurmgen.render(slurmgen.get_profile("gpu"), "aimd.inp", "aimd.out")

        self.assertIn("#SBATCH --gres=gpu:1", text)
        self.assertIn("#SBATCH --ntasks-per-node=1", text)
        self.assertIn("#SBATCH --cpus-per-task=16", text)
        self.assertIn("source $HOME/switch_mpi.sh 5.0", text)
        self.assertIn("export LDFLAGS=", text)
        self.assertIn(os.path.join("build", "bin", "cp2k.psmp"), text)

    def test_walltime_is_normalized(self):
        profile = replace(slurmgen.get_profile("cpu"), walltime="48")

        self.assertIn("#SBATCH -t 48:00:00", slurmgen.render(profile, "a.inp", "a.out"))

    def test_srun_launcher_option(self):
        profile = replace(slurmgen.get_profile("cpu"), launcher="srun")
        text = slurmgen.render(profile, "a.inp", "a.out")

        self.assertIn('srun "$CP2K_BIN" -i "$INPUT_FILE" -o "$OUTPUT_FILE"', text)
        self.assertNotIn("mpirun", text)

    def test_binary_runtime_option_override(self):
        """CP2K 可执行文件路径由运行时选项 `cp2k_bin` 覆盖（取代已取消的环境变量）。"""
        previous = config.set_runtime_option("cp2k_bin", "/opt/cp2k/bin/cp2k.psmp")
        try:
            text = slurmgen.render(slurmgen.get_profile("cpu"), "a.inp", "a.out")
        finally:
            config.set_runtime_option("cp2k_bin", previous)

        self.assertIn('CP2K_BIN="/opt/cp2k/bin/cp2k.psmp"', text)

    def test_cancelled_binary_env_var_is_ignored(self):
        """CP2KFLOW_CP2K_BIN 已取消：设了也不生效（只在大声点名里出现）。"""
        with mock.patch.dict(os.environ, {"CP2KFLOW_CP2K_BIN": "/opt/cp2k/bin/cp2k.psmp"}):
            text = slurmgen.render(slurmgen.get_profile("cpu"), "a.inp", "a.out")

        self.assertNotIn("/opt/cp2k/bin/cp2k.psmp", text)

    def test_profile_binary_wins_over_auto_detection(self):
        """profile 自己的 `cp2k_bin` 仍照旧优先于自动探测（运行时选项未设置时）。"""
        profile = replace(slurmgen.get_profile("cpu"), cp2k_bin="/cluster/cp2k.psmp")

        self.assertEqual(slurmgen.resolve_cp2k_binary(profile), "/cluster/cp2k.psmp")

    def test_no_data_dir_gives_commented_placeholder(self):
        with mock.patch.object(config, "find_cp2k_data_dir", return_value=None):
            text = slurmgen.render(slurmgen.get_profile("cpu"), "a.inp", "a.out")

        self.assertIn('# export CP2K_DATA_DIR="/path/to/cp2k/data"', text)
        self.assertIn('CP2K_BIN="cp2k.psmp"', text)


class ScriptShapeTests(unittest.TestCase):
    """不依赖 bash 的结构校验（Linux 上另有 bash -n 真语法检查）。"""

    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def _check(self, text, expect_launcher):
        self.assertTrue(text.startswith("#!/bin/bash\n"))
        _assert_cleanup_contract(self, text, expect_launcher)
        self.assertIn('if [ ! -f "$INPUT_FILE" ]; then', text)
        self.assertIn("\nfi\n", text)
        self.assertIn(expect_launcher, text)
        self.assertEqual(text.count("{"), text.count("}"), "花括号不配对")
        self.assertNotIn("{profile", text)
        self.assertNotIn("None", text)

        # Slurm 要求 #SBATCH 指令必须全部出现在第一条可执行语句之前
        body_started = False
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                if stripped.startswith("#SBATCH") and body_started:
                    self.fail(f"#SBATCH 出现在脚本主体之后: {line}")
                continue
            body_started = True

        for line in text.splitlines():
            self.assertEqual(line.count('"') % 2, 0, f"引号不配对: {line}")

    def test_cpu_script_shape(self):
        self._check(slurmgen.render(slurmgen.get_profile("cpu"), "a.inp", "a.out"),
                    'mpirun -np $SLURM_NTASKS "$CP2K_BIN"')

    def test_gpu_script_shape(self):
        self._check(slurmgen.render(slurmgen.get_profile("gpu"), "a.inp", "a.out"),
                    'mpirun -np $SLURM_NTASKS "$CP2K_BIN"')

    def test_every_profile_has_one_truthful_cleanup_trap(self):
        """内置 profile（cpu/gpu，以及 JSON 覆盖出来的）逐一渲染校验清理契约。"""
        for name in sorted(slurmgen.profiles()):
            profile = slurmgen.get_profile(name)
            text = slurmgen.render(profile, "a.inp", "a.out")
            _assert_cleanup_contract(self, text, _launcher_line(profile))

    def test_sbatch_lines_are_before_body(self):
        """Slurm 只在脚本主体之前解析 #SBATCH；主体开始后不得再出现指令。"""
        text = slurmgen.render(slurmgen.get_profile("cpu"), "a.inp", "a.out")
        lines = text.splitlines()
        first_body = next(i for i, l in enumerate(lines)
                          if l.strip() and not l.strip().startswith("#"))

        for line in lines[:first_body]:
            if line.strip() and not line.strip().startswith("#"):
                self.fail(f"主体之前出现非注释行: {line}")
        self.assertTrue(any(l.startswith("#SBATCH") for l in lines[:first_body]))
        self.assertFalse(any(l.startswith("#SBATCH") for l in lines[first_body:]),
                         "主体之后不应再出现 #SBATCH")


@unittest.skipUnless(BASH, "未找到可用的 bash，跳过语法校验")
class BashSyntaxTests(unittest.TestCase):
    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def _bash_syntax_ok(self, text):
        with workdir("slurmgen-bash") as root:
            path = os.path.join(root, "cp2k_slurm.sh")
            write(path, text)
            res = subprocess.run([BASH, "-n", path], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace")
        return res

    def test_cpu_and_gpu_scripts_are_syntactically_valid(self):
        for name in ("cpu", "gpu"):
            text = slurmgen.render(slurmgen.get_profile(name), "aimd.inp", "aimd.out")
            res = self._bash_syntax_ok(text)
            self.assertEqual(res.returncode, 0, f"{name}: {res.stderr}")


class CleanupSignalRuntimeTests(unittest.TestCase):
    """真实 bash：SIGTERM（scancel）时清理只执行一次，且退出码是 143。

    这是现场 bug 的直接回归：旧模板的 EXIT 陷阱会被信号处理函数里的 `exit`
    二次触发（banner 打印两遍），且 `$?` 被 `exit` 覆盖成 0，Slurm 看不到取消。
    """

    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def test_sigterm_runs_cleanup_once_and_exits_143(self):
        if not BASH:
            # find_bash() 会实际 `bash -c 'exit 0'`；沙箱里 MSYS 起不来时它返回 None。
            self.skipTest("bash 无法在沙箱内启动")

        with workdir("slurmgen-signal") as root:
            write(os.path.join(root, "aimd.inp"), "&GLOBAL\n&END GLOBAL\n")

            # stub CP2K：睡一会儿，给 SIGTERM 留出到达窗口（bash 会等前台命令结束后
            # 才执行被捕获的信号陷阱，所以它必须自己结束，测试才不会挂住）。
            binary = write(os.path.join(root, "cp2k_stub.sh"),
                           "#!/bin/bash\nsleep 3\nexit 0\n")
            os.chmod(binary, 0o755)

            # stub mpirun：去掉 `-np <n>` 后执行真命令，保留脚本里的启动器写法。
            bindir = os.path.join(root, "bin")
            mpirun = write(os.path.join(bindir, "mpirun"),
                           '#!/bin/bash\nshift 2\nexec "$@"\n')
            os.chmod(mpirun, 0o755)

            profile = replace(slurmgen.get_profile("cpu"),
                              cp2k_bin=binary.replace(os.sep, "/"))
            test_root = root.replace(os.sep, "/")
            script = write(os.path.join(root, "cp2k_slurm.sh"),
                           slurmgen.render(profile, "aimd.inp", "aimd.out"))
            log_path = os.path.join(root, "run.log")
            driver = write(os.path.join(root, "driver.sh"), (
                "#!/bin/bash\n"
                'cd "$1" || exit 1\n'
                'bash "$2" > "$3" 2>&1 &\n'
                "job=$!\n"
                "sleep 0.5\n"
                'kill -TERM "$job" 2>/dev/null\n'
                'wait "$job"\n'
                'echo "STATUS=$?"\n'
                "exit 0\n"
            ))

            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
                       SLURM_NTASKS="1", SLURM_CPUS_PER_TASK="1",
                       SLURM_NODELIST="testnode01",
                       PATH=bindir + os.pathsep + os.environ.get("PATH", ""))
            try:
                res = subprocess.run(
                    [BASH, driver, test_root, script.replace(os.sep, "/"),
                     log_path.replace(os.sep, "/")],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=60, env=env)
            except (OSError, subprocess.SubprocessError) as exc:
                self.skipTest(f"bash 无法在沙箱内启动: {exc}")

            if "couldn't create signal pipe" in (res.stderr or ""):
                self.skipTest("bash 无法在沙箱内启动")

            with open(log_path, encoding="utf-8", errors="replace") as fh:
                log = fh.read()

        self.assertIn("STATUS=143", res.stdout,
                      f"script 退出码不是 143；driver stderr={res.stderr!r}")
        self.assertEqual(log.count("清理完毕。退出码:"), 1,
                         f"清理 banner 必须恰好一次，实际: {log}")
        self.assertIn("清理完毕。退出码: 143", log)
        self.assertEqual(log.count("作业于 "), 1, f"清理 banner 必须恰好一次，实际: {log}")


class ProfileOverrideTests(RuntimeOptionIsolationMixin, unittest.TestCase):
    def test_json_profiles_add_and_override(self):
        with workdir("slurmgen-profile") as root:
            path = os.path.join(root, "profiles.json")
            write(path, json.dumps({
                "cpu": {"partition": "normal", "ntasks_per_node": 32},
                "test": {"partition": "debug", "walltime": "00:30:00", "ntasks_per_node": 8},
            }))
            config.set_runtime_option("slurm_profiles", path)
            table = slurmgen.profiles()

        self.assertEqual(table["cpu"].partition, "normal")
        self.assertEqual(table["cpu"].ntasks_per_node, 32)
        self.assertEqual(table["cpu"].account, "admin")        # 未覆盖字段保留默认
        self.assertIn("test", table)
        self.assertEqual(table["test"].ntasks_per_node, 8)

    def test_unknown_field_fails_loudly_and_lists_legal_fields(self):
        """未知字段必须**报错**（而不是警告后忽略）：它直接决定 #SBATCH 资源，写错会排错队。"""
        with workdir("slurmgen-profile-bad") as root:
            path = os.path.join(root, "profiles.json")
            write(path, json.dumps({"cpu": {"partition": "normal", "not_a_field": 1}}))
            config.set_runtime_option("slurm_profiles", path)
            with self.assertRaises(slurmgen.ProfileError) as ctx:
                slurmgen.profiles()

        message = str(ctx.exception)
        self.assertIn("not_a_field", message)
        self.assertIn(os.path.abspath(path), message)
        for field in ("partition", "account", "ntasks_per_node", "mem", "walltime"):
            self.assertIn(field, message, "报错必须列出合法字段")

    def test_cancelled_env_var_is_ignored(self):
        """CP2KFLOW_SLURM_PROFILES 已取消：设了也不生效（内置 cpu/gpu 不变）。"""
        with workdir("slurmgen-profile-cancelled") as root:
            path = os.path.join(root, "profiles.json")
            write(path, json.dumps({"myprof": {"partition": "normal"}}))
            with mock.patch.dict(os.environ, {"CP2KFLOW_SLURM_PROFILES": path}):
                table = slurmgen.profiles()

        self.assertNotIn("myprof", table)
        self.assertEqual(sorted(table), ["cpu", "gpu"])

    def test_get_profile_falls_back_to_cpu(self):
        with captured() as buf:
            profile = slurmgen.get_profile("does-not-exist")

        self.assertEqual(profile.name, "cpu")
        self.assertIn("未定义 profile", buf.getvalue())

    def test_get_profile_applies_overrides(self):
        profile = slurmgen.get_profile("cpu", partition="gpu-queue", ntasks_per_node=8)

        self.assertEqual(profile.partition, "gpu-queue")
        self.assertEqual(profile.ntasks_per_node, 8)


class EnsureScriptTests(unittest.TestCase):
    def setUp(self):
        self._data = fake_cp2k_data()
        self._data.__enter__()

    def tearDown(self):
        self._data.__exit__(None, None, None)

    def test_generates_when_no_template_exists(self):
        with workdir("slurmgen-generate") as root:
            target, action = slurmgen.ensure_script(
                root, input_file="aimd.inp", output_file="aimd.out",
                job_name="cp2k_aimd")

            text = open(target, encoding="utf-8").read()
            self.assertEqual(action, "generated")
            self.assertIn('INPUT_FILE="aimd.inp"', text)
            self.assertIn("#SBATCH -J cp2k_aimd", text)
            self.assertIn("#SBATCH -p debug", text)

    def test_rewrites_when_template_exists(self):
        with workdir("slurmgen-rewrite") as root:
            write(os.path.join(root, "cp2k_slurm.sh"),
                  "#!/bin/bash\n#SBATCH -p myqueue\n#SBATCH -t 1:00:00\n"
                  "INPUT_FILE=\"old.inp\"\nOUTPUT_FILE=\"old.out\"\n# MY CUSTOM LINE\n")

            target, action = slurmgen.ensure_script(root, input_file="neb.inp",
                                                    output_file="neb.out", walltime="24:00:00")
            text = open(target, encoding="utf-8").read()

            self.assertEqual(action, "rewritten")
            self.assertIn("#SBATCH -p myqueue", text)       # 用户自定义保留
            self.assertIn("# MY CUSTOM LINE", text)
            self.assertIn('INPUT_FILE="neb.inp"', text)
            self.assertIn("#SBATCH -t 24:00:00", text)

    def test_source_dir_is_used_as_master(self):
        with workdir("slurmgen-sourcedir") as root:
            write(os.path.join(root, "cp2k_slurm.sh"), "#!/bin/bash\n#SBATCH -p parent\n")
            os.makedirs(os.path.join(root, "sub"), exist_ok=True)

            target, action = slurmgen.ensure_script(
                os.path.join(root, "sub"), input_file="dos.inp", output_file="dos.out",
                source_dir=root, job_name="cp2k_dos")

            text = open(target, encoding="utf-8").read()
            self.assertEqual(action, "rewritten")
            self.assertIn("#SBATCH -p parent", text)
            self.assertIn('INPUT_FILE="dos.inp"', text)

    def test_dry_run_writes_nothing(self):
        with workdir("slurmgen-dry") as root:
            target, action = slurmgen.ensure_script(root, input_file="a.inp",
                                                    output_file="a.out", dry_run=True)

            self.assertEqual(action, "generated")
            self.assertFalse(os.path.exists(target))

    def test_profile_choice(self):
        with workdir("slurmgen-gpu") as root:
            target, _ = slurmgen.ensure_script(root, input_file="a.inp", output_file="a.out",
                                               profile="gpu", job_name="cp2k_gpu")
            text = open(target, encoding="utf-8").read()

            self.assertIn("#SBATCH --gres=gpu:1", text)

    def test_existing_script_is_not_clobbered_by_generation(self):
        """已有母版时必须走改写，而不是用内置 profile 覆盖掉用户配置。"""
        with workdir("slurmgen-keep") as root:
            write(os.path.join(root, "cp2k_slurm.sh"),
                  "#!/bin/bash\n#SBATCH -p user-queue\nINPUT_FILE=\"x.inp\"\n")

            _, action = slurmgen.ensure_script(root, input_file="y.inp", output_file="y.out")

            self.assertEqual(action, "rewritten")


if __name__ == "__main__":
    unittest.main()
