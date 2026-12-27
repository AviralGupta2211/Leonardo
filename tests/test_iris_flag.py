"""Relight the strip, hold timing, and separate the pupil from the surrounding blades."""

import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

from experiments.iris import flag, flag_check, pupil
from experiments.iris.finish import sha


def test_offset_is_smooth_and_local():
    for t in np.arange(1, 360, 0.125):
        y = flag.lift(t)
        assert y == pytest.approx(flag.lift(336 - t))
        assert 0 <= y <= flag.DISTANCE + 1e-12
        if t <= 149 or t >= 187:
            assert y == 0
        if 160 <= t <= 176:
            assert y == flag.DISTANCE
    for t in (149, 160, 176, 187):
        assert abs(flag.lift(t - 0.01) - flag.lift(t + 0.01)) < 1e-8
    assert [f for f in range(1, 361) if flag.lift(f - 0.21) or flag.lift(f + 0.21)] == list(
        flag.AFFECTED
    )


def test_bright_control_and_ring_measured_separately():
    f = 168
    radius = pupil.projected(f, 0)
    image = np.zeros((1080, 1920, 3), dtype=np.uint16)
    d = flag_check.radii() / radius
    image[d >= 1] = 95 * 257
    image[d <= 0.19, 0] = 100 * 257
    after = flag_check.sample(image, f)
    image[d <= 0.19, 0] += 1
    before = flag_check.sample(image, f)
    assert before["bright"] == pytest.approx((0.19 / 0.9) ** 2, abs=0.002)
    assert after["bright"] == 0 and after["surround"] == 95
    assert flag_check.compare(before, after)["ok"]
    with pytest.raises(ValueError, match="control"):
        flag_check.compare(after, before)


@pytest.mark.parametrize("override", [{"bright": 0.021}, {"surround": 79}, {"error": 0.031}])
def test_cannot_clear_by_dimming_or_resizing(override):
    before = {"bright": 0.1, "surround": 100, "error": 0.018}
    changed = dict(before, bright=0.02)
    assert flag_check.compare(before, changed)["ok"]
    assert not flag_check.compare(before, changed | override)["ok"]


def scene(tmp, name, device, previous=None):
    root = tmp / name
    shots = root / "Plates/03"
    shots.mkdir(parents=True)
    original = root / "Scene.blend"
    original.write_text(name)
    signature = sha(original)
    attributes = {"sha256": signature}
    if previous:
        attributes.update(light=sha(Path(flag.__file__)), prior=previous)
    (root / "scene.json").write_text(json.dumps(attributes))
    for f in flag.CHECKS:
        pic = shots / f"{f:04}.png"
        pic.write_text(f"{name}/{f}")
        receipt = {
            "frame": f,
            "shot": 3,
            "seconds": 1,
            "scene": signature,
            "sha256": sha(pic),
            "hardware": device,
        }
        pic.with_suffix(".json").write_text(json.dumps(receipt))
    return root, signature


@pytest.mark.parametrize("fault", ["device", "plate", "owner", "wrong-source", "none"])
def test_receipts(tmp_path, monkeypatch, fault):
    root, owner = scene(tmp_path, "First", "Metal")
    trial, alt = scene(tmp_path, "Trial", "CPU" if fault == "device" else "Metal", owner)
    monkeypatch.setattr(flag_check, "_read", lambda p: p.read_text())

    def sample(name, frame):
        return {"bright": 0.1 if name.startswith("First/") else 0.005, "surround": 100, "error": 0}

    monkeypatch.setattr(flag_check, "sample", sample)
    if fault == "plate":
        (trial / "Plates/03/0168.png").write_text("wrong")
    if fault == "owner":
        (root / "Scene.blend").write_text("changed")
    if fault == "wrong-source":
        (trial / "scene.json").write_text("{}")
    if fault == "none":
        result = flag_check.check(root, owner, trial, alt)
        assert result["met_target"]
        assert [r["frame"] for r in result["rows"]] == [160, 168, 176]
    else:
        with pytest.raises(ValueError, match="mixed|exposure|scene|changed"):
            flag_check.check(root, owner, trial, alt)
