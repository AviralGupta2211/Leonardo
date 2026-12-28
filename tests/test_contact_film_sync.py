"""Synthetic switch mixes only. No local files, decoders or footage are required."""

import importlib
import json

import pytest

np = pytest.importorskip("numpy")
foley = importlib.import_module("experiments.contact_film.foley")
sync = importlib.import_module("experiments.contact_film.sync")

FRAME = 2000


def _cues(*frames):
    return [(frame, ("press", "release")[i % 2]) for i, frame in enumerate(frames)]


CUES = _cues(9, 22, 48, 52, 94, 112)
INSERT = _cues(44, 96, 122, 126, 168, 186)


@pytest.fixture(scope="module")
def straight():
    return foley.render(142, CUES)[1]


@pytest.fixture(scope="module")
def directed():
    return foley.render(216, INSERT, macro=9, reverse=True)


def _check(reference, decoded, cues=CUES):
    report = sync.check(reference, decoded, cues)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert len(report["attacks"]) == 6
    return report


def test_mild_filtering_pre_echo_and_quieter_returns(straight):
    pcm = straight.copy()
    for (frame, _), level in zip(CUES[1::2], (0.25, 0.45, 0.60), strict=True):
        hit = slice((frame - 1) * FRAME, frame * FRAME)
        pcm[hit] = np.rint(level * pcm[hit])
    # A deterministic perturbation of the decoded waveform, not a codec model.
    x = pcm.astype(float)
    filtered = 0.8 * x + 0.1 * (np.roll(x, -1, axis=0) + np.roll(x, 1, axis=0))
    report = _check(pcm, np.rint(filtered).astype(np.int16))
    assert report["pass"]
    assert report["attack_offsets_samples"] == {"left": [0] * 6, "right": [0] * 6}
    assert report["unexpected_samples"] == []
    assert report["attacks"][1]["left"]["gain"] == pytest.approx(1.0, abs=0.03)


def test_edges_and_short_spacing():
    cues = _cues(1, 3, 60, 62, 140, 142)
    _, pcm = foley.render(142, cues)
    report = _check(pcm, pcm, cues)
    assert report["pass"]
    assert report["reference_onsets"] == [(f - 1) * FRAME for f, _ in cues]


def test_directed_cam_and_moved_snap(directed):
    stems, pcm = directed
    assert _check(pcm, pcm, INSERT)["pass"]
    location = (INSERT[0][0] - 1) * FRAME
    back = (9 - 1 + 74) * FRAME
    # Move just the snap to the first frame back in the continuous shot.
    changed = pcm.copy()
    snap = slice(location, location + 4 * FRAME)
    changed[back : back + 4 * FRAME] = changed[snap]
    changed[snap] = stems["room"][snap] + stems["cam"][snap]
    report = _check(pcm, changed, INSERT)
    assert not report["pass"]
    assert report["attack_offsets_samples"]["left"] == [back - location] + [0] * 5
    assert back in report["unexpected_samples"]


def test_cam_shift_while_all_six_contacts_match(directed):
    stems, pcm = directed
    cam = stems["cam"]
    shifted = pcm - cam + np.roll(cam, -FRAME, axis=0)
    report = _check(pcm, shifted, INSERT)
    assert not report["pass"]
    assert report["attack_offsets_samples"]["right"] == [0] * 6
    assert "local waveform error" in report["errors"]


@pytest.mark.parametrize("shift", [-FRAME, -1, 1, 1024])
def test_common_delay_is_not_drift(straight, shift):
    report = _check(straight, np.roll(straight, shift, axis=0))
    assert not report["pass"]
    assert report["attack_offsets_samples"]["right"] == [shift] * 6
    assert report["drift_samples"] == {"left": 0, "right": 0}


def test_progressive_drift_of_one_channel(straight):
    changed = straight.copy()
    for i, (frame, _) in enumerate(CUES):
        hit = slice((frame - 1) * FRAME, frame * FRAME)
        changed[hit, 1] = np.roll(changed[hit, 1], i * 16)
    report = _check(straight, changed)
    assert not report["pass"]
    assert report["drift_samples"] == {"left": 0, "right": 80}
    assert report["attack_offsets_samples"]["right"] == [0, 16, 32, 48, 64, 80]


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("missing", "left missing or low match"),
        ("soft", "left attack gain"),
        ("clipped front", "left front gain"),
        ("swap", "swapped or lost stereo"),
        ("mono", "swapped or lost stereo"),
        ("inverted", "left inverted"),
    ],
)
def test_one_bad_release(straight, fault, reason):
    changed = straight.copy()
    frame = CUES[3][0]
    hit = changed[(frame - 1) * FRAME : frame * FRAME]
    if fault == "missing":
        hit[:] = 0
    elif fault == "soft":
        hit[:] = hit // 4
    elif fault == "clipped front":
        hit[:48] = 0
    elif fault == "swap":
        hit[:] = hit[:, ::-1]
    elif fault == "mono":
        hit[:] = hit.mean(axis=1, keepdims=True)
    else:
        hit[:, 0] *= -1
    report = _check(straight, changed)
    assert not report["pass"]
    assert [i for i, a in enumerate(report["attacks"]) if a["errors"]] == [3]
    assert reason in report["attacks"][3]["errors"]


def test_attacks_are_checked_against_picture_even_when_both_arrays_agree(straight):
    wrong = CUES.copy()
    wrong[1] = (wrong[1][0] - 1, "release")
    report = _check(straight, straight, wrong)
    assert not report["pass"]
    assert report["attacks"][1]["reference_offset_samples"] == FRAME
    assert report["attacks"][1]["left"]["offset_samples"] == FRAME
    assert report["attacks"][1]["left"]["lag_samples"] == 0


def test_identical_earlier_copy_does_not_steal_the_on_time_match(straight):
    changed = straight.copy()
    start = (CUES[1][0] - 1) * FRAME
    changed[start - FRAME : start] = changed[start : start + FRAME]
    report = _check(straight, changed)
    assert not report["pass"]
    assert report["unexpected_samples"] == [start - FRAME]
    assert report["attack_offsets_samples"] == {"left": [0] * 6, "right": [0] * 6}


def test_extra_quiet_release_in_both_streams(straight):
    extra = straight.copy()
    location = 75 * FRAME + 287
    extra[location : location + FRAME] = extra[21 * FRAME : 22 * FRAME] // 2
    for ref in (straight, extra):
        report = _check(ref, extra)
        assert not report["pass"]
        assert len(report["unexpected_samples"]) == 1
        assert abs(report["unexpected_samples"][0] - location) <= 4


def test_superimposed_copy_in_decay(straight):
    changed = straight.copy()
    start = (CUES[1][0] - 1) * FRAME
    changed[start + 800 : start + 1200] += changed[start : start + 400] // 2
    report = _check(straight, changed)
    assert not report["pass"]
    assert "local waveform error" in report["errors"]


def test_silence_and_a_spike_at_the_very_end(straight):
    silent = np.zeros_like(straight)
    assert not _check(silent, silent)["pass"]
    silent[-1, 1] = -32768
    assert not _check(straight, silent)["pass"]


def test_reject_inconsistent_clocks_and_bad_cues(straight, directed):
    for bad in (straight[:, 0], straight.astype(float), straight[:-1], directed[1]):
        with pytest.raises(ValueError):
            sync.check(straight, bad, CUES)
    for bad in (
        CUES[:-1],
        _cues(0, 2, 3, 4, 5, 6),
        _cues(1, 2, 3, 4, 5, 143),
        _cues(1, 2, 3, 4, 4, 6),
        _cues(True, 2, 3, 4, 5, 6),
        [(9, "release"), *CUES[1:]],
    ):
        with pytest.raises(ValueError):
            sync.check(straight, straight, bad)
