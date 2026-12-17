"""Synthetic host checks for the fixed-shot brushing proxy."""

import json
from math import atan2, cos, exp, hypot, sin, tau
from random import Random

import pytest
from PIL import Image

from leonardo.studio.brushing import inspect


def _frame(scale, kind):
    # Analytic display patterns in mm, sampled at pixel centres. Include a
    # bright rolled rim and a broad strip even in the untextured controls.
    width, height = 640 * scale, 360 * scale
    px = width / 276
    cx = width / 2 + 58 * px
    if kind == "soap":
        cx = width - cx
    image = Image.new("L", (width, height), 42)
    pixels = image.load()
    noise = Random(212)
    for i in range(int(cx - 53 * px), int(cx + 53 * px)):
        x = (i + 0.5 - cx) / px
        light = 60 * exp(-0.5 * ((x - 9) / 11) ** 2)
        for j in range(height):
            y = (j + 0.5 - height / 2) / px
            r = hypot(x, y)
            if r > 53:
                continue
            if r >= 47.5:
                pixels[i, j] = round(130 + 100 * cos(5 * r))
                continue
            base = 124 + light + 32 * cos(2 * atan2(y, x))
            detail = 0
            if kind == "rings":
                detail = (9 + light / 6) * sin(tau * r / 1.73 + 0.9 * sin(0.56 * r))
                detail += 5 * cos(tau * r / 0.94) + noise.uniform(-4, 4)
            elif kind == "weak":
                detail = sin(tau * r / 1.73)
            elif kind == "bands":
                detail = 36 * sin(tau * r / 8)
            elif kind == "offset":
                detail = 24 * sin(tau * hypot(x - 6, y) / 1.73)
            elif kind == "stripes":
                detail = 25 * sin(tau * x / 1.73)
            elif kind == "noise":
                detail = noise.uniform(-32, 32)
            elif kind == "soap":
                detail = 25 * sin(tau * r / 1.73)
            pixels[i, j] = round(base + detail)
    return image.convert("RGB")


def _take(folder, scale, kinds):
    frames = folder / "frames"
    frames.mkdir()
    for i, kind in enumerate(kinds):
        path = frames / f"frame_{i + 1:04d}.png"
        _frame(scale, kind).save(path, compress_level=1)
        for n in range(i + 1 + len(kinds), 97, len(kinds)):
            (frames / f"frame_{n:04d}.png").hardlink_to(path)
    return frames


def _report(folder):
    result = inspect(folder)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert "proxy" in result
    assert bool(result["reasons"]) == (result["status"] != "pass")
    return result


@pytest.mark.parametrize("scale", [1, 2])
def test_visible_grain_over_strip_and_sectors(tmp_path, scale):
    _take(tmp_path, scale, ["rings"])
    report = _report(tmp_path)
    assert report["status"] == "pass", report
    m = report["measurements"]
    assert m["size"] == [640 * scale, 360 * scale]
    assert m["median_paired_rms"] > 2 * m["median_shifted_rms"]
    assert m["median_excess_rms"] > 3
    assert m["median_agreement"] > 0.8
    assert m["supporting_frames"] == 96


@pytest.mark.parametrize("scale", [1, 2])
def test_controls_and_intermittent_marks(tmp_path, scale):
    kinds = ["smooth", "weak", "bands", "offset", "stripes", "noise", "soap", "rings"]
    frames = _take(tmp_path, scale, kinds)
    report = _report(frames)
    assert report["status"] == "fail", report
    m = report["measurements"]
    assert m["supporting_frames"] == 12
    for i, n in enumerate(m["supporting_sectors_by_frame"]):
        kind = kinds[i % len(kinds)]
        assert (n >= report["limits"]["min_sectors"]) == (kind == "rings"), kind


def test_miscentered_grain_is_stronger_in_the_null(tmp_path):
    _take(tmp_path, 1, ["offset"])
    report = _report(tmp_path)
    assert report["status"] == "fail"
    m = report["measurements"]
    assert m["median_shifted_rms"] > 8
    assert m["median_excess_rms"] < 0
    assert m["supporting_frames"] == 0


def test_uniform_lid_has_finite_zero_signal(tmp_path):
    path = tmp_path / "frame_0001.png"
    Image.new("RGBA", (640, 360), (150, 150, 150, 255)).save(path)
    for i in range(2, 97):
        (tmp_path / f"frame_{i:04d}.png").hardlink_to(path)
    report = _report(tmp_path)
    assert report["status"] == "fail"
    m = report["measurements"]
    assert m["median_paired_rms"] == m["median_shifted_rms"] == m["median_agreement"] == 0


@pytest.mark.parametrize("fault", ["missing", "extra", "truncated", "crc", "size", "alpha"])
def test_bad_input_is_inconclusive(tmp_path, fault):
    frames = _take(tmp_path, 1, ["smooth"])
    path = frames / "frame_0096.png"
    path.unlink()
    if fault == "extra":
        path.hardlink_to(frames / "frame_0001.png")
        (frames / "frame_0097.PNG").hardlink_to(path)
    elif fault in ("truncated", "crc"):
        data = (frames / "frame_0001.png").read_bytes()
        path.write_bytes(data[:64] if fault == "truncated" else data[:-1] + b"\x00")
    elif fault == "size":
        Image.new("RGB", (1280, 720)).save(path)
    elif fault == "alpha":
        Image.new("RGBA", (640, 360)).save(path)
    report = _report(tmp_path)
    assert report["status"] == "inconclusive"
    assert "frame_009" in report["reasons"][0]
