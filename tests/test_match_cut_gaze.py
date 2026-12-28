"""Synthetic RGB16 controls for the match-cut screen measurements."""

import importlib
import json
import math

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
gaze = importlib.import_module("experiments.match_cut.gaze")


def _background(width=320):
    image = np.full((width * 9 // 16, width, 3), (30000, 5000, 4000), np.uint16)
    # A much larger, warm region passes the live outline threshold.
    image[10:65, 10:36] = (10000, 16000, 37000)
    return image


def _ruby(image, center, radii, degrees, color=(6000, 8000, 52000)):
    """Sample an analytic ellipse at pixel centres, independent of the fitter."""
    y, x = np.ogrid[: image.shape[0], : image.shape[1]]
    x, y = x + 0.5 - center[0], y + 0.5 - center[1]
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    inside = ((c * x + s * y) / radii[0]) ** 2 + ((c * y - s * x) / radii[1]) ** 2 <= 1
    image[inside] = color
    return image


def _sequence(folder, numbers, image):
    folder.mkdir()
    success, encoded = cv2.imencode(".png", image)
    assert success
    for n in numbers:
        (folder / f"{n:04d}.png").write_bytes(encoded.tobytes())
    return folder


def _set(folder, frame, image):
    assert cv2.imwrite(str(folder / f"{frame:04d}.png"), image)


@pytest.mark.parametrize(
    ("version", "leave", "first", "last", "resume", "length"),
    [("Before", 27, 5, 44, 28, 74), ("Long", 27, 1, 74, 28, 74), ("After", 31, 1, 27, 59, 27)],
)
def test_visible_sides_in_playback_order(tmp_path, version, leave, first, last, resume, length):
    live = _sequence(tmp_path / "live", range(1, 143), _background())
    detail = _sequence(tmp_path / "detail", range(1, length + 1), _background())
    for n in [*range(leave - 2, leave + 1), *range(resume, resume + 3)]:
        pin = _ruby(_background(), (55 + n, 60), (12, 2.5), 82, (3000, 9000, 36000))
        _set(live, n, pin)
    for n in [*range(first, first + 3), *range(last - 2, last + 1)]:
        x = 236 - 2 * n
        jewel = _ruby(_background(), (x, 110), (30, 11), -82)
        jewel[97:105, x - 4 : x + 4] = 65535  # highlight
        _set(detail, n, jewel)

    result = gaze.measure(live, detail, version)
    json.dumps(result, allow_nan=False)
    assert result["version"] == version
    assert not result["pilot"]
    entry, exit_cut = result["entry"], result["exit"]
    for cut, a, b, sign in [(entry, leave, first, 1), (exit_cut, resume, last, -1)]:
        wide, close = (cut["from"], cut["to"]) if sign == 1 else (cut["to"], cut["from"])
        assert (wide["shot"], wide["frame"]) == ("live", a)
        assert (close["shot"], close["frame"]) == ("detail", b)
        assert "thin_patch" in wide["flags"]
        assert 4 < wide["core_pixels"] < close["core_pixels"]
        assert wide["runner_up_fraction"] == 0
        assert wide["center_px"] == pytest.approx([6 * (55 + a), 360], abs=1)
        assert close["center_px"] == pytest.approx([6 * (236 - 2 * b), 660], abs=1)
        delta = [sign * 6 * (181 - 2 * b - a), sign * 300]
        assert cut["delta_px"] == pytest.approx(delta, abs=1)
        assert cut["jump_px"] == pytest.approx(math.hypot(*delta), abs=1)
        assert cut["jump_diagonal_fraction"] == pytest.approx(
            math.hypot(*delta) / math.hypot(1920, 1080), abs=0.001
        )
        assert cut["jump_drift_px"] == 0
        assert cut["axis_delta_deg"] == pytest.approx(sign * 16, abs=2)
        assert cut["detail_over_live_major"] == pytest.approx(2.5, abs=0.2)
        assert wide["motion"]["velocity_px_per_frame"] == pytest.approx([6, 0])
        assert close["motion"]["velocity_px_per_frame"] == pytest.approx([-12, 0])
        assert close["motion"]["net_speed_px_per_frame"] == pytest.approx(12)
        assert close["motion"]["jitter_floor_px_per_frame"] == pytest.approx(3)
        assert close["motion"]["resolved"]
        start, end = cut["from"], cut["to"]
        assert start["motion"]["frames"] == list(range(start["frame"] - 2, start["frame"] + 1))
        assert end["motion"]["frames"] == list(range(end["frame"], end["frame"] + 3))


def test_sparse_pilot_compares_display_coordinates_without_inventing_traces(tmp_path):
    pin = _ruby(_background(), (130, 70), (11, 3), 0)
    live = _sequence(tmp_path / "live", range(1, 143), pin)
    jewel = _ruby(_background(640), (260, 140), (48, 48), 0)
    detail = _sequence(tmp_path / "detail", (1, 9, 14, 22, 27), jewel)
    result = gaze.measure(live, detail, "After")
    assert result["pilot"]
    assert result["source_sizes"]["detail"] == [640, 360]
    for name, side in [("entry", "to"), ("exit", "from")]:
        cut = result[name]
        assert cut["jump_px"] == pytest.approx(0, abs=1)
        assert cut["axis_delta_deg"] is None
        assert "near_circular" in cut[side]["flags"]
        assert "no_adjacent_frames" in cut[side]["flags"]
        assert cut[side]["motion"] is None
    assert not result["entry"]["from"]["motion"]["resolved"]


@pytest.mark.parametrize(
    "reason", ["weak_or_missing_red", "competing_red_patches", "clipped", "insufficient_support"]
)
def test_do_not_match_a_decoy_or_an_unresolved_patch(tmp_path, reason):
    pin = _ruby(_background(), (92, 50), (13, 3), 0)
    live = _sequence(tmp_path / "live", range(1, 143), pin)
    detail = _sequence(
        tmp_path / "detail", range(1, 28), _ruby(_background(), (90, 82), (30, 14), 15)
    )
    image = _background()
    if reason == "competing_red_patches":
        for x in (85, 183):
            _ruby(image, (x, 70), (12, 3), 0)
    elif reason == "clipped":
        _ruby(image, (310, 70), (24, 8), 0)
    elif reason == "insufficient_support":
        image[60, 80:111] = (0, 0, 65535)
    _set(live, 31, image)
    result = gaze.measure(live, detail, "After")
    entry = result["entry"]
    assert reason in entry["from"]["flags"]
    assert entry["from"]["motion"] is None
    for key in ("jump_px", "jump_drift_px", "axis_delta_deg", "detail_over_live_major"):
        assert entry[key] is None
    assert result["exit"]["jump_px"] > 0
    json.dumps(result, allow_nan=False)


def test_balanced_threshold_endpoints_can_hide_a_one_sided_fringe():
    target = np.zeros((180, 320, 3), dtype=np.uint16)
    target[85:95, 120:200, 2] = 220 * 257
    target[65:85, 120:200, 2] = 68 * 257
    target[95:115, 120:200, 2] = 66 * 257
    observed = gaze._observe(target, "live")
    assert observed["center_shift_px"] == pytest.approx(60)
    assert "threshold_sensitive" in observed["flags"]


def test_threshold_sensitivity_and_missing_neighbor(tmp_path):
    pin = _ruby(_background(), (90, 80), (12, 3), 0)
    pin[78:82, 100:119] = (3000, 8000, 8000 + 67 * 257)
    live = _sequence(tmp_path / "live", range(1, 143), pin)
    detail = _sequence(
        tmp_path / "detail", range(1, 28), _ruby(_background(), (92, 80), (28, 11), 0)
    )
    _set(detail, 2, _background())
    cut = gaze.measure(live, detail, "After")["entry"]
    assert "threshold_sensitive" in cut["from"]["flags"]
    assert cut["jump_drift_px"] > cut["jump_px"] > 0
    assert cut["to"]["motion"] is None
    assert "unmeasured_motion" in cut["to"]["flags"]


def test_unstable_outline_cannot_certify_a_velocity(tmp_path):
    pin = _ruby(_background(), (64, 44), (12, 3), 0)
    live = _sequence(tmp_path / "live", range(1, 143), pin)
    detail = _sequence(
        tmp_path / "detail", range(1, 28), _ruby(_background(), (150, 80), (28, 11), 0)
    )
    # Only the relaxed threshold connects this red patch to the frame edge.
    moved = _ruby(_background(), (70, 44), (12, 3), 0)
    moved[:44, 69:71] = (3000, 8000, 8000 + 67 * 257)
    _set(live, 31, moved)
    cut = gaze.measure(live, detail, "After")["entry"]
    assert "unstable_detection" in cut["from"]["flags"]
    assert cut["jump_drift_px"] is None
    assert cut["from"]["motion"]["net_speed_px_per_frame"] > 0
    assert not cut["from"]["motion"]["resolved"]


def test_reject_wrong_edit_incomplete_handles_and_bad_sample(tmp_path):
    live = _sequence(tmp_path / "live", range(1, 143), _background())
    detail = _sequence(tmp_path / "detail", range(1, 28), _background())
    with pytest.raises(ValueError, match="Before, After or Long"):
        gaze.measure(live, detail, "other")
    with pytest.raises(ValueError, match="through 74"):
        gaze.measure(live, detail, "Before")
    for bad in (_background().astype(np.uint8), _background()[:, :, 0], _background(640)):
        _set(detail, 2, bad)
        with pytest.raises(ValueError, match="RGB16|consistent"):
            gaze.measure(live, detail, "After")
    (live / "0142.png").unlink()
    with pytest.raises(ValueError, match="through 142"):
        gaze.measure(live, detail, "After")
