import json
from math import cos, exp, pi, sin

import pytest
from PIL import Image, ImageChops, ImageDraw

from leonardo.studio.glint import inspect


def _take(folder, case, scale=1):
    size = (640 * scale, 360 * scale)
    cx, cy, r = 454 * scale, 180 * scale, 123 * scale
    base = Image.new("RGB", size, (52, 35, 24))
    draw = ImageDraw.Draw(base)

    def disk(x, radius):
        return (x - radius, cy - radius, x + radius, cy + radius)

    draw.ellipse(disk(size[0] - cx, r), (108, 164, 130))
    draw.ellipse(disk(cx, r), (145, 151, 158))
    for radius in range(5, r, 5):
        draw.ellipse(disk(cx, radius), outline=(108, 113, 118))
    draw.ellipse(disk(cx + r // 2, r // 6), (220, 223, 230))
    mask = Image.new("L", size)
    target = size[0] - cx if case == "soap" else cx
    ImageDraw.Draw(mask).ellipse(disk(target, 0.93 * r), 255)
    for i in range(96):
        x = -0.95 * cos(pi * i / 95)
        if case == "reverse":
            x = -x
        if case in ("static", "exposure"):
            x = -0.35
        if case == "cut":
            x = -0.55 if i < 48 else 0.55
        if case == "return":
            x = -0.75 * cos(3 * pi * i / 95)
        sigma = 0.018 if case == "thin" else 0.19
        strength = 90 if case in ("thin", "red", "gain") else 34
        if case == "gap" and 39 <= i < 57:
            strength = 0
        strip = Image.frombytes(
            "L",
            (size[0], 1),
            bytes(
                round(strength * exp(-0.5 * (((u - target) / r - x) / sigma) ** 2))
                for u in range(size[0])
            ),
        )
        light = strip.resize(size, Image.Resampling.NEAREST)
        if case == "gain":
            light = ImageChops.multiply(base, light.convert("RGB"))
        elif case != "global":
            light = ImageChops.multiply(light, mask)
        if case == "red":
            dark = Image.new("L", size)
            light = Image.merge("RGB", (light, dark, dark))
        # A slight overall lighting fluctuation should not obscure a local sweep.
        drift = 0 if case == "static" else round((24 if case == "exposure" else 2) * sin(i / 8))
        frame = ImageChops.add(base, light.convert("RGB"), offset=drift)
        frame.save(folder / f"frame_{i + 1:04d}.png", compress_level=1)


def _report(folder):
    report = inspect(folder)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert set(report) == {"status", "measurements", "limits", "reasons"}
    assert bool(report["reasons"]) == (report["status"] != "pass")
    return report


@pytest.mark.parametrize("scale", [1, 2])
def test_local_sweep_over_fixed_texture_and_hotspot(tmp_path, scale):
    _take(tmp_path, "sweep", scale)
    report = _report(tmp_path)
    assert report["status"] == "pass", report
    m = report["measurements"]
    assert m["size"] == [640 * scale, 360 * scale]
    assert m["travel_radii"] > 1
    assert m["lid_swing"] > m["wood_swing"]
    assert m["median_contrast"] == pytest.approx(34, abs=5)
    assert m["median_width_radii"] == pytest.approx(0.35, abs=0.1)
    assert abs(m["x_radii_per_6_frames"][8]) < 0.2


@pytest.mark.parametrize(
    "case,reason",
    [
        ("static", "Too few"),
        ("exposure", "Too few"),
        ("global", "soap or wood"),
        ("gain", "soap or wood"),
        ("soap", "Too few"),
        ("reverse", "left-to-right"),
        ("return", "reverses"),
        ("thin", "Too few"),
        ("red", "Too few"),
        ("cut", "jumps"),
        ("gap", "disappears"),
    ],
)
def test_reject_false_sweeps(tmp_path, case, reason):
    _take(tmp_path, case)
    report = _report(tmp_path)
    assert report["status"] == "fail", report
    assert any(reason in item for item in report["reasons"])


@pytest.mark.parametrize("fault", ["missing", "extra", "corrupt", "crc", "resized"])
def test_exact_complete_timeline_required(tmp_path, fault):
    path = tmp_path / "frame_0001.png"
    Image.new("RGB", (640, 360)).save(path)
    data = path.read_bytes()
    for i in range(2, 97):
        (tmp_path / f"frame_{i:04d}.png").write_bytes(data)
    last = tmp_path / "frame_0096.png"
    if fault == "missing":
        last.rename(tmp_path / "frame_0097.png")
    elif fault == "extra":
        (tmp_path / "frame_0097.PNG").write_bytes(data)
    elif fault == "corrupt":
        last.write_bytes(data[:50])
    elif fault == "crc":
        last.write_bytes(data[:-1] + b"\x00")
    else:
        Image.new("RGB", (1280, 720)).save(last)
    report = _report(tmp_path)
    assert report["status"] == "inconclusive"
    assert "frame_009" in report["reasons"][0]
