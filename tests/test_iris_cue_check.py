"""Synthetic IRIS attack measurements, including real AAC and PCM round trips."""

import json
import shutil
import subprocess
import sys
import wave

import pytest

np = pytest.importorskip("numpy")
from experiments.iris import cue_check

_STARTS = (140000, 214000, 334000, 382000, 496000)
_NEEDS_FFMPEG = pytest.mark.skipif(
    not all(map(shutil.which, ("ffmpeg", "ffprobe"))), reason="needs FFmpeg"
)


def _pulse(seed):
    rng = np.random.default_rng(seed)
    noise = np.convolve(rng.standard_normal(960), [1, 3, 5, 3, 1], mode="same")
    pulse = noise * np.exp(-np.arange(960) / 360)
    pulse /= np.max(np.abs(pulse))
    pulse[0] = 1
    return pulse


def _fixture():
    signal = np.zeros(48000)
    signal[2000:2960] = _pulse(1) * 2000
    return signal


def _score(signal, stem=None):
    stem = _fixture() if stem is None else stem
    return cue_check._measure(
        cue_check._channel(signal), cue_check._channel(signal, [(2000, stem)]), stem, 2000
    )


@pytest.mark.parametrize("offset", [-2000, -1, 1, 37, 45040])
def test_sample_alignment_and_no_circular_wrap(offset):
    row = _score(np.roll(_fixture(), offset))
    assert not row["ok"] and row["errors"] == ["shifted"]
    assert row["offset_samples"] == offset
    assert row["confidence"] == pytest.approx(1)


def test_normalization_cannot_hide_reversed_or_weak_attacks():
    inverted = _score(-_fixture())
    assert inverted["polarity"] == -1 and "inverted" in inverted["errors"]
    weak = _score(0.1 * _fixture())
    assert weak["confidence"] == pytest.approx(1)
    assert weak["gain"] == pytest.approx(0.1)
    assert not weak["ok"] and "gain" in weak["errors"]


def test_detect_distant_inverted_duplicate_even_with_original_intact():
    signal = _fixture()
    row = _score(signal - 0.6 * np.roll(signal, 31000))
    assert not row["ok"] and "duplicate" in row["errors"]
    assert {row["peak_sample"], row["second_sample"]} == {2000, 33000}


def test_extra_copy_in_stem_cannot_cancel_its_own_detection():
    stem = _fixture()
    stem += np.roll(stem, 16000)
    row = _score(stem, stem)
    assert row["errors"] == ["duplicate"]
    assert row["second_sample"] == 18000


def test_quiet_duplicate_under_a_louder_expected_strike():
    quiet = _fixture()
    loud = np.zeros_like(quiet)
    loud[12000:12960] = _pulse(72) * 20000
    decoded = quiet + loud + np.roll(quiet, 10000)
    residual = cue_check._channel(decoded, [(2000, quiet), (12000, loud)])
    row = cue_check._measure(cue_check._channel(decoded), residual, quiet, 2000)
    assert row["errors"] == ["duplicate"] and row["second_sample"] == 12000


def test_silence_unrelated_sound_and_degenerate_references_fail_closed():
    silence = np.zeros(48000)
    row = _score(silence)
    assert not row["ok"] and row["confidence"] == 0 and row["peak_sample"] is None
    unrelated = np.random.default_rng(4).normal(0, 1500, 48000)
    assert "missing or low confidence" in _score(unrelated)["errors"]
    flat = silence.copy()
    flat[2000:2960] = 1000
    impulse = silence.copy()
    impulse[2000] = 12000
    for bad in (silence, flat, impulse, np.roll(_fixture(), 1), np.roll(_fixture(), -1)):
        assert not _score(bad, bad)["ok"]


def _write_stems(folder):
    focus = np.zeros((720000, 2), dtype="<i2")
    contacts = np.zeros_like(focus)
    for i, at in enumerate(_STARTS):
        stem = contacts if i else focus
        pulse = _pulse(811 + i) * (20000 if i else 1200)
        stem[at : at + 960] = pulse[:, None] * [1, 0.85]
    for name, stem in (("Focus.wav", focus), ("Contacts.wav", contacts)):
        with (folder / name).open("xb") as file, wave.open(file, "wb") as wav:
            wav.setparams((2, 2, 48000, 720000, "NONE", "not compressed"))
            wav.writeframes(stem.tobytes())
    # A bogus cue sheet must have no influence on the independently specified clock.
    (folder / "sound.json").write_text('{"events": []}')
    return focus + contacts


def _encode(path, samples, codec):
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-f",
            "s16le",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-i",
            "pipe:0",
            "-c:a",
            *codec,
            "-movie_timescale",
            "48000",
            "-movflags",
            "+faststart",
            "-use_editlist",
            "1",
            path,
        ],
        input=samples.tobytes(),
        check=True,
    )


def _cli(folder, out):
    return subprocess.run(
        [sys.executable, "-B", "-m", "experiments.iris.cue_check", folder, folder, out],
        check=False,
        capture_output=True,
    )


@_NEEDS_FFMPEG
@pytest.mark.parametrize("damaged", [False, True])
def test_encoded_stereo_and_failure_evidence(tmp_path, damaged):
    samples = _write_stems(tmp_path)
    _encode(tmp_path / "Iris.mp4", samples, ["aac", "-b:a", "256k"])
    if damaged:
        samples[140000:140960, 1] = 0
        samples[214000:214960, 0] *= -1
        samples[334000:334960, 1] //= 10
        samples[382000:382961, 0] = np.roll(samples[382000:382961, 0], 1)
        samples[640000:640960, 1] = samples[496000:496960, 1]
    _encode(tmp_path / "Master.mov", samples, ["pcm_s16le"])
    out = tmp_path / "evidence.json"
    result = _cli(tmp_path, out)
    report = json.loads(out.read_text())
    assert report["ok"] is (not damaged), report
    assert result.returncode == int(damaged), result.stderr
    assert report["files"]["Iris.mp4"]["ok"]
    master = report["files"]["Master.mov"]
    cues = master["cues"]
    assert [cue["expected_sample"] for cue in cues.values()] == list(_STARTS)
    assert cues["rotor"]["left"]["ok"]
    if damaged:
        assert "missing or low confidence" in cues["rotor"]["right"]["errors"]
        assert cues["latch"]["left"]["polarity"] == -1
        assert "gain" in cues["close"]["right"]["errors"]
        assert cues["open"]["left"]["offset_samples"] == 1
        assert "duplicate" in cues["lock"]["right"]["errors"]
    else:
        for movie in report["files"].values():
            for cue in movie["cues"].values():
                for side in ("left", "right"):
                    assert cue[side]["offset_samples"] == 0
                    assert cue[side]["polarity"] == 1


@_NEEDS_FFMPEG
def test_aac_drift_and_unrelated_pcm_fail_independently(tmp_path):
    samples = _write_stems(tmp_path)
    drift = np.zeros_like(samples)
    for lag, at in enumerate(_STARTS):
        drift[at + lag : at + lag + 960] = samples[at : at + 960]
    _encode(tmp_path / "Iris.mp4", drift, ["aac", "-b:a", "256k"])
    unrelated = np.random.default_rng(418).integers(-4000, 4000, samples.shape, dtype="<i2")
    _encode(tmp_path / "Master.mov", unrelated, ["pcm_s16le"])
    report = cue_check.check(tmp_path, tmp_path)
    assert not report["ok"]
    aac, pcm = report["files"]["Iris.mp4"], report["files"]["Master.mov"]
    assert not aac["ok"] and not pcm["ok"]
    for side in ("left", "right"):
        assert [cue[side]["offset_samples"] for cue in aac["cues"].values()] == list(range(5))
        assert all(cue[side]["peak_sample"] is None for cue in pcm["cues"].values())


@_NEEDS_FFMPEG
def test_partial_input_failure_preserves_other_measurements(tmp_path):
    samples = _write_stems(tmp_path)
    _encode(tmp_path / "Master.mov", samples, ["pcm_s16le"])
    (tmp_path / "Iris.mp4").write_bytes(b"truncated")
    out = tmp_path / "partial.json"
    assert _cli(tmp_path, out).returncode != 0
    report = json.loads(out.read_text())
    assert not report["ok"] and report["files"]["Iris.mp4"]["error"]
    assert report["files"]["Master.mov"]["ok"]


def test_missing_inputs_still_write_json_and_never_replace_output(tmp_path):
    out = tmp_path / "evidence.json"
    assert _cli(tmp_path, out).returncode != 0
    report = json.loads(out.read_text())
    assert not report["ok"]
    assert set(report["stem_errors"]) == {"Focus.wav", "Contacts.wav"}
    assert all("error" in entry for entry in report["files"].values())
    sentinel = tmp_path / "existing.json"
    sentinel.write_text("keep this")
    assert _cli(tmp_path, sentinel).returncode != 0
    assert sentinel.read_text() == "keep this"
