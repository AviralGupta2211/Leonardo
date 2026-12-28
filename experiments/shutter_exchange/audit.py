"""Independent geometry and pinhole-camera checks for the 24 fps shutter rehearsal."""

import math

import numpy as np

_WIDTH, _HEIGHT = 1920, 1080
_PIXELS_PER_MM = _WIDTH / 36.0  # Identical to _HEIGHT / 20.25 for the square pixels.
_NEAR, _FAR = 0.001, 40.0


def _check_times(times):
    if (
        type(times) is not np.ndarray
        or times.dtype != np.float64
        or times.ndim != 1
        or len(times) < 2
        or not np.isfinite(times).all()
        or times[0] < 0.79
        or times[-1] > 24.21
        or not (times[1:] > times[:-1]).all()
    ):
        raise ValueError("expected increasing float64 frame times in [0.79, 24.21]")


def _batch(batch, count):
    if not isinstance(batch, tuple) or len(batch) != 3:
        raise ValueError("expected a (points, poses, lenses) tuple")
    for array in batch:
        if type(array) is not np.ndarray or array.dtype not in (np.float32, np.float64):
            raise ValueError("expected plain float32 or float64 arrays")
    points, poses, lenses = batch
    if (
        points.ndim != 3
        or points.shape[0] != count
        or points.shape[1] == 0
        or points.shape[2] != 3
        or poses.shape != (count, 4, 4)
        or lenses.shape != (count,)
    ):
        raise ValueError("expected (T,N,3), (T,4,4), (T,) with at least one vertex")
    if not np.isfinite(lenses).all() or (lenses <= 0).any():
        raise ValueError("expected finite positive focal lengths in mm")
    if not np.isfinite(poses).all() or not (poses[:, 3] == (0, 0, 0, 1)).all():
        raise ValueError("expected finite affine camera poses")

    poses = poses.astype(np.float64, copy=False)
    basis = poses[:, :3, :3]
    # A linear blend of two rotations preserves the relative rotation axis and
    # contracts its perpendicular plane equally in both directions. Allow float32
    # rounding but reject a change of units baked into the camera basis.
    largest, middle, smallest = np.linalg.svd(basis, compute_uv=False).T
    tol = 8 * np.finfo(np.float32).eps
    if (
        (np.linalg.det(basis) <= 0).any()
        or (np.abs(largest - 1) > tol).any()
        or (middle - smallest > tol).any()
    ):
        raise ValueError("expected a right-handed camera rotation or interpolated rotation")
    return points, poses, lenses.astype(np.float64, copy=False)


def _project(points, pose, lens):
    if not np.isfinite(points).all():
        raise ValueError("nonfinite world vertex")
    # Column-vector camera-to-world transforms. A transpose alone cannot undo
    # the contraction between authored rotations. Subtract in float64.
    relative = points - pose[:3, 3]
    camera = np.linalg.inv(pose[:3, :3]) @ relative.T
    x, y, z = camera
    depth = -z
    if not np.isfinite(camera).all() or (depth < _NEAR).any() or (depth > _FAR).any():
        raise ValueError("all camera depths must be in [0.001, 40] metres")

    # Retain centred coordinates so adding the principal point cannot erase
    # a small displacement. Image rows increase downwards.
    scale = lens * _PIXELS_PER_MM / depth
    x *= scale
    y *= -scale
    inside = (x >= -_WIDTH / 2) & (x < _WIDTH / 2) & (y >= -_HEIGHT / 2) & (y < _HEIGHT / 2)
    return x, y, inside


def measure(times, reference, actual):
    """Compare corresponding world vertices and camera samples without a pass threshold.

    Times are frame numbers. Each tuple contains world points in metres, camera-to-world
    matrices and focal lengths in mm. Both depths must lie in [0.001, 40] m. Visibility
    uses the reference [0, 1920) by [0, 1080) image, without occlusion. Pixel distances
    are Euclidean, including offscreen observations. Peak ties select the earliest
    time and then the lowest vertex index. Invalid inputs or results raise ValueError.
    """
    _check_times(times)
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise", under="ignore"):
            result = _measure(times, reference, actual)
    except (FloatingPointError, np.linalg.LinAlgError) as exc:
        raise ValueError("invalid camera transform or nonfinite measurement") from exc
    if any(isinstance(v, float) and not math.isfinite(v) for v in result.values()):
        raise ValueError("nonfinite measurement")
    return result


def _measure(times, reference, actual):
    src, cameras, lenses = _batch(reference, len(times))
    dst, received, focal = _batch(actual, len(times))
    if src.shape != dst.shape:
        raise ValueError("vertex counts differ")

    vertices = len(times) * src.shape[1]
    in_view = left_view = entered_view = 0
    visible_px = rms_px = 0.0
    peak = world_peak = -1.0
    # Only a single time slice of each mesh is widened or projected at once.
    for i, time in enumerate(times):
        x, y, inside = _project(src[i], cameras[i], lenses[i])
        u, v, returned = _project(dst[i], received[i], focal[i])
        errors = np.hypot(u - x, v - y)
        index = int(errors.argmax())
        frame_peak = float(errors[index])
        if frame_peak > peak:
            peak = frame_peak
            worst = [float(time), index]
        if frame_peak:
            # Scale before squaring. Even finite offscreen errors can overflow x*x.
            normalised = errors / frame_peak
            weight = np.sum(normalised * normalised) / vertices
            rms_px = math.hypot(rms_px, frame_peak * math.sqrt(weight))

        in_view += np.count_nonzero(inside)
        left_view += np.count_nonzero(inside & ~returned)
        entered_view += np.count_nonzero(~inside & returned)
        visible_px = max(visible_px, float(errors.max(where=inside, initial=0.0)))

        delta = np.subtract(dst[i], src[i], dtype=np.float64)
        distances = np.hypot.reduce(delta, axis=1)
        index = int(distances.argmax())
        if distances[index] > world_peak:
            world_peak = distances[index]
            worst_world = [float(time), index]

    difference = received - cameras
    return {
        "samples": len(times),
        "vertices": vertices,
        "in_view": in_view,
        "left_view": left_view,
        "entered_view": entered_view,
        "world_um": float(world_peak * 1e6),
        "worst_world": worst_world,
        "pixel": peak,
        "rms_px": rms_px,
        "visible_px": visible_px if in_view else None,
        "worst": worst,
        "lens_mm": float(np.abs(focal - lenses).max()),
        "camera_m": float(np.hypot.reduce(difference[:, :3, 3], axis=1).max()),
        "basis": float(np.abs(difference[:, :3, :3]).max()),
    }
