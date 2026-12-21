"""Continuous numerical separation bound for measured, inspected XY gear plans."""

from dataclasses import dataclass
from itertools import combinations
from math import cos, dist, hypot, pi, sin, tau

_SAMPLES = 256
_GAP = 0.001  # Prove this much at every sample, without optimizing the minimum.
_ROUNDING = 1e-9  # Absolute allowance for binary64 arithmetic at these scene scales.


@dataclass
class _Wheel:
    name: str
    n: int
    center: tuple
    phase: float
    omega: float
    points: list
    radius: float
    error: float


def _measure(w):
    points = w["profile"]
    if points[0] == points[-1]:
        points = points[:-1]
    n = w["teeth"]
    stride, extra = divmod(len(points), n)
    if extra or not stride:
        raise ValueError("unequal tooth vertex counts")

    # Compare corresponding vertices against rotated copies of the first
    # sector. Linear interpolation transfers the same bound to whole edges,
    # including the edge to the next sector and the polygon closure.
    error = 0.0
    for i in range(1, n):
        c, s = cos(tau * i / n), sin(tau * i / n)
        for j in range(stride):
            x, y = points[j]
            error = max(error, dist((c * x - s * y, s * x + c * y), points[i * stride + j]))
    radius = max(hypot(x, y) for x, y in points)
    return _Wheel(w["id"], n, w["center"], w["phase"], w["omega"], points, radius, error)


def _edges(w, angle, side, cut):
    """Keep edges reaching the other disk's x extent expanded by the target gap."""
    cx, cy = w.center
    c, s = cos(angle), sin(angle)
    x, y = w.points[-1]
    ax, ay = cx + c * x - s * y, cy + s * x + c * y
    for x, y in w.points:
        bx, by = cx + c * x - s * y, cy + s * x + c * y
        if side * ax >= cut or side * bx >= cut:
            yield min(ay, by), max(ay, by), min(ax, bx), max(ax, bx), (ax, ay, bx, by)
        ax, ay = bx, by


def _normal_gap(first, second):
    # Both endpoints must project at least GAP beyond the same side of
    # the first segment's line. This suffices even for interior crossings.
    ax, ay, bx, by = first
    x, y, u, v = second
    dx, dy = bx - ax, by - ay
    limit = _GAP * hypot(dx, dy)
    p = dx * (y - ay) - dy * (x - ax)
    q = dx * (v - ay) - dy * (u - ax)
    return (p > limit and q > limit) or (p < -limit and q < -limit)


def _clear(a, b, fraction):
    left = _edges(a, a.phase + tau * fraction / a.n, 1, b.center[0] - b.radius - _GAP)
    right = list(_edges(b, b.phase - tau * fraction / b.n, -1, -a.center[0] - a.radius - _GAP))
    for low, high, xmin, xmax, first in left:
        low -= _GAP
        high += _GAP
        for bottom, top, x0, x1, second in right:
            if bottom > high or top < low or x0 > xmax + _GAP or x1 < xmin - _GAP:
                continue
            if not (_normal_gap(first, second) or _normal_gap(second, first)):
                return False
    return True


def _pair(a, b):
    distance = dist(a.center, b.center)
    report = {"pair": [a.name, b.name], "passed": False, "lower_bound": 0.0}
    # With disjoint boundaries, overlap would require containment. Each
    # center must be inside its own polygon and outside the other's disk.
    if distance <= max(a.radius, b.radius) + _ROUNDING:
        return dict(report, reason="containment not excluded")
    disk_gap = distance - a.radius - b.radius - _ROUNDING
    if disk_gap > 0:
        return dict(report, method="disjoint disks", passed=True, lower_bound=disk_gap)

    if not (a.error + _ROUNDING < 1e-6 and b.error + _ROUNDING < 1e-6):
        return dict(report, reason="tooth symmetry uncertain")

    # Lock B to A's measured rate. Over t in [0,1] the angular residual
    # costs at most radius times the absolute end angle discrepancy.
    drift = abs(b.omega + a.omega * a.n / b.n)
    # Reducing A's signed travel modulo one pitch removes opposite integer
    # pitches on B. Each measured outline and its shifted copy lie within
    # 'error' of the same periodic polygon, hence TWO errors per wheel.
    symmetry = 2 * (a.error + b.error)
    # Each cell midpoint is at most half a cell away in pitch units.
    # Arc lengths bound the displacements of all points on both outlines.
    motion = pi * (a.radius / a.n + b.radius / b.n) / _SAMPLES
    lower = _GAP - motion - symmetry - b.radius * drift - _ROUNDING
    report.update(
        method="one tooth period",
        sample_gap_target=_GAP,
        motion_allowance=motion,
        symmetry_allowance=symmetry,
        drift_allowance=b.radius * drift,
    )
    if not (drift <= 1e-5 and lower > 0):
        return dict(report, reason="uncertain rate or insufficient margin")
    for i in range(_SAMPLES):
        if not _clear(a, b, (i + 0.5) / _SAMPLES):
            return dict(report, reason="sample gap unproven", sample=i)
    return dict(report, passed=True, lower_bound=lower)


def certify(plan: dict) -> dict:
    """Bound separation throughout the measured stroke after gear_check.inspect."""
    result = {
        "passed": False,
        "scope": "Numerical bound on ideal interpolated XY profiles. No engineering guarantees.",
        "assumptions": [
            "Inspected plan with simple closed polygons enclosing their own centers.",
            "Fixed centers and rigid rotations phase + omega*t for t in [0,1].",
            "Binary64 and libm errors within the stated absolute rounding allowance.",
        ],
        "rounding_allowance": _ROUNDING,
        "samples_per_period": _SAMPLES,
        "pairs": [],
    }
    try:
        wheels = [_measure(w) for w in plan["wheels"]]
    except ValueError as exc:
        return dict(result, reason=str(exc))
    result["wheels"] = [
        {"id": w.name, "radius": w.radius, "max_tooth_error": w.error} for w in wheels
    ]
    pairs = [_pair(a, b) for a, b in combinations(wheels, 2)]
    return dict(result, pairs=pairs, passed=bool(pairs) and all(p["passed"] for p in pairs))
