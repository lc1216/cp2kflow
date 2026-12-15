import os
import shutil
import sys

from common import ase_write, stage_relative_data_files
from manifest import write_manifest
from aimd.grad_common import (
    ask_submit,
    ask_walltime,
    balance_charge,
    batch_submit,
    load_base_atoms,
    load_cell_template,
    parse_dft_props,
    parse_initial_multiplicity,
    parse_q_map,
    prompt_removal_plan,
    rewrite_slurm,
    stage_name,
)
from aimd.utils import ensure_geo_outputs, rebuild_inp_for_geo


def run_aimd_grad_opt_workflow(target_dir="gradient_opt"):
    print("\n" + "=" * 68)
    print("  阶段 1 (aimd_grad_opt): 批量扣原子 + 生成/提交 cell_opt（晶胞+原子全弛豫）")
    print("=" * 68)

    geo_lines = load_cell_template()
    base_atoms = load_base_atoms()
    inherited_uks, _ = parse_dft_props(geo_lines)
    initial_mult = parse_initial_multiplicity(geo_lines)
    q_map = parse_q_map(geo_lines)

    matched, total, step, mode, seed, stages, pool = prompt_removal_plan(base_atoms)
    walltime = ask_walltime()

    target = os.path.abspath(target_dir)
    os.makedirs(target, exist_ok=True)

    summary = [
        f"阶段: CELL_OPT\n",
        f"扣除元素: {matched}\n",
        f"基底总数: {total}\n",
        f"每次扣除: {step}\n",
        f"模式: {mode}\n",
        f"随机种子: {seed}\n",
        f"Slurm 时限: {walltime}\n",
        "=" * 60 + "\n",
    ]

    created = []
    submittable = []
    for idx, num_del in enumerate(stages):
        name = stage_name(idx, num_del, total)
        sub = os.path.join(target, name)
        if os.path.exists(sub):
            print(f"  [跳过] 已存在，不覆盖: {sub}")
            summary.append(f"[{name}] 跳过：目录已存在\n")
            continue

        os.makedirs(sub)
        removed = pool[:num_del]
        keep = [i for i in range(len(base_atoms)) if i not in removed]
        atoms = base_atoms[keep]
        charge, mult, valence = balance_charge(
            atoms, q_map, inherited_uks, initial_mult=initial_mult
        )

        inp_lines = rebuild_inp_for_geo(geo_lines, atoms, charge, mult, inherited_uks, relax_cell=True)
        inp_lines = ensure_geo_outputs(inp_lines)
        inp_path = os.path.join(sub, "cell_opt.inp")
        with open(inp_path, "w", encoding="utf-8") as f:
            f.writelines(inp_lines)
        write_manifest(
            sub,
            workflow="aimd_grad_opt",
            input="cell_opt.inp",
            relax_cell=True,
            status="created",
        )
        ase_write(os.path.join(sub, "POSCAR"), atoms, format="vasp", direct=True)

        if os.path.exists("cp2k_slurm.sh"):
            shutil.copy2("cp2k_slurm.sh", os.path.join(sub, "cp2k_slurm.sh"))
            rewrite_slurm(
                os.path.join(sub, "cp2k_slurm.sh"),
                "cell_opt.inp",
                "cell_opt.out",
                "grad_opt",
                walltime,
            )
            submittable.append(sub)
        else:
            print(f"  [提示] 根目录无 cp2k_slurm.sh，跳过 {name} 的提交脚本")

        stage_relative_data_files(os.getcwd(), sub, inp_path)

        del_ids = ", ".join(str(i + 1) for i in sorted(removed)) if removed else "无"
        summary.append(
            f"[{name}] 扣除 {num_del:2d} | 剩余 {len(atoms):2d} | "
            f"CHARGE={charge}, MULT={mult}, VALENCE={valence} | 删除序号: {del_ids}\n"
        )
        print(f"  [生成] {name}: 剩余 {len(atoms)} 原子, CHARGE={charge}, MULT={mult}")
        created.append(sub)

    with open(os.path.join(target, "gradient_cellopt_records.txt"), "w", encoding="utf-8") as f:
        f.writelines(summary)

    print(f"\n目录: {target}")
    print(f"生成 {len(created)} 个 cell_opt 任务，跳过 {len(stages) - len(created)} 个已存在目录")

    if submittable and ask_submit(len(submittable), "cell_opt"):
        batch_submit(submittable)
    else:
        print("未提交；可手动执行：")
        print(f"  for d in {target}/grad_*/; do (cd \"$d\" && sbatch cp2k_slurm.sh); done")


if __name__ == "__main__":
    run_aimd_grad_opt_workflow(sys.argv[1] if len(sys.argv) > 1 else "gradient_opt")
