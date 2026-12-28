"""Compile verified studio camera bytes to bounded, editable 24 fps tracks.

No file access, host imports or optional dependencies. The exchange already put
the pose in centimetres and the basis in forward, right, up order. Its three
axes and translation imply the affine last row (0, 0, 0, 1).
"""

import math
import re
import struct
from itertools import pairwise

# Mirror studio_exchange.media.plan without bringing Pillow into the editor.
# Zero-based starts followed by the exclusive end of the film.
_CUTS = {
    "Forge": {"Original": (0, 36, 72, 96), "Revision": (0, 39, 72, 96)},
    "Iris": {"Original": (0, 60, 132, 204, 276, 360), "Revision": (0, 64, 132, 204, 276, 360)},
}
_RASTER = (2688, 1512)
_HEADER = (
    b"edit,frame,tick24,lens,x_cm,y_cm,z_cm,fx,fy,fz,rx,ry,rz,ux,uy,uz,"
    b"focal_mm,width_mm,height_mm,cx_px,cy_px"
)
_DECIMAL = re.compile(rb"[+-]?([0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_FLOAT = struct.Struct("<f")
_TOL = 1e-5  # Exchange tolerance for single-precision basis vectors.
# Conservative limits for this experiment, independent of any host defaults.
_MAX_CM = 1_000_000
_MAX_MM = 1000
_MAX_PITCH = 89.9
_MAX_STEP = 90.0


def _cuts(film, edit):
    if type(film) is not str or film not in _CUTS:
        raise ValueError("Expected Iris or Forge")
    if type(edit) is not str or edit not in _CUTS[film]:
        raise ValueError("Expected Original or Revision")
    return _CUTS[film][edit]


def _shots(cuts):
    for index, (start, stop) in enumerate(pairwise(cuts), 1):
        yield f"Lens{index:02}", start, stop


def _single(value):
    return _FLOAT.unpack(_FLOAT.pack(value))[0]


def _unit(axis):
    length = math.hypot(*axis)
    if abs(length - 1) > _TOL:
        raise ValueError("Scaled or degenerate camera basis")
    return tuple(v / length for v in axis)


def _cross(a, b):
    x, y, z = a
    i, j, k = b
    return y * k - z * j, z * i - x * k, x * j - y * i


def _check_turn(angles, previous):
    if abs(angles[1]) > _MAX_PITCH:
        raise ValueError("Near-singular camera pitch")
    if previous is None:
        if max(map(abs, angles)) > 180:
            raise ValueError("Expected a principal rotation at the cut")
    elif any(abs(a - b) > _MAX_STEP for a, b in zip(angles, previous, strict=True)):
        raise ValueError("Discontinuous rotation within a shot")


def _rotator(axes, previous):
    forward, right, up = (_unit(axes[i : i + 3]) for i in (0, 3, 6))
    normal = _cross(forward, right)
    dot = sum(a * b for a, b in zip(forward, right, strict=True))
    if abs(dot) > _TOL or math.dist(normal, up) > _TOL:
        raise ValueError("Skewed or reflected camera basis")

    # Preserve the optical axis. Rebuild a perpendicular right and up only
    # after checking the handedness and residual of the supplied third axis.
    up = _unit(normal)
    right = _cross(up, forward)
    fx, fy, fz = forward
    pitch = math.degrees(math.atan2(fz, math.hypot(fx, fy)))
    # FRotator has right.z = -sin(roll) cos(pitch), up.z = cos(roll) cos(pitch).
    roll = math.degrees(math.atan2(-right[2], up[2]))
    yaw = math.degrees(math.atan2(fy, fx))
    if previous is not None:
        # Select the nearest turn independently for each continuous channel.
        roll += 360 * round((previous[0] - roll) / 360)
        yaw += 360 * round((previous[2] - yaw) / 360)
    angles = roll, pitch, yaw
    _check_turn(angles, previous)
    return angles


def _number(field):
    match = _DECIMAL.fullmatch(field) if len(field) <= 32 else None
    if not match:
        raise ValueError("Expected decimal camera values")
    value = float(field)
    # A nonzero significand that parsed to zero cannot come from a float export.
    if not math.isfinite(value) or (value == 0 and match[1].strip(b"0.")):
        raise ValueError("Camera value outside the finite float range")
    return value


def _sample(line, edit, tick, lens):
    # camera_keys.render emits only unquoted ASCII fields with LF terminators.
    prefix = f"{edit},{tick + 1},{tick},{lens},".encode("ascii")
    fields = line[len(prefix) :].split(b",", 17)
    if not line.startswith(prefix) or len(fields) != 17:
        raise ValueError(f"Expected one camera row for {edit} tick {tick} {lens}")
    return tuple(map(_number, fields))


def _bounds(position, focal):
    if max(map(abs, position)) > _MAX_CM or not 1 <= focal <= _MAX_MM:
        raise ValueError("Position or focal length outside the supported range")


def compile_plan(csv_bytes: bytes, film: str, edit: str) -> dict:
    """Check both complete edits and return just the requested cut."""
    frames = _cuts(film, edit)[-1]
    # Bound the input before splitting. Even 17 maximal float reprs fit in 512 bytes.
    if (
        type(csv_bytes) is not bytes
        or len(csv_bytes) > (2 * frames + 1) * 512
        or csv_bytes.count(b"\n") != 2 * frames + 1
        or not csv_bytes.endswith(b"\n")
    ):
        raise ValueError("Expected two complete bounded camera tracks")
    rows = iter(csv_bytes[:-1].split(b"\n"))
    if next(rows) != _HEADER:
        raise ValueError("Expected the exact camera header")

    gates = {}
    samples = {}
    plans = {}
    for version, cuts in _CUTS[film].items():
        shots = []
        for lens, start, stop in _shots(cuts):
            keys = []
            previous = None
            for tick in range(start, stop):
                values = _sample(next(rows), version, tick, lens)
                if gates.setdefault(lens, values[-4:]) != values[-4:]:
                    raise ValueError(f"Filmback or principal point changes for {lens}")
                # Both edits select from the very same array of camera samples.
                if samples.setdefault((lens, tick), values) != values:
                    raise ValueError(f"Conflicting edits for {lens} tick {tick}")
                position, focal = values[:3], values[12]
                _bounds(position, focal)
                angles = _rotator(values[3:12], previous)
                keys.append([tick, *map(_single, (*position, *angles, focal))])
                previous = angles

            width, height, cx, cy = gates[lens]
            shots.append(
                {
                    "lens": lens,
                    "start": start,
                    "stop": stop,
                    "filmback": [width * 7 / 5, height * 7 / 5],
                    "crop": [_RASTER[0] / 2 - cx, _RASTER[1] / 2 - cy],
                    "keys": keys,
                }
            )
        plans[version] = {
            "film": film,
            "edit": version,
            "fps": 24,
            "frames": frames,
            "raster": list(_RASTER),
            "shots": shots,
        }
        validate(plans[version])
    return plans[edit]


def _record(value, fields):
    if (
        type(value) is not dict
        or len(value) != len(fields)
        or any(type(k) is not str or k not in fields for k in value)
    ):
        raise ValueError("Unexpected camera plan fields")


def _array(value, size):
    if type(value) is not list or len(value) != size:
        raise ValueError(f"Expected a list of {size} entries")


def _integer(value, expected):
    if type(value) is not int or value != expected:
        raise ValueError(f"Expected integer {expected}")


def _floats(values):
    if any(type(v) is not float or not math.isfinite(v) for v in values):
        raise ValueError("Expected finite floats")


def _gate(shot):
    for name in ("filmback", "crop"):
        _array(shot[name], 2)
        _floats(shot[name])
    width, height = shot["filmback"]
    if not 1.4 <= width <= _MAX_MM * 7 / 5 or not math.isclose(height, width * 9 / 16):
        raise ValueError("Expected a bounded 16:9 filmback")
    left, top = shot["crop"]
    if not (2 <= left <= _RASTER[0] - 1920 - 2 and 2 <= top <= _RASTER[1] - 1080 - 2):
        raise ValueError("Crop requires two pixels of support on all sides")


def validate(plan: dict) -> None:
    """Fail closed before any host work. Does not attest agreement with source data."""
    _record(plan, {"film", "edit", "fps", "frames", "raster", "shots"})
    cuts = _cuts(plan["film"], plan["edit"])
    _integer(plan["fps"], 24)
    _integer(plan["frames"], cuts[-1])
    _array(plan["raster"], 2)
    for dimension, expected in zip(plan["raster"], _RASTER, strict=True):
        _integer(dimension, expected)
    _array(plan["shots"], len(cuts) - 1)
    for shot, (lens, start, stop) in zip(plan["shots"], _shots(cuts), strict=True):
        _record(shot, {"lens", "start", "stop", "filmback", "crop", "keys"})
        if type(shot["lens"]) is not str or shot["lens"] != lens:
            raise ValueError(f"Expected {lens}")
        _integer(shot["start"], start)
        _integer(shot["stop"], stop)
        _gate(shot)
        _array(shot["keys"], stop - start)
        previous = None
        for tick, key in enumerate(shot["keys"], start):
            _array(key, 8)
            _integer(key[0], tick)
            _floats(key[1:])
            _bounds(key[1:4], key[7])
            angles = key[4:7]
            _check_turn(angles, previous)
            if any(v != _single(v) for v in key[1:]):
                raise ValueError("Expected binary32 camera channels")
            previous = angles
