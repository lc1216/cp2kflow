"""修复效果人工核对demo（跑完自删，不属于测试套件）。

用法: python tests/_demo_fix_evidence.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from helpers import (  # noqa: E402
    CELL_OPT_ANSWERS_UZH,
    SLURM_TEMPLATE,
    fake_cp2k_data,
    fake_multiwfn,
    patched_inputs,
    read,
    run_silently,
    workdir,
    write,
    write_cp2k_trajectory,
    write_multiwfn_output,
    write_poscar,
    MULTIWFN_CP2K_TEMPLATE,
    MULTIWFN_TEMPLATE_NO_MOTION,
)

from flows import restart  # noqa: E402
from flows.opt import cell_opt  # noqa: E402
from flows.opt import geo_opt  # noqa: E402


def demo_restart():
    print("=" * 78)
    print("[P0-1] restart 生成的 cp2k_restart.sh")
    print("=" * 78)
    with workdir("demo-restart"):
        write("cp2k_slurm.sh", SLURM_TEMPLATE)
        write("aimd-1.restart", "# restart\n")
        write("aimd.out", "# old log\n")
        run_silently(restart.run_restart_workflow)
        print(read("cp2k_restart.sh").replace("\r\n", "\n"), end="")


def demo_cell_opt():
    print("=" * 78)
    print("[P0-2] cell 生成的势函数 / RUN_TYPE")
    print("=" * 78)
    with workdir("demo-cell"):
        write_poscar()
        with fake_cp2k_data(), \
             fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_CP2K_TEMPLATE)), \
             patched_inputs(CELL_OPT_ANSWERS_UZH):
            run_silently(cell_opt.run_cell_opt_workflow)
        for line in read("cell_opt.inp").splitlines():
            if any(k in line.upper() for k in ("POTENTIAL", "BASIS_SET ", "RUN_TYPE", "MULTIPLICITY", "UKS")):
                print("   " + line)


def demo_geo_poscar():
    print("=" * 78)
    print("[P0-4] geo 不再覆盖原始 POSCAR")
    print("=" * 78)
    with workdir("demo-geo"):
        write_poscar()
        before = read("POSCAR")
        write("cell_opt.inp", MULTIWFN_CP2K_TEMPLATE)
        write_cp2k_trajectory(
            "cell_opt",
            cells=[(1, 0.0, (5.5, 0, 0, 0, 5.5, 0, 0, 0, 5.5))],
            frames=[[("Fe", 0.05, 0.05, 0.05), ("Cl", 4.9, 4.9, 4.9)]],
        )
        with fake_multiwfn(lambda c, s, w: write_multiwfn_output(s, MULTIWFN_CP2K_TEMPLATE)):
            run_silently(geo_opt.run_geo_opt_workflow)
        print(f"   POSCAR 内容是否保持不变 : {read('POSCAR') == before}")
        print(f"   POSCAR.relaxed 是否生成  : {os.path.exists('POSCAR.relaxed')}")
        print(f"   geo_opt.inp RUN_TYPE     : {[l.strip() for l in read('geo_opt.inp').splitlines() if 'RUN_TYPE' in l]}")


def demo_aimd_missing_motion():
    print("=" * 78)
    print("[P1-5] AIMD 模板缺 &MOTION 时的报错（原为 IndexError）")
    print("=" * 78)
    from flows.aimd.utils import rebuild_inp_for_aimd
    from ase import Atoms

    try:
        rebuild_inp_for_aimd(
            MULTIWFN_TEMPLATE_NO_MOTION.splitlines(keepends=True),
            Atoms("Fe", positions=[(0, 0, 0)]), 100, 1.0, 300.0, "NVT", "keep",
            0, 3, True, True, "10", "1000", "2", "50.0", "1.0E-6",
            source="/abs/path/geo_opt.inp",
        )
    except ValueError as exc:
        print(f"   ValueError: {exc}")


def demo_charge_spin():
    """Phase 2 证据：同一母版账本下，删原子后的多重度由剩余磁矩推导。"""
    print("=" * 78)
    print("[Phase2] 电荷/自旋单一真相源（Li8Fe4Cl8，母版 MULT=17、Fe MAG=4）")
    print("=" * 78)
    from flows.common import compute_charge_multiplicity, load_inherited_config, print_charge_spin_report
    from test_charge_spin import FULL, PARENT_LINES

    cfg = load_inherited_config(PARENT_LINES)
    cases = [
        ("完整态", FULL),
        ("删 1 个 Fe（磁性中心减少）", _drop(FULL, "Fe")),
        ("删 1 个 Li（非磁性原子）", _drop(FULL, "Li")),
    ]
    for title, symbols in cases:
        decision = compute_charge_multiplicity(
            symbols, cfg.kinds, parent_charge=cfg.charge,
            parent_mult=cfg.multiplicity, parent_uks=cfg.uks, label=title)
        print_charge_spin_report(decision, title=f"{title}  (N={decision.n_electrons})")

    print("   对比：旧实现只看价电子奇偶，会给出 MULT=1（或 2），把 Fe 的自旋态洗掉。\n")


def _drop(symbols, elem):
    out = list(symbols)
    out.remove(elem)
    return out


def demo_phase3_config_slurm():
    """Phase 3 证据：CP2K data 目录自动探测 + Slurm 脚本统一改写。"""
    print("=" * 78)
    print("[Phase3] CP2K data 目录自动探测 + Slurm 脚本统一改写")
    print("=" * 78)
    from core import config
    from core import slurm

    with fake_cp2k_data() as root:
        basis, potential = config.resolve_basis_files("uzh")
        print(f"   自动探测到的 data 目录 : {root}")
        print(f"   UZH 基组 / 势文件      : {os.path.basename(basis)} / {os.path.basename(potential)}")

    lines = [
        "#!/bin/bash\n",
        "#SBATCH -t 24:00:00\n",              # 墙钟会被改
        "INPUT_FILE=aimd.inp\n",              # 无引号 + 会被改
        "srun cp2k.psmp -i $INPUT_FILE\n",    # 无关行必须原样保留
    ]
    out = slurm.rewrite_slurm_script(lines, input_file="neb.inp", output_file="neb.out",
                                     walltime="48", job_name="neb_job")
    print("   统一改写结果 (job/time/input/output 四件套):")
    for line in out:
        print("     " + line.rstrip())
    print()


def demo_phase4_job_layer():
    """Phase 4 证据：只生成不提交的预览 + 作业状态推进（不需要真实集群）。"""
    print("=" * 78)
    print("[Phase4] Slurm 作业层：批量提交预览 + 状态推进 + 失败诊断")
    print("=" * 78)
    from core import slurm

    with workdir("demo-slurm"):
        for name in ("grad_00", "grad_01", "grad_02"):
            write(os.path.join(name, "cp2k_slurm.sh"), SLURM_TEMPLATE)
        print("   --no-submit 批量提交预览（不会真的提交）:")
        slurm.submit_many(["grad_00", "grad_01", "grad_02"], dry_run=True)

    # 用脚本化的状态序列模拟两个作业：一个跑完，一个失败
    scripted = {"111": ["PENDING", "PENDING", "RUNNING", "COMPLETED"],
                "222": ["PENDING", "RUNNING", "FAILED"]}

    def fake_state(job_id):
        states = scripted.get(str(job_id)) or ["COMPLETED"]
        return states.pop(0) if len(states) > 1 else states[0]

    original_state = slurm.job_state
    slurm.job_state = fake_state
    try:
        print("\n   状态推进（t=0 起，sleep 被替换为立即返回）:")
        result = slurm.wait_for(
            ["111", "222"], poll_seconds=0, grace_cycles=2, sleep=lambda _s: None,
            on_tick=lambda states, elapsed: print(f"     t={elapsed:.0f}s  {states}"))
        print(f"   -> 结束状态 : {result.states}")
        print(f"   -> 失败作业 : {[slurm.job_report(j) for j in result.failed]}")
    finally:
        slurm.job_state = original_state
    print()


def demo_phase6_neb_energy():
    """Phase 6 证据：NEB 能量监控改用 ASE 平滑拟合求真实势垒与 TS 位置。"""
    print("=" * 78)
    print("[Phase6] conv neb_energy：按 STEP NUMBER 对齐 + 平滑拟合势垒/TS 定位")
    print("=" * 78)
    from flows import conv

    with workdir("demo-neb-energy"):
        energies = {
            1: {1: -10.00, 2: -9.98, 3: -10.10},
            2: {1: -10.00, 2: -9.95, 3: -10.10},
            3: {1: -10.00, 2: -9.90, 3: -10.10},
            4: {1: -10.00, 2: -9.89, 3: -10.10},
        }
        for replica in (1, 2, 3):
            write("cp2k-BAND{}.out".format(replica), "".join(
                " BAND STEP NUMBER = {}\n"
                " ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] : {:.8f}\n".format(step, energies[step][replica])
                for step in sorted(energies)))

        conv.run_neb_energy_workflow(3)
        import json
        with open("neb_energy.json", encoding="utf-8") as fh:
            payload = json.load(fh)
        print("   JSON 摘要: 步数 = {}, 推荐帧 = {}".format(
            len(payload["steps"]), payload["recommended"]))


if __name__ == "__main__":
    demo_restart()
    demo_cell_opt()
    demo_geo_poscar()
    demo_aimd_missing_motion()
    demo_charge_spin()
    demo_phase3_config_slurm()
    demo_phase4_job_layer()
    demo_phase6_neb_energy()
