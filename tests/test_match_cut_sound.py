"""Synthetic HD blade exposures, pin readings and stereo prints. No movie tools required."""

import importlib
import json
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
sound = importlib.import_module("experiments.match_cut.sound_check")
foley = importlib.import_module("experiments.contact_film.foley")
project = importlib.import_module("experiments.contact_film.project")

FRAMES = {"Before": [59, 105, 143, 146, 160, 163], "After": [28, 65, 103, 106, 120, 123]}
COUNT = {"Before": 169, "After": 129}


def cues(version):
    return [[f, ("press", "release")[i % 2]] for i, f in enumerate(FRAMES[version])]


@pytest.fixture(scope="module")
def mixes():
    return {v: foley.render(n, cues(v))[1] for v, n in COUNT.items()}


def blade(edge):
    image = np.full((1080, 1920, 3), 185, np.uint8)
    image[528:533, 1060:1190] = (0, 50, 55)
    image[edge:650, 1060:1190] = 25
    return image


@pytest.fixture(scope="module")
def live():
    up, down = blade(590), blade(575)
    frames = [up] * 129
    for start, stop in [(28, 65), (103, 106), (120, 123)]:
        frames[start - 1 : stop - 1] = [down] * (stop - start)
    # Remove the upper landmark during one mixed exposure.
    blur = down.copy()
    blur[528:533] = 185
    blur[575:590, 1060:1190] = 121
    frames[122] = blur
    return frames


def pictures(live, version):
    # Encode a synthetic source address in each constant detail frame.
    def detail(f):
        return np.broadcast_to(np.uint8([f, 0, 0]), (1080, 1920, 3))

    if version == "Before":
        return live[:27] + [detail(f) for f in range(5, 45)] + live[27:]
    return live[:31] + [detail(f) for f in range(1, 28)] + live[58:]


def pins(frame, image):
    assert image[0, 0, 0] == frame
    # Cross the angular seam, reach full travel, overshoot, then settle.
    angle = [0, 1, 5, 10, 14, 19, 22, 23.6, 25, 24.1, 23.4][min(10, max(0, frame - 29))]
    return (angle + 36) % 40 - 20, 50


class Capture:
    def __init__(self, frames):
        self.frames = iter(frames)

    def isOpened(self):
        return True

    def get(self, key):
        assert key == cv2.CAP_PROP_FPS
        return 24

    def read(self):
        image = next(self.frames, None)
        return image is not None, image

    def release(self):
        pass


def delivery(monkeypatch, root, live, version, mix, pad=0):
    (root / "Delivery").mkdir()
    (root / "Audio").mkdir()
    project.print_wave(root / "Audio/Mix.wav", mix)
    frames = {name: pictures(live, version) for name in ("Review.mp4", "Master.mov")}
    for name in frames:
        (root / "Delivery" / name).touch()
    raw = mix.astype("<i2").tobytes()
    tracks = {"Master.mov": raw, "Review.mp4": raw + bytes(4 * pad)}

    def probe(path, count, size):
        assert size == (1920, 1080) and count == COUNT[version]
        return {}, {}, len(tracks[path.name]) // 4

    def decode(*args):
        return tracks[next(arg.name for arg in args if isinstance(arg, Path))]

    monkeypatch.setattr(sound.delivery, "_probe", probe)
    monkeypatch.setattr(sound.delivery, "_ff", decode)
    monkeypatch.setattr(sound.evaluate, "phase", pins)
    monkeypatch.setattr(cv2, "VideoCapture", lambda p, api: Capture(frames[Path(p).name]))
    return frames, tracks


@pytest.mark.parametrize(("version", "pad"), [("Before", 944), ("After", 48), ("After", 0)])
def test_both_native_clocks_and_full_stereo_report(
    monkeypatch, tmp_path, live, mixes, version, pad
):
    mix = mixes[version]
    _, tracks = delivery(monkeypatch, tmp_path, live, version, mix, pad)
    # Mild filtering exercises the lossy path without requiring an encoder.
    x = mix.astype(float)
    low = np.rint(0.8 * x + 0.1 * (np.roll(x, 1, axis=0) + np.roll(x, -1, axis=0)))
    tracks["Review.mp4"] = low.astype("<i2").tobytes() + bytes(4 * pad)
    report = sound.check(tmp_path, version)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert report["pass"] and report["frames"] == COUNT[version]
    assert report["sample_rate"] == 48000
    assert report["samples_per_channel"] == len(mix) == COUNT[version] * 2000
    assert set(report["files"]) == set(tracks)
    for name, file in report["files"].items():
        assert file["trailing_samples"] == (0 if name == "Master.mov" else pad)
        picture = file["picture"]
        assert picture["cues"] == cues(version)
        assert picture["live"][-1]["bracket"] == [122, 124]
        assert picture["live"][-1]["blur_fraction"] == pytest.approx(0.6)
        if version == "Before":
            assert picture["studio"]["frame"] == 36
        else:
            assert picture["studio"] is None
        audio = file["sound"]
        assert audio["pass"] and len(audio["attacks"]) == 6
        assert audio["attack_offsets_samples"] == {"left": [0] * 6, "right": [0] * 6}
        assert audio["drift_samples"] == {"left": 0, "right": 0}
        assert audio["reference_onsets"] == [(f - 1) * 2000 for f in FRAMES[version]]


@pytest.mark.parametrize("fault", ["early", "blur", "hold", "extra", "short", "missing", "double"])
def test_review_requires_its_own_picture(monkeypatch, tmp_path, live, mixes, fault):
    frames, _ = delivery(monkeypatch, tmp_path, live, "After", mixes["After"])
    review = frames["Review.mp4"]
    if fault == "early":
        review[26] = review[27]
    elif fault == "blur":
        review[122] = review[122].copy()
        review[122][575:590, 1060:1190] = 105
    elif fault == "hold":
        review[58] = review[0]
    elif fault == "extra":
        review.append(review[-1])
    elif fault == "short":
        review.pop()
    elif fault == "missing":
        review[102:105] = [review[0]] * 3
    else:
        review[121] = review[122]
    with pytest.raises(ValueError):
        sound.check(tmp_path, "After")


@pytest.mark.parametrize("version", ["Before", "After"])
@pytest.mark.parametrize("fault", ["gain", "saturation", "reversed"])
def test_adjacent_switch_cannot_use_brightness_or_reversed_pads(live, version, fault):
    altered = list(live)
    if fault == "gain":
        strip = blade(590)
        strip[:528] = 200
        strip[533:575] = 200
        strip[575:590] = 120
        strip[590:] = 40
        pair = [np.rint(strip * k).astype(np.uint8) for k in (0.68, 0.97)]
        assert [sound.observe._contact_span(v[:, :, ::-1]) for v in pair] == [59.5, 44.5]
        altered[26:28] = pair
    elif fault == "saturation":
        dim = blade(590)
        dim[:528] = 230
        dim[533:575] = 230
        dim[575:590] = 180
        dim[590:] = 140
        pair = [cv2.convertScaleAbs(dim, alpha=1.4), dim]
        assert [sound.observe._contact_span(v[:, :, ::-1]) for v in pair] == [59.5, 44.5]
        altered[26:28] = pair
    else:
        for i in (26, 27):
            altered[i] = live[i].copy()
            altered[i][545:610, 1116:1190] = 5
        altered[27][570:576, 1142:1160] = 160
    trace, pads = {}, {}
    for kind, f in sound.direct.edit(version):
        if kind == "Live":
            im = altered[f - 1]
            trace[f] = (sound.observe._contact_span(im[:, :, ::-1]), im[545:621, 1060:1150, 1])
            pads[f] = sound.evaluate.pad_gap(im[:, :, 1])
    with pytest.raises(ValueError, match="stationary blade|pin gap contradicts"):
        sound._contacts(trace, pads)


@pytest.mark.parametrize("fault", ["dim", "half", "residual"])
def test_contrast_cannot_date_a_stationary_blade(monkeypatch, tmp_path, live, mixes, fault):
    frames, _ = delivery(monkeypatch, tmp_path, live, "After", mixes["After"])
    review = frames["Review.mp4"]
    image = review[122] = review[122].copy()
    # All three have the nominal 60% projection onto the endpoint change.
    # Raising the entire dark region leaves the boundary at row 575.
    if fault == "dim":
        image[575:650, 1060:1190] = 121
    elif fault == "half":
        image[575:650, 1105:1190] = 121
    else:
        image[545:565, 1060:1105] = 100
    with pytest.raises(ValueError, match="Review.mp4.*(residual|stationary edge)"):
        sound.check(tmp_path, "After")


def test_stationary_model_must_lose_to_blend():
    # An exact scalar blend can also be a change of gain at a fixed edge.
    first = np.full((76, 90), 185, np.uint8)
    first[30:] = 25
    last, middle = first.copy(), first.copy()
    last[30:], middle[30:] = 125, 85
    with pytest.raises(ValueError, match="stationary edge"):
        sound.evaluate._blend(first, middle, last, 0.6)


@pytest.mark.parametrize("fault", [None, "missing", "one strip", "late", "opposite"])
def test_jaw_relative_motion_through_recoil(monkeypatch, tmp_path, live, mixes, fault):
    frames, _ = delivery(monkeypatch, tmp_path, live, "After", mixes["After"])
    for movie in frames.values():
        for index, dy in [(121, 0), (122, 8), (123, 1)]:
            image = movie[index] = movie[index].copy()
            image[545 + dy : 610, 1116:1190] = 5
            if (index != 121) != (fault == "opposite"):
                image[570 + dy : 576 + dy, 1142:1160] = 160
            if index == 122:
                if fault == "missing":
                    image[510:615, 1110:1190] = 140
                elif fault == "one strip":
                    image[570 + dy : 576 + dy, 1148:1160] = 5
                elif fault == "late":
                    image[570 + dy : 576 + dy, 1142:1160] = 5
    if fault:
        with pytest.raises(ValueError, match="pin gap|incompatible live contact"):
            sound.check(tmp_path, "After")
    else:
        data = sound.check(tmp_path, "After")
        for file in data["files"].values():
            final = file["picture"]["live"][-1]
            assert final["blur_fraction"] is None and final["frame"] == 123
            assert [p["state"] for p in final["pads"]] == ["closed", "open", "open"]
            assert [p["jaw"] for p in final["pads"]] == [540, 548, 541]


@pytest.mark.parametrize("dy", [0, 7])
def test_dimmer_mark_cannot_open_a_stationary_slot(dy):
    def patch(shift, gain, bright):
        g = np.full((1080, 1920), 80, np.uint8)
        g[545 + shift : 610 + shift, 1116:1190] = 5
        g[570 + shift : 576 + shift, 1142:1160] = bright
        return g * gain

    # No change in the gap profile other than gain, even during camera recoil.
    images = [patch(0, 1, 19), patch(dy, 3, 19), patch(0, 1, 65)]
    gaps = dict(zip((122, 123, 124), map(sound.evaluate.pad_gap, images), strict=True))
    assert [s["contrast"][0] for s in gaps.values()] == [14, 42, 60]
    assert [s["state"] for s in gaps.values()] == ["closed", "open", "open"]
    first = blade(575)[545:621, 1060:1150, 1]
    last = blade(590)[545:621, 1060:1150, 1]
    trace = {f: (42.5, first) for f in range(1, 123)}
    trace[123] = (None, first)
    trace.update({f: (57.5, last) for f in range(124, 130)})
    with pytest.raises(ValueError, match="stationary pin gap"):
        sound._contacts(trace, gaps)


def test_return_cannot_replace_a_late_pin_snap(monkeypatch, tmp_path, live, mixes):
    delivery(monkeypatch, tmp_path, live, "Before", mixes["Before"])

    def delayed(frame, image):
        return pins(frame - 1, np.uint8([[[frame - 1, 0, 0]]]))

    monkeypatch.setattr(sound.evaluate, "phase", delayed)
    with pytest.raises(ValueError, match="visible snap"):
        sound.check(tmp_path, "Before")


@pytest.mark.parametrize(
    ("name", "delta"),
    [("Review.mp4", -1), ("Review.mp4", 1), ("Review.mp4", 1024), ("Master.mov", 48)],
)
def test_only_codec_padding_is_allowed(monkeypatch, tmp_path, live, mixes, name, delta):
    _, tracks = delivery(monkeypatch, tmp_path, live, "After", mixes["After"])
    tracks[name] = tracks[name][: delta * 4] if delta < 0 else tracks[name] + bytes(delta * 4)
    with pytest.raises(ValueError):
        sound.check(tmp_path, "After")


def test_identical_one_sample_late_mix_and_both_prints(monkeypatch, tmp_path, live, mixes):
    shifted = np.roll(mixes["Before"], 1, axis=0)
    delivery(monkeypatch, tmp_path, live, "Before", shifted)
    with pytest.raises(ValueError, match="mix differs"):
        sound.check(tmp_path, "Before")


@pytest.mark.parametrize("fault", ["rate", "mono", "length", "truncated"])
def test_mix_clock_is_read_from_the_file(tmp_path, mixes, fault):
    (tmp_path / "Audio").mkdir()
    path = tmp_path / "Audio/Mix.wav"
    pcm = mixes["After"]
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1 if fault == "mono" else 2)
        output.setsampwidth(2)
        output.setframerate(44100 if fault == "rate" else 48000)
        if fault == "mono":
            pcm = pcm[:, 0]
        if fault == "length":
            pcm = pcm[:-1]
        output.writeframes(pcm.astype("<i2").tobytes())
    if fault == "truncated":
        path.write_bytes(path.read_bytes()[:-4])
    with pytest.raises(ValueError, match="Mix.wav"):
        sound.check(tmp_path, "After")


@pytest.mark.parametrize("fault", ["probe", "master", "return"])
def test_independent_print_controls(monkeypatch, tmp_path, live, mixes, fault):
    mix = mixes["Before"]
    _, tracks = delivery(monkeypatch, tmp_path, live, "Before", mix)
    changed = mix.copy()
    if fault == "probe":
        monkeypatch.setattr(sound.delivery, "_probe", lambda *args: ({}, {}, len(mix) + 1))
        error = "inconsistent decoded length"
    elif fault == "master":
        changed[-1, 0] += 1
        tracks["Master.mov"] = changed.astype("<i2").tobytes()
        error = "master differs"
    else:
        # A second copy of the replaced press on returning to Live 28.
        changed[67 * 2000 : 68 * 2000] = mix[58 * 2000 : 59 * 2000]
        tracks["Review.mp4"] = changed.astype("<i2").tobytes()
        error = "Review.mp4.*attack count"
    with pytest.raises(ValueError, match=error):
        sound.check(tmp_path, "Before")


@pytest.mark.parametrize("fault", ["slip", "drift", "extra", "tail", "mute", "swap", "inverted"])
def test_bad_stereo_attacks(mixes, fault):
    mix = mixes["After"]
    changed = mix.copy()
    start = (FRAMES["After"][2] - 1) * 2000
    hit = changed[start : start + 2000]
    if fault == "slip":
        hit[:, 1] = np.roll(hit[:, 1], 1)
    elif fault == "drift":
        for i, f in enumerate(FRAMES["After"]):
            section = changed[(f - 1) * 2000 : f * 2000, 0]
            section[:] = np.roll(section, i * 11)
    elif fault == "extra":
        changed[0:2000, 1] = hit[:, 1] // 2
    elif fault == "tail":
        hit[800:1200] += hit[:400] // 2
    elif fault == "mute":
        hit[:, 0] = 0
    elif fault == "swap":
        hit[:] = hit[:, ::-1]
    else:
        hit[:, 0] *= -1
    with pytest.raises(ValueError):
        sound._sound(mix, changed, cues("After"))
