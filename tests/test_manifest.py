from manifest import read_manifest, write_manifest


def test_manifest_roundtrip(tmp_path):
    write_manifest(tmp_path, workflow="test", total_steps=100)
    write_manifest(tmp_path, status="running")
    data = read_manifest(tmp_path)
    assert data["workflow"] == "test"
    assert data["total_steps"] == 100
    assert data["status"] == "running"
    assert "updated_at" in data
