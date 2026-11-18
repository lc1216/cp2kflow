#!/bin/bash
# CP2K Cholesky 失败隔离测试
# 用法：
#   bash cholesky_test.sh                 # 只生成测试目录，不提交
#   bash cholesky_test.sh --submit        # 生成并提交
#   bash cholesky_test.sh cell_opt.inp cholesky_tests --submit
#
# 不会修改当前目录的 cell_opt.inp / POSCAR / cp2k_slurm.sh。

set -u

SUBMIT=""
if [ "${1:-}" = "--submit" ]; then
    SUBMIT="--submit"
    shift
fi

BASE_INP="${1:-cell_opt.inp}"
OUTDIR="${2:-cholesky_tests}"
if [ "${3:-}" = "--submit" ]; then
    SUBMIT="--submit"
fi

DATA_DIR="${CP2K_DATA_DIR:-/home/zyn/dft_software/cp2k-2026.1/data}"
GPU_BIN="${CP2KFLOW_CP2K_BIN:-/home/zyn/dft_software/cp2k-2026.1/build-gpu/bin/cp2k.psmp}"
CPU_BIN="${CP2K_CPU_BIN:-/home/zyn/dft_software/cp2k-2026.1/build/bin/cp2k.psmp}"

if [ ! -f "$BASE_INP" ]; then
    echo "[错误] 找不到 $BASE_INP"
    exit 1
fi
if [ ! -f POSCAR ]; then
    echo "[错误] 找不到 POSCAR"
    exit 1
fi
if [ ! -f cp2k_slurm.sh ]; then
    echo "[错误] 找不到 cp2k_slurm.sh"
    exit 1
fi

echo "== 0. 结构检查 =="
python - <<'PY'
from ase.io import read
import numpy as np
at = read('POSCAR')
d = at.get_all_distances(mic=True)
np.fill_diagonal(d, 1e9)
i, j = np.unravel_index(np.argmin(d), d.shape)
print('原子数:', len(at))
print('最近距离: %.3f A' % d[i, j])
print('原子对:', i, at[i].symbol, '<->', j, at[j].symbol)
PY

echo
echo "== 1. 基组/赝势检查 =="
if [ -f "$DATA_DIR/BASIS_MOLOPT" ]; then
    grep -m1 'Fe.*DZVP-MOLOPT-SR-GTH-q16' "$DATA_DIR/BASIS_MOLOPT" \
        && echo "  Fe q16 基组: OK" || echo "  Fe q16 基组: 未找到"
    grep -m1 'GTH-PBE-q16' "$DATA_DIR/GTH_POTENTIALS" \
        && echo "  GTH-PBE-q16: OK" || echo "  GTH-PBE-q16: 未找到"
else
    echo "  [警告] 找不到 $DATA_DIR/BASIS_MOLOPT"
fi

echo
echo "== 2. 生成测试输入 =="
if [ -e "$OUTDIR" ]; then
    echo "[错误] $OUTDIR 已存在；请换一个目录名或先移走"
    exit 1
fi
mkdir -p "$OUTDIR"

python - "$BASE_INP" "$OUTDIR" "$DATA_DIR" "$GPU_BIN" "$CPU_BIN" <<'PY'
import os
import re
import shutil
import sys

base, outdir, data_dir, gpu_bin, cpu_bin = sys.argv[1:6]
with open(base, 'r', encoding='utf-8') as f:
    base_lines = f.readlines()


def remove_block(lines, tag):
    out = []
    skip = False
    for line in lines:
        u = line.strip().upper()
        if not skip and u.startswith('&' + tag) and not u.startswith('&END'):
            skip = True
            continue
        if skip:
            if u.startswith('&END ' + tag):
                skip = False
            continue
        out.append(line)
    return out


def remove_keyword(lines, key):
    return [line for line in lines if not line.strip().upper().startswith(key.upper())]


def make_single(lines):
    out = []
    for line in lines:
        u = line.strip().upper()
        if u.startswith('RUN_TYPE'):
            out.append('  RUN_TYPE ENERGY\n')
        else:
            out.append(line)
    return remove_block(out, 'CELL_OPT')


def add_scf_line(lines, text):
    out = []
    inserted = False
    for line in lines:
        out.append(line)
        if not inserted and line.strip().upper() == '&SCF':
            out.append('      ' + text + '\n')
            inserted = True
    return out


def set_eps(lines, key, value):
    out = []
    found = False
    for line in lines:
        if re.match(r'^\s*' + re.escape(key) + r'\b', line, re.IGNORECASE):
            indent = line[:len(line) - len(line.lstrip())]
            out.append(f'{indent}{key} {value}\n')
            found = True
        else:
            out.append(line)
    if not found:
        out = add_scf_line(out, f'{key} {value}')
    return out


variants = {}
base_single = make_single(remove_keyword(base_lines, 'CHOLESKY'))
variants['A_original_single'] = base_single

b = add_scf_line(base_single, 'CHOLESKY OFF')
variants['B_cholesky_off'] = b

c = add_scf_line(base_single, 'CHOLESKY OFF')
c = set_eps(c, 'EPS_DEFAULT', '1.0E-8')
c = set_eps(c, 'EPS_EIGVAL', '1.0E-4')
variants['C_loose_eps'] = c

d = [line.replace('BASIS_SET DZVP-MOLOPT-SR-GTH-q16', 'BASIS_SET DZVP-MOLOPT-GTH')
     for line in base_single]
variants['D_fe_basis'] = d

# 每个变体准备一个目录
for name, lines in variants.items():
    path = os.path.join(outdir, name)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, 'single.inp'), 'w', encoding='utf-8') as f:
        f.writelines(lines)
    shutil.copy2('POSCAR', os.path.join(path, 'POSCAR'))
    shutil.copy2('cp2k_slurm.sh', os.path.join(path, 'cp2k_slurm.sh'))

    slurm = os.path.join(path, 'cp2k_slurm.sh')
    with open(slurm, 'r', encoding='utf-8') as f:
        sl = f.readlines()
    new = []
    for line in sl:
        s = line.strip()
        if s.startswith('INPUT_FILE='):
            new.append('INPUT_FILE="single.inp"\n')
        elif s.startswith('OUTPUT_FILE='):
            new.append('OUTPUT_FILE="single.out"\n')
        elif s.startswith('#SBATCH -J'):
            new.append(f'#SBATCH -J {name}\n')
        elif s.startswith('CP2K_DATA_DIR=') or s.startswith('export CP2K_DATA_DIR='):
            new.append(f'export CP2K_DATA_DIR="{data_dir}"\n')
        elif s.startswith('CP2K_BIN='):
            new.append(f'CP2K_BIN="{gpu_bin}"\n')
        else:
            new.append(line)
    with open(slurm, 'w', encoding='utf-8') as f:
        f.writelines(new)

# 额外生成一个 CPU 版
cpu_dir = os.path.join(outdir, 'E_cpu_build')
os.makedirs(cpu_dir, exist_ok=True)
with open(os.path.join(cpu_dir, 'single.inp'), 'w', encoding='utf-8') as f:
    f.writelines(base_single)
shutil.copy2('POSCAR', os.path.join(cpu_dir, 'POSCAR'))
shutil.copy2('cp2k_slurm.sh', os.path.join(cpu_dir, 'cp2k_slurm.sh'))

slurm = os.path.join(cpu_dir, 'cp2k_slurm.sh')
with open(slurm, 'r', encoding='utf-8') as f:
    sl = f.readlines()
new = []
for line in sl:
    s = line.strip()
    if s.startswith('INPUT_FILE='):
        new.append('INPUT_FILE="single.inp"\n')
    elif s.startswith('OUTPUT_FILE='):
        new.append('OUTPUT_FILE="single.out"\n')
    elif s.startswith('#SBATCH -J'):
        new.append('#SBATCH -J E_cpu_build\n')
    elif s.startswith('#SBATCH --gres'):
        continue
    elif s.startswith('CP2K_BIN='):
        new.append(f'CP2K_BIN="{cpu_bin}"\n')
    elif s.startswith('CP2K_DATA_DIR=') or s.startswith('export CP2K_DATA_DIR='):
        new.append(f'export CP2K_DATA_DIR="{data_dir}"\n')
    else:
        new.append(line)
with open(slurm, 'w', encoding='utf-8') as f:
    f.writelines(new)

print('已生成:')
for name in list(variants) + ['E_cpu_build']:
    print(' ', os.path.join(outdir, name))
PY

echo
echo "== 3. 测试目录 =="
ls -1 "$OUTDIR"

if [ "$SUBMIT" != "--submit" ]; then
    echo
    echo "未提交。检查后执行："
    echo "  for d in $OUTDIR/*/; do (cd \"\$d\" && sbatch cp2k_slurm.sh); done"
    exit 0
fi

echo
echo "== 4. 提交作业 =="
IDS=""
for d in "$OUTDIR"/*/; do
    id=$(cd "$d" && sbatch --parsable cp2k_slurm.sh)
    echo "  $d -> $id"
    IDS="${IDS}${id},"
done
IDS="${IDS%,}"

echo
echo "== 5. 等待作业结束 =="
while true; do
    n=$(squeue -h -j "$IDS" -o "%i" 2>/dev/null | wc -l)
    [ "$n" -eq 0 ] && break
    echo "  仍有 $n 个作业运行..."
    sleep 10
done

echo
echo "== 6. 结果 =="
for d in "$OUTDIR"/*/; do
    echo
    echo "----- $(basename "$d") -----"
    if [ -f "$d/single.out" ]; then
        grep -m1 -E 'SCF WAVEFUNCTION OPTIMIZATION|Cholesky decompose|ABORT|PROGRAM STARTED' "$d/single.out" || true
        grep -m1 -E 'GLOBAL\| Run type|GLOBAL\| Input file' "$d/single.out" || true
    else
        echo "  没有 single.out"
    fi
done

echo
echo "完成。重点看哪个变体出现了 SCF WAVEFUNCTION OPTIMIZATION。"
