"""Offline fieldbook contracts. Tests do not require archived movies."""

import json
from hashlib import sha256

import pytest
from PIL import Image

from experiments import fieldbook as f


def test_timelines_are_complete_and_all_attempts_charged(tmp_path):
    reports = f.studies()
    f.pages(tmp_path, reports)
    data = json.loads(
        (tmp_path / "data.js").read_text().removeprefix("window.films = ").removesuffix(";\n")
    )
    assert data == f.timeline(reports)
    assert all(
        (tmp_path / name).is_file() for name in ["index.html", "fieldbook.css", "fieldbook.js"]
    )
    for name, x in data.items():
        assert x["direct"] < x["sustain"]["success"] <= x["sustain"]["charged"]
        assert x["sustain"]["passed"] and not x["net"]["passed"]
        assert x["net"]["charged"] > x["direct"] / 10
        assert len(x["net"]["frames"]) == 96
        assert all(row["min_block_ssim"] < 0.92 for row in x["net"]["frames"])
        assert x["net"]["worst"] == {"original": 58, "edit": 69}[name]
    assert data["edit"]["sustain"]["charged"] - data["edit"]["sustain"]["success"] == pytest.approx(
        118.901, abs=0.001
    )


def test_reject_reference_mix_and_frame_skip():
    r = f.studies()
    r["net"]["original"]["direct_movie"] = r["direct"]["edit"]["movie"]
    with pytest.raises(ValueError, match="Crossed"):
        f.timeline(r)
    r = f.studies()
    r["sustain"]["edit"]["quality"]["frame_metrics"].pop(51)
    with pytest.raises(ValueError, match="timeline"):
        f.timeline(r)


def test_detail_requires_the_exact_rgb(tmp_path):
    p = tmp_path / "native.png"
    im = Image.new("RGB", (1920, 1080), (44, 5, 10))
    im.save(p)
    expected = sha256(im.tobytes()).hexdigest()
    f.check_picture(p, expected)
    im.putpixel((1919, 1079), (45, 5, 10))
    im.save(p)
    with pytest.raises(ValueError, match="Incorrect"):
        f.check_picture(p, expected)
    im.crop((0, 0, 10, 10)).save(p)
    with pytest.raises(ValueError, match="native"):
        f.check_picture(p, expected)


def test_no_output_in_archives_or_existing_paths(tmp_path):
    for p in (tmp_path, tmp_path / "delivery" / "new", tmp_path / "run" / "sub" / "new"):
        with pytest.raises(ValueError):
            f.pack(tmp_path / "delivery", tmp_path / "run", p)
    assert not list(tmp_path.iterdir())


def test_wrong_comparison_length(monkeypatch, tmp_path):
    result = {
        "streams": [{"width": 3840, "height": 1080, "r_frame_rate": "24/1", "nb_frames": "96"}]
    }
    monkeypatch.setattr(f.subprocess, "check_output", lambda *a, **k: json.dumps(result))
    f.check_view(tmp_path, 3840, 96)
    with pytest.raises(ValueError):
        f.check_view(tmp_path, 3840, 95)
    with pytest.raises(ValueError):
        f.check_view(tmp_path, 1920, 96)
