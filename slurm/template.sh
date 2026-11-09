#!/bin/bash
# 本脚本由 cp2kflow 的 slurm 生成器（python cp2kflow.py slurm）生成
#SBATCH -p {{PARTITION}}                 # 分区（队列）
#SBATCH -A {{ACCOUNT}}                 # 账户/项目名
#SBATCH -N {{NODES}}                     # 节点数
#SBATCH --ntasks-per-node={{NTASKS_PER_NODE}}     # MPI 进程数
#SBATCH --cpus-per-task={{CPUS_PER_TASK}}        # 每个进程的 OpenMP 线程数
#SBATCH --mem={{MEMORY}}               # 内存申请
#SBATCH -t {{TIME}}             # 时间限制
#SBATCH -J {{JOB_NAME}}         # 作业名称
#SBATCH -o %j.out
#SBATCH -e %j.err

# ==========================================
# 1. 终极安全机制：防僵尸进程与内存泄漏
# ==========================================
cleanup() {
    local exit_code=$?
    echo "========================================"
    echo "作业于 $(date) 捕获到结束/中断信号"
    echo "正在清理底层 CP2K 子进程，释放节点内存..."
    pkill -P $$
    echo "清理完毕。退出码: $exit_code"
    echo "========================================"
    exit $exit_code
}
trap cleanup EXIT SIGINT SIGTERM

# ==========================================
# 2. 核心环境与内存解锁
# ==========================================
# 无限制释放栈内存，防止波函数计算时段错误崩溃
ulimit -s unlimited
# 加载 CP2K 编译环境（按你的机器修改）
source {{CP2K_SETUP}}

# ==========================================
# 3. 混合并行 (MPI+OpenMP) 满载优化策略
# ==========================================
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
export OMP_PLACES=cores
export OMP_PROC_BIND=close
export OMP_STACKSIZE={{OMP_STACKSIZE}}         # 给多线程分配充足的栈空间
export MKL_NUM_THREADS=1          # 压制底层数学库的抢核行为
export OPENBLAS_NUM_THREADS=1
export CP2K_DATA_DIR="{{CP2K_DATA_DIR}}"

# ==========================================
# 4. 任务调度与执行 (绝对避免 1% CPU 陷阱)
# ==========================================
# 既然用了 --cpus-per-task，就必须用 .psmp (混合并行版)
CP2K_BIN="{{CP2K_BIN}}"

# 指定本次任务的 CP2K 输入/输出文件
INPUT_FILE="{{INPUT_FILE}}"
OUTPUT_FILE="{{OUTPUT_FILE}}"

# 运行前文件存在性检查 (防呆设计)
if [ ! -f "$INPUT_FILE" ]; then
    echo "❌ 严重错误: 找不到输入文件 $INPUT_FILE ！！！"
    exit 1
fi

echo "🚀 开始执行 CP2K 任务..."
echo "节点: $SLURM_NODELIST | 调度模式: $SLURM_NTASKS MPI x $OMP_NUM_THREADS OpenMP"

# 使用原生 MPI 启动器，让 CP2K 自己的通信库接管绑核
{{MPI_LAUNCHER}} -np $SLURM_NTASKS "$CP2K_BIN" -i "$INPUT_FILE" -o "$OUTPUT_FILE"
mpi_status=$?
if [ $mpi_status -ne 0 ]; then
    echo "❌ CP2K / MPI 异常退出，退出码: $mpi_status（请检查 $OUTPUT_FILE 与作业 err 文件）"
    exit $mpi_status
fi

echo "✅ 任务顺利结束于: $(date)"
