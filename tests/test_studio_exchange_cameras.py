"""Exercise camera commands on a synthetic, shifted, horizontal-fit stage."""

import csv
import hashlib
import json

import pytest

from experiments.studio_exchange import cameras, landmarks


@pytest.fixture
def paths(tmp_path, monkeypatch):
    root = tmp_path / "stage"
    root.mkdir()
    plan = cameras.media.plan("Forge")
    cuts = {"Original": plan["cuts"], "Revision": plan["revised"]}
    identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    reference = {
        "film": "Forge",
        "fps": 24,
        "raster": [1920, 1080],
        "first_frame": 1,
        "meters_per_unit": 1,
        "native_edit": "Revision",
        "cuts": cuts["Revision"],
        "decisions": cuts,
        "cameras": {"Lens01": "Survey", "Lens02": "Contact", "Lens03": "Drive"},
        "lens_fields": [
            "focal_mm",
            "filmback_width_mm",
            "effective_height_mm",
            "shift_x",
            "shift_y",
        ],
        "world_from_camera": [[identity] * 3] * 96,
        "lenses": [
            [[frame + i, 32, 18, 1 / 128, -1 / 256] for i in (1, 2, 3)] for frame in range(1, 97)
        ],
    }
    (root / "Reference.json").write_text(json.dumps(reference))
    rows = [landmarks.FIELDS]
    for edit, starts in cuts.items():
        for frame in range(1, 97):
            lens = sum(frame >= start for start in starts)
            for vertex in range(8):
                # A plane one metre down -Z, at 60 pixels per mm of filmback.
                x, y = (vertex - 4) / 64, (vertex % 3 - 1) / 64
                scale = 60 * (frame + lens)
                uv = [945 + x * scale, 532.5 - y * scale]
                rows.append([edit, frame, f"Lens{lens:02}", "Part001", vertex, x, y, -1, *uv])
    for scene in ("OriginalScene.csv", "ReopenedScene.csv"):
        with (root / scene).open("w", newline="") as stream:
            csv.writer(stream).writerows(rows)
    monkeypatch.setattr(cameras.bundle, "verify_stage", lambda d, p, sha: int(sha))
    return root, tmp_path / "poses.csv"


def test_create_check_and_detect_replacement(paths):
    stage, target = paths
    assert not cameras.main(["create", "Forge", str(stage), "1", str(target)])
    result = cameras.run("check", "Forge", stage, "1", target)
    assert result["passed"] and not result["if_centered"]["passed"]
    assert result["optics"]["keys"] == 192
    assert result["optics"]["failures"] == []
    assert hashlib.sha256(target.read_bytes()).hexdigest() == result["sha256"]
    target.write_bytes(b"direction")
    assert cameras.main(["check", "Forge", str(stage), "1", str(target)]) == 1
    with pytest.raises(FileExistsError):
        cameras.run("create", "Forge", stage, "1", target)
    assert target.read_bytes() == b"direction"


def test_equal_ratio_wrong_lens_fails_check_and_create(paths, monkeypatch, capsys):
    stage, target = paths
    cameras.run("create", "Forge", stage, "1", target)
    rows = list(csv.reader(target.read_text().splitlines()))
    # At this cut the revision still uses Lens01 while the original uses Lens02.
    rows[96 + 37][16:19] = [76, 64, 36]
    with target.open("w", newline="") as stream:
        csv.writer(stream).writerows(rows)
    assert cameras.main(["check", "Forge", str(stage), "1", str(target)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert not result["passed"]
    assert result["source"]["screen_px"] == result["reopened"]["screen_px"] == 0
    assert not result["if_centered"]["passed"]
    optics = result["optics"]
    assert optics["failures"] == ["focal_mm", "width_mm", "height_mm"]
    assert (optics["focal_mm"], optics["width_mm"], optics["height_mm"]) == (38, 32, 18)
    assert optics["worst"]["width_mm"] == {"edit": "Revision", "frame": 37, "lens": "Lens01"}
    monkeypatch.setattr(cameras.camera_keys, "render", lambda film, ref: target.read_bytes())
    output = target.with_name("export.csv")
    with pytest.raises(ValueError, match="optics"):
        cameras.run("create", "Forge", stage, "1", output)
    assert cameras.main(["create", "Forge", str(stage), "1", str(output)]) == 1
    assert json.loads(capsys.readouterr().out) == result
    assert not output.exists()


@pytest.mark.parametrize("cx, passed", [("945.1", True), ("945.15", False)])
def test_principal_point_independent_of_compensating_pose(paths, cx, passed):
    stage, target = paths
    cameras.run("create", "Forge", stage, "1", target)
    rows = list(csv.reader(target.read_text().splitlines()))
    rows[1][16:19] = ["2.001", "32.001", "18.0005625"]
    # At 25 mm, moving 0.01 cm right shifts this plane 0.15 px left.
    rows[24][4], rows[24][19] = "0.01", cx
    with target.open("w", newline="") as stream:
        csv.writer(stream).writerows(rows)
    result = cameras.run("check", "Forge", stage, "1", target)
    assert result["source"]["passed"] and result["reopened"]["passed"]
    assert result["passed"] is passed
    assert result["optics"]["failures"] == ([] if passed else ["principal_px"])


@pytest.mark.parametrize("passed", [True, False])
def test_both_real_and_fault_controls_must_work(paths, monkeypatch, passed):
    stage, target = paths
    monkeypatch.setattr(cameras.camera_check, "measure", lambda *a, **k: {"passed": passed})
    with pytest.raises(ValueError):
        cameras.run("create", "Forge", stage, "1", target)
    assert not target.exists()


def test_no_stage_mutation_and_no_aliases(paths):
    stage, target = paths
    before = {p.name: p.read_bytes() for p in stage.iterdir()}
    with pytest.raises(ValueError):
        cameras.run("create", "Forge", stage, "stale", target)
    with pytest.raises(ValueError):
        cameras.run("create", "Forge", stage, "1", stage / "target.csv")
    target.symlink_to(stage / "Reference.json")
    for action in ("create", "check"):
        with pytest.raises(ValueError):
            cameras.run(action, "Forge", stage, "1", target)
    assert {p.name: p.read_bytes() for p in stage.iterdir()} == before
