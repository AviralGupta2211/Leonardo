"""Independent XY checks for a linear train of external involute gears."""

import itertools
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import (
    acos,
    atan2,
    cos,
    floor,
    gcd,
    hypot,
    isfinite,
    pi,
    radians,
    remainder,
    sin,
    sqrt,
    tan,
    tau,
)

_MODULE = 0.04
_PRESSURE = radians(20)
_FRAMES = 96
_PERIOD_STEPS = 64
_LENGTH_TOL = 1e-6
_PHASE_TOL = 1e-4  # tooth pitches
_ANGLE_TOL = 1e-5  # radians over the whole animation
_FLANK_TOL = 0.0005  # allow for polygon chords at the pitch circle
_EPS = 1e-12


def _number(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError
    return float(value)


def _point(value):
    x, y = value
    return _number(x), _number(y)


@dataclass
class _Wheel:
    name: str
    n: int
    center: tuple[float, float]
    phase: float
    omega: float
    points: list[tuple[float, float]]
    angles: list[float]
    root: float
    tip: float

    @property
    def pitch(self):
        return _MODULE * self.n / 2

    @classmethod
    def read(cls, data):
        n = data["teeth"]
        if type(n) is not int or n <= 0:
            raise ValueError("teeth")
        points = [_point(p) for p in data["profile"]]
        if points and points[0] == points[-1]:
            points.pop()
        if len(points) < 3:
            raise ValueError("profile")
        radii = [hypot(x, y) for x, y in points]
        if min(radii) <= 0:
            raise ValueError("profile")

        # Require a CCW polar sweep, allowing radial edges down to the root.
        # Keep the supplied vertex order, including at the -pi/pi seam.
        raw = [atan2(y, x) for x, y in points]
        angles = [raw[0]]
        # JSON rounding can reverse the endpoints of a nominally radial edge
        # by a small amount. Clamp only the search index, without accumulating drift.
        tolerance = 2 * _LENGTH_TOL / min(radii)
        angle = raw[0]
        for a, b in zip(raw, raw[1:] + raw[:1]):
            step = remainder(b - a, tau)
            angle += step
            if angle < angles[-1] - tolerance or step >= pi:
                raise ValueError("profile")
            angles.append(max(angles[-1], angle))
        angles.pop()
        if abs(angle - angles[0] - tau) > 1e-8:
            raise ValueError("profile")
        return cls(
            data["id"],
            n,
            _point(data["center"]),
            _number(data["phase"]),
            _number(data["omega"]),
            points,
            angles,
            min(radii),
            max(radii),
        )


def _edge_bound(a, b, pitch, base, period, half):
    """Bound tangential deviation along one straight flank, including radial joins."""
    u, v = a
    x, y = b
    r0, r1 = hypot(u, v), hypot(x, y)
    for radius in (pitch + _MODULE, pitch - 1.25 * _MODULE):
        if max(abs(r0 - radius), abs(r1 - radius)) <= _LENGTH_TOL:
            return 0.0  # Tip and root arcs are outside the flank metric.
    length = hypot(x - u, y - v)
    if length == 0:
        return 0.0
    dx, dy = (x - u) / length, (y - v) / length
    start = u * dx + v * dy
    side = -1 if r1 > r0 else 1
    first = remainder(atan2(v, u), period)
    # s measures signed distance along the edge from the foot of the
    # perpendicular. Its distance to the axis is q and r^2 = s^2 + q^2.
    # The angular slope has magnitude q/r^2. The involute angle's slope
    # has magnitude |s| sqrt(r^2-base^2)/(base r^2). Equal slopes require
    # |s|=base. Below the base circle the target angle is constant.
    maximum = 0.0
    for t in (0.0, length, base - start, -base - start):
        if 0 <= t <= length:
            px, py = u + t * dx, v + t * dy
            phi = acos(min(1.0, base / hypot(px, py)))
            target = half + tan(_PRESSURE) - _PRESSURE - (tan(phi) - phi)
            angle = first + atan2(u * py - v * px, u * px + v * py)
            maximum = max(maximum, abs(side * angle - target))
    return maximum * max(r0, r1)


def _outline(w, failures):
    """Measure each tooth, including both actual polygon crossings of the pitch circle."""
    pitch = w.pitch
    base = pitch * cos(_PRESSURE)
    half = (pi / 2 - 0.045) / w.n
    period = tau / w.n
    tips, roots = set(), set()
    rising, falling = [], []
    flank_error = pitch_error = edge_bound = 0.0
    flanks = set()
    for i, (x, y) in enumerate(w.points):
        r = hypot(x, y)
        angle = w.angles[i]
        tooth = round(angle / period) % w.n
        offset = remainder(angle, period)
        if abs(r - pitch - _MODULE) <= _LENGTH_TOL:
            tips.add(tooth)
        elif abs(r - pitch + 1.25 * _MODULE) <= _LENGTH_TOL:
            roots.add(floor(angle / period) % w.n)
        elif r >= base - _LENGTH_TOL:
            # Angular displacement from the pitch crossing is inv(alpha) - inv(phi).
            phi = acos(min(1.0, base / r))
            target = half + tan(_PRESSURE) - _PRESSURE - (tan(phi) - phi)
            flank_error = max(flank_error, abs(abs(offset) - target) * r)
            flanks.add((tooth, offset > 0))

        u, v = w.points[i - 1]
        edge_bound = max(edge_bound, _edge_bound((u, v), (x, y), pitch, base, period, half))
        start = hypot(u, v)
        if (start < pitch) == (r < pitch):
            continue
        # Solve |p + t(q-p)| = pitch on a segment straddling the circle.
        dx, dy = x - u, y - v
        dot = u * dx + v * dy
        length2 = dx * dx + dy * dy
        disc = dot * dot + length2 * (pitch * pitch - start * start)
        t = (-dot + (1 if r > start else -1) * sqrt(max(0, disc))) / length2
        crossing = atan2(v + t * dy, u + t * dx)
        (rising if r > start else falling).append(round(crossing / period) % w.n)
        expected = -half if r > start else half
        pitch_error = max(pitch_error, abs(remainder(crossing - expected, period)) * pitch)

    if any(len(side) != w.n or len(set(side)) != w.n for side in (rising, falling)):
        failures.add("tooth_count")
    if (
        len(tips) != w.n
        or len(roots) != w.n
        or abs(w.tip - pitch - _MODULE) > _LENGTH_TOL
        or abs(w.root - pitch + 1.25 * _MODULE) > _LENGTH_TOL
    ):
        failures.add("radii")
    if max(flank_error, pitch_error, edge_bound) > _FLANK_TOL or len(flanks) != 2 * w.n:
        failures.add("profile")
    return {
        "id": w.name,
        "teeth": w.n,
        "outline_teeth": len(rising),
        "root_radius": w.root,
        "pitch_radius": pitch,
        "tip_radius": w.tip,
        "max_flank_error": flank_error,
        "flank_edge_bound": edge_bound,
        "max_pitch_error": pitch_error,
    }


def _patch(w, rotation, side, distance, other_tip):
    """Yield triangles of the polygon fan that can reach the other tip disk.

    The x axis is the line of centers. In each wheel's inward-facing coordinates
    the lens lies entirely beyond x = distance - other_tip. Use that plane to
    bound the angular search, then the y extent of each candidate in the lens.
    """
    cut = distance - other_tip
    angle = rotation if side == 1 else rotation - pi
    start = w.angles[0]
    if cut > 0:
        span = acos(min(1.0, cut / w.tip))
        middle = start + (-angle - start) % tau
        left = bisect_left(w.angles, middle - span) - 1
        right = bisect_right(w.angles, middle + span)
        size = len(w.points)
        if middle - span < start:
            left = bisect_left(w.angles, middle - span + tau) - 1 - size
        if middle + span >= start + tau:
            right = size + bisect_right(w.angles, middle + span - tau)
    else:
        left, right = 0, len(w.points)
    origin = 0.0 if side == 1 else distance
    c, s = cos(rotation), sin(rotation)
    previous = None
    for i in range(left, right + 1):
        x, y = w.points[i % len(w.points)]
        point = (origin + x * c - y * s, x * s + y * c)
        if previous is not None:
            a, b = previous, point
            ax, ay = a
            bx, by = b
            near = min(ax, bx) if side == -1 else distance - max(ax, bx)
            if near < other_tip and (ax - origin) * by - (bx - origin) * ay > _EPS:
                # Intersect the radial rays with the cut for a tighter y box.
                low, high = min(ay, by, 0), max(ay, by, 0)
                if cut > 0 and (ax - origin) * side > 0 and (bx - origin) * side > 0:
                    scale = min(1.0, cut / max(abs(ax - origin), abs(bx - origin)))
                    low, high = (
                        min(ay, by, ay * scale, by * scale),
                        max(ay, by, ay * scale, by * scale),
                    )
                yield low, high, ((origin, 0.0), a, b)
        previous = point


def _separated(first, second):
    # Separating axis test on the three outward normals of a CCW triangle.
    # Boundary-only contact has zero area and is not interference.
    (x1, y1), (x2, y2), (x3, y3) = second
    for i, (x, y) in enumerate(first):
        u, v = first[i - 1]
        dx, dy = x - u, y - v
        if (
            dx * (y1 - y) - dy * (x1 - x) <= _EPS
            and dx * (y2 - y) - dy * (x2 - x) <= _EPS
            and dx * (y3 - y) - dy * (x3 - x) <= _EPS
        ):
            return True
    return False


def _overlap(a, b, angle_a, angle_b, distance):
    if distance >= a.tip + b.tip:
        return False
    right = list(_patch(b, angle_b, -1, distance, a.tip))
    for low, high, first in _patch(a, angle_a, 1, distance, b.tip):
        for bottom, top, second in right:
            if high <= bottom or top <= low:
                continue
            if not _separated(first, second) and not _separated(second, first):
                return True
    return False


def _pair(a, b, failures):
    dx, dy = b.center[0] - a.center[0], b.center[1] - a.center[1]
    distance = hypot(dx, dy)
    nominal = a.pitch + b.pitch
    if dx <= 0 or abs(distance - nominal) > _LENGTH_TOL:
        failures.add("centers")

    # Length of contact along the common base tangent, in base pitches.
    base_sum = nominal * cos(_PRESSURE)
    path = sum(sqrt(max(0, w.tip**2 - (w.pitch * cos(_PRESSURE)) ** 2)) for w in (a, b))
    contact = (path - sqrt(max(0, distance**2 - base_sum**2))) / (pi * _MODULE * cos(_PRESSURE))
    if distance < base_sum or contact < 1:
        failures.add("contact_ratio")
    if abs(a.n * a.omega + b.n * b.omega) > _ANGLE_TOL * max(a.n, b.n):
        failures.add("kinematics")

    bearing = atan2(dy, dx)
    hits = 0
    first_hit = None
    max_error = 0.0
    # Cover up to one tooth period without extrapolating beyond the stroke.
    times = [i / (_FRAMES - 1) for i in range(_FRAMES)]
    if a.omega:
        period = min(1.0, tau / (a.n * abs(a.omega)))
        times.extend(period * i / _PERIOD_STEPS for i in range(_PERIOD_STEPS + 1))
    for time in times:
        angle_a = a.phase + a.omega * time - bearing
        angle_b = b.phase + b.omega * time - bearing
        # Opposing rays point at angles 0 and pi. Their tooth coordinates
        # must sum to a half integer throughout the roll, including odd gears.
        position = (-a.n * angle_a + b.n * (pi - angle_b)) / tau
        max_error = max(max_error, abs(remainder(position - 0.5, 1.0)))
        if _overlap(a, b, angle_a, angle_b, distance):
            hits += 1
            if first_hit is None:
                first_hit = time
    if max_error > _PHASE_TOL:
        failures.add("phase")
    if hits:
        failures.add("interference")
    return {
        "pair": [a.name, b.name],
        "center_distance": distance,
        "expected_distance": nominal,
        "contact_ratio": contact,
        "max_phase_error": max_error,
        "frames_checked": _FRAMES,
        "period_samples": len(times) - _FRAMES,
        "mesh_checks": len(times),
        "interference_samples": hits,
        "first_interference_time": first_hit,
    }


def _inspect(plan, failures):
    goal = plan["goal"]
    numerator, denominator = goal["ratio"]
    lower, upper = goal["min_driver"], goal["max_driver"]
    bounds = (numerator, denominator, lower, upper)
    if any(type(n) is not int or n <= 0 for n in bounds) or goal["direction"] not in (
        "same",
        "opposite",
    ):
        raise ValueError("goal")
    if abs(_number(plan["module"]) - _MODULE) > _EPS:
        failures.add("module")
    turns = _number(plan["turns"])
    if len(plan["wheels"]) not in (2, 3):
        raise ValueError("sequence")
    wheels = [_Wheel.read(data) for data in plan["wheels"]]
    driver, output = wheels[0], wheels[-1]
    ids = ["driver", "idler", "output"] if len(wheels) == 3 else ["driver", "output"]
    if [w.name for w in wheels] != ids:
        failures.add("sequence")
    if any(not 18 <= w.n <= 84 for w in wheels):
        failures.add("teeth")
    if not lower <= driver.n <= upper:
        failures.add("driver_teeth")
    if any(abs(w.center[1]) > _LENGTH_TOL for w in wheels):
        failures.add("centers")
    if (
        turns <= 0
        or abs(driver.omega - tau * turns) > _ANGLE_TOL
        or any(not w.omega for w in wheels)
    ):
        failures.add("kinematics")

    direction = "same" if driver.omega * output.omega > 0 else "opposite"
    if direction != goal["direction"] or (direction == "same") != (len(wheels) == 3):
        failures.add("direction")
    divisor = gcd(driver.n, output.n)
    ratio = [output.n // divisor, driver.n // divisor]
    speed_ratio = _number(abs(driver.omega / output.omega)) if output.omega else None
    if (
        output.n * denominator != driver.n * numerator
        or speed_ratio is None
        or abs(abs(driver.omega) - abs(output.omega) * numerator / denominator) > _ANGLE_TOL
    ):
        failures.add("ratio")

    def extent(axis):
        return max(w.center[axis] + w.tip for w in wheels) - min(
            w.center[axis] - w.tip for w in wheels
        )

    width, height = extent(0), extent(1)
    max_width, max_height = _number(goal["max_width"]), _number(goal["max_height"])
    # Each end of the envelope carries its own radial rounding error.
    if width > max_width + 2 * _LENGTH_TOL:
        failures.add("width")
    if height > max_height + 2 * _LENGTH_TOL:
        failures.add("height")

    outlines = [_outline(w, failures) for w in wheels]
    pairs = [_pair(a, b, failures) for a, b in itertools.pairwise(wheels)]
    return {
        "ratio": ratio,
        "speed_ratio": speed_ratio,
        "direction": direction,
        "width": width,
        "height": height,
        "wheels": outlines,
        "pairs": pairs,
        "frames_checked": _FRAMES,
        "mesh_checks": sum(p["mesh_checks"] for p in pairs),
        "limits": {
            "module": _MODULE,
            "pressure_angle_degrees": 20,
            "ratio": [numerator, denominator],
            "direction": goal["direction"],
            "teeth": [18, 84],
            "driver_teeth": [lower, upper],
            "max_width": max_width,
            "max_height": max_height,
            "min_contact_ratio": 1.0,
            "length_tolerance": _LENGTH_TOL,
            "envelope_tolerance": 2 * _LENGTH_TOL,
            "phase_tolerance_pitches": _PHASE_TOL,
            "angle_tolerance": _ANGLE_TOL,
            "flank_tolerance": _FLANK_TOL,
            "period_steps": _PERIOD_STEPS,
        },
    }


def inspect(plan: dict) -> dict:
    """Return JSON diagnostics. Times are fractions of the frame 1 to 96 interval."""
    failures = set()
    try:
        report = _inspect(plan, failures)
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        code = str(exc)
        failures.add(code if code in {"profile", "teeth", "sequence", "goal"} else "schema")
        report = {"frames_checked": 0, "mesh_checks": 0}
    return {"passed": not failures, "failures": sorted(failures), **report}
