"""Check physical camera keys and independently reproject verified stage landmarks."""

import csv
import math
from bisect import bisect_right
from decimal import ROUND_UP, Context, Decimal, DecimalException, localcontext
from itertools import groupby
from pathlib import Path

from . import camera_keys, landmarks, media, stage

FIELDS = [
    "edit",
    "frame",
    "tick24",
    "lens",
    "x_cm",
    "y_cm",
    "z_cm",
    "fx",
    "fy",
    "fz",
    "rx",
    "ry",
    "rz",
    "ux",
    "uy",
    "uz",
    "focal_mm",
    "width_mm",
    "height_mm",
    "cx_px",
    "cy_px",
]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _check_basis(forward, right, up):
    # Allow rounding of Blender's single-precision transforms.
    tolerance = Decimal("0.00001")
    axes = forward, right, up
    for i, axis in enumerate(axes):
        if abs(_dot(axis, axis) - 1) > tolerance or any(
            abs(_dot(axis, other)) > tolerance for other in axes[:i]
        ):
            raise ValueError("Camera axes must be orthonormal")
    # In the reflected studio coordinates, forward, right and up map to +X, +Y, +Z.
    fx, fy, fz = forward
    rx, ry, rz = right
    if _dot((fy * rz - fz * ry, fz * rx - fx * rz, fx * ry - fy * rx), up) <= 0:
        raise ValueError("Mirrored camera basis")


def _reader(stream):
    reader = csv.reader(stream, strict=True)
    if next(reader, None) != FIELDS:
        raise ValueError("Expected the exact camera header")
    return reader


def _key(reader, edit, frame, lens, size):
    row = next(reader, [])
    if len(row) != len(FIELDS) or row[:4] != [edit, str(frame), str(frame - 1), lens]:
        raise ValueError(f"Expected one camera key for {edit} {frame} {lens}")
    fields = row[4:]
    if not all(landmarks.NUMBER.fullmatch(s) for s in fields):
        raise ValueError("Expected decimal camera values")
    values = tuple(map(Decimal, fields))
    if not all(map(math.isfinite, values)):
        raise ValueError("Nonfinite camera value")
    focal, width, height = values[12:15]
    w, h = size
    if min(focal, width, height) <= 0 or not math.isclose(width / height, w / h, rel_tol=1e-6):
        raise ValueError("Expected positive optics and a square-pixel filmback")
    return values


def _reference_optics(sample, size):
    # Reuse the exporter's type and range checks, but keep the original numbers.
    camera_keys._numbers(sample, 5, "reference lens")
    focal, width, height, sx, sy = (Decimal(str(value)) for value in sample)
    w, h = size
    if min(focal, width, height) <= 0 or not math.isclose(height, width * h / w):
        raise ValueError("Invalid reference focal length or filmback")
    # Horizontal fit scales both shifts by raster width. Image Y points down.
    cx, cy = w // 2 - w * sx, h // 2 + w * sy
    if not math.isfinite(cx) or not math.isfinite(cy):
        raise ValueError("Nonfinite reference principal point")
    return focal, width, height, cx, cy


def optics(film: str, csv_path: Path, reference: dict) -> dict:
    """Measure each active key against the verified stage, independent of projection."""
    spec = media.plan(film)
    if not isinstance(reference, dict) or reference.get("lens_fields") != camera_keys._LENS_FIELDS:
        raise ValueError("Unexpected reference lens fields")
    tracks = camera_keys._array(reference.get("lenses"), spec["frames"], "lenses")
    mm = Decimal(str(stage.LIMITS["lens_mm"]))
    limits = dict.fromkeys(("focal_mm", "width_mm", "height_mm"), mm)
    limits["principal_px"] = Decimal(str(stage.LIMITS["screen_px"]))
    maxima = dict.fromkeys(limits, Decimal(0))
    keys, worst = 0, {}
    try:
        # As in landmarks.check, compare squared distances before rounding for JSON.
        with (
            localcontext(Context(prec=1400, rounding=ROUND_UP)),
            csv_path.open(encoding="utf-8", newline="") as stream,
        ):
            reader = _reader(stream)
            for edit, cuts in (("Original", spec["cuts"]), ("Revision", spec["revised"])):
                for frame, samples in enumerate(tracks, 1):
                    index = bisect_right(cuts, frame)
                    lens = f"Lens{index:02}"
                    camera_keys._array(samples, len(spec["shots"]), f"lenses frame {frame}")
                    expected = _reference_optics(samples[index - 1], spec["size"])
                    actual = _key(reader, edit, frame, lens, spec["size"])[-5:]
                    squares = [(a - b) ** 2 for a, b in zip(actual, expected, strict=True)]
                    errors = (*squares[:3], sum(squares[3:]))
                    for name, squared in zip(limits, errors, strict=True):
                        if squared > maxima[name]:
                            maxima[name] = squared
                            worst[name] = {"edit": edit, "frame": frame, "lens": lens}
                    keys += 1
            if next(reader, None) is not None:
                raise ValueError("Extra camera keys")
            failures = [name for name, limit in limits.items() if maxima[name] > limit**2]
            distances = {name: float(value.sqrt()) for name, value in maxima.items()}
    except (csv.Error, DecimalException, OSError) as error:
        raise ValueError("Invalid camera optics") from error
    if not all(map(math.isfinite, distances.values())):
        raise ValueError("Camera error exceeds float range")
    return {"passed": not failures, "keys": keys, **distances, "failures": failures, "worst": worst}


def _errors(values, samples, size, centered):
    x_cm, y_cm, z_cm = values[:3]
    forward, right, up = values[3:6], values[6:9], values[9:12]
    _check_basis(forward, right, up)
    focal, width, height, cx, cy = values[12:]
    w, h = size
    if centered:
        cx, cy = w // 2, h // 2

    for (_, _, _, part, vertex), (x, y, z, u, v) in samples:
        # Convert Blender metres to studio centimetres before subtracting the camera.
        delta = (100 * x - x_cm, -100 * y - y_cm, 100 * z - z_cm)
        depth = _dot(delta, forward)
        if depth <= 0:
            raise ValueError("Landmark must be in front of the camera")
        du = cx - u + w * focal * _dot(delta, right) / (width * depth)
        dv = cy - v - h * focal * _dot(delta, up) / (height * depth)
        yield part, vertex, du**2 + dv**2


def measure(film: str, csv_path: Path, observed: Path, *, centered=False) -> dict:
    """Measure both edits after package and landmark verification. Centering is a control."""
    spec = media.plan(film)
    rows, maximum, worst = 0, Decimal(-1), {}
    try:
        for path in (csv_path, observed):
            media._directory(path.parent)
            if path.is_symlink() or not path.is_file():
                raise ValueError("Expected regular CSV files without links")
        with (
            localcontext(Context(prec=64)),
            csv_path.open(encoding="utf-8", newline="") as cameras,
            observed.open(encoding="utf-8", newline="") as scene,
        ):
            reader = _reader(cameras)
            # The landmark reader enforces the plan, including eight points per active lens.
            points = landmarks._samples(scene, spec, "observed")
            for (edit, frame, lens), samples in groupby(points, key=lambda item: item[0][:3]):
                values = _key(reader, edit, frame, lens, spec["size"])
                for part, vertex, squared in _errors(values, samples, spec["size"], centered):
                    rows += 1
                    if squared > maximum:
                        maximum = squared
                        worst = {"edit": edit, "frame": frame, "part": part, "vertex": vertex}
            if next(reader, None) is not None:
                raise ValueError("Extra camera keys")
            passed = maximum <= landmarks.LIMITS["screen_px"] ** 2
            screen_px = float(maximum.sqrt())
    except (csv.Error, DecimalException, OSError) as error:
        raise ValueError("Invalid camera or landmark CSV") from error
    if not math.isfinite(screen_px):
        raise ValueError("Projection error exceeds float range")
    return {"passed": passed, "rows": rows, "screen_px": screen_px, "worst": worst}
