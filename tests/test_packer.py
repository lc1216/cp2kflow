import tarfile

from packer.packer import _parse_selection, run_pack_workflow


def test_parse_selection():
    assert _parse_selection("", 3) == [1, 2, 3]
    assert _parse_selection("1 3", 3) == [1, 3]
    assert _parse_selection("2-3", 3) == [2, 3]


def test_pack_creates_pack_dir(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.txt").write_text("a" * 10, encoding="utf-8")
    (tmp_path / "b.txt").write_text("b" * 20, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    answers = iter(["1 2", "y"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))
    run_pack_workflow()
    archives = list((tmp_path / "pack").glob("*.tar.gz"))
    assert len(archives) == 1
    with tarfile.open(archives[0]) as tar:
        assert sorted(tar.getnames()) == ["a.txt", "b.txt"]
