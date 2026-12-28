"""The two contacts stay on the same samples when angular travel changes."""

import hashlib

import pytest

np = pytest.importorskip("numpy")

from experiments.iris import finish, foley, follow


def travel():
    t = np.linspace(0, 1, 74_001)
    return -39 + 39 * (0.2 * t + 0.8 * (3 * t**2 - 2 * t**3))


def test_lock_contacts_and_stems(tmp_path):
    angle = travel()
    path, stats = follow.align(angle, angle[2000::2000])
    assert np.allclose(path * 39 - 39, angle, atol=1e-9, rtol=0)
    assert 0.019 < stats["max_travel_change"] < 0.020
    assert 30 < stats["max_crossing_change_ms"] < 80
    original = tmp_path / "old"
    out = tmp_path / "new"
    out.mkdir()
    info = foley.make_audio(original / "Audio")
    baseline = {p.name: finish.sha(p) for p in (original / "Audio").iterdir()}
    mix = follow.synthesize(original, out, path)
    assert 141_000 < mix["first"] < mix["last"] < 214_000
    assert 71000 < mix["sample_frames_changed"] < 74000
    assert {p.name for p in (out / "Audio").iterdir()} == {"Mix.wav", "Focus.wav"}
    stems = [
        finish.pcm((out if name == "Focus.wav" else original) / "Audio" / name)
        for name in info["stems"]
    ]
    pcm = finish.pcm(out / "Audio/Mix.wav")
    assert pcm.shape == (720_000, 2)
    assert np.array_equal(sum(stems), pcm)
    assert np.max(np.abs(pcm)) == mix["peak_pcm"] < 32767
    assert hashlib.sha256(pcm.astype("<i2")).hexdigest() == mix["pcm"]
    source = finish.pcm(original / "Audio/Mix.wav")
    assert np.array_equal(source[:141_000], pcm[:141_000])
    assert np.array_equal(source[214_000:], pcm[214_000:])
    for event in info["events"]:
        s = event["sample"]
        edge = np.argmax(np.abs(np.diff(pcm[s - 2001 : s + 2000], axis=0)), axis=0)
        assert np.all(edge == 2000)
    assert baseline == {p.name: finish.sha(p) for p in (original / "Audio").iterdir()}
    (original / "Audio/Contacts.wav").write_bytes(b"drift")
    with pytest.raises(ValueError, match="fixed stem drift"):
        follow.synthesize(original, tmp_path / "reject", path)


@pytest.mark.parametrize("fault", ["zero", "short", "reversal", "angles", "nan", "end"])
def test_invalid_trajectory(fault):
    angles = travel()
    expected = angles[2000::2000].copy()
    if fault == "zero":
        angles[:] = -39
    elif fault == "short":
        angles = angles[:-1]
    elif fault == "reversal":
        angles[9] = angles[7]
    elif fault == "angles":
        expected[5] += 0.1
    elif fault == "nan":
        angles[53] = np.nan
    else:
        angles[-1] = expected[-1] = 1
    with pytest.raises(ValueError):
        follow.align(angles, expected)


@pytest.mark.parametrize("path", [np.arange(74_001) / 74002, np.linspace(0, 1, 74001) ** 3])
def test_reject_wrong_stop_or_implausible_speed(path):
    with pytest.raises(ValueError, match="mechanical stroke"):
        foley._slide(None, 71, 71, 108, 12, foley._FOCUS, 17, 0.096, -0.18, path)
