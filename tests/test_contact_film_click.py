"""Synthetic procedural stems only. All positions below are per stereo channel."""

import importlib

import pytest

np = pytest.importorskip("numpy")
foley = importlib.import_module("experiments.contact_film.foley")
click = importlib.import_module("experiments.contact_film.click")

FRAME = 2000
CONTACTS = ("case", "latch", "spring", "skin")


def _check_cam(before, after, cut):
    # The two cubic ramps mirror each other. Compute distance to the nearer
    # endpoint and interpolate adjacent stereo pairs independently of click.
    left, right = cut + 27 * FRAME, cut + 45 * FRAME
    assert np.array_equal(after[: left + 1], before[: left + 1])
    assert np.array_equal(after[right:], before[right:])
    i = np.arange(right - left)
    u = np.minimum(1, np.minimum(i, right - left - i) / (7 * FRAME))
    source = left + i - 4000 * (3 * u**2 - 2 * u**3)
    low = np.floor(source).astype(int)
    frac = (source - low)[:, None]
    expected = (1 - frac) * before[low] + frac * before[low + 1]
    assert np.max(np.abs(after[left:right] - expected)) <= 0.500001

    # At f=28.525 the exact source sample is 54985 + 7/8. Exercise ties to even.
    pair = before[cut + 54985 : cut + 54987].astype(float)
    assert np.array_equal(after[cut + 55050], np.rint((pair[0] + 7 * pair[1]) / 8))

    # No interpolation error through the attack, including both plateau ends.
    start, stop = cut + 34 * FRAME, cut + 38 * FRAME + 1
    assert np.array_equal(after[start:stop], before[start - 4000 : stop - 4000])
    assert not np.array_equal(after[left:start], before[left:start])
    assert not np.array_equal(after[stop:right], before[stop:right])


@pytest.mark.parametrize(("macro", "reverse"), [(1, False), (13, True), (143, False)])
def test_exact_attack_tail_room_and_later_events(macro, reverse):
    cues = [(macro + 35, "press")]
    if macro < 143:
        # A release immediately on the cut back, overlapping the next press.
        cues += [(macro + 74, "release"), (macro + 76, "press"), (216, "release")]
    stems, original = foley.render(216, cues, macro=macro, reverse=reverse)
    for pcm in stems.values():
        pcm.flags.writeable = False
    edited, mix = click.delay(stems, macro)

    cut = (macro - 1) * FRAME
    end = cut + 74 * FRAME
    hit = cut + 37 * FRAME
    assert edited.keys() == stems.keys()
    assert mix.shape == (432000, 2) and mix.dtype == np.int16
    total = np.zeros_like(mix, dtype=np.int32)
    for name, pcm in edited.items():
        assert pcm.shape == mix.shape and pcm.dtype == mix.dtype
        assert not np.shares_memory(pcm, stems[name])
        assert np.array_equal(pcm[:cut], stems[name][:cut])
        assert np.array_equal(pcm[end:], stems[name][end:])
        total += pcm
    assert np.array_equal(total, mix)
    assert np.array_equal(original[:cut], mix[:cut])
    assert np.array_equal(original[end:], mix[end:])
    assert np.array_equal(edited["room"], stems["room"])
    _check_cam(stems["cam"], edited["cam"], cut)

    for name in CONTACTS:
        pcm = edited[name]
        assert not pcm[cut:hit].any()
        assert pcm[hit].all()
        assert np.array_equal(pcm[hit:end], stems[name][hit - 4000 : end - 4000])
        assert not stems[name][end - 4000 : end].any()
    # Remove only the fixed room. The complete first frame of effects must null.
    old = slice(hit - 4000, hit - 4000 + FRAME)
    new = slice(hit, hit + FRAME)
    assert np.array_equal(
        total[new] - edited["room"][new], original[old].astype(np.int32) - stems["room"][old]
    )
    assert np.abs(total[hit : hit + 48]).max() > 8000
    assert np.abs(total[hit : hit + FRAME]).max(axis=1).argmax() < 240


@pytest.fixture(scope="module")
def original():
    return foley.render(216, [(48, "press"), (90, "release")], macro=13)


@pytest.mark.parametrize("macro", [None, True, 13.0, 0, -1, 144, 12, 14])
def test_reject_invalid_or_misaligned_insert(original, macro):
    with pytest.raises(ValueError):
        click.delay(original[0], macro)


def test_reject_bad_stems_and_repeat_edit(original):
    stems, _ = original
    room = stems["room"]
    for invalid in (
        None,
        {k: v for k, v in stems.items() if k != "skin"},
        {**stems, "extra": room},
        {**stems, "room": room[:-1]},
        {**stems, "room": room[:, 0]},
        {**stems, "room": room.astype(np.float32)},
        {**stems, "room": []},
        {**stems, "cam": room},
        {**stems, "cam": np.zeros_like(room)},
        {**stems, "spring": np.zeros_like(room)},
    ):
        with pytest.raises(ValueError):
            click.delay(invalid, 13)
    edited, _ = click.delay(stems, 13)
    with pytest.raises(ValueError, match="isolated"):
        click.delay(edited, 13)


@pytest.mark.parametrize("extra", [37, 74])
def test_reject_another_strike_even_inside_the_tail(extra):
    stems, _ = foley.render(216, [(36, "press"), (extra, "release")], macro=1)
    with pytest.raises(ValueError, match="isolated"):
        click.delay(stems, 1)


@pytest.mark.parametrize("sign", [-1, 1])
def test_reject_overflow_instead_of_wrapping_or_limiting(original, sign):
    stems, mix = original
    # Put a legal room sample under the new peak so only the edited sum clips.
    hit = 47 * FRAME
    impact = sum(stems[name][hit : hit + FRAME, 0].astype(np.int32) for name in CONTACTS)
    sample = hit + 4000 + np.argmax(sign * impact)
    room = stems["room"].copy()
    room[sample, 0] = sign * 28000
    prior = int(mix[sample, 0]) - int(stems["room"][sample, 0]) + int(room[sample, 0])
    assert -32768 <= prior <= 32767
    with pytest.raises(ValueError, match="headroom"):
        click.delay({**stems, "room": room}, 13)
