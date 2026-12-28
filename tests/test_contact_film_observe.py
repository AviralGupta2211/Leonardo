"""Generated native RGB controls. These tests need no footage or solve."""

import importlib
import json

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
observe = importlib.import_module("experiments.contact_film.observe")
cv2.setNumThreads(1)


def _image():
    return np.full((1080, 1920, 3), 145, dtype=np.uint8)


def _cap(rgb, center, axes=(74, 17), angle=0, colour=(210, 161, 38)):
    cv2.ellipse(rgb, center, axes, angle, 0, 360, colour, -1, cv2.LINE_AA)


def _blade(rgb, closed, dy=0):
    # Both edges share camera motion. Only relative travel is a press.
    upper = 536 + dy
    edge = upper + (40 if closed else 59)
    rgb[490:660, 1050:1220] = 145
    rgb[upper - 4 : upper + 5, 1065:1180] = (124, 81, 17)
    rgb[upper + 9 : edge, 1065:1180] = 205
    rgb[edge : edge + 15, 1065:1180] = 62


@pytest.mark.parametrize("angle", [-7, 0, 5])
def test_visible_rim_under_shadow_and_noise(angle):
    rng = np.random.default_rng(29)
    rgb = _image()
    _cap(rgb, (1442, 645), (83, 19), angle)
    patch = rgb[560:700, 1280:1560]
    patch[:] = np.clip(patch * 0.65 + rng.normal(0, 2, patch.shape), 0, 255)
    row = observe._rivet(rgb)
    assert row["valid"] and 0 < row["confidence"] <= 1
    assert row["x"] == pytest.approx(1442, abs=1)
    assert row["y"] == pytest.approx(645, abs=1)
    assert row["width"] == pytest.approx(166, abs=3)
    assert row["ratio"] == pytest.approx(19 / 83, abs=0.015)
    assert row["angle_deg"] == pytest.approx(angle, abs=0.5)


@pytest.mark.parametrize("method", ["outline", "waist", "seam"])
def test_pair_selects_near_cap_even_when_touching(method):
    rgb = _image()
    _cap(rgb, (1408, {"outline": 606, "waist": 617, "seam": 620}[method]))
    if method == "seam":
        _cap(rgb, (1434, 651), angle=-3, colour=(90, 66, 20))
        _cap(rgb, (1434, 651), (70, 13), angle=-3)
    else:
        _cap(rgb, (1434, 651))
    row = observe._rivet(rgb)
    assert row["valid"] and row["method"] == method
    assert row["x"] == pytest.approx(1434, abs=1)
    assert row["y"] == pytest.approx(651, abs=1.5)
    assert row["width"] == pytest.approx(148, abs=3)
    assert row["ratio"] == pytest.approx(17 / 74, abs=0.02)
    assert row["angle_deg"] == pytest.approx(-3 if method == "seam" else 0, abs=0.5)


@pytest.mark.parametrize(
    "case", ["blank", "grey", "box", "rear", "merged", "overlap", "covered", "clipped"]
)
def test_do_not_invent_an_observation(case):
    rgb = _image()
    if case == "grey":
        _cap(rgb, (1434, 651), colour=(230, 227, 225))
    elif case == "box":
        rgb[634:668, 1360:1508] = (210, 161, 38)
    elif case == "rear":
        _cap(rgb, (1408, 612))
    elif case in ("merged", "overlap"):
        _cap(rgb, (1408, 626 if case == "merged" else 633))
        _cap(rgb, (1434, 651))
    elif case in ("covered", "clipped"):
        _cap(rgb, (1434, 651))
        edge = 1455 if case == "covered" else 1498
        rgb[550:720, edge:1560] = (239, 178, 160)
    row = observe._rivet(rgb)
    assert not row["valid"] and row["confidence"] == 0
    assert all(row[key] is None for key in ("x", "y", "ratio", "width", "angle_deg"))


def test_cut_off_side_rejects_an_otherwise_visible_seam():
    rgb = _image()
    _cap(rgb, (1408, 620))
    _cap(rgb, (1434, 651), colour=(90, 66, 20))
    _cap(rgb, (1434, 651), (70, 13))
    assert observe._rivet(rgb)["valid"]
    rgb[550:720, 1492:1560] = (218, 160, 142)
    assert not observe._rivet(rgb)["valid"]


def test_stream_reacquires_moved_cap_and_times_contacts_independently():
    def frames():
        # Reuse one buffer. Reading it after advancing the iterator loses motion.
        rgb = _image()
        for i in range(356):
            rgb[550:730, 1260:1580] = 145
            if i < 41:
                _cap(rgb, (1394 + i, 655), (69, 15))
            elif i >= 49:
                _cap(rgb, (1453, 640), (86, 20), 4)
            closed = 30 <= i < 57 or 172 <= i < 231 or i == 270
            _blade(rgb, closed, dy=10 if i % 5 < 2 else -7)
            yield i, rgb

    result = observe.study(frames)
    json.dumps(result, allow_nan=False)
    rows = result["rows"]
    assert [row["i"] for row in rows] == list(range(356))
    assert result["gaps"] == [{"start": 41, "end": 48, "count": 8}]
    assert [row["x"] for row in rows[:41]] == pytest.approx(range(1394, 1435), abs=1)
    assert all(row["x"] is None for row in rows[41:49])
    assert rows[49]["x"] == pytest.approx(1453, abs=1)
    assert rows[49]["width"] == pytest.approx(172, abs=3)
    assert result["events"] == {
        "press": 172,
        "release": 231,
        "sound_cue": 172,
        "cycles": [{"press": 30, "release": 57}, {"press": 172, "release": 231}],
    }


def test_missing_contact_and_single_frame_flash_have_no_cue():
    rgb = _image()
    assert observe._contact_span(rgb) is None
    for spans in (
        [60] * 30,
        [60, 60, 42, 60, 60],
        [60, 60, None, 42, 42, 60, 60],
        [60, 60, 42, 42, None, 42, 42, 60, 60],
    ):
        events = observe._events(spans)
        assert not events["cycles"]
        assert events["press"] is events["release"] is events["sound_cue"] is None


def test_reject_bad_gate_and_indices():
    rgb = _image()
    for inputs in ([], [(1, rgb)], [(0, rgb), (0, rgb)], [(0, rgb[::2])], [(0, rgb.view("int8"))]):
        with pytest.raises(ValueError):
            observe.study(inputs.__iter__)
