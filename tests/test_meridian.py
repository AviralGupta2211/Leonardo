"""Analytic checks for the Blender pilot, without requiring a Blender install."""

import math

import pytest

from experiments.assembly_blend import PALETTE, bounds
from experiments.assembly_pilot import scene
from experiments.meridian import SIZES, N, pose
from experiments.meridian_run import summarize
from experiments.take_format import SIZES as SUPPORTED


def test_paired_views():
    fixed, moving = [[pose(i, flag) for i in range(1, N + 1)] for flag in (False, True)]
    assert [p[:2] for p in moving] == [p[:2] for p in fixed]
    assert len({p[0] for p in moving}) == len({p[1] for p in moving}) == N
    assert len({p[2] for p in moving}) == N
    assert len({p[2] for p in fixed}) == 1
    assert math.dist(moving[0][2], moving[-1][2]) > 4
    assert tuple(SIZES.values()) == SUPPORTED


@pytest.mark.parametrize("name", ["case", "other"])
@pytest.mark.parametrize("edited", [False, True])
def test_bounds_include_motion(name, edited):
    parts = scene(name, edited)["parts"]
    center, scale = bounds(parts)
    assert scale > 0
    for part in parts:
        assert part["finish"] in PALETTE
        for field in ("start", "end"):
            z = part[field][2]
            assert abs(z - center[2]) + part["size"][2] / 2 <= 1.56 * scale


def test_timing_receipts():
    stamps = [[i, i + 1.5] for i in range(1, N + 1)]
    meta = {"times": stamps, "probe": False}
    assert summarize(meta, 98)["outside_write_interval_s"] == 3
    with pytest.raises(ValueError):
        summarize(meta, 97)
    with pytest.raises(ValueError):
        summarize({"times": stamps[:-1], "probe": False}, 98)
    stamps[26][1] = stamps[25][1]
    with pytest.raises(ValueError):
        summarize(meta, 98)
    probes = [stamps[i - 1] for i in (1, 48, N)]
    assert summarize({"times": probes, "probe": True}, 99)["frame_count"] == 3


def test_receipt_rejects_mixed_run(tmp_path):
    import json

    from experiments.meridian_report import verify_receipt
    from experiments.meridian_run import digest, frame_digest

    shot = tmp_path / "still" / "shot.blend"
    shot.parent.mkdir()
    shot.write_bytes(b"one")
    dest = tmp_path / "fixed-probe"
    dest.mkdir()
    stamps = [[1, 1], [48, 2], [96, 3]]
    for i, _ in stamps:
        (dest / f"frame_{i:04d}.png").write_bytes(bytes([i]))
    meta = {
        "height": 360,
        "samples": 12,
        "probe": True,
        "seed": 37,
        "gpu_denoise_requested": False,
        "moving": False,
        "times": stamps,
    }
    (dest / "render.json").write_text(json.dumps(meta))
    record = {**meta, **summarize(meta, 4), "project_sha256": digest(shot), "frame_bytes": 3}
    record["frames_digest"] = frame_digest(dest, stamps)
    (dest / "receipt.json").write_text(json.dumps(record))
    assert verify_receipt(tmp_path, dest.name, "still", probe=True)["frame_count"] == 3
    with pytest.raises(ValueError, match="Invalid setup"):
        verify_receipt(tmp_path, dest.name, "still")
    for i, j in [(1, 48), (48, 1)]:
        (dest / f"frame_{i:04d}.png").write_bytes(bytes([j]))
    with pytest.raises(ValueError, match="Frame digest mismatch"):
        verify_receipt(tmp_path, dest.name, "still", probe=True)
    del meta["gpu_denoise_requested"]
    (dest / "render.json").write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="Configuration mismatch"):
        verify_receipt(tmp_path, dest.name, "still", probe=True)
    shot.write_bytes(b"two")
    with pytest.raises(ValueError, match="Project mismatch"):
        verify_receipt(tmp_path, dest.name, "still", probe=True)


def test_stale_audit_rejected(tmp_path):
    from experiments.meridian_report import verify_audit
    from experiments.meridian_run import digest

    plan = tmp_path / "original.json"
    plan.write_bytes(b"first")
    audit = {"project_sha256": "a", "plan_sha256": digest(plan)}
    verify_audit(tmp_path, "original", audit, {"project_sha256": "a"})
    with pytest.raises(ValueError, match="Stale"):
        verify_audit(tmp_path, "original", audit, {"project_sha256": "b"})
    plan.write_bytes(b"second")
    with pytest.raises(ValueError, match="Stale"):
        verify_audit(tmp_path, "original", audit, {"project_sha256": "a"})


def test_published_frames_are_free_of_blender_paths():
    from pathlib import Path

    from PIL import Image

    root = Path(__file__).resolve().parents[1] / "evidence" / "25-meridian"
    for name in ("case.png", "cabinet.png"):
        with Image.open(root / name) as frame:
            frame.load()
            assert frame.mode == "RGB" and frame.size == (640, 360)
            assert not frame.text
            assert not frame.getexif()
        assert b"/Users/" not in (root / name).read_bytes()
