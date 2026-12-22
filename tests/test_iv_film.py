"""Local deterministic controls. No third-party pictures or GPU required."""

from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from experiments.iv_audio import tooth_events
from experiments.iv_composite import (
    ROI,
    composite,
    display,
    matte,
    read_cg,
    to_linear,
)
from experiments.iv_crossing import layers
from experiments.iv_delivery import conform, prepare
from experiments.iv_inspect import diagnose, observe, reprojection
from experiments.iv_timeline import _cg_motion
from experiments.iv_track import WITNESSES, contact, extract, features


def test_tooth_clock_follows_speed_ramp():
    events = tooth_events()
    assert len(events) == 11
    for i, t in enumerate(events, 1):
        source, _ = _cg_motion(48 + 24 * t, 48)
        assert (source - 48) * 0.32 == pytest.approx(i, abs=1.0e-6)
    assert events[0] > events[-1] - events[-2]


def test_contact_wrap_and_wobble():
    a = [177.0] * 96
    a[34] = -177.0
    a[48:] = [-178.0, -176.0, -173.0] + [-160.0] * 45
    assert contact(a) == 48
    with pytest.raises(ValueError):
        contact([177.0] * 96)


def test_transfer_roundtrip():
    levels = np.arange(256, dtype=np.uint8)
    assert np.array_equal(display(to_linear(levels)), levels)


def test_checker_points_excluded():
    rng = np.random.default_rng(320)
    gray = rng.integers(0, 255, (1080, 1920), dtype=np.uint8)
    dist = np.linalg.norm(features(gray)[:, None] - np.array(WITNESSES)[None], axis=2)
    assert np.min(dist) > 52


def test_never_overwrite_or_use_another_take(tmp_path: Path):
    p = tmp_path / "source.mp4"
    p.write_bytes(b"wrong source")
    with pytest.raises(ValueError):
        extract(p, tmp_path / "media")
    assert not (tmp_path / "media").exists()
    with pytest.raises(ValueError):
        matte(np.zeros((512, 512, 3), dtype=np.uint8))
    wrong = tmp_path / "wrong.png"
    cv2.imwrite(str(wrong), np.ones((30, 30, 3), dtype=np.uint8))
    with pytest.raises(ValueError):
        read_cg(wrong)
    (tmp_path / "track.json").write_text('{"event": 49}')
    with pytest.raises(ValueError):
        prepare(tmp_path)
    with pytest.raises(FileExistsError):
        conform(tmp_path, {"frames": []}, ".")


def test_observation_and_injected_faults():
    cv2.setNumThreads(1)
    plate = np.full((1080, 1920, 3), 15, np.uint8)
    cv2.line(plate, (752, 598), (938, 582), (7, 21, 173), 24)
    cg = np.full((720, 960, 3), 0.36, np.float32)
    w = np.eye(3)
    row = {"check_xy": WITNESSES, "check_ids": list(range(6))}
    out, mask = composite(plate, cg, w, 72)
    assert np.any(out != plate)
    region = np.zeros(plate.shape[:2], bool)
    region[ROI] = True
    assert np.array_equal(out[~region], plate[~region])
    assert diagnose(observe(plate, out, w, row, mask["shadow"], 96000)) == []
    leaked, _ = composite(plate, cg, w, 72, hide=False)
    wrong = w.copy()
    wrong[0, 2] = 4
    faults = observe(plate, leaked, wrong, row, np.roll(mask["shadow"], 13, axis=1), 102000)
    assert diagnose(faults) == ["drift", "leak", "lag", "click"]
    assert faults["rms"] == 4
    with pytest.raises(ValueError):
        reprojection(w, {"check_ids": [0, 1]})


def test_thumb_holdout():
    for f in (322, 333, 339, 341, 343, 349):
        _, _, aperture, visible = layers(f)
        retained = float((aperture * visible).sum() / aperture.sum())
        if 338 <= f <= 343:
            assert retained == 0
        else:
            assert retained > 0.7


def test_street_track_follows_motion_and_rejects_cuts():
    from experiments.iv_street import panel, solve

    first = np.random.default_rng(508).integers(0, 255, (720, 1280), dtype=np.uint8)
    shifted = np.roll(first, (3, -4), axis=(0, 1))
    row = solve(first, shifted)
    assert row["shift"] == pytest.approx([-4, 3], abs=0.02)
    assert max(row["errors_px"]) < 0.1
    with pytest.raises(ValueError):
        solve(first, np.zeros_like(first))
    original = cv2.cvtColor(shifted, cv2.COLOR_GRAY2BGR)
    result = panel(original, np.full((720, 960, 3), 55, np.uint8), row["shift"])
    diff = np.any(original != result, axis=2)
    assert diff.any()
    diff[188:330, 84:330] = False
    assert not diff.any()
