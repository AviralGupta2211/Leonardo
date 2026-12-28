"""Geometric and numeric controls. No renderer required."""

import importlib
import shutil

import pytest

np = pytest.importorskip("numpy")
crop = importlib.import_module("experiments.edge_transfer.crop")


@pytest.fixture(scope="module")
def solver():
    if not shutil.which("c++"):
        pytest.skip("a C++17 compiler is required")
    with crop.compiler() as k:
        yield k


def plane(height, width, k, b, left=0, top=0):
    """Independent integral of clip(k*y + b - x, 0, 1) over a vertical interval."""
    y, x = np.indices((height, width), dtype=float)
    start = k * (y + top) + b - x - left

    def ramp(t):
        return np.where(t < 0, 0, np.where(t < 1, t * t * 0.5, t - 0.5))

    p = np.clip(start, 0, 1) if k == 0 else (ramp(start + k) - ramp(start)) / k
    return (np.clip(p, 0, 1)[..., None] * [0.2, 2.25, 0.12, 1]).astype("f")


@pytest.mark.parametrize("slope", [0, 0.011, 0.19, 0.38, 0.91, 1, -1, -1.57, -3, 6.89])
@pytest.mark.parametrize("dx,dy", [(0.215, 0.699), (0.0, 0.5), (0.9999, 0.0), (0.3, 0.3)])
def test_linear_precision(solver, slope, dx, dy):
    b = 43.736 - 24 * slope
    original = plane(48, 90, slope, b)
    truth = plane(40, 82, slope, b, 4 + dx, 4 + dy)
    actual = solver.crop(original, 4 + dx, 4 + dy, 82, 40, "sharp")
    np.testing.assert_allclose(actual, truth, atol=1e-6, rtol=0)


@pytest.mark.parametrize("mode", crop.METHODS)
def test_integer_crop_is_exact_and_independent(solver, mode):
    a = plane(18, 24, -0.25, 14)
    b = solver.crop(a, 0, 0, 24, 18, mode)
    assert not np.shares_memory(a, b)
    assert np.array_equal(b, a)
    assert np.array_equal(solver.crop(a, 12, 3, 12, 12, mode), a[3:15, 12:])


def test_unresolved_alpha_and_ringing(solver):
    row = plane(24, 24, 0, 11.5)
    truth = plane(10, 10, 0, 11.5, 5.5, 5.25)
    assert np.max(abs(solver.crop(row, 5.5, 5.25, 10, 10, "sharp") - truth)) < 1e-6
    assert np.max(abs(solver.crop(row, 5.5, 5.25, 10, 10) - truth)) > 0.2
    # A translucent constant strip can have the same samples as coverage.
    # Require explicit sharp selection. Signed kernels ring on this step.
    for name in ("cubic", "lanczos"):
        alpha = solver.crop(row, 5.5, 5.25, 10, 10, name)[:, :, 3]
        assert alpha.min() < 0 and alpha.max() > 1


@pytest.mark.parametrize("name", ["sharp", "continuous"])
def test_mass_and_colour(solver, name):
    rng = np.random.default_rng(301)
    v = np.zeros((120, 140, 4), np.float32)
    v[21:99, 26:121] = rng.random((78, 95, 4))
    v[:, :, :3] *= v[:, :, 3:] * 9
    expected = v.sum(axis=(0, 1), dtype="f8")
    before = v.copy()
    for d in (0.15, 0.5, 0.91):
        result = solver.crop(v, 5 + d, 6.28, 123, 107, name)
        assert result.min() >= 0 and result[:, :, 3].max() <= 1.0000002
        assert result.max() > 1
        np.testing.assert_allclose(expected, result.sum(axis=(0, 1), dtype="f8"), rtol=5e-8)
        assert np.array_equal(v, before)


def test_default_is_bilinear(solver):
    rng = np.random.default_rng(0)
    arr = rng.random((24, 16, 4), dtype=np.float32)
    arr[:, :, :3] *= arr[:, :, 3:]
    a = solver.crop(arr, 5.31, 4.74, 7, 8)
    b = sum(
        arr[y : y + 8, x : x + 7] * u * v
        for y, v in ((4, 0.26), (5, 0.74))
        for x, u in ((5, 0.69), (6, 0.31))
    )
    np.testing.assert_allclose(a, b, atol=2e-7)


def test_nonmatching_data(solver):
    array = plane(24, 32, -0.37, 12)
    for trial in (None, array.astype("f8"), array[:, :, 0], array[::2], np.zeros((0, 0, 4), "f")):
        with pytest.raises(ValueError):
            solver.crop(trial, 3, 3, 8, 8)
    for value in (np.nan, np.inf, -1, 2):
        test = array.copy()
        test[0, 0, 3] = value
        with pytest.raises(ValueError):
            solver.crop(test, 3, 3, 8, 8)
    array[0, 0, :] = (1, 0, 0, 0)
    with pytest.raises(ValueError):
        solver.crop(array, 3, 3, 8, 8)


@pytest.mark.parametrize(
    "args",
    [
        (-1, 3, 5, 4),
        (0.25, 0.25, 5, 5, "sharp"),
        (2, 2, 32, 24),
        (2.1, 2, 29, 22, "lanczos"),
        (0, 0, True, False),
        (4, 4, 1 << 40, 0),
        (0, 0, 4097, 4096),
        (np.nan, 2, 2, 2),
        (1, 2, 3, 5, "unknown"),
        (2.0, 0.125, 8, 8, "sharp"),
        (2, 3, 0, 1),
    ],
)
def test_bounds_before_sampling(solver, args):
    with pytest.raises(ValueError):
        solver.crop(plane(24, 32, 0, 20), *args)
