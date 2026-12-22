import math
import shutil

import pytest
from PIL import Image

from experiments import duel


def test_rank_budgets_raster_tie_and_misses():
    rank = duel.select([2.0, 2.0, 2.0, 3.0, -10.0, 0.0, -3.0, 1.0], 8)
    assert rank == bytes([2, 1, 1, 2, 0, 0, 0, 0])
    assert duel.hit_counts(rank, bytes([1, 0, 1, 0, 0, 1, 1, 1])) == [1, 2]
    assert duel.hit_counts(rank, bytes(8)) == [0, 0]


@pytest.mark.parametrize("a", [[1.0, 2.0, 3.0], [0, 1, 2, math.inf], [0, 1, math.nan, 3]])
def test_reject_bad_output(a):
    with pytest.raises(ValueError):
        duel.select(a, 4)


@pytest.mark.parametrize("mask", [bytes(4), bytes([1, 1, 2, 0]), bytes([1, 2, 3, 0])])
def test_reject_bad_caps(mask):
    with pytest.raises(ValueError):
        duel.hit_counts(mask, bytes(4))


def test_input_guard_and_incomplete_native_result():
    short = bytes(5)
    a = bytes(duel.NBYTES)

    def noop(*args):
        return None

    for left, right in [(None, a), (a, short), (short, None), (bytearray(a), None)]:
        with pytest.raises(ValueError):
            duel.run(noop, left, right)
    with pytest.raises(ValueError):
        duel.select(duel.run(noop, a, None))


def test_negative_control_and_zero_denominator():
    image = Image.new("RGB", (32, 24), "red")
    assert duel.simple(image, None) == duel.simple(image, image) == [0.0] * 4
    row = {"failed": 0}
    for k in duel.ARMS:
        row[k] = {"hits": [0, 0], "estimate_s": 0.001, "wall_s": 0.1, "process_cpu_s": 0.01}
    v = duel.totals([row])
    assert v["arms"]["a"]["recall"] == [None, None]
    assert v["arms"]["simple"]["frames_with_misses"] == [0, 0]


@pytest.mark.skipif(not (shutil.which("clang++") or shutil.which("c++")), reason="C++17 required")
def test_both_locked_selectors_cover_last_row():
    w, h = duel.SIZE
    flat = bytes([80, 80, 80]) * (w * h)
    band = flat[: -w * 8 * 3] + bytes([255, 255, 255, 0, 0, 0]) * (w * 4)
    with duel.compiled() as (handles, _, _):
        for f in handles.values():
            cold = duel.run(f, flat, None)
            hot = duel.run(f, band, flat)
            assert len(cold) == len(hot) == 8160
            assert max(hot[-120:]) > min(cold)
            assert hot == duel.run(f, band, flat)
            mask = duel.select(hot)
            assert mask.count(2) == mask.count(1) == 2040
            assert cold == duel.run(f, flat, None)
