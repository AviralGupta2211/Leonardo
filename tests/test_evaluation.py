from leonardo.evaluation import inspect_render

def test_missing_artifacts_fail(tmp_path):
    r=inspect_render(tmp_path,expected_frames=3)
    assert not r.passed and r.frame_count==0 and not r.blend_file_exists

def test_artifact_integrity_passes(tmp_path):
    (tmp_path/"scene.blend").write_bytes(b"placeholder"); d=tmp_path/"frames"; d.mkdir()
    for i in range(1,4): (d/f"frame_{i:04d}.png").write_bytes(b"\x89PNG\r\n\x1a\n"+b"test")
    r=inspect_render(tmp_path,expected_frames=3)
    assert r.passed and r.frame_count==3
