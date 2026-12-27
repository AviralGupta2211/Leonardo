"""Offline camera keys for Leonardo's two edits of Forge and Iris."""

import csv
import io
import math
from bisect import bisect_right

from .media import plan

HEADER = (
    "edit,frame,tick24,lens,x_cm,y_cm,z_cm,fx,fy,fz,rx,ry,rz,ux,uy,uz,"
    "focal_mm,width_mm,height_mm,cx_px,cy_px"
)
_LENS_FIELDS = ["focal_mm", "filmback_width_mm", "effective_height_mm", "shift_x", "shift_y"]
_TOL = 1e-5  # Allow roundoff in Blender's single-precision transforms.


def _matches(value, expected):
    # JSON booleans and floating-point frame numbers must not pass as integers.
    if type(value) is not type(expected):
        return False
    if isinstance(expected, dict):
        return value.keys() == expected.keys() and all(
            _matches(value[k], v) for k, v in expected.items()
        )
    if isinstance(expected, list):
        return len(value) == len(expected) and all(
            _matches(a, b) for a, b in zip(value, expected, strict=True)
        )
    return value == expected


def _array(value, size, where):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError(f"Expected {size} entries in {where}")
    return value


def _numbers(row, size, where):
    values = _array(row, size, where)
    try:
        if all(type(v) in (int, float) and math.isfinite(v) for v in values):
            return tuple(map(float, values))
    except OverflowError:
        pass
    raise ValueError(f"Expected finite numbers in {where}")


def _unit(axis, where):
    length = math.hypot(*axis)
    if abs(length - 1) > _TOL:
        raise ValueError(f"Scaled camera at {where}")
    return tuple(v / length for v in axis)


def _sample(matrix, lens, where):
    x, y, z, w = (_numbers(row, 4, where) for row in _array(matrix, 4, where))
    if w != (0, 0, 0, 1):
        raise ValueError(f"Non-affine camera at {where}")

    # Reflect world Y on all columns. Blender camera axes are +X right, +Y up, -Z forward.
    right, up, back, origin = zip(x, (-v for v in y), z, strict=True)
    position = tuple(100 * v for v in origin)
    forward = _unit(tuple(-v for v in back), where)
    right, up = _unit(right, where), _unit(up, where)
    fx, fy, fz = forward
    rx, ry, rz = right
    # In the studio basis forward cross right must recover the recorded up vector.
    cross = (fy * rz - fz * ry, fz * rx - fx * rz, fx * ry - fy * rx)
    if abs(fx * rx + fy * ry + fz * rz) > _TOL or math.dist(cross, up) > _TOL:
        raise ValueError(f"Skewed or reflected camera at {where}")

    focal, width, height, shift_x, shift_y = _numbers(lens, len(_LENS_FIELDS), where)
    if min(focal, width, height) <= 0 or not math.isclose(height, width * (9 / 16)):
        raise ValueError(f"Invalid focal length or filmback at {where}")
    # Horizontal fit uses the image width for both shifts. Pixel Y increases downwards.
    cx, cy = 960 - 1920 * shift_x, 540 + 1920 * shift_y
    if not all(map(math.isfinite, (*position, cx, cy))):
        raise ValueError(f"Camera conversion overflow at {where}")
    return (*position, *forward, *right, *up, focal, width, height, cx, cy)


def render(film: str, reference: dict) -> bytes:
    """Build both camera tracks from a decoded Stage/Reference.json or raise ValueError."""
    spec = plan(film)
    decisions = {"Original": spec["cuts"], "Revision": spec["revised"]}
    native = "Revision" if film == "Forge" else "Original"
    cameras = {f"Lens{i:02}": shot["name"] for i, shot in enumerate(spec["shots"], 1)}
    expected = {
        "film": film,
        "fps": spec["fps"],
        "raster": spec["size"],
        "first_frame": 1,
        "meters_per_unit": 1,
        "native_edit": native,
        "cuts": decisions[native],
        "decisions": decisions,
        "cameras": cameras,
        "lens_fields": _LENS_FIELDS,
    }
    for field, value in expected.items():
        if not isinstance(reference, dict) or not _matches(reference.get(field), value):
            raise ValueError(f"Unexpected stage {field}")

    # Validate even inactive cameras. A revised cut can expose a different sample.
    matrices = _array(reference.get("world_from_camera"), spec["frames"], "world_from_camera")
    lenses = _array(reference.get("lenses"), spec["frames"], "lenses")
    tracks = []
    for frame, (poses, optics) in enumerate(zip(matrices, lenses, strict=True), 1):
        _array(poses, len(cameras), f"world_from_camera frame {frame}")
        _array(optics, len(cameras), f"lenses frame {frame}")
        tracks.append(
            [
                _sample(poses[i], optics[i], f"frame {frame} {name}")
                for i, name in enumerate(cameras)
            ]
        )

    stream = io.StringIO()
    stream.write(HEADER + "\n")
    writer = csv.writer(stream, lineterminator="\n")
    for edit, cuts in decisions.items():
        for frame, samples in enumerate(tracks, 1):
            index = bisect_right(cuts, frame)
            writer.writerow((edit, frame, frame - 1, f"Lens{index:02}", *samples[index - 1]))
    return stream.getvalue().encode("utf-8")
