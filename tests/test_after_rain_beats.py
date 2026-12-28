from copy import deepcopy
from importlib import import_module

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
b = import_module("experiments.after_rain.beats")


def test_window_phase_channel_swap_and_truncation():
    x = np.random.default_rng(10).integers(-12000, 12000, size=(b.N, 2)).astype("f8")
    same = b.alignment(x, x)
    assert same["max_lag_samples"] == 0 and same["exact_pcm"] and same["snr_db"] is None
    for delay in (-2000, 1, 1999):
        y = x.copy()
        y[40000:60000, 0] = np.roll(y[40000:60000, 0], delay)
        info = b.alignment(x, y)
        assert info["max_lag_samples"] == abs(delay)
        assert not info["exact_pcm"]
    assert b.alignment(x, x[:, ::-1])["min_peak_correlation"] < 0.2
    with pytest.raises(ValueError):
        b.alignment(x, x[:-1])


def test_scale_occlusion():
    plate = np.full((32, 64), 175, "u1")
    red = {k: plate.copy() for k in range(78, 88)}
    for f in range(80, 87):
        x = 52 - 8 * (f - 80)
        red[f][:, x : x + 10] = abs(f - 83) * 45
    study = b.brush(red)
    assert study["peak"] == 83
    assert np.diff(study["direction_81_84"]) == pytest.approx([-0.125] * 3)
    assert b.brush({k: plate for k in red})["red_loss"] == 0


def test_achromatic_tracking_near_predicted_motion():
    picture = np.zeros((180, 320, 3), "u1")
    args = ([1100, 850, 1200, 950], [1150, 900])
    picture[150:155, 190:195, 0] = 230
    assert b.sparkle(picture, *args)["x"] is None
    picture[150:155, 190:195, :] = 230
    result = b.sparkle(picture, *args)
    assert result["x"] == 1155 and result["y"] == 915
    assert result["peak_above_local"] == 230 and result["samples"] == 25


def healthy():
    view = {
        "pass": {"red_loss": 2, "peak": 83, "direction_81_84": [0.8, 0.6, 0.4, 0.2]},
        "underside_blue": 0.0,
        "fully_open_min": 0.21,
        "first_blue_tenth": 127,
        "drop": {str(i): {"y": 12 * (i - 220) ** 2} for i in range(226, 232)},
    }
    audio = {
        "pass": {"peak": 83},
        "full_pass": {"peak": 83},
        "full_pan_81_85": [0.3, -0.2],
        "residual_pan_81_85": [0.8, -0.6],
        "opening": {"peak": 132},
        "drop": {"peak": 234, "pan": 0.32},
        "wing": [{"peak": f, "pan": -0.4} for f in (185, 204, 223)],
    }
    clock = {"exact_pcm": True, "min_peak_correlation": 1, "max_lag_samples": 0}
    return view, audio, clock


@pytest.mark.parametrize(
    "field,value,expected",
    [
        ("1.pass.peak", 79, "brush_timing"),
        ("1.full_pan_81_85", [-0.3, 0.7], "brush_stereo"),
        ("1.wing.1.pan", 0.44, "receding_left"),
        ("1.wing.2.peak", 218, "flight_timing"),
        ("1.drop.peak", 230, "offscreen_right"),
        ("1.opening.peak", 140, "opening_sound"),
        ("0.first_blue_tenth", None, "unfold"),
        ("0.pass.red_loss", 0, "visible_leaf"),
        ("0.drop.229.y", 0, "visible_fall"),
        ("2.max_lag_samples", 5, "clock"),
        ("2.exact_pcm", False, "pcm_if_master"),
    ],
)
def test_faults(field, value, expected):
    original = healthy()
    assert all(b.judge(*original, master=True).values())
    trial = deepcopy(original)
    obj = trial
    parts = field.split(".")
    for part in parts[:-1]:
        obj = obj[part] if isinstance(obj, dict) else obj[int(part)]
    obj[parts[-1]] = value
    result = b.judge(*trial, master=True)
    assert [k for k, ok in result.items() if not ok] == [expected]
