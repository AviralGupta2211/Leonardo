"""Synthetic, locked-camera 96-frame PNG sequences only."""

import json
from random import Random

import pytest
from PIL import Image, ImageDraw

from leonardo.studio.sand_check import inspect

_SKY = (165, 202, 235)
_SAND = (204, 106, 47)


def _sequence(folder, effect="veil", *, slope=0.3, first=40, last=80):
    rng = Random(42)
    base = Image.new("RGB", (160, 90), _SKY)
    ridge = [round(45 - slope * (x - 80)) for x in range(160)]
    for x, y in enumerate(ridge):
        base.paste(_SAND, (x, y, x + 1, 90))
    for i in range(1, 97):
        frame = base.copy()
        draw = ImageDraw.Draw(frame)
        if first <= i <= last and (effect != "flicker" or i % 2 == 0):
            t = (i - first) / max(1, last - first)
            if effect == "flash":
                frame = base.point(lambda v: v + 20)
            elif effect == "sky":
                frame = base.point(lambda v: min(255, v + 20) if v in _SKY else v)
            elif effect != "static":
                center = round(122 - 84 * t)
                if effect == "reverse":
                    center = 160 - center
                if effect == "pulse":
                    center = 80
                depth = round(9 - 6 * abs(2 * t - 1))
                for x in range(center - 32, center + 32):
                    y = ridge[x] - (24 if effect == "aloft" else 3)
                    draw.line((x, y - depth, x, y), (185, 201, 207))
                if effect == "exposure":
                    draw.rectangle((0, 72, 159, 89), (230, 146, 87))
        if effect == "noise":
            for _ in range(650):
                draw.point((rng.randrange(160), rng.randrange(90)), (179, 217, 248))
        if effect == "large":
            frame = frame.convert("RGBA").resize((480, 270))
        frame.save(folder / f"frame_{i:04d}.png")


@pytest.mark.parametrize("effect", ["veil", "noise", "large"])
def test_transient_veil(tmp_path, effect):
    _sequence(tmp_path, effect)
    result = inspect(tmp_path)
    json.dumps(result, allow_nan=False)
    assert result["status"] == "pass", result
    m = result["measurements"]
    assert m["centroid_direction"] == "left"
    assert m["centroid_shift"] < -0.2
    assert 0.05 < m["peak_fraction"] < 0.2
    assert 55 <= m["peak_frame"] <= 65
    assert m["active_middle"] >= 30
    assert m["final_fraction"] < 0.001
    assert m["rise"] > 0.35


@pytest.mark.parametrize(
    "options, reason",
    [
        ({"effect": "static"}, "insufficient"),
        ({"effect": "flash"}, "foreground"),
        ({"effect": "flicker"}, "intermittent"),
        ({"effect": "sky"}, "peak sky"),
        ({"effect": "exposure"}, "foreground"),
        ({"effect": "pulse"}, "fixed patch"),
        ({"effect": "aloft"}, "far from crest"),
        ({"slope": -0.3}, "ridge"),
        ({"slope": 0}, "ridge"),
        ({"first": 60, "last": 61}, "insufficient"),
        ({"first": 10, "last": 50}, "quiet"),
        ({"last": 96}, "quiet"),
    ],
)
def test_rejects_false_positives(tmp_path, options, reason):
    _sequence(tmp_path, **options)
    result = inspect(tmp_path)
    assert result["status"] == "fail", result
    assert any(reason in s for s in result["reasons"]), result


def test_reverse_centroid_is_not_proof_of_wind(tmp_path):
    _sequence(tmp_path, "reverse")
    result = inspect(tmp_path)
    assert result["status"] == "inconclusive"
    assert result["measurements"]["centroid_direction"] == "right"


def test_closed_set_and_unreadable_inputs(tmp_path):
    assert inspect(tmp_path)["status"] == "inconclusive"
    _sequence(tmp_path)
    extra = tmp_path / "frame_0097.png"
    extra.write_bytes(b"")
    assert inspect(tmp_path)["status"] == "inconclusive"
    extra.unlink()
    second = tmp_path / "frame_0002.png"
    second.write_bytes(b"bad png")
    assert inspect(tmp_path)["status"] == "inconclusive"
    for mode, size in [("RGB", (176, 99)), ("RGB", (160, 80)), ("I;16", (160, 90))]:
        Image.new(mode, size).save(second)
        assert inspect(tmp_path)["status"] == "inconclusive"
    Image.new("RGB", (160, 90), _SKY).save(tmp_path / "frame_0001.png")
    assert "separate" in inspect(tmp_path)["reasons"][0]
