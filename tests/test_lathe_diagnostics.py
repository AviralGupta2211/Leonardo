"""Small CPU-only Lathe receipts. No renderer or real shot required."""

import json
from hashlib import sha256

import pytest
from PIL import Image

from experiments.lathe_diagnostics import diagnose


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _replace(folder, frame, image, compression=1):
    path = folder / f"frame_{frame:04d}.png"
    image.save(path, compress_level=compression)
    manifest = folder / "result.json"
    result = json.loads(manifest.read_bytes())
    result["writes"][frame - 1]["sha256"] = _digest(path)
    manifest.write_text(json.dumps(result))


def _frame(f):
    im = Image.new("RGB", (32, 18), (40 + f, 70, 100))
    im.paste((180, 30 + f, 90), (8, 5, 24, 13))
    return im


@pytest.fixture
def shot(tmp_path):
    source = tmp_path / "frozen.json"
    scene = {
        "camera": [[i, 0, 1, 0, 0, 0, 40] for i in range(1, 97)],
        "objects": [{"poses": [[0, 0, 0, 1, 0, 0, 0]] * 96}],
        "lights": [{"poses": [[0, 0, 0, 1, 1, 1]] * 96}],
    }
    source.write_text(json.dumps(scene))
    ids = list(range(1, 97))
    writes = []
    for f in ids:
        path = tmp_path / f"frame_{f:04d}.png"
        _frame(f).save(path, compress_level=1)
        writes.append({"frame": f, "sha256": _digest(path)})
    manifest = {"frames": ids, "size": [32, 18], "scene_sha256": _digest(source), "writes": writes}
    (tmp_path / "result.json").write_text(json.dumps(manifest))
    return tmp_path, source


def test_complete_and_calibrated_without_mutation(shot):
    folder, _ = shot
    before = {p: p.read_bytes() for p in folder.iterdir()}
    report = diagnose(*shot)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert report["passed"] and not report["failed_frames"]
    assert report["frames_checked"] == report["unique_rasters"] == 96
    assert report["transitions_checked"] == 95
    assert report["median_change"] == pytest.approx(1 / 3)
    for kind, n in {"stale": 95, "blank": 96, "changed": 94, "corrupt": 96}.items():
        assert report["calibration"][kind] == {"tested": n, "detected": n, "missed_frames": []}
    assert before == {p: p.read_bytes() for p in folder.iterdir()}


def test_visual_faults_with_matching_receipts(shot):
    folder, _ = shot
    _replace(folder, 10, _frame(9), compression=9)
    _replace(folder, 26, _frame(3))
    almost = _frame(44)
    almost.putpixel((1, 1), (85, 70, 100))
    _replace(folder, 45, almost)
    _replace(folder, 67, Image.new("RGB", (32, 18)))
    _replace(folder, 93, Image.new("RGB", (32, 18), (240, 40, 210)))
    report = diagnose(*shot)
    assert not report["passed"] and not report["errors"]
    assert report["failed_frames"] == [10, 26, 45, 67, 93]
    rows = report["rows"]
    assert rows[9]["sha256"] != rows[8]["sha256"]
    assert rows[9]["duplicate_of"] == 9
    assert "stale" in rows[9]["issues"]
    assert rows[25]["duplicate_of"] == 3
    assert rows[44]["issues"] == ["stale"]
    assert "black" in rows[66]["issues"]
    assert rows[92]["issues"] == ["discontinuity"]
    assert rows[92]["change"] > rows[92]["limits"]["high"]


def test_file_faults_do_not_hide_later_frames_or_bridge_gaps(shot):
    folder, _ = shot
    (folder / "frame_0001.png").unlink()
    (folder / "frame_0020.png").write_bytes(b"damaged")
    _replace(folder, 50, Image.new("RGB", (16, 9)))
    _replace(folder, 51, Image.new("L", (32, 18)))
    _frame(96).save(folder / "frame_0096.png", compress_level=9)
    report = diagnose(*shot)
    assert report["failed_frames"] == [1, 20, 50, 51, 96]
    assert report["frames_checked"] == 92
    rows = report["rows"]
    assert rows[0]["issues"] == ["missing"]
    assert rows[19]["issues"] == ["sha256", "invalid_png"]
    assert "change" not in rows[20]
    assert rows[49]["issues"] == rows[50]["issues"] == ["invalid_png"]
    assert rows[-1]["issues"] == ["sha256"]


def test_truncated_png_with_matching_digest(shot):
    folder, _ = shot
    path = folder / "frame_0037.png"
    path.write_bytes(path.read_bytes()[:-12])
    manifest = folder / "result.json"
    result = json.loads(manifest.read_bytes())
    result["writes"][36]["sha256"] = _digest(path)
    manifest.write_text(json.dumps(result))
    report = diagnose(*shot)
    assert report["failed_frames"] == [37]
    assert report["rows"][36]["issues"] == ["invalid_png"]


def test_local_reference_adapts_to_speed(shot):
    folder, _ = shot
    for f in range(65, 97):
        _replace(folder, f, _frame(64 + 4 * (f - 64)))
    report = diagnose(*shot)
    assert report["passed"]
    slow, fast = report["rows"][20], report["rows"][80]
    assert fast["change"] > slow["limits"]["high"]
    assert fast["limits"]["median"] == pytest.approx(4 * slow["limits"]["median"])


def test_source_and_manifest_coverage(shot):
    folder, source = shot
    scene = json.loads(source.read_bytes())
    scene["lights"][0]["poses"].pop()
    source.write_text(json.dumps(scene))
    manifest = folder / "result.json"
    result = json.loads(manifest.read_bytes())
    result["frames"][:2] = [2, 1]
    result["writes"][-1] = result["writes"][-2]
    manifest.write_text(json.dumps(result))
    _frame(97).save(folder / "frame_0097.png")
    report = diagnose(*shot)
    assert not report["passed"]
    assert report["failed_frames"] == [1, 2, 95, 96]
    assert "scene_sha256 mismatch" in report["errors"]
    assert "expected 96 poses for lights[0]" in report["errors"]
    assert any("frame_0097.png" in e for e in report["errors"])
    assert report["frames_checked"] == 96


def test_missing_inputs_are_reported(tmp_path):
    report = diagnose(tmp_path, tmp_path / "missing.json")
    assert not report["passed"] and report["errors"]
    assert report["failed_frames"] == list(range(1, 97))
    assert report["median_change"] is None
    assert report["calibration"]["changed"]["tested"] == 0
