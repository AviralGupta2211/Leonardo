"""Public ribbon control. Exercise projection and interpolation without a DCC or USD."""

import importlib

import pytest

np = pytest.importorskip("numpy")
kinetic = importlib.import_module("experiments.shutter_exchange.kinetic")

_CENTRES = np.arange(1.0, 25.0)


def _keys():
    # Eight intervals while the shutter is open and eight in each gap.
    shutter = _CENTRES[:, None] + np.linspace(-0.21, 0.21, 9)
    gaps = _CENTRES[:-1, None] + np.linspace(0.21, 0.79, 9)[1:-1]
    return np.sort(np.concatenate((shutter.ravel(), gaps.ravel())))


def _project(points, poses, lenses):
    # Entrywise interpolation can break orthogonality. Use the affine inverse.
    relative = points - poses[:, None, :3, 3]
    local = relative @ np.linalg.inv(poses[:, :3, :3]).transpose(0, 2, 1)
    depth = -local[:, :, 2]
    assert np.all((depth > 0.001) & (depth < 40.0))
    scale = np.array([1920 / 36, 1080 / 20.25]) * lenses[:, None, None]
    return local[:, :, :2] * scale / depth[:, :, None]  # centred pixels, +Y up


def _replay(keys, times):
    # Hold the first and last samples outside the authored range.
    hi = np.searchsorted(keys, times).clip(1, len(keys) - 1)
    lo = hi - 1
    weight = ((times - keys[lo]) / (keys[hi] - keys[lo])).clip(0, 1)

    def linear(values):
        w = weight.reshape((-1,) + (1,) * (values.ndim - 1))
        return values[lo] + w * (values[hi] - values[lo])

    return _project(*(linear(values) for values in kinetic.sample(keys)))


def test_channels_are_rigid_where_required_and_independent_of_batch():
    times = np.array([0.79, 1.0, 8.125, 12.49, 23.9, 24.21])
    times.flags.writeable = False
    points, poses, lenses = batch = kinetic.sample(times)
    assert points.shape == (6, 729, 3)
    assert poses.shape == (6, 4, 4)
    assert lenses.shape == (6,)
    for values, subset in zip(batch, kinetic.sample(times[::2]), strict=True):
        assert type(values) is np.ndarray and values.dtype == np.float64
        assert np.isfinite(values).all()
        np.testing.assert_allclose(values[::2], subset, rtol=0, atol=1e-13)

    assert np.ptp(np.linalg.norm(points[:, 0] - points[:, -1], axis=1)) > 0.001
    assert np.all(poses[:, 3, :] == [0, 0, 0, 1])
    rotations = poses[:, :3, :3]
    assert np.allclose(rotations.transpose(0, 2, 1) @ rotations, np.eye(3), rtol=0, atol=1e-12)
    np.testing.assert_allclose(np.linalg.det(rotations), 1.0, rtol=0, atol=1e-12)
    assert np.ptp(rotations, axis=0).max() > 0.1
    assert np.ptp(poses[:, :3, 3], axis=0).max() > 0.05
    assert lenses.min() > 0 and np.ptp(lenses) > 1


@pytest.mark.parametrize("times", [[1.0, 2.0], _CENTRES.astype(np.float32), np.ma.array(_CENTRES)])
def test_only_plain_float64_arrays(times):
    with pytest.raises(TypeError):
        kinetic.sample(times)


@pytest.mark.parametrize(
    "times",
    [
        [],
        [1.0],
        [[1.0, 2.0]],
        [0.78, 1.0],
        [1.0, 24.22],
        [2.0, 1.0],
        [1.0, 1.0],
        [1.0, np.nan],
        [1.0, np.inf],
    ],
)
def test_only_ordered_finite_in_shot_vectors(times):
    with pytest.raises(ValueError):
        kinetic.sample(np.array(times, dtype=np.float64))


def test_ribbon_is_an_unbroken_front_facing_sheet_inside_the_gate():
    faces = kinetic.faces()
    assert type(faces) is np.ndarray and faces.dtype == np.int32
    assert faces.shape == (1280, 3)
    np.testing.assert_array_equal(np.unique(faces), np.arange(729))
    # Every triangle stays in a single grid cell. Two neighbours sharing
    # an edge must traverse it in opposite directions.
    assert np.all(np.ptp(faces // 9, axis=1) == 1)
    assert np.all(np.ptp(faces % 9, axis=1) == 1)
    edges = np.column_stack((faces.ravel(), np.roll(faces, -1, axis=1).ravel()))
    assert len(np.unique(edges, axis=0)) == len(edges)
    _, uses = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    assert np.count_nonzero(uses == 1) == 2 * (80 + 8)

    points, poses, lenses = kinetic.sample(_keys())
    # The triangulated ribbon is a graph over XZ, so it cannot cross itself.
    grid = points.reshape(len(points), 81, 9, 3)
    assert np.all(grid[..., 0] == grid[:, :, :1, 0])
    assert np.all(np.diff(grid[:, :, 0, 0], axis=1) > 0)
    assert np.all(np.diff(grid[..., 2], axis=2) > 0)

    xy = _project(points, poses, lenses)
    assert np.all(np.abs(xy) < [960 - 50, 540 - 50])
    assert 900 < np.ptp(xy, axis=1).max() < 1550
    a, b, c = (xy[:, index] for index in faces.T)
    ab, ac = b - a, c - a
    assert np.all(ab[..., 0] * ac[..., 1] - ab[..., 1] * ac[..., 0] > 0)


def test_centres_hide_gust_but_subframes_recover_it():
    expected = _project(*kinetic.sample(_CENTRES))
    np.testing.assert_allclose(_replay(_CENTRES, _CENTRES), expected, rtol=0, atol=1e-9)

    keys = _keys()
    held = (keys[1:] + keys[:-1]) / 2
    assert not np.intersect1d(held, keys).size
    truth = _project(*kinetic.sample(held))
    coarse = np.linalg.norm(_replay(_CENTRES, held) - truth, axis=2)
    dense = np.linalg.norm(_replay(keys, held) - truth, axis=2)
    assert coarse.max() > 1.0
    assert coarse[np.abs(held - np.rint(held)) < 0.21].max() > 1.0
    assert coarse[held > 20].max() < 1.0
    assert dense.max() < 0.3
