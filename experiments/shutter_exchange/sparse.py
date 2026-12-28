"""Select shared geometry and camera keys on a shutter training grid."""

from itertools import pairwise
from math import isfinite
from numbers import Real

import numpy as np

WORLD_TOLERANCE_M = 50e-6
_PIXELS_PER_MM = 1920.0 / 36.0  # Also 1080 / 20.25 on the centred, square-pixel gate.


def _validate(times, points, poses, lenses, required, tolerance):
    if type(times) is not np.ndarray or times.dtype != np.float64 or times.ndim != 1:
        raise ValueError("times must be a plain float64 vector")
    count = len(times)
    if (
        count < 2
        or not np.isfinite(times).all()
        or times[0] < 0.79
        or times[-1] > 24.21
        or not (times[1:] > times[:-1]).all()
    ):
        raise ValueError("expected at least two increasing frame times in [0.79, 24.21]")
    if (
        type(required) is not list
        or len(required) < 2
        or any(type(i) is not int for i in required)
        or required[0] != 0
        or required[-1] != count - 1
        or any(i >= j for i, j in pairwise(required))
    ):
        raise ValueError("required must be increasing Python int indices including both endpoints")
    if (
        isinstance(tolerance, bool)
        or not isinstance(tolerance, Real)
        or not isfinite(tolerance)
        or tolerance <= 0
    ):
        raise ValueError("tolerance must be a positive finite pixel distance")

    for array in (points, poses, lenses):
        if type(array) is not np.ndarray or array.dtype not in (np.float32, np.float64):
            raise ValueError("expected plain float32 or float64 arrays")
    if points.ndim != 3 or points.shape[0] != count or not points.shape[1] or points.shape[2] != 3:
        raise ValueError("points must have shape (T, N, 3) with at least one vertex")
    if poses.shape != (count, 4, 4) or not np.isfinite(poses).all():
        raise ValueError("poses must have shape (T, 4, 4) and be finite")
    if lenses.shape != (count,) or not np.isfinite(lenses).all() or not (lenses > 0).all():
        raise ValueError("lenses must be a vector of T positive finite focal lengths")

    rotations = poses[:, :3, :3].astype(np.float64, copy=False)
    if (
        not (poses[:, 3] == (0, 0, 0, 1)).all()
        or not np.allclose(rotations.transpose(0, 2, 1) @ rotations, np.eye(3), rtol=0, atol=1e-6)
        or not (np.linalg.det(rotations) > 0).all()
    ):
        raise ValueError("source poses must be proper rigid camera-to-world transforms")


def _project(vertices, pose, lens):
    # Matrix keys interpolate entry by entry. A transpose alone would assume rigidity.
    camera = (vertices - pose[:3, 3]) @ np.linalg.inv(pose[:3, :3]).T
    depth = -camera[:, 2]
    if not np.isfinite(camera).all() or (depth <= 0.001).any():
        raise ValueError("non-finite vertex or depth at or behind the near plane")
    # The principal point and vertical sign cancel in Euclidean screen distances.
    screen = camera[:, :2] * ((_PIXELS_PER_MM * lens) / depth)[:, None]
    if not np.isfinite(screen).all():
        raise ValueError("non-finite projection")
    return screen


def _peak(delta):
    return np.linalg.norm(delta, axis=1).max()


def _farthest(times, points, poses, lenses, left, right, tolerance):
    start = points[left].astype(np.float64, copy=False)
    end = points[right].astype(np.float64, copy=False)
    worst, split = 0.0, None
    for i in range(left + 1, right):
        u = (times[i] - times[left]) / (times[right] - times[left])
        exact = points[i].astype(np.float64, copy=False)
        predicted = (1 - u) * start + u * end
        pose = (1 - u) * poses[left] + u * poses[right]
        lens = (1 - u) * lenses[left] + u * lenses[right]
        source = _project(exact, poses[i], lenses[i])
        estimate = _project(predicted, pose, lens)
        score = max(
            _peak(estimate - source) / tolerance,
            _peak(predicted - exact) / WORLD_TOLERANCE_M,
        )
        if score > worst:
            worst, split = score, i
    return split if worst >= 1.0 else None


def select(
    times: np.ndarray,
    points: np.ndarray,
    poses: np.ndarray,
    lenses: np.ndarray,
    required: list[int],
    tolerance: float = 0.35,
) -> list[int]:
    """Keep required indices and split at the largest normalized error, earliest on ties.

    Supply both endpoints and all desired frame centres in required. At each training
    time every vertex (including off-screen ones) must stay below the pixel tolerance
    and below 50 micrometres in world space. No claim is made between probes.
    Scratch space is O(T + N), streaming one time at a time even for float32 geometry.
    """
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            _validate(times, points, poses, lenses, required, tolerance)
            poses = poses.astype(np.float64, copy=False)
            lenses = lenses.astype(np.float64, copy=False)
            tolerance = float(tolerance)

            # Anchors never appear inside an interval. Check them even for a dense schedule.
            for i in required:
                _project(points[i].astype(np.float64, copy=False), poses[i], lenses[i])

            keys = required.copy()
            intervals = list(pairwise(required))
            while intervals:
                left, right = intervals.pop()
                if right == left + 1:
                    continue
                split = _farthest(times, points, poses, lenses, left, right, tolerance)
                if split is not None:
                    keys.append(split)
                    intervals.extend(((left, split), (split, right)))
            return sorted(keys)
    except (FloatingPointError, np.linalg.LinAlgError) as error:
        raise ValueError("singular pose or non-finite projection arithmetic") from error
