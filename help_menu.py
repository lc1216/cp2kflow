import os
import sys
import unicodedata


def _color_enabled():
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("CLICOLOR_FORCE"):
        return True
    try:
        return sys.stdout.isatty()
    except Exception:
        return False


def _paint(text, enabled, code="1;92"):
    return f"\033[{code}m{text}\033[0m" if enabled else text


COMMAND_WIDTH = 46
CMD_CODE = "1;92"
ARG_CODE = "1;96"
FLAG_CODE = "1;93"


def _display_width(text):
    return sum(
        2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        for ch in text
    )


def _render_command(command, color):
    """命令名绿色，参数青色，全局开关黄色。"""
    if " / " in command:
        return " / ".join(_paint(part, color, CMD_CODE) for part in command.split(" / "))
    if command.startswith("--"):
        return _paint(command, color, FLAG_CODE)

    parts = command.split(None, 1)
    rendered = _paint(parts[0], color, CMD_CODE)
    if len(parts) > 1:
        rendered += " " + _paint(parts[1], color, ARG_CODE)
    return rendered


def _print_help_line(line, color):
    if line.startswith("【"):
        print(_paint(line, color, CMD_CODE))
        return
    if line.startswith("统一入口："):
        print(
            "统一入口："
            + _paint("python cp2kflow.py", color, CMD_CODE)
            + " "
            + _paint("<指令> [参数]", color, ARG_CODE)
        )
        return
    if line.startswith("  • ") and " : " in line:
        command, description = line[4:].split(" : ", 1)
        command = command.rstrip()
        padding = " " * max(1, COMMAND_WIDTH - _display_width(command))
        print(
            "  • "
            + _render_command(command, color)
            + padding
            + _paint(":", color, CMD_CODE)
            + " "
            + description.lstrip()
        )
        return
    print(line)


def print_help_menu():
    from config import VERSION

    color = _color_enabled()
    banner = [
        "*****************************************************************************************************************************************",
        f"  ██████╗ ██████╗ ██████╗ ██╗  ██╗███████╗██╗      ██████╗ ██╗    ██╗      v.{VERSION}",
        " ██╔════╝ ██╔══██╗╚════██╗██║ ██╔╝██╔════╝██║     ██╔═══██╗██║    ██║      Copyright (c) 2026 University of",
        " ██║      ██████╔╝ █████╔╝█████╔╝ █████╗  ██║     ██║   ██║██║ █╗ ██║      CP2KFLOW Developer Team",
        " ██║      ██╔═══╝ ██╔═══╝ ██╔═██╗ ██╔══╝  ██║     ██║   ██║██║███╗██║",
        " ╚██████╗ ██║     ███████╗██║  ██╗██║     ███████╗╚██████╔╝╚███╔███╔╝      Copyright (c) 2026",
        "  ╚═════╝ ╚═╝     ╚══════╝╚═╝  ╚═╝╚═╝     ╚══════╝  ╚════╝  ╚══╝╚══╝",
        "*****************************************************************************************************************************************",
    ]
    for line in banner:
        print(_paint(line, color))

    lines = [
        "",
        "  本页只写怎么调：在哪执行、要哪些文件、产出什么。",
        "  交互细节与完整参数见 docs/commands.md",
        "",
        "统一入口：python cp2kflow.py <指令> [参数]",
        "-" * 85,
        "",
        "【💡 全局开关】",
        "  • help / -h / --help       : 显示本页",
        "  • version / --version      : 打印版本号",
        "  • <指令> [目录名]           : 目录名省略时使用该模块默认位置",
        "  • --no-submit              : 目前 aimd_single 支持；只生成文件，不提交作业",
        "  • --force                  : 目前 aimd_single 支持；允许覆盖已有任务目录",
        "",
        "-" * 85,
        "",
        "【⚙️ SETUP 模块（环境配置，代码在 setup_env.py）】",
        "  • setup                    : 交互登记 CPU 配置，写入 ~/.cp2kflow/env.sh",
        "  • setup gpu                : 登记 GPU 配置，写入 ~/.cp2kflow/env_gpu.sh",
        "    setup 会探测 CP2K / Multiwfn / MPI / 分区，并生成 Slurm 默认值",
        "",
        "【⚙️ OPT 模块（结构优化）】",
        "  • cell [目录名]            : 母版目录（需 POSCAR）；生成 cell_opt.inp；给目录名时创建目录并把 CONTCAR 复制为 POSCAR",
        "  • geo                      : 母版目录；生成固定单胞 geo_opt.inp",
        "  • slurm [gpu]              : 当前目录；生成 cp2k_slurm.sh（gpu 读取 env_gpu.sh）",
        "",
        "【🔬 AIMD / MD 模块】",
        "  • aimd_single [目录] [--force] [--no-submit] : 需 geo_opt.inp 或 cell_opt.inp；可选 CONTCAR/POSCAR/轨迹；产出 aimd_<温度>/",
        "  • aimd_grad_opt [目录]     : 需 cell_opt.inp；批量扣原子并生成 grad_*/cell_opt 任务",
        "  • aimd_grad_aimd [目录]    : 检查 grad_*/cell_opt 收敛后生成 AIMD",
        "  • aimd_restart [目录]      : 需 aimd-1.restart；新建 _restart/，只补跑剩余步数",
        "  • aimd_merge [主] [续算] [输出] : 合并主算与续算的 ener/cell/xyz/out 并打包",
        "  • aimd_grad [目录]         : [已弃用] 旧版批量 AIMD；推荐 aimd_grad_opt + aimd_grad_aimd",
        "",
        "【🧭 NEB 模块】",
        "  • neb_endpoint [目录]      : 阶段 1；生成 IS/FS 端点并提交 geo_opt",
        "  • neb_interpolation [目录] : 阶段 2；等待端点收敛后插值并提交 NEB",
        "  • neb_relay [帧数]          : 阶段 3；提取镜像重建路径续跑（别名 neb_continue）",
        "  • neb [目录]               : 一键连跑 endpoint + interpolation",
        "",
        "【📊 CONV 模块】",
        "  • conv                     : 当前目录；基础弛豫收敛监控大表",
        "  • conv neb_energy [n]      : NEB 根目录；能量监控，默认 15 步",
        "  • conv neb_force           : NEB 根目录；受力监控",
        "  • conv neb_traj [帧数]     : NEB 根目录；迁移路径叠加图",
        "",
        "【🔄 RESTART 模块】",
        "  • restart                  : 当前目录；原地接力续跑",
        "  • restart pos              : 清洗位置轨迹重复帧",
        "  • restart frc              : 清洗受力轨迹重复帧",
        "  • restart cell             : 清洗晶胞轨迹重复帧",
        "  • restart ener             : 清洗能量轨迹重复帧",
        "  • restart out              : 拼接主日志与 .bak",
        "  • restart md               : 一键清洗 pos/frc/cell/ener/out",
        "",
        "【♻️ CONVERT 模块】",
        "  • convert pdb              : 从 *pos*.pdb 最后一帧导出 CONTCAR",
        "  • convert pdb_xyz          : 从 PDB 轨迹导出 CELL 与 XYZ",
        "",
        "【⚛️ ESC 模块】",
        "  • dos                      : 当前目录；纯 Gamma 点 evGW0 DOS 初始化",
        "",
        "【🧰 TOOL 模块】",
        "  • pack                     : 当前目录；按编号选择文件，打包到 pack/（显示进度）",
        "",
        "【❓ 帮助】",
        "  • help / -h                : 显示本页",
        "  • version / --version      : 打印版本号",
        "=" * 85,
    ]
    for line in lines:
        _print_help_line(line, color)
