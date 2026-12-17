import json

import pytest
from PIL import Image

from leonardo import improve
from leonardo.benchmarks import challenge
from leonardo.evaluation import ArtifactError
from leonardo.repair import CATEGORIES, propose


def test_evaluate_without_blender_detects_frozen_motion_and_allows_holds(tmp_path):
    frames = []
    for i in range(1, 13):
        Image.new("RGB", (160, 96), (170, 170, 170)).save(tmp_path / f"frame_{i:04d}.png")
        frames.append(
            {
                "frame": i,
                "bbox": [0.1, 0.1, 0.8, 0.9],
                "supported": True,
                "gaps": {"foot_L": 0, "foot_R": 0},
            }
        )
    held, _, _ = improve.evaluate_frames(tmp_path, frames, 12)
    assert not held.defects()
    for i, row in enumerate(frames):
        row["bbox"][0] += i / 500
    frozen, _, _ = improve.evaluate_frames(tmp_path, frames, 12)
    assert frozen.defects() == ["motion"] and frozen.frozen_at == 5
    assert propose(challenge("studio", 640, 24, 8), frozen, "motion") is None
    path = tmp_path / "frame_0008.png"
    path.write_bytes(path.read_bytes()[:-4])
    with pytest.raises(ArtifactError, match="0008"):
        improve.evaluate_frames(tmp_path, frames, 12)


def test_invalid_artifact_stops_and_records_category(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise ArtifactError("missing frame")

    monkeypatch.setattr(improve, "take", fail)
    monkeypatch.setattr(improve, "locate_blender", lambda _: "stand-in")
    with pytest.raises(ArtifactError):
        improve.improve(challenge("studio", 640, 24, 8), tmp_path / "job")
    report = json.loads((tmp_path / "job/report.json").read_text())
    assert report["failure"]["code"] == "artifact_integrity"
    assert report["categories"] == CATEGORIES
    assert set(CATEGORIES.values()) == {
        "composition",
        "lighting",
        "geometry",
        "continuity",
        "motion",
        "artifact_integrity",
    }
