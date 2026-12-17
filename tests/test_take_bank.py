"""Ensure wrap-around carries into the neighboring pixel, including negative positions."""

import math

import pytest

from experiments import take_bank as bank


@pytest.mark.parametrize(
    "shift",
    [-45, -1.8, -0.375, -0.125, -0.001, 0, 0.1, 0.25, 0.499, 0.625, 0.9, 1, 29, 45],
)
def test_carry(shift):
    result = list(bank.taps(shift, None))
    assert sum(w for _, _, w in result) == pytest.approx(1)
    assert sum((dx + q / 4) * w for q, dx, w in result) == pytest.approx(shift, abs=0.5 / 1024)
    assert all(0 <= i < 4 for i, _, _ in result)


def test_invalid_bank():
    for shift in (math.nan, math.inf, -59, 60):
        with pytest.raises(ValueError):
            list(bank.taps(shift, None))
    for row in ([0, 1, 0], [0, 1, 1, 0], [0, math.nan, 0, 0]):
        with pytest.raises(ValueError):
            list(bank.taps(0, [row] * 256))


@pytest.mark.parametrize("axis", [0, 1])
def test_center(axis):
    np = pytest.importorskip("numpy")
    images = np.zeros((4, 488, 768, 3), dtype=np.float32)
    for q in range(4):
        grid = np.arange(768)[None, :] if axis == 0 else np.arange(488)[:, None]
        images[q, :, :, 0] = grid + q / 4
    for shift in (-45.5, -0.375, -0.125, 0.25, 0.625, 12.875):
        got = bank.gather(images, axis, shift, None)
        assert got.getpixel((0, 0))[0] == math.floor(64 + shift + 0.5)
