from leonardo.evaluation import inspect_render


def test_missing_artifacts_fail(tmp_path):
    report = inspect_render(tmp_path, expected_frames=3)
    assert not report.passed
    assert report.frame_count == 0
    assert not report.blend_file_exists


def test_artifact_integrity_passes(tmp_path):
    (tmp_path / "scene.blend").write_bytes(b"placeholder")
    frames = tmp_path / "frames"
    frames.mkdir()
    for index in range(1, 4):
        (frames / f"frame_{index:04d}.png").write_bytes(
            b"\x89PNG\r\n\x1a\n" + b"test"
        )

    report = inspect_render(tmp_path, expected_frames=3)
    assert report.passed
    assert report.frame_count == 3
