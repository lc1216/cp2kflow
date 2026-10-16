"""🚦 命令行开关表面：放行哪些长开关、已取消的开关怎么响亮报错、已取消的环境变量点名。

为什么单独成模块
----------------
这三件事都是**入口层的机械动作**，与"查表 → 分派"无关，却把 `cp2kflow.py` 撑长。
搬出来之后入口文件只剩"入口 + 路由"，读一遍就知道命令是怎么被派出去的。

守卫的强度不能降：`_reject_removed_flags` 必须**先于任何位置参数解析**跑，
否则 `neb --profile gpu` 里的 `gpu` 会被当成目录名、在错误的目录上静默跑下去。

依赖只有 `core.registry`（放行清单里的别名来自注册表）与 `core.config`
（已取消环境变量的提示文本），都不带 ASE——`help` / `restart` / `slurm` /
`scf` / `spec` 在没有 ASE 的机器上照样能用。

落在 `cli/` 包内、与 `clihelp.py` 同级：本模块属于**入口层的支撑**，只向下依赖 `core`。
**刻意不放进 `core/`**：`core/` 在 docs/architecture.md 里的硬约束是
"不 import flows/"，而入口层的东西一旦进去，那条约束就得跟着放宽；
**也不散在仓库根**：CLI 专属的支撑收在一个包里，根目录才只剩"入口 + 共享层"。
"""

import os

from core import config
from core import registry


# =========================================================================
# 🚦 命令行表面：只剩一个开关
# =========================================================================
#: 允许出现的长开关。`--no-submit` 是唯一保留的控制开关；
#: `--template` 只是 `spec` 的区分符（`spec --template [workflow]`，
#: 是否接受由注册表条目的 `accepts_template` 决定），
#: 其余长别名（目前只有 `--help`）由注册表派生——加别名不必回来改这里。
ALLOWED_FLAGS = ("--no-submit", "--template") + registry.long_flags()

_SPEC_HINT = "。脚本/CI 请改用 spec 的 options（docs/commands.md）"
_LOCAL_HINT = "。该命令没有 spec 驱动路径，非交互场景请勿使用（docs/commands.md）"

#: ⚠️ 已取消的开关一律**大声报错**，绝不静默忽略。
#: 位置参数解析不再吞掉未知的 `--xxx`：若放任不管，`neb --profile gpu` 里的 `gpu`
#: 会被当成目录名（危险的静默误解析）。每条消息都点名"改成在执行过程中问什么"，
#: 并在末尾给出脚本/CI 的替代通道。带取值的开关（--profile/--input/--state …）的
#: 取值 token 会被整条消息挡在门外，因此错误信息就是唯一的输出。
REMOVED_FLAGS = {
    "--profile": ('现在在执行过程中会询问"用哪个提交脚本配方"（cpu / gpu，默认 cpu）'
                  + _SPEC_HINT),
    "--max-parallel": ('现在在执行过程中会询问"每波并行提交的作业数上限"（默认 0 = 一次全投）'
                       + _SPEC_HINT),
    "--ci-neb": '现在在执行过程中会询问"是否启用爬坡像 CI-NEB"（默认否）' + _SPEC_HINT,
    "--no-ci-neb": '现在在执行过程中会询问"是否启用爬坡像 CI-NEB"（默认否）' + _SPEC_HINT,
    "--ci-steps": '启用 CI-NEB 后会接着询问"先做多少步 IT-NEB"（默认 5）' + _SPEC_HINT,
    "--npt-virial": ('定压系综下会询问"定向晶胞弛豫 VIRIAL 分量"（默认 XYZ = 各向同性）'
                     + _SPEC_HINT),
    "--scf-fallback": '现在 neb 会询问"端点失败自动恢复次数"（默认 0 = 不自动恢复）' + _SPEC_HINT,
    "--level": '现在 scf 会询问"是否强制指定 &SCF 升级级别"（默认按阶梯自动推导）' + _LOCAL_HINT,
    "--attempts": '现在 recover 会询问"允许的自动恢复次数"（默认 1）' + _LOCAL_HINT,
    "--state": '现在 recover 会询问"是否直接按 Slurm 状态判定"（默认否 = 读日志）' + _LOCAL_HINT,
    "--spin": '现在 cell / neb / aimd_* 会询问"是否考虑自旋极化 UKS"' + _SPEC_HINT,
    "--no-spin": '现在 cell / neb / aimd_* 会询问"是否考虑自旋极化 UKS"' + _SPEC_HINT,
    "--charge": '现在会询问"净电荷 CHARGE"（默认继承母版）' + _SPEC_HINT,
    "--mult": '现在会询问"自旋多重度 MULTIPLICITY"（默认由磁矩/母版推导）' + _SPEC_HINT,
    "--poll": '轮询间隔不可配置（端点守护固定每 30 秒轮询一次）' + _LOCAL_HINT,
    "--print": '现在 slurm 会询问"是否只打印脚本内容、不落盘"' + _LOCAL_HINT,
    "--input": '现在 slurm 会询问"输入文件名"（默认 cp2k.inp）' + _LOCAL_HINT,
    "--output": '现在 slurm 会询问"输出文件名"（默认与输入同名的 .out）' + _LOCAL_HINT,
    "--job-name": '现在 slurm 会询问"作业名"（默认取 profile 的 job_name）' + _LOCAL_HINT,
    "--no-wait": '现在 neb 会询问"提交端点后是否立即返回、不等待收敛"' + _SPEC_HINT,
    "--skip-endpoints": '现在 neb 会询问"是否跳过端点建档/提交/等待"' + _SPEC_HINT,
    "--legacy-poscar": ('现在 geo 会询问"是否让松弛结构覆盖 POSCAR"；非交互请用 spec 的 '
                        'options.legacy_poscar（docs/commands.md）'),
    "--dry-run": "请改用 --no-submit（效果完全相同，它是唯一保留的开关）",
    "--submit": "提交本来就是默认行为，现在不需要任何开关",
}


def _reject_removed_flags(args):
    """扫出已取消/未知的长开关，返回一条响亮的错误文本（没问题是 None）。

    必须在任何位置参数解析之前调用：`neb --profile gpu` 若只跳过 `--profile`，
    `gpu` 就会被当成目录名。带取值的开关连同取值一起被整条消息挡下，
    因此这里不需要区分它是否带取值——错误信息永远是唯一的输出。
    """
    for token in args:
        if not token.startswith("--"):
            continue
        key = token.split("=", 1)[0]
        if key in ALLOWED_FLAGS:
            continue
        hint = REMOVED_FLAGS.get(key)
        if hint is not None:
            return f"[错误] {key} 已取消：{hint}"
        return (f"[错误] 未知开关 {key}：命令行只保留 --no-submit（提交控制），"
                f"其余控制都在执行过程中询问（docs/commands.md）")
    return None


def _positionals(args):
    """命令之后的位置参数（目录 / 帧号 / 子命令）。

    走到这里时非法开关已经被 `_reject_removed_flags` 挡下，所以只需过滤
    剩下的合法开关（`--no-submit` / `--template`）。注意单短横线 token
    （如 `neb3 -1` 的帧号）是位置参数，不能被当成开关吃掉。
    """
    return [token for token in args[1:] if not token.startswith("--")]


def _kept_flags(args):
    """解析唯一保留的开关。返回 (no_submit, template)。"""
    no_submit = False
    template = False
    for token in args[1:]:
        if token == "--no-submit":
            no_submit = True
        elif token == "--template":
            template = True
    return no_submit, template

# =========================================================================
# ⚠️ 已取消的环境变量：设了就大声点名并忽略（绝不静默吞掉）
# =========================================================================
def _announce_cancelled_env_vars():
    """逐个点名已取消的用户可见环境变量；打印后**忽略**它们（不读取、不生效）。"""
    for name, hint in config.CANCELLED_ENV_VARS.items():
        if os.environ.get(name):
            print(f"  ⚠️ 已取消的环境变量 {name}：{hint}")
