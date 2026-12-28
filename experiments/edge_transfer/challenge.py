"""Independent box integrals for the camera transfer challenge.

The clover is a single opaque cutout under constant light. Each rounded
lobe is 22 px wide where it meets the two neighbouring valley arcs.
For consecutive control steps u, v, the quadratic's radius of curvature is
|u + s(v-u)|^3 / |cross(u,v)|. The minimum exceeds 7.9 px on every arc.
Rigid motion preserves that scale.

The other two cases deliberately violate this model. Eccentric grooves
taper to 1/16 px at one end of a diameter. The glass plates have moving
patterns of partial opacity, distinct HDR colours and true layer overlap.
Both spline shapes fit within 40 px of a centre moving by at most (5, 3)
from (96, 60). The plates stay in [15, 168] x [15, 93]. All coordinates
are in full-raster pixels, with y increasing downwards.

The box integrals are analytic up to float64 arithmetic. Spline areas
within 1e-12 of 0 or 1 snap to that endpoint before the float32 export.
"""

from math import copysign, cos, sin, sqrt, tau

import numpy as np

# The continuous cohort includes unresolved opaque edges.
CASES = {
    "challenge_clover": "sharp",
    "challenge_grooves": "continuous",
    "challenge_glass": "continuous",
}


def _crossings(a, b, c, controls):
    """Parameters where a quadratic coordinate crosses an integer grid line."""
    offsets = c - np.arange(np.ceil(controls.min()), np.floor(controls.max()) + 1)
    if a == 0:
        return -offsets / b if b != 0 else np.empty(0)
    d = b * b - 4 * a * offsets
    # A tangent does not change cell. Obtain the smaller-magnitude root by product
    # to avoid cancellation even for almost linear arcs.
    crosses = d > 0
    q = -0.5 * (b + copysign(1, b) * np.sqrt(d[crosses]))
    return np.concatenate((q / a, offsets[crosses] / q))


def _coverage(loops, width, height):
    """Signed area of closed quadratic B-splines, clockwise positive.

    Green's theorem gives pixel (i,j) area as the boundary integral of
    clamp(x-i,0,1) dy within row j. Split at every grid crossing. On each
    span the integrand is at most cubic, so two Gauss points are exact.
    A point contributes fully to pixels on its left and fractionally to
    its own column. Accumulate differences and sum from right to left.
    """
    changes = np.zeros((height, width + 1))
    for loop in loops:
        starts = (np.roll(loop, 1, axis=0) + loop) / 2
        for start, control, end in zip(starts, loop, np.roll(starts, -1, axis=0)):
            a = start - 2 * control + end
            b = 2 * (control - start)
            points = np.array((start, control, end))
            roots = np.concatenate([_crossings(a[k], b[k], start[k], points[:, k]) for k in (0, 1)])
            cuts = np.sort(np.concatenate(([0, 1], roots[(roots > 0) & (roots < 1)])))
            half = np.diff(cuts) / 2
            mid = cuts[:-1] + half
            s = np.stack((mid - half / sqrt(3), mid + half / sqrt(3)))
            x = (a[0] * s + b[0]) * s + start[0]
            y = (a[1] * s + b[1]) * s + start[1]
            dy = half * (2 * a[1] * s + b[1])
            inside = (y >= 0) & (y < height)
            row = y[inside].astype(int)
            x = x[inside].clip(0, width)
            col = x.astype(int)
            fraction = x - col
            np.add.at(changes, (row, col), (1 - fraction) * dy[inside])
            np.add.at(changes, (row, np.ceil(x).astype(int)), fraction * dy[inside])

    area = np.cumsum(changes[:, :0:-1], axis=1)[:, ::-1]
    # Suppress float64 cancellation residue from signed boundary terms.
    area[np.abs(area) < 1e-12] = 0
    area[np.abs(area - 1) < 1e-12] = 1
    return area


def _band(edges, start, length, period=None):
    """Integrate a finite strip, either solid or 0.5 + 0.45 cos(2πx/period)."""
    s = np.clip(edges - start, 0, length)
    if period is not None:
        omega = tau / period
        s = 0.5 * s + (0.45 / omega) * np.sin(omega * s)
    return np.diff(s)


def _glass(x, y, phase):
    ax, ay = 24 + 9 * sin(phase), 36 + 6 * sin(2 * phase)
    bx, by = 72 - 12 * sin(phase), 18 + 3 * sin(phase)
    front = np.outer(_band(y, ay, 48), _band(x, ax, 96, 2.4))
    back = np.outer(_band(y, by, 72, 8), _band(x, bx, 84))
    # Integrate front * back over the common rectangle before averaging.
    # The two cosine patterns vary along orthogonal axes, so this factors.
    blocked = np.outer(
        _band(y.clip(ay, ay + 48), by, 72, 8),
        _band(x.clip(bx, bx + 84), ax, 96, 2.4),
    )
    blue = front[..., None] * (0.125, 2.5, 3.75, 1)
    red = (back - blocked)[..., None] * (3.5, 0.25, 0.125, 1)
    return blue + red


def frame(
    name: str, t: int, width: int, height: int, left: float = 0.0, top: float = 0.0
) -> np.ndarray:
    """Integrate straight scene colours times opacity over unit pixels at (left, top)."""
    phase = tau * t / 24
    if name == "challenge_glass":
        rgba = _glass(np.arange(width + 1) + left, np.arange(height + 1) + top, phase)
    else:
        center = np.array([96 + 5 * sin(phase) - left, 60 + 3 * sin(2 * phase) - top])
        angle = phase / 4 if name == "challenge_clover" else phase
        rotation = np.array([[cos(angle), sin(angle)], [-sin(angle), cos(angle)]])
        if name == "challenge_clover":
            quarter = np.array([(38, -12), (38, 12), (10, 10)])
            side = quarter[:, ::-1] * (-1, 1)
            outline = np.concatenate((quarter, side, -quarter, -side))
            loops = [outline @ rotation + center]
            colour = (3.75, 1.125, 0.25, 1)
        elif name == "challenge_grooves":
            square = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)])
            loops = []
            for radius in range(10, 37, 2):
                # The unit spline is convex and contains the unit disk.
                # Shrinking by 3/4 leaves room for the 11/16 offset hole.
                hole = square[::-1] * (radius - 0.75) + (0.6875, 0)
                loops.extend((square * radius @ rotation + center, hole @ rotation + center))
            colour = (0.25, 1.75, 3.5, 1)
        else:
            raise KeyError(name)
        rgba = _coverage(loops, width, height)[..., None] * colour
    return np.ascontiguousarray(rgba, dtype=np.float32)
