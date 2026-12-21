import hashlib

import pytest
from PIL import Image

from experiments import window_record as record


def test_wrong_assembled_pixels(monkeypatch, tmp_path):
    pixels = bytes([69, 10, 77]) * 256
    monkeypatch.setattr(record, "SIZE", (16, 16))
    monkeypatch.setattr(record, "rgb_frames", lambda *_: iter([pixels]))
    rec = {"writes": [{"rgb_sha256": hashlib.sha256(pixels).hexdigest()}]}
    assert next(record.verified(tmp_path, rec))[1].tobytes() == pixels
    rec["writes"][0]["rgb_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Changed decoded"):
        list(record.verified(tmp_path, rec))
    rec["writes"] = []
    with pytest.raises(ValueError):
        list(record.verified(tmp_path, rec))


def timeline(frames, shift=False, pose=False):
    for i in frames:
        changed = shift and i == 48
        image = Image.new("RGB", (16, 16), "white" if changed else "black")
        yield (
            {
                "pose": i + int(pose),
                "frame": i,
                "rect": i >= 48 and shift,
                "rgb_sha256": hashlib.sha256(image.tobytes()).hexdigest(),
            },
            image,
        )


def test_include_border_jumps_and_last_frame(monkeypatch):
    frames = list(range(1, 97))
    monkeypatch.setattr(record, "SIZE", (16, 16))
    result = record.compare(timeline(frames), timeline(frames, True), True)
    assert not result["quality"]["passed"]
    assert result["max_temporal_at_change"] == 1
    assert result["border_changes"] == [48]
    assert result["max_rgb_code_error"] == 255
    assert len(result["pixel_identical_frames"]) == 95
    with pytest.raises(ValueError, match="Changed pose"):
        record.compare(timeline(frames), timeline(frames, pose=True), True)
    short = frames[:-1]
    with pytest.raises(ValueError, match="sequence"):
        record.compare(timeline(short), timeline(short), True)


def test_pilot_has_no_temporal_claim(monkeypatch):
    monkeypatch.setattr(record, "SIZE", (16, 16))
    frames = (1, 48, 96)
    result = record.compare(timeline(frames), timeline(frames, True), False)
    assert "quality" not in result
    assert all(p["temporal_mae"] is None for p in result["probes"])


def test_reject_impossible_tail():
    data = {
        "worker": {"wall_s": 4},
        "wall_s": 6,
        "job": {"movie": True},
        "sink": {"encode_s": 4, "verify_s": 1, "wall_s": 5},
        "driver_cpu_s": 1,
        "children_cpu_s": 5,
        "prep_s": 1,
        "writes": [],
    }
    record.costs(data)
    data["sink"]["verify_s"] = 2
    with pytest.raises(ValueError):
        record.costs(data)
