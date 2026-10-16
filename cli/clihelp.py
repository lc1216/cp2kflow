#: 命令注册表：单一真相源在 `core/registry.py`（纯声明式数据，谁都能 import 而无循环）。
#:
#: 本模块只是它的**展示层**：菜单那一行（在哪个目录执行 + 一行作用）来自表里的
#: `directory` / `summary` 字段，分组顺序来自 `group` 字段。因此
#: "注册了命令却忘了写菜单" 这种漂移在结构上就不可能发生；
#: 防漂移测试（tests/test_command_registry.py）另外守住"表 ↔ 路由 ↔ spec ↔ 文档"四边一致。
#:
#: 完整手册（执行目录原文/前置条件/参数/产物/常见坑/相关测试）见 docs/commands.md。
from core import registry

#: 兼容视图：`{命令: (在哪个目录执行, 一行作用)}`，由注册表派生（不再手工维护）。
COMMANDS = registry.command_map()

#: 菜单分组：只影响打印顺序与分组标题，不影响注册表本身。
#: 条目自带 `group` 键；`GROUP_MISC`（也是 `Command` 的默认分组）有兜底标题，
#: 没写进任何标题的命令会被自动补到最后一组，菜单因此永远漏不掉命令。
_GROUP_TITLES = (
    (registry.GROUP_OPT, "【⚙️ OPT 模块 - 结构几何弛豫优化】"),
    (registry.GROUP_ESC, "【⚛️ ESC 模块 - 高阶电子结构计算】"),
    (registry.GROUP_NEB, "【🧭 NEB 模块 - 过渡态橡皮筋能带寻径】"),
    (registry.GROUP_AIMD, "【🔬 AIMD 模块 - 高阶动力学反应模拟】"),
    (registry.GROUP_RESTART, "【🔄 RESTART 模块 - 原地断点接力大闸】"),
    (registry.GROUP_CONVERT, "【♻️  CONVERT 模块 - 逆向格式转换大闸】"),
    (registry.GROUP_CONV, "【📊 CONV 模块 - 多维数据矩阵监控中心】"),
    (registry.GROUP_TOOLS, "【🖥 SLURM / 恢复 / 规格 / 帮助】"),
    (registry.GROUP_MISC, "【🧩 其他命令】"),
)


def command_names():
    """供防漂移测试使用的命令名集合（来自注册表）。"""
    return registry.command_names()


def _display_width(text):
    """按终端显示宽度计（中日韩全角字符算 2 格），用于把菜单列对齐。"""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text, width):
    return text + " " * max(0, width - _display_width(text))


def _row(name, directory, purpose):
    return f"   {_pad(name, 13)}| {_pad(directory, 44)} | {purpose}"


def _command_row(name):
    entry = registry.lookup(name)
    return _row(entry.name, entry.directory, entry.summary)


def print_help_menu():
    # 🌟 完美复刻图片样式：全星号外框 + 3D立体双线描边阴影 Block 字型 + 右侧流式对齐版权大闸
    print("*****************************************************************************************************************************************")
    print("  ██████╗ ██████╗ ██████╗ ██╗  ██╗███████╗██╗      ██████╗ ██╗    ██╗      v.2026.06.23")
    print(" ██╔════╝ ██╔══██╗╚════██╗██║ ██╔╝██╔════╝██║     ██╔═══██╗██║    ██║      Copyright (c) 2026 University of")
    print(" ██║      ██████╔╝ █████╔╝█████╔╝ █████╗  ██║     ██║   ██║██║ █╗ ██║      CP2KFLOW Developer Team")
    print(" ██║      ██╔═══╝ ██╔═══╝ ██╔═██╗ ██╔══╝  ██║     ██║   ██║██║███╗██║")
    print(" ╚██████╗ ██║     ███████╗██║  ██╗██║     ███████╗╚██████╔╝╚███╔███╔╝      Copyright (c) 2026")
    print("  ╚═════╝ ╚═╝     ╚══════╝╚═╝  ╚═╝╚═╝     ╚══════╝  ╚════╝  ╚══╝╚══╝")
    print("*****************************************************************************************************************************************")
    print("使用主入口命令: python cp2kflow.py <提示词/命令> [可选参数]")
    print("")
    print("【🚀 执行向导】三步走：cd 到「在哪个目录执行」→ 敲命令 → 按提示回答；")
    print("   每条命令的完整手册（前置条件/参数/产物/常见坑/相关测试）见 docs/commands.md")
    print(_row("命令", "在哪个目录执行", "一句话作用"))
    print("   " + "-" * 13 + "+" + "-" * 47 + "+" + "-" * 32)

    printed = set()
    by_group = registry.groups()
    for group, title in _GROUP_TITLES:
        rows = by_group.get(group, ())
        if not rows:
            continue
        print(title)
        for entry in rows:
            printed.add(entry.name)
            print(_row(entry.name, entry.directory, entry.summary))

    rest = [entry for entry in registry.entries() if entry.name not in printed]
    if rest:
        print("【🧩 其他命令】")
        for entry in rest:
            print(_row(entry.name, entry.directory, entry.summary))

    print("")
    print("【🚀 提交控制】")
    print("   python cp2kflow.py <命令> [目录] [--no-submit]")
    print("")
    print("【帮助系统】")
    print("   - python cp2kflow.py help / -h            : 打印本执行向导")
    print("   - 完整命令手册 : docs/commands.md（每条命令的执行目录/前置条件/参数/产物/常见坑/相关测试）")
    print("*****************************************************************************************************************************************")
