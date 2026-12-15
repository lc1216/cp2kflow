import cp2kflow


def test_aimd_single_args_flags():
    target, force, auto_submit = cp2kflow._aimd_single_args(
        ["aimd_single", "aimd_900", "--force", "--no-submit"]
    )
    assert target == "aimd_900"
    assert force is True
    assert auto_submit is False


def test_help_does_not_require_environment(monkeypatch, capsys):
    monkeypatch.setenv("CP2KFLOW_CP2K_DATA", "")
    assert cp2kflow.main(["--help"]) == 0
    assert "cp2kflow" in capsys.readouterr().out
