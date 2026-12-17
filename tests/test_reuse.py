from random import Random

import pytest

from leonardo.reuse import choose_key, signature


def test_learned_key_survives_dilation_and_detects_rigid_or_sideways_edits():
    fit = choose_key()
    assert 0 < fit["matches"] < fit["tested"]
    assert 0 < fit["same"] < fit["pairs"]
    rng = Random(779)
    for _ in range(64):
        lamp = [rng.uniform(-5, 5) for _ in range(3)]
        center = [rng.uniform(-2, 2) for _ in range(3)]
        factor = rng.uniform(1.1, 1.3)
        moved = [l + factor * (c - l) for l, c in zip(lamp, center)]
        before = signature(fit["expression"], center, lamp, 1)
        assert signature(fit["expression"], moved, lamp, factor) == pytest.approx(before)
        assert signature(fit["expression"], moved, lamp, 1) != pytest.approx(before)
        moved[1] += 0.01
        assert signature(fit["expression"], moved, lamp, factor) != pytest.approx(before)
    with pytest.raises(ValueError):
        signature(fit["expression"], center, lamp, 0)
