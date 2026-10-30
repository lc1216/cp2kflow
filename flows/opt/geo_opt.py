import os
import sys
import glob
import shutil

from core import cp2kinp
from ..common import (ase_read, ase_write, parse_last_frame, build_with_multiwfn, find_structure_file,
                      load_inherited_config, write_job_params)  #[cite: 7]

def run_geo_opt_workflow(legacy_poscar=False):
    """固定单胞高精优化校准。

    `legacy_poscar=True` 时松弛结构覆盖 POSCAR（旧行为）。命令行上的开关已取消，
    改由执行向导提问（非交互走 spec 的 options.legacy_poscar；已取消的环境变量
    CP2KFLOW_LEGACY_POSCAR 不再被读取），因此这里只认参数、不再偷看 sys.argv。
    """
    print("\n==================================================")
    print("     工作流 4 (geo_opt): 基于 cell_opt 母版高精缝合    ")
    print("==================================================")
    pwd = os.getcwd()  #[cite: 7]
    
    optimized_atoms = parse_last_frame(".")  #[cite: 7]
    structure_source = "cell_opt 轨迹末帧"
    if optimized_atoms is None:
        fallback = find_structure_file(("CONTCAR", "POSCAR.relaxed", "POSCAR"))
        if fallback is None:
            print("[错误] 未检测到任何弛豫完结的结构文件(轨迹/CONTCAR/POSCAR.relaxed/POSCAR)！")  #[cite: 7]
            sys.exit(1)  #[cite: 7]
        optimized_atoms = ase_read(fallback)
        structure_source = fallback
        print(f"  ⚠️  [结构锁定]: 轨迹缺失，自动拉取 {fallback} 作为基底")
            
    # 🛡 数据安全：默认绝不覆盖用户的原始 POSCAR（它同时是 cell_opt 的输入底相）。
    #   需要旧行为时在执行向导里回答"是"（非交互走 spec 的 options.legacy_poscar）。
    if legacy_poscar:
        if os.path.exists("POSCAR") and not os.path.exists("POSCAR.orig"):
            shutil.copy2("POSCAR", "POSCAR.orig")
            print("  -> [安全备份] 原始输入结构已归档为 POSCAR.orig")
        print("  ⚠️  [兼容模式] 松弛后结构将覆盖 POSCAR（原始结构见 POSCAR.orig）")
        poscar_name = "POSCAR"
    else:
        poscar_name = "POSCAR.relaxed"
        if os.path.exists("POSCAR"):
            print("  -> [数据保护] 原始 POSCAR 保持不动，松弛结构单独写入 POSCAR.relaxed")

    ase_write(poscar_name, optimized_atoms, format="vasp", direct=True)  #[cite: 7]
    poscar_abs_path = os.path.join(pwd, poscar_name)  #[cite: 7]
    geo_opt_inp_abs_path = os.path.join(pwd, "geo_opt.inp")  #[cite: 7]
    
    cell_opt_template = os.path.join(pwd, "cell_opt.inp")  #[cite: 7]
    if not os.path.exists(cell_opt_template):  #[cite: 7]
        inps = glob.glob(os.path.join(pwd, "*cell_opt*.inp")) + glob.glob(os.path.join(pwd, "*.inp"))  #[cite: 7]
        inps = [f for f in inps if "geo_opt" not in f.lower() and "neb" not in f.lower() and "dos" not in f.lower()]  #[cite: 7]
        if inps:  #[cite: 7]
            cell_opt_template = inps[0]  #[cite: 7]
        else:
            print("[错误] 目录下未检测到任何可供继承的 cell_opt.inp 母版控制流！")  #[cite: 7]
            sys.exit(1)  #[cite: 7]
            
    print(f"  ➔ [母版挂载]: 成功锁定变胞控制流源头: {os.path.basename(cell_opt_template)}")  #[cite: 7]
    
    tmp_multiwfn_inp = os.path.join(pwd, "tmp_multiwfn.inp")  #[cite: 7]
    commands = [poscar_abs_path, "cp2k", tmp_multiwfn_inp, "-1", "3", "0", "q"]  #[cite: 7]
    if not build_with_multiwfn(commands, tmp_multiwfn_inp):
        print("[错误] Multiwfn 未能就地生成几何映射元文件，已中止。")
        sys.exit(1)
        
    with open(tmp_multiwfn_inp, 'r', encoding='utf-8') as f:  #[cite: 7]
        m_lines = f.readlines()  #[cite: 7]

    # 结构化提取几何块（Phase 5）：取代 in_cell / in_coord 逐行状态机
    try:
        mw_doc = cp2kinp.parse(m_lines)
    except cp2kinp.InpParseError as exc:
        print(f"[错误] Multiwfn 产出的临时文件结构不合法: {exc}")
        sys.exit(1)
    cell_sec = mw_doc.find_deep("CELL")
    coord_sec = mw_doc.find_deep("COORD")
    if cell_sec is None or coord_sec is None:
        print("[错误] Multiwfn 产物中缺少 &CELL 或 &COORD 段，无法提取几何结构。")
        sys.exit(1)
    cell_lines = [line.text.strip() for line in cell_sec.lines if line.text.strip()]
    coord_lines = [line.text.strip() for line in coord_sec.lines if line.text.strip()]

    if os.path.exists(tmp_multiwfn_inp):  #[cite: 7]
        os.remove(tmp_multiwfn_inp)  #[cite: 7]
        
    with open(cell_opt_template, 'r', encoding='utf-8') as f:  #[cite: 7]
        orig_lines = f.readlines()  #[cite: 7]

    # 结构化改写（Phase 5）：改 RUN_TYPE、去掉应力张量、&CELL_OPT → &GEO_OPT、缝合 CELL/COORD
    try:
        doc = cp2kinp.parse(orig_lines)
    except cp2kinp.InpParseError as exc:
        print(f"[错误] 母版 {os.path.basename(cell_opt_template)} 结构不合法: {exc}")
        sys.exit(1)

    doc.ensure("GLOBAL").set("RUN_TYPE", "GEO_OPT")

    force_eval = doc.find("FORCE_EVAL")
    if force_eval is not None:
        force_eval.drop("STRESS_TENSOR")
    if doc.find("FORCE_EVAL/STRESS_TENSOR") is not None:
        doc.drop_path("FORCE_EVAL/STRESS_TENSOR")

    cell_opt = doc.find("MOTION/CELL_OPT")
    if cell_opt is not None:
        cell_opt.rename("GEO_OPT")

    subsys = doc.find("FORCE_EVAL/SUBSYS")
    if subsys is None:
        print("[错误] 母版缺少 FORCE_EVAL/SUBSYS 段，无法缝合几何结构。")
        sys.exit(1)
    subsys.ensure("CELL").replace_body([f"      {line}\n" for line in cell_lines])
    subsys.ensure("COORD").replace_body([f"      {line}\n" for line in coord_lines])

    final_geo_lines = doc.dump().splitlines(keepends=True)  #[cite: 7]
        
    with open(geo_opt_inp_abs_path, 'w', encoding='utf-8') as f:  #[cite: 7]
        f.writelines(final_geo_lines)  #[cite: 7]

    inherited_cs = load_inherited_config(orig_lines)
    write_job_params(os.path.join(pwd, "geo_opt.job.json"), {
        "workflow": "geo",
        "template": os.path.basename(cell_opt_template),
        "structure_source": structure_source,
        "n_atoms": len(optimized_atoms),
        "cell_angstrom": optimized_atoms.cell.array.tolist(),
        "relaxed_structure_file": poscar_name,
        "legacy_poscar_overwrite": legacy_poscar,
        # 本工作流不做独立裁决：电荷/自旋原样继承自 cell_opt.inp
        "inherited_charge_spin": {
            "charge": inherited_cs.charge,
            "multiplicity": inherited_cs.multiplicity,
            "uks": inherited_cs.uks,
        },
    })

    print("\n" + "="*50 + "\n🎉 固定单胞高精度控制流 geo_opt.inp 组装完毕！\n -> 精度与 FORMAT 无损放行，&CELL_OPT 已完美换装为 &GEO_OPT 门禁线。\n" + "="*50)  #[cite: 7]
    # 本命令只生成输入文件、从不提交作业：把下一步（以及要填的准确文件名）当场说清楚。
    print("➔ 下一步：python cp2kflow.py slurm      # 输入文件名填 geo_opt.inp，再 sbatch cp2k_slurm.sh")
    print("   （geo 只生成 geo_opt.inp，不提交作业；它继承自 cell_opt.inp 母版，两者都要在目录里。）")