"""Synthetic cue sheets only. No plate, sound files or media tools."""

import importlib

import pytest

np = pytest.importorskip("numpy")
foley = importlib.import_module("experiments.contact_film.foley")

FRAME = 2000


def _cues(*frames):
    return [(frame, "release" if i % 2 else "press") for i, frame in enumerate(frames)]


NORMAL = _cues(17, 29, 55, 61, 89, 114)
DIRECTED = _cues(52, 103, 129, 135, 163, 188)


def _rms(x):
    return np.sqrt(np.mean(np.square(x.astype(float))))


def _assert_onsets(stems, mix, cues):
    # Find the first sample of each latch strike independently of the room,
    # rubbing cam, and overlapping spring and fingertip tails.
    latch = np.abs(stems["latch"].astype(np.int32)).max(axis=1)
    active = np.flatnonzero(latch > 500)
    starts = active[np.diff(active, prepend=-FRAME) > FRAME // 2]
    assert starts.tolist() == [(frame - 1) * FRAME for frame, _ in cues]
    for start in starts:
        hit = np.abs(mix[start : start + FRAME].astype(np.int32)).max(axis=1)
        assert hit[:48].max() > 8000  # Strong attack within one millisecond.
        assert hit.argmax() < 240  # Maximum within five milliseconds.


@pytest.mark.parametrize(("count", "cues", "macro"), [(142, NORMAL, None), (216, DIRECTED, 17)])
def test_stereo_clock_headroom_and_exact_replay(count, cues, macro):
    stems, mix = foley.render(count, cues, macro=macro)
    assert mix.shape == (count * FRAME, 2)
    assert mix.dtype == np.int16
    total = np.zeros_like(mix, dtype=np.int32)
    for name, pcm in stems.items():
        assert name.isascii() and name.isidentifier()
        assert pcm.dtype == mix.dtype and pcm.shape == mix.shape
        assert pcm.any()
        total += pcm
    assert 16000 < np.abs(total).max() < 27000
    assert np.array_equal(mix, total)
    _assert_onsets(stems, mix, cues)

    # The same switch should give different strikes and a lighter return.
    hits = [slice((f - 1) * FRAME, f * FRAME) for f, _ in cues]
    strikes = [stems["latch"][hit, 0] for hit in hits[::2]]
    similarity = np.corrcoef(strikes)
    assert np.max(np.abs(similarity - np.eye(3))) < 0.95
    for down, up in zip(hits[::2], hits[1::2], strict=True):
        assert _rms(stems["case"][down]) > _rms(stems["case"][up])

    # Quiet air in the gaps, with no digital holes or unintended extra events.
    quiet = slice(-12 * FRAME, None)
    assert np.array_equal(mix[quiet], stems["room"][quiet])
    air = stems["room"].astype(float).reshape(count, -1)
    levels = np.sqrt(np.mean(air**2, axis=1))
    assert 6 < levels.min() <= levels.max() < 40
    assert not mix[0].any() and not mix[-1].any()
    assert 0.85 < np.corrcoef(mix.T)[0, 1] < 0.999
    assert _rms(mix.mean(axis=1)) > 0.95 * _rms(mix)

    again, replay = foley.render(count, cues, macro=macro)
    assert np.array_equal(replay, mix)
    assert again.keys() == stems.keys()
    for name in stems:
        assert np.array_equal(stems[name], again[name])


def test_insert_replaces_first_impact_and_preserves_the_rest_of_the_shot():
    normal, straight = foley.render(142, NORMAL)
    directed, cut = foley.render(216, DIRECTED, macro=17)
    start = 16 * FRAME
    back = start + 74 * FRAME
    assert np.array_equal(straight[:start], cut[:start])
    assert np.array_equal(normal["room"][start:], directed["room"][back:])
    # At the return to the filmed press there must be only the room.
    assert np.array_equal(cut[back : back + FRAME], directed["room"][back : back + FRAME])
    assert np.array_equal(straight[start + 8 * FRAME :], cut[back + 8 * FRAME :])
    for name in normal:
        assert np.array_equal(normal[name][start + 8 * FRAME :], directed[name][back + 8 * FRAME :])


def test_reverse_has_local_weight_and_timbre_and_leaves_normal_playback_alone():
    original, dry = foley.render(142, NORMAL)
    unchanged, other = foley.render(142, NORMAL, reverse=True)
    assert np.array_equal(dry, other)
    for name in original:
        assert np.array_equal(original[name], unchanged[name])

    forward, before = foley.render(216, DIRECTED, macro=17)
    backward, after = foley.render(216, DIRECTED, macro=17, reverse=True)
    _assert_onsets(backward, after, DIRECTED)
    assert np.array_equal(before[: 16 * FRAME], after[: 16 * FRAME])
    assert np.array_equal(before[90 * FRAME :], after[90 * FRAME :])
    for name in ("room", "skin"):
        assert np.array_equal(forward[name], backward[name])
    first = slice(51 * FRAME, 52 * FRAME)
    assert _rms(backward["case"][first]) > 1.1 * _rms(forward["case"][first])
    assert _rms(backward["latch"][first]) < _rms(forward["latch"][first])
    run_up = slice(45 * FRAME, 51 * FRAME)
    assert _rms(forward["cam"][run_up]) > 10 * _rms(forward["room"][run_up])
    assert not np.array_equal(forward["cam"][run_up], backward["cam"][run_up])


def test_two_frame_contacts_and_retiming_at_film_edges():
    cues = _cues(1, 3, 69, 71, 140, 142)
    stems, mix = foley.render(142, cues)
    _assert_onsets(stems, mix, cues)
    assert not mix[-1].any()
    shifted, _ = foley.render(142, _cues(10, 12, 69, 71, 140, 142))
    assert np.array_equal(stems["room"], shifted["room"])
    for name in ("latch", "spring", "case", "skin"):
        assert not stems[name][20 * FRAME : 60 * FRAME].any()
        assert np.array_equal(stems[name][: 12 * FRAME], shifted[name][9 * FRAME : 21 * FRAME])
        assert np.array_equal(stems[name][21 * FRAME :], shifted[name][21 * FRAME :])


def test_insert_can_bookend_a_quiet_shot_without_changing_its_air():
    _, quiet = foley.render(142, [])
    for macro in (1, 143):
        _, cut = foley.render(216, _cues(macro + 35), macro=macro)
        start = (macro - 1) * FRAME
        assert np.array_equal(quiet[:start], cut[:start])
        assert np.array_equal(quiet[start:], cut[start + 74 * FRAME :])


@pytest.mark.parametrize(
    ("cues", "macro"),
    [
        (_cues(0, 8), None),
        (_cues(8, 8), None),
        (_cues(11, 10), None),
        (_cues(17, 217), None),
        ([(1, "tap")], None),
        (_cues(53, 100), 17),
        (_cues(185, 191), 150),
    ],
)
def test_bad_cues_cannot_wrap_or_silently_move(cues, macro):
    with pytest.raises(ValueError):
        foley.render(216, cues, macro=macro)
