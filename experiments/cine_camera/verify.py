"""Compare decoded, frame-sampled camera tracks with a verified studio camera CSV."""

import math
import struct
from itertools import pairwise

# Independent zero-based boundaries, including the exclusive end, from studio_exchange.media.
_CUTS = {
    "Forge": {"Original": (0, 36, 72, 96), "Revision": (0, 39, 72, 96)},
    "Iris": {"Original": (0, 60, 132, 204, 276, 360), "Revision": (0, 64, 132, 204, 276, 360)},
}
_HEADER = (
    "edit,frame,tick24,lens,x_cm,y_cm,z_cm,fx,fy,fz,rx,ry,rz,ux,uy,uz,"
    "focal_mm,width_mm,height_mm,cx_px,cy_px"
)
# (output pixel X, output pixel Y, forward depth in cm). Vary depth to expose parallax.
_TARGETS = (
    (960, 540, 100),
    (32, 24, 128),
    (1880, 32, 200),
    (1872, 1040, 360),
    (48, 1032, 240),
    (391, 443, 480),
    (1200, 179, 160),
    (752, 831, 600),
    (1550, 735, 1000),
)


def _single(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _fields(value, names, where):
    if type(value) is not dict or value.keys() != names:
        raise ValueError(f"Missing or unsupported channels in {where}")


def _array(value, size, where):
    if type(value) is not list or len(value) != size:
        raise ValueError(f"Wrong array or count at {where}")


def _integer(value, expected, where):
    if type(value) is not int or value != expected:
        raise ValueError(f"Wrong {where}")


def _floats(values, where):
    if not all(type(x) is float and math.isfinite(x) for x in values):
        raise ValueError(f"Expected finite float channels at {where}")


def _reference(csv_bytes, film, edit):
    # camera_keys.render emits unquoted ASCII fields and both edits in a fixed order.
    if type(csv_bytes) is not bytes:
        raise ValueError("Expected camera CSV bytes")
    lines = csv_bytes.decode("ascii").splitlines()
    frames = _CUTS[film][edit][-1]
    if len(lines) != 1 + 2 * frames or lines[0] != _HEADER:
        raise ValueError("Wrong camera header or frame count")
    rows = iter(lines[1:])
    samples = []
    for name, bounds in _CUTS[film].items():
        for number, (start, stop) in enumerate(pairwise(bounds), 1):
            for tick in range(start, stop):
                row = next(rows).split(",")
                labels = [name, str(tick + 1), str(tick), f"Lens{number:02}"]
                if len(row) != 21 or row[:4] != labels:
                    raise ValueError(f"Wrong CSV address at {name} tick {tick}")
                try:
                    values = tuple(map(float, row[4:]))
                except ValueError:
                    raise ValueError(f"Invalid CSV number at {name} tick {tick}") from None
                if not all(map(math.isfinite, values)):
                    raise ValueError(f"Nonfinite CSV data at {name} tick {tick}")
                if name == edit:
                    axes = values[3:6], values[6:9], values[9:12]
                    samples.append((values[:3], axes, *values[12:]))
    return samples


def _basis(roll, pitch, yaw):
    """World columns of Rz(yaw) Ry(-pitch) Rx(-roll) on forward, right, up."""
    angles = tuple(map(math.radians, (roll, pitch, yaw)))
    cr, cp, cy = map(math.cos, angles)
    sr, sp, sy = map(math.sin, angles)
    return (
        (cp * cy, cp * sy, sp),
        (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp),
        (-cr * sp * cy - sr * sy, sr * cy - cr * sp * sy, cr * cp),
    )


def _angle(a, b):
    # The Frobenius distance of rotation matrices is 2 sqrt(2) sin(theta/2).
    chord = math.hypot(*(math.dist(x, y) for x, y in zip(a, b, strict=True)))
    return math.degrees(2 * math.asin(min(1.0, chord / math.sqrt(8))))


def _difference(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def _local(vector, basis):
    return tuple(sum(v * x for v, x in zip(axis, vector, strict=True)) for axis in basis)


def _project(delta, basis, focal, filmback, crop):
    depth, right, up = _local(delta, basis)
    if depth <= 0:
        raise ValueError("Landmark behind camera")
    return (
        1344 + 2688 * focal * right / (filmback[0] * depth) - crop[0],
        756 - 1512 * focal * up / (filmback[1] * depth) - crop[1],
    )


def _projection_error(source, position, basis, focal, filmback, crop):
    origin, axes, mm, width, height, cx, cy = source
    worst = 0.0
    for x, y, depth in _TARGETS:
        # Back-project known image points using only the source camera and physical gate.
        right = (x - cx) * depth * width / (1920 * mm)
        up = (cy - y) * depth * height / (1080 * mm)
        world = tuple(
            c + depth * f + right * r + up * u for c, f, r, u in zip(origin, *axes, strict=True)
        )
        pixel = _project(_difference(world, position), basis, focal, filmback, crop)
        error = math.dist(pixel, (x, y))
        if not math.isfinite(error):
            raise ValueError("Nonfinite landmark projection")
        worst = max(worst, error)
    return worst


def _static_error(actual, expected, where):
    # Static fields can be retained in double precision or read back as single precision.
    for a, b in zip(actual, expected, strict=True):
        if not math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12) and a != _single(b):
            raise ValueError(f"Wrong {where}")
    return math.dist(actual, expected)


def _measure(source, row, filmback, crop, previous, report, tick):
    where = f"tick {tick}"
    _array(row, 8, where)
    _integer(row[0], tick, f"key time at {where}")
    _floats(row[1:], where)
    if any(_single(x) != x for x in row[1:]):
        raise ValueError(f"Expected float32 channels at {where}")
    position, angles, focal = row[1:4], row[4:7], row[7]
    origin, axes, mm, width, height, cx, cy = source
    if min(mm, width, height) <= 0 or not math.isclose(height, width * 9 / 16):
        raise ValueError(f"Invalid source optics at {where}")
    if position != list(map(_single, origin)):
        raise ValueError(f"Wrong position in centimetres at {where}")
    if focal <= 0 or focal != _single(mm):
        raise ValueError(f"Wrong focal length at {where}")
    gate = _static_error(filmback, (width * 1.4, height * 1.4), f"filmback at {where}")
    shift = _static_error(crop, (1344 - cx, 756 - cy), f"crop at {where}")

    # Alternate Euler triples may reproduce a centre while flipping the
    # interpolated camera between two neighbouring keys.
    if abs(angles[1]) > 89.9 or (previous is None and max(map(abs, angles)) > 180):
        raise ValueError(f"Non-principal or singular camera return at {where}")
    basis = _basis(*angles)
    angle = _angle(axes, basis)
    if angle > 0.0001:
        raise ValueError(f"Angular drift at {where}")
    pixels = _projection_error(source, position, basis, focal, filmback, crop)
    if pixels > 0.02:
        raise ValueError(f"Projection drift exceeds 0.02 px at {where}")

    if previous is not None:
        last_origin, last_axes, last_position, last_basis, last_angles = previous
        step = max(map(abs, _difference(angles, last_angles)))
        if step > 90:
            raise ValueError(f"Discontinuous Euler channel at {where}")
        travel = math.dist(_difference(origin, last_origin), _difference(position, last_position))
        # Compare relative rotations so equal-speed turns in opposite directions differ.
        turn = _angle(
            tuple(_local(axis, last_axes) for axis in axes),
            tuple(_local(axis, last_basis) for axis in basis),
        )
        report["max_channel_step_deg"] = max(report["max_channel_step_deg"], step)
        report["max_step_error_cm"] = max(report["max_step_error_cm"], travel)
        report["max_step_error_deg"] = max(report["max_step_error_deg"], turn)
        report["steps"] += 1

    if pixels > report["max_projection_px"]:
        report["worst_tick"] = tick
    report["max_projection_px"] = max(report["max_projection_px"], pixels)
    report["max_position_cm"] = max(report["max_position_cm"], math.dist(origin, position))
    report["max_angle_deg"] = max(report["max_angle_deg"], angle)
    report["max_focal_mm"] = max(report["max_focal_mm"], abs(mm - focal))
    report["max_filmback_mm"] = max(report["max_filmback_mm"], gate)
    report["max_crop_px"] = max(report["max_crop_px"], shift)
    report["frames"] += 1
    report["landmarks"] += len(_TARGETS)
    return origin, axes, position, basis, angles


def check(csv_bytes: bytes, plan: dict) -> dict:
    """Check one decoded edit at every integer tick. Raise ValueError on a mismatch.

    Maxima compare decoded channels with unrounded source values. Steps exclude cuts.
    The worst tick is the first maximum Euclidean landmark error after cropping.
    """
    _fields(plan, {"film", "edit", "fps", "frames", "raster", "shots"}, "plan")
    film, edit = plan["film"], plan["edit"]
    if (
        type(film) is not str
        or film not in _CUTS
        or type(edit) is not str
        or edit not in _CUTS[film]
    ):
        raise ValueError("Unknown film or edit")
    bounds = _CUTS[film][edit]
    _integer(plan["fps"], 24, "fps")
    _integer(plan["frames"], bounds[-1], "frame count")
    _array(plan["raster"], 2, "raster")
    _integer(plan["raster"][0], 2688, "raster width")
    _integer(plan["raster"][1], 1512, "raster height")
    _array(plan["shots"], len(bounds) - 1, "shots")
    source = _reference(csv_bytes, film, edit)
    report = {
        "film": film,
        "edit": edit,
        "shots": len(plan["shots"]),
        "frames": 0,
        "landmarks": 0,
        "steps": 0,
        "max_projection_px": 0.0,
        "worst_tick": 0,
        "max_position_cm": 0.0,
        "max_angle_deg": 0.0,
        "max_focal_mm": 0.0,
        "max_filmback_mm": 0.0,
        "max_crop_px": 0.0,
        "max_channel_step_deg": 0.0,
        "max_step_error_cm": 0.0,
        "max_step_error_deg": 0.0,
    }
    for i, (start, stop) in enumerate(pairwise(bounds)):
        shot = plan["shots"][i]
        lens = f"Lens{i + 1:02}"
        _fields(shot, {"lens", "start", "stop", "filmback", "crop", "keys"}, lens)
        if type(shot["lens"]) is not str or shot["lens"] != lens:
            raise ValueError(f"Expected {lens}")
        _integer(shot["start"], start, f"cut start for {lens}")
        _integer(shot["stop"], stop, f"exclusive cut stop for {lens}")
        _array(shot["keys"], stop - start, f"keys for {lens}")
        filmback, crop = shot["filmback"], shot["crop"]
        for field in ("filmback", "crop"):
            _array(shot[field], 2, field)
            _floats(shot[field], field)
        if min(filmback) <= 0 or not (0 <= crop[0] <= 768 and 0 <= crop[1] <= 432):
            raise ValueError(f"Invalid filmback or crop for {lens}")
        previous = None
        for tick, row in enumerate(shot["keys"], start):
            try:
                previous = _measure(source[tick], row, filmback, crop, previous, report, tick)
            except (ArithmeticError, struct.error) as error:
                raise ValueError(f"Invalid camera arithmetic at tick {tick}") from error
    return report
