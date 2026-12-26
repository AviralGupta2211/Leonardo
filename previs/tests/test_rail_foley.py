"""The train's cues against the 792 frames of Signal 2. No player, media or renderer."""

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import rail_foley

RATE = 48000


@pytest.fixture(scope="module")
def stems():
    return rail_foley.render()


def part(sound, start, end):
    return sound[round(start * RATE):round(end * RATE)]


def rms(sound):
    return np.sqrt(np.mean(sound ** 2))


def test_three_repeatable_stereo_stems_with_headroom(stems):
    assert set(stems) == {"engine", "brakes", "clatter"}
    again = rail_foley.render()
    for name, sound in stems.items():
        assert sound.shape == (1584000, 2) and sound.dtype == np.float32
        assert np.isfinite(sound).all() and .72 <= np.abs(sound).max() <= .75
        assert np.array_equal(sound, again[name])
        assert not np.shares_memory(sound, again[name])
        assert not part(sound, 0, 4.4).any() and not sound[-960:].any()
        assert np.max(np.abs(sound.mean(axis=0))) < .001
        # The pan and reflections should survive both stereo and a mono phone speaker.
        assert rms(sound[:, 0] - sound[:, 1]) > .1 * rms(sound)
        assert rms(sound.mean(axis=1)) > .9 * rms(sound)


def test_the_call_precedes_the_turn_and_the_train_passes_to_the_right(stems):
    engine = stems["engine"]
    assert rms(part(engine, 4.5, 4.6)) > .01  # he turns at 4.6
    for sound in (engine, stems["clatter"]):
        far = rms(part(sound, 6.5, 7.9))
        assert .003 < far < .06
        assert rms(part(sound, 15.4, 16.45)) > 3 * far
        assert rms(part(sound, 21, 22.25)) > 3 * far
        left = part(sound, 15, 15.5)
        right = part(sound, 16.27, 16.5)
        assert rms(left[:, 0]) > 1.2 * rms(left[:, 1])
        assert rms(right[:, 1]) > 1.1 * rms(right[:, 0])


@pytest.mark.parametrize("start,end,speed", [(12, 14, 12), (15, 16.5, 17), (21.1, 22.25, 15)])
def test_four_exhausts_per_turn_at_each_running_speed(stems, start, end, speed):
    # Read the pulse rate from the finished sound in 5 ms windows.
    block = part(stems["engine"], start, end).reshape(-1, RATE // 200, 2)
    energy = np.sqrt((block ** 2).mean(axis=(1, 2)))
    power = np.abs(np.fft.rfft((energy - energy.mean()) * np.hanning(len(energy)), n=2000))
    hz = np.fft.rfftfreq(2000, 1 / 200)
    peak = hz[np.argmax(power * (hz > 12) * (hz < 25))]
    assert peak == pytest.approx(4 * speed / (2 * np.pi * .55), abs=.6)


def test_exhaust_stops_at_lock_but_steel_keeps_sliding(stems):
    engine, brakes = stems["engine"], stems["brakes"]
    assert not part(brakes, 0, 22.5).any()
    assert rms(part(brakes, 22.5, 22.56)) > .05
    assert rms(part(engine, 22.2, 22.5)) > .04
    assert not part(engine, 22.85, 27.4).any()
    for sound in (brakes, stems["clatter"]):
        assert rms(part(sound, 22.8, 23.4)) > rms(part(sound, 26.3, 27.4)) > .01
        assert not part(sound, 28.1, 33).any()
    # Compare the change per sample at equal RMS. Friction darkens as well as fading.
    early, late = part(brakes, 22.8, 23.4), part(brakes, 27.2, 27.8)
    assert rms(np.diff(early, axis=0)) / rms(early) > 1.5 * rms(np.diff(late, axis=0)) / rms(late)


def test_only_the_steam_reaches_the_sleeping_child(stems):
    engine = stems["engine"]
    gap = rms(part(engine, 28.2, 28.9))
    inside = rms(part(engine, 29.15, 30))
    assert gap > .02 and .0005 < inside < gap / 4
    assert rms(part(engine, 32, 33)) < inside / 3
