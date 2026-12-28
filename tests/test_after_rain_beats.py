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
        "departure": {"raised": True, "downstroke": True, "dip": 187, "upper_exit": True},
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
        ("0.departure.raised", False, "visible_departure"),
        ("0.departure.downstroke", False, "visible_departure"),
        ("0.departure.upper_exit", False, "visible_departure"),
        ("0.departure.dip", 190, "visible_departure"),
        ("1.opening.peak", None, "opening_sound"),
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


def test_colour_path_and_deleted_butterfly(monkeypatch):
    class Reader:
        def __init__(self, present):
            self.i = 0
            self.present = present

        def isOpened(self):
            return True

        def release(self):
            pass

        def read(self):
            self.i += 1
            if self.i == 241:
                return False, None
            im = np.zeros((180, 320, 3), dtype="u1")
            if self.present:
                p = {174: (156, 116), 184: (144, 55), 192: (192, 100), 197: (98, 15)}.get(self.i)
                if p:
                    x, y = p
                    im[y - 12 : y + 12, x - 35 : x + 35, 0] = 166
            return True, im

    rows = [
        {"frame": i, "box_px": [1100, 850, 1200, 950], "centre_px": [1150, 900]}
        for i in range(218, 232)
    ]
    for present in [True, False]:
        monkeypatch.setattr(b.cv2, "VideoCapture", lambda *_, flag=present: Reader(flag))
        departure = b.picture("synthetic", (320, 180), rows)["departure"]
        view, audio, sync = healthy()
        view["departure"] = departure
        assert b.judge(view, audio, sync, master=True)["visible_departure"] is present


def test_stationary_patch_does_not_prove_motion_when_it_disappears():
    red = {i: np.full((10, 50), 144, "u1") for i in range(78, 88)}
    for i in (81, 82, 83):
        red[i][:, 21:38] = 40 - (i - 80) * 5
    view, audio, sync = healthy()
    view["pass"] = b.brush(red)
    assert view["pass"]["direction_81_84"][-1] is None
    assert not b.judge(view, audio, sync, master=True)["visible_leaf"]


def test_silence_and_an_absent_stem_are_reported():
    signal = np.zeros((b.N, 2))
    quiet = b.alignment(signal, signal)
    assert quiet["max_lag_samples"] == 0 and quiet["measured_windows"] == 0
    assert quiet["min_peak_correlation"] is None
    signal[34567, :] = 1000
    good = b.alignment(signal, signal)
    assert good["max_lag_samples"] == 0 and good["silent_reference_windows"] == 46
    missing = b.alignment(signal, signal * 0)
    assert missing["missing_windows"] == 2
    assert b.alignment(signal * 0, signal)["unexpected_sound_windows"] == 2
    view, audio, _ = healthy()
    assert not b.judge(view, audio, quiet, master=True)["clock"]
    audio = b.events(signal, dict.fromkeys(b.STEMS, signal * 0), signal + 1)
    assert audio["opening"] == {"peak": None, "pan": None}
    result = b.judge(view, audio, good, master=False)
    assert not result["receding_left"] and not result["opening_sound"]
