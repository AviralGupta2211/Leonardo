"""Procedural controls for the bracket tracker. No external assets."""

import importlib
import json

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")
track = importlib.import_module("experiments.contact_film.track")
cv2.setNumThreads(1)


def _bracket(lip=None):
    rng = np.random.default_rng(41)
    image = np.full((1080, 1920), 42, np.uint8)
    if lip:
        x, y = lip
        image[y:515, x:1245] = 151
    for x0, y0, x1, y1 in (
        (1055, 515, 1300, 548),
        (1280, 528, 1320, 703),
        (1310, 680, 1615, 712),
    ):
        tile = rng.integers(40, 241, (y1 - y0, x1 - x0), np.uint8)
        image[y0:y1, x0:x1] = cv2.GaussianBlur(tile, (5, 5), 1.0)
    return image


def _move(image, dx, dy, angle, scale):
    matrix = cv2.getRotationMatrix2D((1424, 650), -angle, scale)
    matrix[:, 2] += (dx, dy)
    return cv2.warpAffine(image, matrix, (1920, 1080), borderValue=42)


def _solve_short(monkeypatch, images, reference):
    monkeypatch.setattr(track, "FRAME_COUNT", len(images))
    monkeypatch.setattr(track, "REFERENCE_FRAME", reference)

    def frames():
        # Reuse the decoder's backing buffer to exercise the streaming contract.
        buffer = np.empty((1080, 1920, 3), np.uint8)
        for i, image in enumerate(images):
            buffer[:] = image[:, :, None]
            yield i, buffer

    result = track.solve(frames)
    json.dumps(result, allow_nan=False)
    assert [p["i"] for p in result] == list(range(len(images)))
    assert all(0.0 <= p["confidence"] <= 1.0 for p in result)
    return result


def test_registration_crossing_failure_and_reacquisition(monkeypatch):
    plate = _bracket()
    before = _move(plate, -23.75, 14.25, -2.4, 1.025)
    crossing = _move(plate, 12, -17, 3.2, 0.98)
    crossing[:, 1280:] = 227
    after = _move(plate, 42.5, -37.5, 4.1, 0.97)
    blank = np.full_like(plate, 170)
    frames = [blank, before, plate, crossing, blank, after, blank]
    rows = _solve_short(monkeypatch, frames, 2)
    for i, dx, dy, angle, scale in [
        (1, -23.75, 14.25, -2.4, 1.025),
        (2, 0, 0, 0, 1),
        (3, 12, -17, 3.2, 0.98),
        (5, 42.5, -37.5, 4.1, 0.97),
    ]:
        pose = rows[i]
        assert pose["valid"] and pose["mode"] == "measured"
        assert pose["x"] == pytest.approx(1424 + dx, abs=1.0)
        assert pose["y"] == pytest.approx(650 + dy, abs=1.0)
        assert pose["roll_deg"] == pytest.approx(angle, abs=0.2)
        assert pose["width"] == pytest.approx(148 * scale, abs=0.7)
        assert pose["ratio"] == pytest.approx(0.16)
        assert not pose["parallax"]
    assert rows[3]["confidence"] < rows[1]["confidence"]
    assert rows[3]["lower_inliers"] == 0
    for i in (0, 4, 6):
        assert not rows[i]["valid"]
        assert rows[i]["confidence"] == 0.0
        assert rows[i]["residual_px"] is None
    assert rows[4]["interpolated"]
    assert rows[4]["x"] == pytest.approx((rows[3]["x"] + rows[5]["x"]) / 2)
    assert rows[0]["mode"] == rows[6]["mode"] == "held"
    assert rows[0]["x"] == rows[1]["x"]
    assert rows[6]["y"] == rows[5]["y"]


def test_held_pixels_do_not_influence_templates_or_pose(monkeypatch):
    clean = _bracket()
    decoy = clean.copy()
    decoy[587:674, 1325:1540] = np.random.default_rng(99).integers(0, 256, (87, 215), np.uint8)
    shift = (-16.25, 6.75, -1.8, 1.01)
    control = _solve_short(monkeypatch, [clean, _move(clean, *shift)], 0)
    changed = _solve_short(monkeypatch, [decoy, _move(decoy, *shift)], 0)
    assert all(p["valid"] for p in control)
    assert changed == control


def test_foreshortening_comes_from_the_upper_lip(monkeypatch):
    plate = _bracket(lip=(1058, 489))
    tilted = _bracket(lip=(1062, 483))
    ref, pose = _solve_short(monkeypatch, [plate, tilted], 0)
    assert ref["valid"] and pose["valid"] and pose["parallax"]
    assert pose["plane_x"] == pytest.approx(ref["plane_x"], abs=0.3)
    assert pose["plane_y"] == pytest.approx(ref["plane_y"], abs=0.3)
    assert pose["x"] - ref["x"] == pytest.approx(0.55 * 4, abs=0.6)
    assert pose["y"] - ref["y"] == pytest.approx(-0.55 * 6, abs=0.6)
    assert pose["ratio"] - ref["ratio"] == pytest.approx(6 / 200, abs=0.005)


def test_dark_blurred_foreground_and_unrelated_texture(monkeypatch):
    plate = _bracket()
    shaded = _move(plate, 34.5, -22.25, 3.6, 0.98)
    shaded = cv2.convertScaleAbs(cv2.GaussianBlur(shaded, (13, 13), 1.8), alpha=0.55, beta=12)
    shaded[:, 1280:] = 215
    unrelated = np.random.default_rng(94).integers(0, 256, plate.shape, np.uint8)
    ref, lost, pose = _solve_short(monkeypatch, [plate, unrelated, shaded], 0)
    assert not lost["valid"] and lost["interpolated"]
    assert pose["valid"] and pose["metal_luma"] < ref["metal_luma"]
    assert pose["confidence"] < ref["confidence"]
    assert pose["x"] == pytest.approx(1458.5, abs=1.0)
    assert pose["y"] == pytest.approx(627.75, abs=1.0)
    assert pose["roll_deg"] == pytest.approx(3.6, abs=0.2)


def test_target_alone_cannot_validate_a_reference():
    blank = np.full((1080, 1920, 3), 100, np.uint8)
    cv2.ellipse(blank, (1424, 650), (75, 15), 0, 0, 360, (230, 160, 12), -1)
    rows = track.solve(lambda: ((i, blank) for i in range(356)))
    assert len(rows) == 356
    assert all(not p["valid"] and p["mode"] == "unavailable" for p in rows)
    json.dumps(rows, allow_nan=False)


def test_rejects_malformed_streams():
    frame = np.zeros((1080, 1920, 3), np.uint8)
    with pytest.raises(ValueError, match="consecutive"):
        track.solve(lambda: iter([(0, frame), (2, frame)]))
    with pytest.raises(ValueError, match="356"):
        track.solve(lambda: iter([(0, frame)]))
    with pytest.raises(ValueError, match="uint8 RGB"):
        track.solve(lambda: iter([(0, frame[:, :, :2])]))
