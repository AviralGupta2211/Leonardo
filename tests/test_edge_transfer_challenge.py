"""Independent area and registration checks for the held-out camera crops."""

from math import cos, sin, sqrt, tau

import pytest

np = pytest.importorskip("numpy")

from experiments.edge_transfer.challenge import CASES, frame


@pytest.mark.parametrize("name", CASES)
def test_moving_crop_preserves_integrals_and_support(name):
    previous = None
    for t in range(24):
        full = frame(name, t, 192, 120)
        crop = frame(name, t, 172, 100, 8 + (t * 7 % 25) / 8, 8 + (t * 3 % 25) / 8)
        for pixels, shape in ((full, (120, 192, 4)), (crop, (100, 172, 4))):
            assert pixels.shape == shape
            assert pixels.dtype == np.float32 and pixels.flags.c_contiguous
            assert np.isfinite(pixels).all() and pixels.min() >= 0
            assert pixels[..., 3].max() <= 1
            assert np.all(pixels[..., :3] <= 4 * pixels[..., 3:])
            assert pixels[..., :3].max() > 1
        y, x = np.nonzero(full[..., 3])
        assert 14 <= x.min() and x.max() < 178
        assert 14 <= y.min() and y.max() < 106
        assert previous is None or not np.array_equal(previous, full)
        previous = full
        total = full.sum(axis=(0, 1), dtype=np.float64)
        np.testing.assert_allclose(crop.sum(axis=(0, 1), dtype=np.float64), total, rtol=1.3e-7)

        # Each quadratic arc adds 2/3 of its signed control triangle to
        # the area enclosed by its chord. Rotation leaves both areas fixed.
        if name == "challenge_clover":
            assert total[3] == pytest.approx(2582 + (2864 - 2582) * 2 / 3, abs=1e-5)
        elif name == "challenge_grooves":
            unit = 2 + (4 - 2) * 2 / 3
            rings = sum(r**2 - (r - 0.75) ** 2 for r in range(10, 37, 2))
            assert total[3] == pytest.approx(unit * rings, abs=1e-5)


@pytest.mark.parametrize("name", CASES)
def test_window_can_cut_through_the_subject(name):
    full = frame(name, 7, 192, 120, 0.375, 0.625)
    tile = frame(name, 7, 51, 33, 71.375, 44.625)
    np.testing.assert_allclose(tile, full[44:77, 71:122], rtol=0, atol=2e-7)


def test_clover_tip_straddles_the_pixel():
    assert CASES["challenge_clover"] == "sharp"
    # Right tip with y measured from the horizontal axis. Its two arcs
    # have x = 134 - 14s² and |y| = 24s - 13s². Integrate the missing
    # 14s² dy from the axis to |y| = 1/2 on each side.
    stop = 1 / (24 + sqrt(550))
    area = 0.5 - 2 * (112 * stop**3 - 91 * stop**4)
    pixel = frame("challenge_clover", 0, 1, 1, 133.5, 59.5)[0, 0]
    np.testing.assert_allclose(pixel, area * np.array([3.75, 1.125, 0.25, 1]), rtol=1e-7)


def test_groove_thinner_than_a_tenth_of_a_pixel():
    assert CASES["challenge_grooves"] == "continuous"

    def inset(radius):
        # Right quadrant with x inset r*s² and y = r*(2s - s²).
        # Integrate the inset over the first unit of height.
        s = 1 - sqrt(1 - 1 / radius)
        return radius**2 * (2 * s**3 / 3 - s**4 / 2)

    area = 1 / 16 - inset(36) + inset(35.25)
    pixel = frame("challenge_grooves", 0, 1, 1, 131, 60)[0, 0]
    assert pixel[3] == pytest.approx(area, abs=1e-8)


def test_glass_overlap_integrates_transmission_before_filtering():
    assert CASES["challenge_glass"] == "continuous"
    blue = np.array([0.125, 2.5, 3.75, 1])
    red = np.array([3.5, 0.25, 0.125, 1])
    # The complete plates and their overlap span whole cosine cycles at t=0.
    total = frame("challenge_glass", 0, 192, 120).sum(axis=(0, 1), dtype=np.float64)
    expected = 96 * 48 / 2 * blue + (84 * 72 / 2 - 48 * 48 / 4) * red
    np.testing.assert_allclose(total, expected, rtol=1e-7)

    # Only the bottom-right quarter of this pixel sees both plates.
    # The front wave peaks at x=72 and the back falls through 0.5 at y=36.
    wx, wy = tau / 2.4, tau / 8
    front_half = 0.25 + 0.45 * sin(wx / 2) / wx
    back_half = 0.25 - 0.45 * (1 - cos(wy / 2)) / wy
    expected = front_half * blue + (0.25 - front_half * back_half) * red
    pixel = frame("challenge_glass", 0, 1, 1, 71.5, 35.5)[0, 0]
    np.testing.assert_allclose(pixel, expected, rtol=1e-7)
