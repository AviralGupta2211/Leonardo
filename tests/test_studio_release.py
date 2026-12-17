"""Portable checks on the published evidence. Do not require Blender or the training rig."""

import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path("evidence/08-studio")
DATA = ROOT / "records"


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("path", sorted(DATA.glob("[0-9]*.json")), ids=lambda p: p.stem)
def test_studio_records(path):
    payload = read(path)
    report = payload["run"]
    assert len(payload["checks"]) == len(report["takes"]) > 0
    selected = None
    for item, checks in zip(report["takes"], payload["checks"], strict=True):
        assert item["render"]["assets"] or item["settings"]["assets"] == "procedural"
        cfg = item["settings"]
        n = cfg["frames"]
        assert checks["geometry"]["passed"] and checks["pixels"]["frames"] == n
        assert checks["movie"]["nb_read_frames"] == str(n)
        assert checks["movie"]["r_frame_rate"] == "24/1"
        assert (checks["movie"]["width"], checks["movie"]["height"]) == (
            cfg["width"],
            cfg["width"] * 9 // 16,
        )
        hashes = checks["manifest"]
        assert hashes["shot.blend"] == item["project"]
        assert hashes["plan.json"] == item["render"]["plan_sha256"]
        assert sum(k.startswith("frames/") for k in hashes) == n
        assert (
            hashlib.sha256(
                (json.dumps(hashes, indent=2, sort_keys=True) + "\n").encode()
            ).hexdigest()
            == item["evidence"]
        )
        if report["plan"]["family"] == "kinetic":
            assert checks["physics"]["status"] in {"pass", "inconclusive", "fail"}
        assert item["accepted"] == (
            selected is None or set(item["defects"]) < set(selected["defects"])
        )
        if item["accepted"]:
            selected = item
            media = hashes
    assert selected["take"] == report["selected"]
    assert selected["technical_pass"] == (report["status"] == "technical_pass")
    for ext, key in ((".mp4", "preview.mp4"), (".png", "frames/frame_0001.png")):
        if path.with_suffix(ext).exists():
            assert digest(path.with_suffix(ext)) == media[key]


def test_showcase_and_revision():
    original = read(DATA / "03-hybrid.json")
    revision = read(DATA / "04-revision.json")
    assert revision["run"]["plan"] == dict(original["run"]["plan"], speed=0.3)
    first, second = (
        item["checks"][0]["geometry"]["motion"]["camera_translation_m"]
        for item in (original, revision)
    )
    assert first > 0 and second == pytest.approx(first / 2, abs=1e-6)
    assert read(DATA / "04-underexposed.json")["run"]["selected"] == "take-00"
    assert read(DATA / "05-repair.json")["run"]["selected"] == "take-01"
    assert digest(DATA / "advisory.png") == read(DATA / "advisory.json")["sheet_sha256"]
    for path in (ROOT / "reopen").glob("*.json"):
        report = read(path)
        assert report["passed"] and not report["errors"]
        assert len(report["frames"]) == read(DATA / path.name)["checks"][0]["pixels"]["frames"]
