"""Independent analytic box integrals for moving edge-transfer fixtures.

Each unit pixel integrates scene-linear premultiplied RGBA at one instant.
Opaque polygons have straight edges, the disk has a circular boundary, and
the translucent patch has separable linear feathers. Visibility is resolved
before integration. All areas use float64 arithmetic and round to float32
on output. No sampling grid, source image or reconstruction is involved.
"""

from itertools import pairwise

import numpy as np

CASES = {
    "quad": "sharp",
    "rectangles": "sharp",
    "circle": "sharp",
    "notch": "sharp",
    "filaments": "sharp",
    "line_pairs": "sharp",
    "overlap": "sharp",
    "feather": "continuous",
}

_AMBER = (4.0, 0.5, 0.125, 1.0)
_BLUE = (0.125, 1.25, 3.0, 1.0)


def _ramp(z):
    """Antiderivative of clip(z, 0, 1)."""
    return 0.5 * np.clip(z, 0, 1) ** 2 + np.maximum(z - 1, 0)


def _polygon(x, y, points):
    """Green's theorem for clockwise outlines in downwards-positive y.

    For pixel (i, j), integrate clip(edge_x - x[i], 0, 1) dy along
    the directed boundary within row j. The ramp primitive splits the
    integral at both vertical pixel boundaries, even for concave paths.
    """
    area = np.zeros((y.size - 1, x.size - 1))
    for (ax, ay), (bx, by) in pairwise((*points, points[0])):
        if ay == by:
            continue
        rows = np.clip(y, min(ay, by), max(ay, by))[:, None]
        dy = np.diff(rows, axis=0)
        slope = (bx - ax) / (by - ay)
        if slope == 0:
            strip = dy * np.clip(ax - x[:-1], 0, 1)
        else:
            z = (ax - x[:-1]) + slope * (rows - ay)
            strip = np.diff(_ramp(z), axis=0) / slope
            # Preserve exact cancellation to the left of the entire edge.
            strip = np.where(np.minimum(z[:-1], z[1:]) >= 1, dy, strip)
        area += strip if by > ay else -strip
    return np.clip(area, 0, 1)


def _disk(x, y, radius):
    """Difference the signed area between the origin and each pixel corner."""
    x, y = x[None, :], y[:, None]
    u, v = np.minimum(abs(x), radius), np.minimum(abs(y), radius)
    r2 = radius**2
    h, w = np.sqrt(r2 - u**2), np.sqrt(r2 - v**2)
    # Beyond the arc, two right triangles and a circular sector fill
    # the intersection of the quadrant rectangle with the disk.
    angle = np.arctan2(u, h) - np.arctan2(w, v)
    sector = 0.5 * (u * h + v * w + r2 * angle)
    signed = np.sign(x) * np.sign(y) * np.where(u**2 + v**2 <= r2, u * v, sector)
    area = np.diff(np.diff(signed, axis=1), axis=0)
    # Exclude exterior cells exactly despite cancellation of sector areas.
    dx = np.maximum(abs(x[:, :-1] + 0.5) - 0.5, 0)
    dy = np.maximum(abs(y[:-1] + 0.5) - 0.5, 0)
    return np.where(dx**2 + dy**2 >= r2, 0, np.clip(area, 0, 1))


def _interval(edges, start, length):
    return np.diff(np.clip(edges - start, 0, length))


def _feather(edges, start, length, fade):
    z = np.clip(edges - start, 0, length)
    return fade * np.diff(_ramp(z / fade) - _ramp((z - length + fade) / fade))


def frame(
    name: str, t: int, width: int, height: int, left: float = 0.0, top: float = 0.0
) -> np.ndarray:
    """Return (height, width, 4) with pixel (0, 0) starting at (left, top).

    World x increases rightwards and y downwards. The 24 frames translate
    by (13/32, 9/32) per frame, with additional foreground motion in overlap.
    The canvas only selects which unit boxes to integrate.
    """
    x = np.arange(width + 1, dtype=np.float64) + left - t * 13 / 32
    y = np.arange(height + 1, dtype=np.float64) + top - t * 9 / 32

    def box(x0, y0, w, h):
        return _interval(y, y0, h)[:, None] * _interval(x, x0, w)

    if name == "quad":
        mask = _polygon(x, y, [(31.25, 36.5), (142.25, 20.5), (158.25, 76.5), (47.25, 92.5)])
    elif name == "rectangles":
        a = box(25.25, 26.5, 45.5, 56.25)
        b = box(87.125, 46.125, 70.25, 17.5)
        return (a[..., None] * _AMBER + b[..., None] * _BLUE).astype(np.float32)
    elif name == "circle":
        mask = _disk(x - 89.25, y - 56.5, 32.5)
    elif name == "notch":
        mask = _polygon(x, y, [(25.5, 23.25), (157.5, 56.25), (25.5, 89.25), (76.5, 56.25)])
    elif name == "filaments":
        mask = np.zeros((height, width))
        for y0, thickness in ((23.375, 0.1875), (34.125, 0.375), (45.625, 0.75)):
            tip = y0 + 44
            mask += _polygon(
                x,
                y,
                [
                    (33.125, y0),
                    (150.125, tip),
                    (150.125, tip + thickness),
                    (33.125, y0 + thickness),
                ],
            )
    elif name == "line_pairs":
        # Sixteen equal line/gap pairs in each of three spatial frequencies.
        bars = np.zeros(width)
        for start, size in ((30.125, 0.75), (62.125, 1.0), (102.125, 1.5)):
            for k in range(16):
                bars += _interval(x, start + 2 * k * size, size)
        mask = _interval(y, 28.125, 56)[:, None] * bars
    elif name == "overlap":
        back = box(35.25, 38.25, 110, 44)
        shift = 4 * np.sin(t * np.pi / 12)

        def sash(lo, hi):
            a = 48.25 + shift + (lo - 20.25) / 2
            b = a + (hi - lo) / 2
            return _polygon(x, y, [(a, lo), (a + 34, lo), (b + 34, hi), (b, hi)])

        # The moving sash stays between the back's vertical edges. Its
        # intersection is exactly the section between the two horizontal edges.
        front = sash(20.25, 92.25)
        visible = np.maximum(back - sash(38.25, 82.25), 0)
        return (visible[..., None] * _BLUE + front[..., None] * _AMBER).astype(np.float32)
    elif name == "feather":
        mask = 0.625 * _feather(y, 25.5, 64, 7)[:, None] * _feather(x, 36.25, 110, 4)
    else:
        raise KeyError(name)
    return (mask[..., None] * _AMBER).astype(np.float32)
