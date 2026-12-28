"""Closed-form controls for the synthetic edge-transfer references."""

from math import asin, pi, sqrt

import pytest

np = pytest.importorskip("numpy")

from experiments.edge_transfer.targets import CASES, frame

AMBER = np.array([4, 0.5, 0.125, 1])
BLUE = np.array([0.125, 1.25, 3, 1])
TOTALS = {
    "quad": (111 * 56 + 16**2) * AMBER,
    "rectangles": 45.5 * 56.25 * AMBER + 70.25 * 17.5 * BLUE,
    "circle": pi * 32.5**2 * AMBER,
    "notch": (132 - 51) * 33 * AMBER,
    "filaments": 117 * (0.1875 + 0.375 + 0.75) * AMBER,
    "line_pairs": 16 * (0.75 + 1 + 1.5) * 56 * AMBER,
    "overlap": 34 * 72 * AMBER + (110 - 34) * 44 * BLUE,
    "feather": 0.625 * (110 - 4) * (64 - 7) * AMBER,
}


def test_case_modes():
    assert CASES == {name: "continuous" if name == "feather" else "sharp" for name in TOTALS}


@pytest.mark.parametrize("name", TOTALS)
def test_gate_and_integrated_rgba_over_motion(name):
    for t in range(24):
        rgba = frame(name, t, 192, 120)
        assert rgba.shape == (120, 192, 4) and rgba.dtype == np.float32
        alpha = rgba[..., 3]
        assert np.all(rgba >= 0) and np.all(alpha <= 1)
        assert np.all(rgba[..., :3] <= 4 * alpha[..., None])
        y, x = np.nonzero(alpha)
        assert x.min() >= 15 and x.max() < 177 and y.min() >= 15 and y.max() < 105
        # Each nonnegative component is rounded once to float32.
        np.testing.assert_allclose(
            rgba.sum(axis=(0, 1), dtype=np.float64), TOTALS[name], rtol=2**-24
        )


@pytest.mark.parametrize("name", TOTALS)
def test_repeatable_world_space_crop_and_motion(name):
    full = frame(name, 0, 192, 120, -0.375, 0.125)
    # At frame 12 the sash has returned to its initial relative position.
    crop = frame(name, 12, 119, 60, 33 - 0.375 + 12 * 13 / 32, 29 + 0.125 + 12 * 9 / 32)
    np.testing.assert_array_equal(crop, full[29:89, 33:152])
    np.testing.assert_array_equal(frame(name, 0, 192, 120, -0.375, 0.125), full)


@pytest.mark.parametrize("name", TOTALS)
def test_fractional_crop_with_decimal_origin(name):
    left, top = -0.3613, -0.2523
    full = frame(name, 6, 192, 120, left, top)
    crop = frame(name, 6, 123, 72, left + 43, top + 29)
    # Adding the crop offset first can round a world coordinate differently.
    np.testing.assert_allclose(crop, full[29:101, 43:166], rtol=2**-23, atol=2e-12)


@pytest.mark.parametrize(
    "name, left, top, coverage",
    [
        ("quad", 31.25, 36.5, 6 / 7),
        ("rectangles", 25, 26, 3 / 8),
        ("notch", 156.5, 55.75, 1 / 4),  # outer tip
        ("notch", 75.5, 55.75, 17 / 44),  # reentrant corner
        ("filaments", 33.125, 23.375, 3 / 16),
        ("feather", 36.25, 25.5, 0.625 / (8 * 14)),
    ],
)
def test_single_pixel_integrals(name, left, top, coverage):
    pixel = frame(name, 0, 1, 1, left, top)[0, 0]
    np.testing.assert_allclose(pixel, coverage * AMBER, rtol=2**-24)


def test_circular_segment_at_equator():
    r = 32.5
    # Integral of sqrt(r² - y²) from 0 to 1, less the pixel's inner radius.
    coverage = (sqrt(r**2 - 1) + r**2 * asin(1 / r)) / 2 - (r - 0.25)
    pixel = frame("circle", 0, 1, 1, 89.25 + r - 0.25, 56.5)[0, 0]
    np.testing.assert_allclose(pixel, coverage * AMBER, rtol=2**-24)


def test_alternating_opaque_lines_at_two_phases():
    aligned = frame("line_pairs", 0, 32, 1, 62.125, 40)
    shifted = frame("line_pairs", 0, 32, 1, 62.625, 40)
    np.testing.assert_array_equal(aligned[0, :, 3], [1, 0] * 16)
    np.testing.assert_array_equal(shifted[0, :-1, 3], 0.5)


@pytest.mark.parametrize("t, shift", [(0, 0), (6, 4), (18, -4)])
def test_overlap_resolves_visibility_inside_the_pixel(t, shift):
    # Front width is 7/8 - y/2. The back covers y in [1/4, 1], so its
    # visible area is 3/4 - 27/64, different from (3/4) * (1 - 5/8).
    pixel = frame("overlap", t, 1, 1, 57 + t * 13 / 32 + shift, 38 + t * 9 / 32)[0, 0]
    np.testing.assert_array_equal(pixel, 5 / 8 * AMBER + 21 / 64 * BLUE)
