import os

from ase import Atoms
from ase.io import write

from common import _preferred_trajectory, parse_last_frame_with_explicit_cell


def test_preferred_trajectory_picks_newest(tmp_path):
    a = tmp_path / "a-pos-1.xyz"
    b = tmp_path / "b-pos-1.xyz"
    a.write_text("1\n\nH 0 0 0\n", encoding="utf-8")
    b.write_text("1\n\nH 1 2 3\n", encoding="utf-8")
    os.utime(a, (1, 1))
    os.utime(b, (2, 2))
    assert _preferred_trajectory(tmp_path, "xyz").endswith("b-pos-1.xyz")


def test_explicit_cell_reads_last_frame(tmp_path):
    atoms = Atoms("H", positions=[[0.0, 0.0, 0.0]])
    write(tmp_path / "a-pos-1.xyz", atoms, format="xyz")
    out = parse_last_frame_with_explicit_cell(
        tmp_path, [[5, 0, 0], [0, 5, 0], [0, 0, 5]]
    )
    assert out is not None
    assert abs(out.cell[0, 0] - 5.0) < 1e-8
