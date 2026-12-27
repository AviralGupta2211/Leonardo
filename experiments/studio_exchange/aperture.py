"""Centered filmbacks and fractional crops for verified 1920 by 1080 camera keys."""

import csv
import math
import re
from itertools import islice
from pathlib import Path

_HEADER = [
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
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)
_WIDTH, _HEIGHT = 1920, 1080
_GUARD = 3


def _axis(pixels, mm, principal):
    center = pixels // 2
    # Round outward before subtracting the integral center. Otherwise a principal
    # just below a whole pixel can lose its fraction and cost one guard pixel.
    reach = max(center - math.floor(principal), math.ceil(principal) - center)
    margin = reach + _GUARD if reach else 0
    extended = pixels + 2 * margin
    if extended > 2 * pixels:
        raise ValueError("Centered raster exceeds twice the original size")
    aperture = mm * (extended / pixels)
    if not math.isfinite(aperture):
        raise ValueError("Extended aperture exceeds float range")
    # Subtracting the crop origin must put the centered optic at the original principal.
    return extended, aperture, extended / 2 - principal


def _crop(width, height, cx, cy):
    if width / _WIDTH <= 0 or not math.isclose(width / _WIDTH, height / _HEIGHT):
        raise ValueError("Expected a positive filmback with square pixels")
    w, w_mm, left = _axis(_WIDTH, width, cx)
    h, h_mm, top = _axis(_HEIGHT, height, cy)
    return {
        "width_px": w,
        "height_px": h,
        "width_mm": w_mm,
        "height_mm": h_mm,
        "left_px": left,
        "top_px": top,
    }


def _keys(stream):
    reader = csv.reader(stream, strict=True)
    if next(reader, None) != _HEADER:
        raise ValueError("Expected the exact camera key header")
    rows = list(islice(reader, 2 * 360 + 1))
    if len(rows) not in (2 * 96, 2 * 360):
        raise ValueError("Expected both complete camera tracks")
    frames = len(rows) // 2
    for index, row in enumerate(rows):
        edit = "Original" if index < frames else "Revision"
        tick = index % frames
        if len(row) != len(_HEADER) or row[:3] != [edit, str(tick + 1), str(tick)]:
            raise ValueError(f"Malformed camera row for {edit} frame {tick + 1}")
        lens = row[3]
        if not re.fullmatch(r"Lens(?!00)[0-9]{2}", lens):
            raise ValueError(f"Invalid lens for {edit} frame {tick + 1}")
        if not all(_NUMBER.fullmatch(s) for s in row[4:]):
            raise ValueError(f"Expected decimal camera values for {edit} frame {tick + 1}")
        values = tuple(map(float, row[4:]))
        if not all(map(math.isfinite, values)) or values[-5] <= 0:
            raise ValueError(f"Expected finite camera values and positive focal length for {lens}")
        yield lens, values[-4:]


def steps(csv_path: Path) -> dict:
    """Plan one centered render per lens after the caller verifies cuts and poses.

    Keep pose and focal length at each key. Sample a 1920 by 1080 crop at the
    returned top-left pixel coordinates without rounding either coordinate.
    """
    optics = {}
    try:
        with csv_path.open(encoding="utf-8", newline="") as stream:
            for lens, sample in _keys(stream):
                if optics.setdefault(lens, sample) != sample:
                    raise ValueError(f"Filmback or principal point changes for {lens}")
    except csv.Error as error:
        raise ValueError("Malformed camera CSV") from error
    return {lens: _crop(*sample) for lens, sample in optics.items()}
