"""Synthetic controls for training-time shutter key selection."""

import importlib

import pytest

np = pytest.importorskip("numpy")
sparse = importlib.import_module("experiments.shutter_exchange.sparse")


def _shot(times=(1.0, 1.5, 2.0), vertices=1, dtype=np.float64):
    times = np.array(times, dtype=np.float64)
    points = np.zeros((len(times), vertices, 3), dtype=dtype)
    points[:, :, 2] = -0.1
    poses = np.repeat(np.eye(4, dtype=dtype)[None], len(times), axis=0)
    lenses = np.full(len(times), 30, dtype=dtype)
    return times, points, poses, lenses


def test_frame_centres_miss_a_1_28_pixel_excursion_on_the_last_offscreen_vertex():
    grid = sorted([0.79, *range(1, 25), 6.21, 12.21, 19.21, 24.21])
    times, points, poses, lenses = _shot(grid, vertices=257)
    required = [i for i, t in enumerate(grid) if t in range(1, 25) or t in (0.79, 24.21)]
    spike = grid.index(12.21)
    lenses[:] = 60
    points[:, -1, 0] = 0.2
    points[spike, -1, 1] = 40e-6
    for array in (times, points, poses, lenses):
        array.setflags(write=False)

    # Every centre agrees exactly. The lone excursion is below the world guard.
    assert np.all(points[required] == points[0])
    assert 40e-6 / 0.1 * 60 * 1080 / 20.25 == pytest.approx(1.28)
    keys = sparse.select(times, points, poses, lenses, required, tolerance=1)
    assert keys == sorted([*required, spike])
    assert all(type(i) is int for i in keys)
    assert sparse.select(times, points, poses, lenses, required, tolerance=1.29) == required


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_farthest_split_uses_elapsed_time_and_preserves_preselected_keys(dtype):
    times, points, poses, lenses = _shot([1, 1.125, 1.25, 1.375, 1.5, 1.875, 2], dtype=dtype)
    points[:, 0, 0] = np.interp(times, [1, 1.25, 2], [0, 0.0002, 0])
    poses[:, 0, 3] = (times - 1) * 0.01
    lenses[:] = 20 + 20 * (times - 1)
    required = [0, 4, 6]
    assert sparse.select(times, points, poses, lenses, required) == [0, 2, 4, 6]
    assert required == [0, 4, 6]


def test_equal_peaks_choose_the_earliest_key():
    shot = _shot([1, 1.25, 1.75, 2])
    shot[1][1:3, 0, 0] = 30e-6
    # Both initially miss by 0.48 px. Keeping either cuts the other error to 0.32 px.
    assert sparse.select(*shot, [0, 3]) == [0, 1, 3]


def test_camera_translation_alone_can_require_a_key():
    times, points, poses, lenses = _shot()
    poses[1, 1, 3] = 25e-6  # 0.4 px of vertical motion with static geometry
    assert sparse.select(times, points, poses, lenses, [0, 2]) == [0, 1, 2]


def test_both_children_are_rescored_after_a_split():
    shot = _shot([1, 1.25, 1.5, 1.75, 2])
    shot[1][2, 0, 0] = 80e-6
    # At first the quarter points are exact. Splitting introduces 0.64 px at each.
    assert sparse.select(*shot, [0, 4]) == [0, 1, 2, 3, 4]


def test_pixel_distance_is_euclidean():
    shot = _shot()
    shot[1][1, 0, :2] = 18.75e-6  # 0.3 pixels on each axis
    assert sparse.select(*shot, [0, 2]) == [0, 1, 2]
    assert sparse.select(*shot, [0, 2], tolerance=0.425) == [0, 2]


@pytest.mark.parametrize(("microns", "keys"), [(49, [0, 2]), (51, [0, 1, 2])])
def test_camera_cancellation_cannot_hide_world_motion(microns, keys):
    times, points, poses, lenses = _shot()
    points[1, 0, :2] = np.array([0.6, 0.8]) * microns * 1e-6
    poses[1, :2, 3] = points[1, 0, :2]
    assert sparse.select(times, points, poses, lenses, [0, 2]) == keys


def test_affine_inverse_and_lens_interpolation_cancel_at_midpoint():
    times, points, poses, lenses = _shot()
    points[:, 0, 0] = 0.01
    poses[:, 0, 3] = [-0.004, 0, 0.004]
    s = np.sqrt(3) / 2
    poses[0, :2, :2] = [[0.5, -s], [s, 0.5]]
    poses[2, :2, :2] = [[0.5, s], [-s, 0.5]]
    # The interpolated 2x2 block is 0.5 I. Its inverse doubles x at a 30 mm lens,
    # matching the rigid source at 60 mm. A transpose or normalized pose fails.
    lenses[:] = [20, 60, 40]
    assert sparse.select(times, points, poses, lenses, [0, 2]) == [0, 2]
    lenses[1] += 0.1  # 0.5333... pixels
    assert sparse.select(times, points, poses, lenses, [0, 2]) == [0, 1, 2]


def test_float32_inputs_are_promoted_before_interpolation():
    times, points, poses, lenses = _shot(dtype=np.float32)
    poses[:, 0, 3] = points[:, 0, 0] = 1000
    points[2, 0, 0] = np.nextafter(np.float32(1000), np.float32(1001))
    # The midpoint rounds back to 1000 in float32, hiding a 0.488 px error.
    assert sparse.select(times, points, poses, lenses, [0, 2]) == [0, 1, 2]


def test_mixed_precision_reconstruction_meets_both_bounds_at_every_probe():
    times, points, poses, lenses = _shot(np.linspace(1, 3, 41), vertices=7, dtype=np.float32)
    x = np.linspace(-0.05, 0.05, 7)
    phase = 2 * times[:, None] + 40 * x
    points[:, :, 0] = x + 0.0002 * np.sin(phase)
    points[:, :, 1] = 0.3 * x + 0.00011 * np.cos(phase)
    points[:, :, 2] = -0.1 + 0.0006 * np.sin(phase)
    poses = poses.astype(np.float64)
    poses[:, 1, 3] = 0.001 * np.sin(times)
    lenses[:] += np.cos(times)
    required = [0, 20, 40]
    keys = sparse.select(times, points, poses, lenses, required)
    assert set(required) < set(keys) and len(keys) < len(times)

    # Reconstruct each scalar independently and solve the full homogeneous systems.
    def reconstruct(data):
        columns = data.reshape(len(times), -1).T
        values = [np.interp(times, times[keys], column[keys]) for column in columns]
        return np.column_stack(values).reshape(data.shape)

    def pixels(xyz, transforms, focal):
        world = np.dstack((xyz, np.ones(xyz.shape[:2])))
        camera = np.linalg.solve(transforms, world.swapaxes(1, 2)).swapaxes(1, 2)
        scale = focal[:, None, None] * np.array([1920 / 36, -1080 / 20.25])
        return np.array([960, 540]) + camera[:, :, :2] * scale / -camera[:, :, 2:3]

    geometry, cameras, focal = map(reconstruct, (points, poses, lenses))
    error = pixels(geometry, cameras, focal) - pixels(points, poses, lenses)
    assert np.linalg.norm(error, axis=2).max() < 0.35
    assert np.linalg.norm(geometry - points, axis=2).max() < 50e-6


def test_tolerance_is_strict_and_two_keys_are_sufficient_for_a_pair():
    shot = _shot()
    shot[1][1, 0, 0] = 0.25 / 16000
    assert sparse.select(*shot, [0, 2], tolerance=0.25) == [0, 1, 2]
    assert sparse.select(*_shot([1, 1.21]), [0, 1]) == [0, 1]


@pytest.mark.parametrize("slot", range(4))
@pytest.mark.parametrize("defect", ["nan", "inf", "masked", "integer", "missing"])
def test_reject_bad_arrays_even_when_every_time_is_required(slot, defect):
    batch = list(_shot())
    array = batch[slot]
    if defect == "masked":
        batch[slot] = np.ma.array(array, mask=False)
    elif defect == "integer":
        batch[slot] = array.astype(np.int64)
    elif defect == "missing":
        batch[slot] = array[:-1]
    else:
        array.flat[-1] = float(defect)
    with pytest.raises(ValueError):
        sparse.select(*batch, [0, 1, 2])


@pytest.mark.parametrize("grid", [[1], [1, 1, 2], [1, 1.75, 1.5], [0.78, 1, 2], [1, 2, 24.22]])
def test_reject_invalid_grid(grid):
    with pytest.raises(ValueError):
        sparse.select(*_shot(grid), [0, len(grid) - 1])


def test_require_float64_time_vector_and_nonempty_xyz_targets():
    times, points, poses, lenses = _shot()
    for invalid in (times.astype(np.float32), times[:, None], times.tolist()):
        with pytest.raises(ValueError):
            sparse.select(invalid, points, poses, lenses, [0, 2])
    for invalid in (points[:, :0], points[:, 0], points[:, :, :2], None):
        with pytest.raises(ValueError):
            sparse.select(times, invalid, poses, lenses, [0, 2])


@pytest.mark.parametrize(
    "required",
    [
        [],
        [0],
        [1, 2],
        [0, 1],
        [0, -1, 2],
        [0, 3, 2],
        [0, 1, 1, 2],
        [0, True, 2],
        [0, 1.0, 2],
        [0, np.int64(1), 2],
        (0, 2),
        np.array([0, 2]),
    ],
)
def test_reject_invalid_anchors(required):
    with pytest.raises(ValueError):
        sparse.select(*_shot(), required)


@pytest.mark.parametrize("tolerance", [True, 0, -0.1, np.inf, np.nan, "1", np.array(1.0)])
def test_reject_invalid_pixel_limits(tolerance):
    with pytest.raises(ValueError):
        sparse.select(*_shot(), [0, 2], tolerance=tolerance)


@pytest.mark.parametrize("i", [0, 1, 2])
@pytest.mark.parametrize("z", [0.1, 0, -0.0009, -0.001, np.nan])
def test_invalid_depth_at_any_source_time_is_fatal(i, z):
    shot = _shot(vertices=2)
    shot[1][i, -1, 2] = z
    with pytest.raises(ValueError):
        sparse.select(*shot, [0, 2])


@pytest.mark.parametrize("defect", ["reflection", "scale", "projective", "zero_lens"])
def test_reject_invalid_source_camera(defect):
    times, points, poses, lenses = _shot()
    if defect == "zero_lens":
        lenses[1] = 0
    elif defect == "projective":
        poses[1, 3, 0] = 0.01
    else:
        poses[1, 0, 0] = -1 if defect == "reflection" else 1.01
    with pytest.raises(ValueError):
        sparse.select(times, points, poses, lenses, [0, 2])


def test_reject_singular_interpolated_pose():
    times, points, poses, lenses = _shot()
    poses[0, :2, :2] *= -1
    with pytest.raises(ValueError):
        sparse.select(times, points, poses, lenses, [0, 2])


def test_reject_interpolated_near_plane_crossing_despite_valid_source():
    times, points, poses, lenses = _shot()
    poses[0, :3, :3] = [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]
    points[0, 0] = [-0.1, 0, 0.2]
    # All source depths are 0.1 m. The raw interpolated midpoint has zero depth.
    with pytest.raises(ValueError):
        sparse.select(times, points, poses, lenses, [0, 2])
