#: 命令注册表：`cp2kflow._dispatch` 里每个分支都必须在这里登记。
#: 防漂移测试（tests/test_clihelp.py）把这张表与 _dispatch 的实际分支逐一比对，
#: 新增命令却忘了登记时直接失败——避免"帮助菜单里查不到某个命令"。
COMMANDS = {
    # 结构优化
    "cell": "全胞变胞晶格优化初始化",
    "geo": "固定单胞高精度优化校准",
    # 电子结构
    "dos": "纯 Gamma 点 GW-DOS 建档（含 GW/PDOS 面板）",
    # 能带寻径
    "neb": "一体化 NEB 流水线（端点建模→递交→监控→插值）",
    "neb3": "能带接力重启（提取指定帧全部镜像续跑）",
    # 动力学
    "aimd_single": "单点缺陷动力学造样",
    "aimd_grad": "梯度累计扣取批量 AIMD",
    # 断点与转换
    "restart": "断点接力 + 轨迹/日志重叠清洗缝合",
    "convert": "PDB 轨迹逆向提取（CONTCAR / CELL+XYZ）",
    # 监控
    "conv": "收敛与能带监控（含 ASE 平滑拟合势垒/TS）",
    # 工具
    "slurm": "生成/更新提交脚本（内置 cpu/gpu profile）",
    "scf": "SCF 失败诊断与 &SCF 升级重投",
    "recover": "失败分类与自动恢复（只有 SCF 才改输入）",
    "spec": "非交互任务规格（脚本/CI 驱动）",
    "help": "帮助菜单",
}


def command_names():
    """供防漂移测试使用的命令名集合。"""
    return set(COMMANDS)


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
    print("【⚙️ OPT 模块 - 结构几何弛豫优化】")
    print("   - python cp2kflow.py cell                 : 全胞变胞晶格优化初始化 (自适应 UKS 自旋极化、过渡金属 Hubbard U 矩阵绑定与 MULTIPLICITY 锁死)")
    print("   - python cp2kflow.py geo              : 固定单胞高精度优化校准 (1对1精准缝合置换母版高级电子步与高精 SCF/混合网格参数)")
    print("")
    print("【⚛️ ESC 模块 - 高阶电子结构计算】")
    print("   - python cp2kflow.py dos [--profile cpu|gpu] : 超胞纯 Gamma 点 GW-DOS 初始化 (Multiwfn 托管建档 + UZH 基组缝合 + GW/PDOS 参数面板)")
    print("")
    print("【🧭 NEB 模块 - 过渡态橡皮筋能带寻径】")
    print("   - python cp2kflow.py neb [文件夹]         : 一体化全自动流水线 (端点建模优化自动递交 -> 进程守护监控 -> 收敛后自动插值并提交 NEB)")
    print("   - python cp2kflow.py neb3 [帧数序号]       : 能带时空拦截与接力重启 (自动提取指定步全部镜像，接力续跑)")
    print("")
    print("【🔬 AIMD 模块 - 高阶动力学反应模拟】")
    print("    [前置依赖说明]: 运行以下动力学命令前，须确保已完成结构优化 (生成 geo_opt.inp 并计算完成)，")
    print("                   AIMD 模块将自动寻找并读取优化收敛后的结构文件 (geo_opt-1.restart)。")
    print("    - python cp2kflow.py aimd_single [文件夹] : 单点缺陷动力学特异化造样 (支持定点/随机空位剔除，注入 ASPC 外推机制、CSVR 控温与 Slurm 自动递交)")
    print("    - python cp2kflow.py aimd_grad   [文件夹] : 梯度累计扣取批量 AIMD (支持 0/1 奇偶模式、阶梯步长累计裁剪、随机种子死锁与 eV 门禁)")
    print("")
    print("【🔄 RESTART 模块 - 原地断点接力大闸】")
    print("   - python cp2kflow.py restart              : 原地独立接力续跑控制 (自适应捞取最新 *.restart 断点树，自动备份历史主日志为 .out.bak，一键衍生 cp2k_restart.sh 并生成手动递交引导)")
    print("   - python cp2kflow.py restart pos          : 位置轨迹时空重叠清洗 (自动扫描当前目录下所有包含 'pos' 的 *.xyz 位置轨迹，精准剔除因续跑导致的重复步 i 冗余帧并独立导出为 *-restart.xyz)")
    print("   - python cp2kflow.py restart frc          : 受力轨迹时空重叠清洗 (自动扫描当前目录下所有包含 'frc' 的 *.xyz 受力轨迹，精准剔除因续跑导致的重复步 i 冗余帧并独立导出为 *-restart.xyz)")
    print("   - python cp2kflow.py restart cell         : 晶胞轨迹时空重叠清洗 (自动扫描当前目录下所有 *.cell 晶胞参数文件，精准剔除第一列 Step 回溯行并独立导出为 *-restart.cell)")
    print("   - python cp2kflow.py restart ener         : 能量轨迹时空重叠清洗 (自动扫描当前目录下所有 *.ener 能量热力学文件，精准剔除第一列 Step Nr. 回溯行并独立导出为 *-restart.ener)")
    print("   - python cp2kflow.py restart out          : 输出日志时空无缝缝合 (自动比对非纯数字主日志与 .bak 备份，基于重叠 Step number 强行切片并无缝拼接为 *-restart.out)")
    print("   - python cp2kflow.py restart md           : AIMD 全能管家一体化排查 : 一键静默扫描上述 pos, frc, cell, ener, out 满足的所有重叠条件，自动完成全套数据矩阵清洗缝合")
    print("")
    print("【♻️  CONVERT 模块 - 逆向格式转换大闸】")
    print("   - python cp2kflow.py convert pdb          : 💡 PDB轨迹逆向提取 CONTCAR : 自动检索含 'pos' 的 *.pdb 变胞优化位置轨迹，强行提取最后一帧并独立安全导出为标准 VASP 格式的 CONTCAR 文件")
    print("   - python cp2kflow.py convert pdb_xyz      : 💡 PDB轨迹级联分解为 CELL & XYZ : 自动提取包含非正交点阵矢量的完整晶胞变胞信息与时空原子位置轨迹")
    print("")
    print("【📊 CONV 模块 - 多维数据矩阵监控中心】")
    print("   - python cp2kflow.py conv                 : 基础弛豫收敛监控大表 (受力/位移格栅 + CELL_OPT 内压收敛列)")
    print("   - python cp2kflow.py conv neb_energy [步数] : 能带能量监控中心 (ASE 平滑拟合势垒/ΔE/TS 定位 + 拓扑审计, 导出 neb_energy.json)")
    print("   - python cp2kflow.py conv neb_force       : 能带力学受力门禁监控 (跨步提取展现整态能带四大核心力学与位移受力达标收敛状态)")
    print("   - python cp2kflow.py conv neb_traj [帧数] : 迁移路径时空叠加阴影图 (自适应过滤邻近局域弹性让步, 迁移离子全时空叠加导出平衡态 POSCAR)")
    print("")
    print("【🌐 全局物理量覆盖开关 (可附加在 cell / neb / aimd_single / aimd_grad 之后)】")
    print("   --spin / --no-spin                       : 强制开启/关闭自旋极化 UKS (省略即交互询问, 优先继承母版)")
    print("   --charge N                               : 强制指定净电荷 CHARGE (默认继承母版)")
    print("   --mult N                                 : 强制指定初始自旋多重度 MULTIPLICITY")
    print("   (环境变量 CP2KFLOW_DEBUG=1 打印完整异常堆栈; geo 会将松弛结构写入 POSCAR.relaxed)")
    print("")
    print("【🚀 提交与编排开关 (neb / aimd_single / aimd_grad / restart / dos)】")
    print("   --profile cpu|gpu                         : 用哪个提交脚本配方 (默认 cpu；内置，无需外源 .sh 母版)")
    print("   --dry-run                                 : 只生成输入文件与提交脚本，回显将执行的 sbatch 命令，不真正提交")
    print("   --no-wait                                 : 提交端点后立即返回 (配合 --skip-endpoints 事后接力)")
    print("   --skip-endpoints                          : 跳过端点建档/提交/等待，直接用既有 IS/FS 收敛轨迹插值")
    print("   --submit / --max-parallel N                : aimd_grad 批量提交 (N 为每波并行上限，队列友好)")
    print("   --ci-neb / --no-ci-neb [--ci-steps N]      : neb 启用爬坡像 CI-NEB (&CI_NEB, 默认先做 5 步 IT-NEB)")
    print("   --scf-fallback N                          : neb 作业失败时自动分类并恢复 (只有 SCF 未收敛才改输入重投; 超时/内存只给建议)")
    print("   --npt-virial X|Y|Z|XY|XZ|YZ                : AIMD 只沿指定方向松弛晶胞 (&BAROSTAT/VIRIAL, 手册限 NPT_F；工具会自动切换到 NPT_F 并提示)")
    print("")
    print("【🔁 失败恢复 (scf / recover)】")
    print("   - python cp2kflow.py scf [目录] [--level N] [--dry-run] [--submit]")
    print("     读日志诊断 SCF 不收敛 → 按阶梯升级 &SCF 策略（原输入时间戳留档）→ 打印/执行重投命令")
    print("   - python cp2kflow.py recover [目录] [--attempts N] [--state STATE] [--submit]")
    print("     失败分类与自动恢复：只有 SCF 未收敛才改输入并重投；超时/内存/磁盘只给建议不改输入；")
    print("     节点瞬时故障（NODE_FAIL）原样重投。可用 --state 直接按 Slurm 状态判定")
    print("")
    print("【📋 SPEC 模块 - 非交互任务规格 (脚本/CI 可驱动)】")
    print("   - python cp2kflow.py spec <规格.json>      : 按规格文件跑完整工作流，不再逐条提问")
    print("   - python cp2kflow.py spec --template neb  : 生成骨架 (含可传参数与提问顺序说明)")
    print("   (规格文件也可用 .yaml，需要环境里有 PyYAML；否则请用 JSON)")
    print("")
    print("【🖥 SLURM 模块 - 提交脚本生成器 (不再依赖外源 .sh)】")
    print("   - python cp2kflow.py slurm [目录]          : 用内置 profile 生成 cp2k_slurm.sh (已有脚本自动时间戳备份)")
    print("   - python cp2kflow.py slurm --profile gpu   : 生成 GPU 异构版脚本 (gres/switch_mpi/LDFLAGS 已内置)")
    print("   - python cp2kflow.py slurm --input aimd.inp --output aimd.out --job-name my_job")
    print("   - python cp2kflow.py slurm --print         : 只打印脚本内容，不落盘")
    print("   (profile 可用环境变量 CP2KFLOW_SLURM_PROFILES=<json> 覆盖/新增)")
    print("")
    print("【⚙️  环境变量 (可选)】")
    print("   CP2KFLOW_DATA_DIR / CP2K_DATA_DIR : CP2K data 目录 (基组/势文件, 默认自动探测)")
    print("   CP2KFLOW_MULTIWFN  : Multiwfn 可执行名或绝对路径 (默认 Multiwfn)")
    print("   CP2KFLOW_WALLTIME  : Slurm 默认墙钟时间 (默认 120:00:00)")
    print("   CP2KFLOW_TM_TABLE  : 覆盖过渡金属 MAG/U 默认值的 JSON 文件")
    print("")
    print("【帮助系统】")
    print("   - python cp2kflow.py help / -h            : 唤醒此说明菜单")
    print("*****************************************************************************************************************************************")