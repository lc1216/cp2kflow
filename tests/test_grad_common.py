from ase import Atoms

from aimd.grad_common import balance_charge, parse_initial_multiplicity


def test_initial_multiplicity_parsed():
    assert parse_initial_multiplicity(["    MULTIPLICITY 5\n"]) == 5


def test_balance_charge_preserves_compatible_spin():
    atoms = Atoms("Fe", positions=[[0, 0, 0]])
    charge, mult, valence = balance_charge(
        atoms, {"FE": 8}, inherited_uks=True, initial_mult=5
    )
    assert valence == 8
    assert (charge, mult) == (0, 5)


def test_balance_charge_fixes_parity():
    atoms = Atoms("Fe", positions=[[0, 0, 0]])
    charge, mult, valence = balance_charge(
        atoms, {"FE": 9}, inherited_uks=True, initial_mult=1
    )
    assert valence == 9
    assert (charge, mult) == (0, 2)
