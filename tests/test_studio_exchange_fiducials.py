"""Check pixel-center conventions, separation, and the raster fallback without Blender."""

import math

import pytest

from experiments.studio_exchange.fiducials import centroid, clearance, translate


def test_target_selection():
    rows = [{"u_px": x, "v_px": y} for x in (250, 700, 1060, 1650) for y in (160, 890)]
    assert clearance(rows) == 160
    assert clearance([*rows[:-1], rows[0]]) == 0
    with pytest.raises(ValueError):
        clearance(rows[1:])
    with pytest.raises(ValueError):
        clearance([*rows[:-1], {"u_px": 9, "v_px": math.nan}])


def test_integer_and_subpixel():
    np = pytest.importorskip("numpy")
    image = np.zeros((1100, 2000), dtype="f")
    y, x = np.ogrid[:1100, :2000]
    image[(y - 533) ** 2 + (x - 810) ** 2 <= 24**2] = 1.0
    assert centroid(image, (810, 533)) == (810.5, 533.5)
    cut = translate(image, 29.25, 3.125)
    assert cut.shape == (1080, 1920)
    assert centroid(cut, (782, 530)) == (781.25, 530.375)
    assert np.array_equal(translate(image, 80, 20), image[20:, 80:])
    with pytest.raises(ValueError):
        centroid(cut, (780, 360))
    with pytest.raises(ValueError):
        translate(image, 80.25, 20)
    with pytest.raises(ValueError):
        translate(image, 0, -0.01)
