from aimd.aimd_restart import _resolve_total_steps


def test_restart_total_prefers_manifest():
    assert _resolve_total_steps(15000, 12000, 6000, 9000) == 15000


def test_restart_total_uses_input_total():
    assert _resolve_total_steps(0, 12000, 6000, 9000) == 12000


def test_restart_total_uses_checkpoint_plus_remaining():
    assert _resolve_total_steps(0, 0, 6000, 9000) == 15000
