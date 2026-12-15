from aimd.utils import ensure_geo_outputs, replace_cell_block


def test_replace_cell_only_touches_subsys():
    lines = [
        "&FORCE_EVAL\n",
        "  &SUBSYS\n",
        "    &CELL\n",
        "      A 1 0 0\n",
        "    &END CELL\n",
        "  &END SUBSYS\n",
        "  &PRINT\n",
        "    &CELL\n",
        "      &EACH\n",
        "        GEO_OPT 1\n",
        "      &END EACH\n",
        "    &END CELL\n",
        "  &END PRINT\n",
        "&END FORCE_EVAL\n",
    ]
    out = "".join(replace_cell_block(lines, [[2, 0, 0], [0, 3, 0], [0, 0, 4]]))
    assert "A 2.0000000000 0.0000000000 0.0000000000" in out
    assert out.count("&CELL") == 2
    assert "&EACH" in out


def test_ensure_geo_outputs_forces_xyz_and_cell():
    lines = [
        "&MOTION\n",
        "  &PRINT\n",
        "    &TRAJECTORY\n",
        "      FORMAT pdb\n",
        "    &END TRAJECTORY\n",
        "  &END PRINT\n",
        "&END MOTION\n",
    ]
    out = ensure_geo_outputs(lines)
    text = "".join(out)
    assert "FORMAT xyz" in text
    assert "FORMAT pdb" not in text
    assert "&CELL" in text
