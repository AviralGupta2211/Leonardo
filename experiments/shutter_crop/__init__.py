"""Conservative pixel bounds for an isolated foreground layer over one exposure.

Camera space is right (+x), down (+y), forward (+z). See evidence/shutter-crop
for the convex-hull contract, depth-of-field model and fallback policy.
"""

from dataclasses import dataclass
from fractions import Fraction
from math import floor, isfinite
from typing import NamedTuple

Scalar = int | float | Fraction
Point = tuple[Scalar, Scalar, Scalar]


@dataclass(frozen=True, slots=True)
class Camera:
    """Centred projection with square pixels and fixed intrinsics during exposure.

    Focus distance and aperture radius use the same units as the moving geometry.
    Filter radius is an extra pixel margin on each side of the projected image.
    """

    width: int
    height: int
    focal_px: Scalar
    focus_distance: Scalar
    aperture_radius: Scalar = 0
    filter_px: Scalar = 0


class Crop(NamedTuple):
    """Top-left origin. Right and bottom are exclusive."""

    left: int
    top: int
    right: int
    bottom: int


def _number(x: Scalar) -> Fraction:
    if type(x) in (int, Fraction) or (type(x) is float and isfinite(x)):
        return Fraction(x)
    raise ValueError("expected a finite int, float or Fraction")


def _point(value: Point) -> tuple[Fraction, Fraction, Fraction]:
    if type(value) not in (tuple, list) or len(value) != 3:
        raise ValueError("expected a camera-space triple")
    x, y, z = value
    return _number(x), _number(y), _number(z)


def shutter_crop(
    camera: Camera, hull: list[Point] | tuple[Point, ...] | None, radius: Scalar | None
) -> Crop | None:
    """Enclose all supported samples mapped to pixels by flooring each coordinate.

    The centre must stay inside the convex hull of the supplied points. A sphere of
    the given radius around it must contain everything the layer can contribute.
    Unknown hull or radius (None) or possible contact with the camera plane returns
    the full raster. None as a *result* means the entire enclosure misses the raster.
    An invalid camera type raises TypeError. Malformed parameters raise ValueError.
    Treat neither error as an empty layer.
    """
    if not isinstance(camera, Camera):
        raise TypeError("expected a Camera")
    w, h = camera.width, camera.height
    if any(type(n) is not int or n <= 0 for n in (w, h)):
        raise ValueError("positive integer dimensions required")
    f = _number(camera.focal_px)
    focus = _number(camera.focus_distance)
    pupil = _number(camera.aperture_radius)
    pad = _number(camera.filter_px)
    if f <= 0 or focus <= 0 or pupil < 0 or pad < 0:
        raise ValueError("invalid lens or filter")
    if hull is not None and (type(hull) not in (list, tuple) or not hull):
        raise ValueError("supply at least one control point or None for an unknown path")
    points = [_point(p) for p in hull] if hull is not None else []
    r = _number(radius) if radius is not None else None
    if r is not None and r < 0:
        raise ValueError("negative radius")
    if r is None or not points or any(z <= r for _, _, z in points):
        return Crop(0, 0, w, h)

    # At fixed pupil position the perspective map takes each segment at positive
    # depth into the segment joining its projected endpoints. Enclose the sphere
    # by a cube at each control point. Evaluate both depths of every cube.
    cx, cy = Fraction(w, 2), Fraction(h, 2)
    left, top, right, bottom = w, h, 0, 0
    for x, y, z in points:
        for depth in (z - r, z + r):
            scale = f / depth
            margin = r * scale + pupil * abs(f / focus - scale) + pad
            u, v = cx + x * scale, cy + y * scale
            left = min(left, floor(u - margin))
            top = min(top, floor(v - margin))
            # A closed bound exactly on an integer still contributes that pixel.
            right = max(right, floor(u + margin) + 1)
            bottom = max(bottom, floor(v + margin) + 1)

    lo, hi = max(0, left), min(w, right)
    first, stop = max(0, top), min(h, bottom)
    if lo >= hi or first >= stop:
        return None
    return Crop(lo, first, hi, stop)
