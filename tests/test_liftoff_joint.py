"""Replay a synthetic loading motion with the four authored leg dimensions."""

import importlib
import math

import pytest

np = pytest.importorskip("numpy")
joint = importlib.import_module("experiments.liftoff.joint")

REST = np.array([0.0, 0.0, 11.0])
MIRROR = np.diag([-1, 1, 1])
# Frozen thorax-local pivots in mm. The sloped perch gives L and R different
# pad heights, even though the hip, knee and ankle are exact mirror pairs.
LEGS = {
    "Mid.R": (
        (2.68, 0.77, -3.77),
        (7.25, 5.65, -2.25),
        (7.33, 4.36, -7.39),
        (6.2, 6, -10.73992),
    ),
    "Mid.L": (
        (-2.68, 0.77, -3.77),
        (-7.25, 5.65, -2.25),
        (-7.33, 4.36, -7.39),
        (-6.2, 6, -10.85152),
    ),
    "Hind.R": (
        (2.53, -3.1, -3.47),
        (7.2, -6.52, -1.7),
        (8.84, -10.08, -7.13),
        (7.6, -9.2, -10.679632),
    ),
    "Hind.L": (
        (-2.53, -3.1, -3.47),
        (-7.2, -6.52, -1.7),
        (-8.84, -10.08, -7.13),
        (-7.6, -9.2, -10.816432),
    ),
}


def _pitch(degrees):
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _forward(joints, position, rotation, turns):
    """Compose parent transforms and untranslated rest offsets like the rig."""
    points = [position + rotation @ joints[0]]
    for turn, offset in zip(turns, np.diff(joints, axis=0), strict=True):
        rotation = rotation @ turn
        points.append(points[-1] + rotation @ offset)
    return np.array(points), rotation


def _check_pose(joints, position, rotation):
    turns = joint.pinned(joints, position, rotation)
    assert isinstance(turns, tuple) and len(turns) == 3
    for matrix in turns:
        assert isinstance(matrix, np.ndarray) and matrix.shape == (3, 3)
        assert matrix.dtype == np.float64
        assert np.max(np.abs(matrix.T @ matrix - np.eye(3))) < 1e-12
        assert abs(np.linalg.det(matrix) - 1) < 1e-12

    points, tarsus = _forward(joints, position, rotation, turns)
    lengths = np.linalg.norm(np.diff(joints, axis=0), axis=1)
    posed = np.linalg.norm(np.diff(points, axis=0), axis=1)
    assert np.max(np.abs(posed - lengths)) < 1e-12
    assert np.max(np.abs(points[2:] - (REST + joints[2:]))) < 1e-12
    # Pin every direction, including claw offsets away from the pad axis.
    assert np.max(np.abs(tarsus - np.eye(3))) < 1e-12
    return points, np.stack(turns)


@pytest.mark.parametrize("name", LEGS)
def test_rest_and_subframe_loading(name):
    turns = joint.pinned(LEGS[name], REST.tolist(), np.eye(3).tolist())
    for turn in turns:
        np.testing.assert_array_equal(turn, np.eye(3))

    # Two eight-frame cosine eases, sampled every eighth of a frame.
    joints = np.array(LEGS[name])
    knees, samples = [], []
    for t in np.linspace(-1, 1, 129):
        load = 0.5 + 0.5 * math.cos(math.pi * t)
        push = 0.5 - 0.5 * math.cos(math.pi * max(0, t))
        position = REST + [0, 0.5 * push, 2.1 * push - 0.8 * load]
        points, turns = _check_pose(joints, position, _pitch(4 * push))
        knees.append(points[1])
        samples.append(turns)

    # A flip, a twist jump or a kink can survive endpoint checks alone.
    assert np.linalg.norm(np.diff(knees, axis=0), axis=1).max() < 0.04
    steps = np.diff(samples, axis=0)
    assert np.linalg.norm(steps, axis=(2, 3)).max() < 0.025
    assert np.linalg.norm(np.diff(steps, axis=0), axis=(2, 3)).max() < 0.002


def _bend(points):
    hip, knee, ankle, _ = points
    axis = (ankle - hip) / np.linalg.norm(ankle - hip)
    pole = knee - hip - axis * (axis @ (knee - hip))
    return axis, pole / np.linalg.norm(pole)


@pytest.mark.parametrize("kind", ["Mid", "Hind"])
def test_mirrored_sides_and_transported_knee(kind):
    position = REST + [0.23, 0.5, 2.1]
    angle = math.radians(2)
    c, s = math.cos(angle), math.sin(angle)
    yaw = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    rotation = yaw @ _pitch(4)
    right, left = (np.array(LEGS[kind + suffix]) for suffix in (".R", ".L"))
    points, turns = _check_pose(right, position, rotation)
    _, mirrored = _check_pose(left, MIRROR @ position, MIRROR @ rotation @ MIRROR)
    np.testing.assert_allclose(mirrored, MIRROR @ turns @ MIRROR, atol=1e-12, rtol=0)

    # Independently rotate the rest pole via Rodrigues' formula.
    before, pole = _bend(right)
    after, actual = _bend(points)
    cross = np.cross(before, after)
    first = np.cross(cross, pole)
    expected = pole + first + np.cross(cross, first) / (1 + before @ after)
    np.testing.assert_allclose(actual, expected, atol=1e-12, rtol=0)


def test_float32_input_keeps_rotations_rigid():
    joints = np.array(LEGS["Mid.R"], dtype=np.float32)
    position = np.array([0, 0.5, 13.1], dtype=np.float32)
    rotation = _pitch(4).astype(np.float32)
    turns = joint.pinned(joints, position, rotation)
    for turn in turns:
        assert turn.dtype == np.float64
        np.testing.assert_allclose(turn.T @ turn, np.eye(3), atol=1e-12, rtol=0)
    points, tarsus = _forward(joints.astype(float), position, rotation, turns)
    np.testing.assert_allclose(points[2:], REST + joints[2:], atol=1e-6, rtol=0)
    np.testing.assert_allclose(tarsus, np.eye(3), atol=1e-7, rtol=0)


def test_nearly_straight_rest_links_keep_rigid_frames():
    joints = np.array([(0, 0, 0), (1, 2, 3), (2 + 1e-9, 4, 6), (2, 3, 6)])
    _check_pose(joints, REST + [0, 1, 0], np.eye(3))


def test_opposite_axis_ambiguity_and_nearby_valid_pose():
    joints = np.array(LEGS["Mid.R"])
    opposite = REST + 2 * (joints[2] - joints[0])
    with pytest.raises(ValueError, match="opposite"):
        joint.pinned(joints, opposite, np.eye(3))
    _check_pose(joints, opposite + [1e-8, 0, 0], np.eye(3))


def test_hind_reach_at_positive_pitch_and_forward_shift():
    for side in (".L", ".R"):
        joints = np.array(LEGS["Hind" + side])
        _check_pose(joints, REST + [0, 0.5, 4.48], _pitch(4))
        with pytest.raises(ValueError, match="unreachable"):
            joint.pinned(joints, REST + [0, 0.5, 4.49], _pitch(4))


# A 3-4-5 rest triangle with an exact reachable interval of [1, 7] mm.
TRIANGLE = np.array([(0, 0, 0), (3, 0, 0), (3, 4, 0), (3, 4, -1)])


@pytest.mark.parametrize(("distance", "knee_x"), [(1, -3), (7, 3)])
def test_tangent_spheres(distance, knee_x):
    position = REST + [3 - distance, 4, 0]
    points, _ = _check_pose(TRIANGLE, position, np.eye(3))
    np.testing.assert_allclose(points[1] - position, [knee_x, 0, 0], atol=1e-12)


@pytest.mark.parametrize("distance", [1 - 1e-10, 7 + 1e-10])
def test_no_clamping_at_either_reach_limit(distance):
    with pytest.raises(ValueError, match="unreachable"):
        joint.pinned(TRIANGLE, REST + [3 - distance, 4, 0], np.eye(3))


@pytest.mark.parametrize(
    "joints, position, rotation",
    [
        (TRIANGLE[:3], REST, np.eye(3)),
        (TRIANGLE, REST[:, None], np.eye(3)),
        (TRIANGLE, REST, np.eye(4)),
        (TRIANGLE * np.nan, REST, np.eye(3)),
        (TRIANGLE, [0, 0, np.inf], np.eye(3)),
        (TRIANGLE, REST, np.full((3, 3), np.nan)),
        (TRIANGLE, REST, MIRROR),
        (TRIANGLE, REST, np.diag([2, 0.5, 1])),
        (TRIANGLE[[0, 0, 2, 3]], REST, np.eye(3)),
        (TRIANGLE[[0, 1, 1, 3]], REST, np.eye(3)),
        (TRIANGLE[[0, 1, 2, 2]], REST, np.eye(3)),
        (np.arange(12).reshape(4, 3), REST, np.eye(3)),
        (TRIANGLE, REST + [6, 8, 0], np.eye(3)),
        ([(0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, -1)], REST + [1, 1, 0], np.eye(3)),
    ],
)
def test_invalid_or_ambiguous_input(joints, position, rotation):
    with pytest.raises(ValueError):
        joint.pinned(joints, position, rotation)
