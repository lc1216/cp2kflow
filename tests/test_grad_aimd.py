from aimd.aimd_grad_aimd import _cell_done


def test_cell_done_accepts_pdb_fallback(tmp_path):
    (tmp_path / "cell_opt.out").write_text(
        "CELL OPTIMIZATION COMPLETED\n", encoding="utf-8"
    )
    (tmp_path / "cell_opt-pos-1.pdb").write_text(
        "END\n", encoding="utf-8"
    )
    assert _cell_done(tmp_path) == (True, "")
