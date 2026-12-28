"""Independent timing and appearance controls for a decoded review."""

import importlib
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
e = importlib.import_module("experiments.contact_film.evaluate")


def traces(first=36, sign=1):
    # Deliberately pass the +/-20 degree seam of the nine pins.
    marks = {f: 0.0 for f in range(26, 44)}
    for f in range(first - 5, 44):
        marks[f] = [2, 6, 13, 17, 22, 23.5, 25, 24.1, 23.2][min(f - first + 5, 8)]
    return {f: (((v + 16) * sign + 20) % 40 - 20, 50.0) for f, v in marks.items()}


@pytest.mark.parametrize("sign", [-1, 1])
@pytest.mark.parametrize("first", [36, 38])
def test_full_travel_after_wrap(sign, first):
    p = e.snap(traces(first, sign), sign)
    assert p["frame"] == first
    assert p["degree_travel"][first - 26] == pytest.approx(23.5)


@pytest.mark.parametrize("fault", ["fade", "jump", "missing", "return", "reverse", "blank"])
def test_dub_cannot_define_a_visual_arrival(fault):
    t = traces()
    direction = 1
    if fault == "fade":
        t[30] = (0, 5)
    elif fault == "jump":
        t[32] = (3, 55)
    elif fault == "missing":
        del t[28]
    elif fault == "return":
        t[37] = t[36]
    elif fault == "reverse":
        direction = -1
    else:
        t = {f: (0, 45) for f in t}
    with pytest.raises(ValueError):
        e.snap(t, direction)


def test_missing_highlights_have_no_phase_contrast():
    _, score = e.phase(34, np.full((1080, 1920, 3), 165, np.uint8))
    assert score < 20


def positions():
    spans = [57.5] * 142
    for x, y in [(13, 37), (76, 83), (109, 118)]:
        spans[x - 1 : y - 1] = [43.5] * (y - x)
    # The blade moves down three rows. Fixed bright and dark reference bands
    # on both sides distinguish travel from a global change in gain.
    patches = []
    for v in spans:
        blade = np.full((8, 9), 30, np.uint8)
        blade[: 5 if v > 50 else 2] = 100
        patches.append(blade)
    return spans, patches


@pytest.mark.parametrize("code,last", [(72, 118), (58, 119)])
def test_keep_blur_uncertainty_and_actual_bracket(code, last):
    s, p = positions()
    s[117] = None
    p[117][2:5] = code
    events = e.impacts(s, p)
    assert [v["frame"] for v in events] == [13, 37, 76, 83, 109, last]
    assert events[-1]["bracket"] == [117, 119]
    assert events[-1]["blur_fraction"] == pytest.approx((code - 30) / 70)


@pytest.mark.parametrize("fault", ["even", "blank", "double", "extra", "miss"])
def test_unsupported_contact_is_a_failure(fault):
    s, p = positions()
    if fault == "even":
        s[117] = None
        p[117][2:5] = 65
    elif fault == "blank":
        p[12] = p[11]
    elif fault == "double":
        s[12] = s[13] = None
    elif fault == "extra":
        s[41] = 44.5
        p[41][:] = 22
    else:
        s[108:117] = [57.5] * 9
    with pytest.raises(ValueError):
        e.impacts(s, p)


@pytest.mark.parametrize(
    "fault", ["gain", "constant", "one_side", "missing_gap", "partial", "loss", "end"]
)
def test_no_timing_from_unreliable_evidence(fault):
    spans, patches = positions()
    spans[117] = None
    gaps = [None] * len(spans)
    patches[117][2:5] = 72
    if fault == "gain":
        patches[117][2:] = 72
    elif fault == "constant":
        for p, value in zip(patches[116:119], [30, 72, 100], strict=True):
            p[:] = value
    elif fault == "one_side":
        patches[117][5:, 4:] = 72
    elif fault == "missing_gap":
        gaps.pop()
    elif fault == "partial":
        gaps[116] = {"state": "closed"}
    elif fault == "loss":
        spans[3:6] = [None] * 3
    else:
        spans[128:] = [None] * 14
    with pytest.raises(ValueError):
        e.impacts(spans, patches, gaps)


@pytest.mark.parametrize("fault", ["exposure", "reversed", "one end", "one half"])
def test_adjacent_blade_requires_spatial_change_and_consistent_pads(fault):
    s, p = positions()
    pads = [None] * len(s)
    if fault == "exposure":
        p[12] = p[11] // 2
    elif fault == "one half":
        p[12][:, :4] = p[11][:, :4] // 2
    else:
        pads[11] = {"state": "closed"}
        if fault == "reversed":
            pads[12] = {"state": "open"}
    with pytest.raises(ValueError, match="stationary blade|pin gap contradicts"):
        e.impacts(s, p, pads)


@pytest.mark.parametrize(
    "levels,gain", [((235, 175, 120), 1.45), ((230, 180, 140), 1.4), ((200, 120, 40), 2.0)]
)
@pytest.mark.parametrize("reverse", [False, True])
def test_clipped_gain_is_not_travel(levels, gain, reverse):
    s, p = positions()
    dim = np.repeat(np.array(levels, np.uint8), [30, 15, 31])[:, None].repeat(90, axis=1)
    bright = np.clip(np.rint(dim * gain), 0, 255).astype(np.uint8)
    assert bright[0, 0] == 255 and bright[-1, 0] < 255
    p[11:13] = [dim, bright] if reverse else [bright, dim]
    with pytest.raises(ValueError, match="stationary blade"):
        e.impacts(s, p)


def test_finger_may_hide_blade_after_last_live_shot():
    spans, patches = positions()
    spans[129:] = [None] * 13
    assert [r["frame"] for r in e.impacts(spans, patches)] == [13, 37, 76, 83, 109, 118]


@pytest.mark.parametrize("length", [3999, 5024])
def test_short_or_too_much_aac_padding_is_not_sync(monkeypatch, length):
    monkeypatch.setattr(e.delivery, "_ff", lambda *args: bytes(4 * length))
    with pytest.raises(ValueError, match="unpadded"):
        e.audio(Path("review.mp4"), 4000)
