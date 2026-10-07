#: 命令注册表：`cp2kflow._dispatch` 里每个分支都必须在这里登记。
#: 防漂移测试（tests/test_clihelp.py）把这张表与 _dispatch 的实际分支逐一比对，
#: 新增命令却忘了登记时直接失败——避免"帮助菜单里查不到某个命令"。
#:
#: 每项 = (在哪个目录执行[菜单用简写], 一行作用)。
#: 完整手册（执行目录原文/前置条件/参数/产物/常见坑/相关测试）见 docs/commands.md，
#: 防漂移测试也会检查那份文档覆盖了这里注册的每一条命令。
COMMANDS = {
    # 结构优化
    "cell": ("结构优化工作目录（需 POSCAR）",
             "全胞变胞晶格优化初始化（自旋/Hubbard U/MULTIPLICITY 锁死）"),
    "geo": ("同 cell（母版优先 cell_opt.inp）",
            "固定单胞高精度优化校准（缝合母版电子步，松弛写 POSCAR.relaxed）"),
    # 电子结构
    "dos": ("已优化超胞目录（产物落 dos/）",
            "纯 Gamma 点 GW-DOS 建档（Multiwfn 建档 + 基组缝合 + GW/PDOS 面板）"),
    # 能带寻径
    "neb": ("任意目录（产物落 neb/）",
            "一体化 NEB 流水线（端点建模→递交→守护监控→插值提交）"),
    "neb3": ("能带工作目录（产物落 path_step_<帧>）",
             "能带接力重启（提取指定帧全部镜像续跑）"),
    # 动力学
    "aimd_single": ("结构优化工作目录（产物落 md/）",
                    "单点缺陷动力学造样（空位剔除 + ASPC 外推 + CSVR 控温 + 自动递交）"),
    "aimd_grad": ("结构优化工作目录（产物落 gradient_md/ 多个子目录）",
                  "梯度累计扣取批量 AIMD（0/1 阶梯模式 + 随机种子死锁 + eV 门禁）"),
    # 断点与转换
    "restart": ("断点所在目录（默认当前目录）",
                "断点接力 + 轨迹/日志重叠清洗缝合（裸命令先清洗再接力）"),
    "convert": ("含 *pos*.pdb 轨迹的目录",
                "PDB 轨迹逆向提取（CONTCAR / CELL+XYZ）"),
    # 监控
    "conv": ("含 *.out 或 *-BAND*.out 的目录",
             "收敛与能带监控（含 ASE 平滑拟合势垒/TS 定位）"),
    # 工具
    "slurm": ("目标目录（默认当前目录）",
              "生成/更新提交脚本 cp2k_slurm.sh（内置 cpu/gpu profile）"),
    "scf": ("失败作业所在目录",
            "SCF 失败诊断与 &SCF 阶梯升级重投（原输入时间戳留档）"),
    "recover": ("失败作业所在目录",
                "失败分类与自动恢复（只有 SCF 才改输入）"),
    "spec": ("任意目录（按规格里的 workflow）",
             "非交互任务规格（脚本/CI 驱动）"),
    "help": ("任意目录",
             "帮助菜单（本执行向导；完整手册见 docs/commands.md）"),
}

#: 菜单分组：只影响打印顺序与分组标题，不影响注册表本身。
#: 注册了却没写进任何分组的命令会被自动补到最后一组，菜单因此永远漏不掉命令。
_MENU_GROUPS = (
    ("【⚙️ OPT 模块 - 结构几何弛豫优化】", ("cell", "geo")),
    ("【⚛️ ESC 模块 - 高阶电子结构计算】", ("dos",)),
    ("【🧭 NEB 模块 - 过渡态橡皮筋能带寻径】", ("neb", "neb3")),
    ("【🔬 AIMD 模块 - 高阶动力学反应模拟】", ("aimd_single", "aimd_grad")),
    ("【🔄 RESTART 模块 - 原地断点接力大闸】", ("restart",)),
    ("【♻️  CONVERT 模块 - 逆向格式转换大闸】", ("convert",)),
    ("【📊 CONV 模块 - 多维数据矩阵监控中心】", ("conv",)),
    ("【🖥 SLURM / 恢复 / 规格 / 帮助】", ("slurm", "scf", "recover", "spec", "help")),
)


def command_names():
    """供防漂移测试使用的命令名集合。"""
    return set(COMMANDS)


def _display_width(text):
    """按终端显示宽度计（中日韩全角字符算 2 格），用于把菜单列对齐。"""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text, width):
    return text + " " * max(0, width - _display_width(text))


def _row(name, directory, purpose):
    return f"   {_pad(name, 13)}| {_pad(directory, 44)} | {purpose}"


def _command_row(name):
    directory, purpose = COMMANDS[name]
    return _row(name, directory, purpose)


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
    for title, names in _MENU_GROUPS:
        rows = [name for name in names if name in COMMANDS]
        if not rows:
            continue
        print(title)
        for name in rows:
            printed.add(name)
            print(_command_row(name))

    rest = [name for name in COMMANDS if name not in printed]
    if rest:
        print("【🧩 其他命令】")
        for name in rest:
            print(_command_row(name))

    print("")
    print("【🌐 全局物理量覆盖开关 / 提交与编排开关（哪个开关配哪些命令，见 docs/commands.md）】")
    print("   --spin / --no-spin            : 强制开/关 UKS 自旋极化（省略即交互询问，优先继承母版）")
    print("   --charge N / --mult N         : 强制指定净电荷 / 初始自旋多重度")
    print("   --profile cpu|gpu             : 用哪个提交脚本配方（默认 cpu；内置，无需外源 .sh 母版）")
    print("   --dry-run                     : 只生成输入文件与提交脚本，回显 sbatch 命令，不真正提交")
    print("   --submit / --max-parallel N   : 批量提交与每波并行上限（aimd_grad；scf / recover 也用 --submit）")
    print("   --no-wait / --skip-endpoints  : neb 分段接力（先返回，事后跳过端点直接插值）")
    print("   --ci-neb / --no-ci-neb / --ci-steps N : neb 爬坡像 CI-NEB（默认先做 5 步 IT-NEB）")
    print("   --npt-virial X|Y|Z|XY|XZ|YZ   : AIMD 只沿指定方向松弛晶胞（自动切换 NPT_F 并提示）")
    print("   --scf-fallback N              : neb 端点失败自动分类恢复（只有 SCF 未收敛才改输入）")
    print("   --level N / --attempts N / --state STATE : scf / recover 的升级级别、恢复次数、Slurm 状态判定")
    print("   slurm 专用 --print/--input/--output/--job-name；spec 专用 --template <workflow>")
    print("")
    print("【⚙️  环境变量（可选，详见 docs/commands.md）】")
    print("   CP2KFLOW_DATA_DIR / CP2K_DATA_DIR : CP2K data 目录 (基组/势文件, 默认自动探测)")
    print("   CP2KFLOW_MULTIWFN  : Multiwfn 可执行名或绝对路径 (默认 Multiwfn)")
    print("   CP2KFLOW_WALLTIME  : Slurm 默认墙钟时间 (默认 120:00:00)")
    print("   CP2KFLOW_TM_TABLE  : 覆盖过渡金属 MAG/U 默认值的 JSON 文件")
    print("   CP2KFLOW_SLURM_PROFILES / CP2KFLOW_DEBUG / CP2KFLOW_LEGACY_POSCAR : profile 覆盖 / 异常堆栈 / geo 覆盖 POSCAR")
    print("")
    print("【帮助系统】")
    print("   - python cp2kflow.py help / -h            : 打印本执行向导")
    print("   - 完整命令手册 : docs/commands.md（每条命令的执行目录/前置条件/参数/产物/常见坑/相关测试）")
    print("*****************************************************************************************************************************************")
