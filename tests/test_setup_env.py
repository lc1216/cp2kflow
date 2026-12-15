from setup_env import _cuda_runtime_lib_dirs


def test_cuda_dirs_from_ldd(tmp_path, monkeypatch):
    (tmp_path / "libnvrtc-builtins.so.13.0").write_text("", encoding="utf-8")
    (tmp_path / "libnvrtc.so.13").write_text("", encoding="utf-8")
    class Result:
        stdout = f"libnvrtc.so.13 => {tmp_path / 'libnvrtc.so.13'} (0x123)\n"
    monkeypatch.setattr("setup_env._run", lambda args: Result())
    assert _cuda_runtime_lib_dirs("/fake/cp2k.psmp") == [str(tmp_path)]
