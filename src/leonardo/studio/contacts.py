"""Kinematic evidence from reopened, evaluated meshes, in metres and seconds.

A pass means consistency with the stated model at frame centres. The observer
doesn't see support meshes, subframes, mass or the orientation of a sphere.
Neither a fitted surface nor an overlap of boxes proves mesh contact.
"""

from itertools import combinations, groupby, pairwise
from math import asin, cos, dist, hypot, isfinite, pi, sin, sqrt
from statistics import mean, median
from typing import NamedTuple

_GRAVITY = 9.80665  # standard gravity, m/s²
_MM = 0.001


class _Pose(NamedTuple):
    x: float
    y: float
    z: float
    width: float
    depth: float
    height: float

    @property
    def center(self):
        return self[:3]

    @property
    def bottom(self):
        return self.z - self.height / 2


def _pose(bounds):
    if (
        not isinstance(bounds, (list, tuple))
        or len(bounds) != 6
        or not all(type(v) in (int, float) and isfinite(v) for v in bounds)
    ):
        raise ValueError("Expected six finite world bounds")
    lo, hi = bounds[:3], bounds[3:]
    sizes = [b - a for a, b in zip(lo, hi)]
    if min(sizes) <= 0:
        raise ValueError("Empty or inverted world bounds")
    return _Pose(*(a + s / 2 for a, s in zip(lo, sizes)), *sizes)


def _tracks(geometry, prefix):
    rows = geometry["frames"]
    fps = geometry["fps"]
    if type(fps) not in (int, float) or not isfinite(fps) or fps <= 0:
        raise ValueError("Missing or invalid frame rate")
    if not rows or geometry.get("frame_end", len(rows)) != len(rows):
        raise ValueError("Incomplete frame sequence")
    count = len(rows[0]["heroes"])
    if geometry.get("hero_count", count) != count:
        raise ValueError("Missing hero observations")
    indices = range(1, count + 1)
    if prefix == "Rebound":
        if not 1 <= count <= 3:
            raise ValueError("Expected one to three rebound balls")
        # The middle pad carries a solo ball, the outer two carry a pair.
        indices = {1: (2,), 2: (1, 3), 3: (1, 2, 3)}[count]
    if prefix == "Roller" and count > 2:
        raise ValueError("Expected one or two rollers")
    tracks = {f"Hero.{prefix} {i}": [] for i in indices}
    for number, row in enumerate(rows, 1):
        if row.get("frame") != number or row.get("error"):
            raise ValueError(f"Missing or invalid frame {number}")
        if not tracks or row["heroes"].keys() != tracks.keys():
            raise ValueError(f"Incomplete or unexpected {prefix} meshes at frame {number}")
        for name, poses in tracks.items():
            poses.append(_pose(row["heroes"][name]["world_bounds"]))
    return fps, tracks


def _check(checks, name, subject, ok, frame=None, **data):
    status = "inconclusive" if ok is None else "pass" if ok else "fail"
    row = dict(check=name, subject=subject, status=status, **data)
    if frame is not None:
        row["frame"] = frame
    checks.append(row)


def _limit(checks, name, subject, errors, tolerance):
    i, worst = max(enumerate(errors), key=lambda item: item[1])
    _check(checks, name, subject, worst <= tolerance, i + 1, error_m=worst, tolerance_m=tolerance)


def _spheres(checks, tracks):
    radii = {}
    for name, poses in tracks.items():
        # Rotating a tessellated sphere changes its extrema slightly.
        diameter = median(max(p[3:]) for p in poses)
        radii[name] = diameter / 2
        _limit(
            checks,
            "constant spherical extents",
            name,
            (max(abs(v - diameter) for v in p[3:]) for p in poses),
            0.003 * diameter,
        )
        _limit(checks, "fixed lane", name, (abs(p.y - poses[0].y) for p in poses), _MM)
    for left, right in combinations(tracks, 2):
        _limit(
            checks,
            "sphere penetration",
            [left, right],
            (
                max(0, radii[left] + radii[right] - dist(a.center, b.center))
                for a, b in zip(tracks[left], tracks[right])
            ),
            2 * _MM,
        )
    return radii


def _bounce(checks, name, poses, fps, radius):
    _limit(checks, "vertical path", name, (abs(p.x - poses[0].x) for p in poses), _MM)
    z = [p.z - radius for p in poses]
    # Second differences of a ballistic arc are -g dt². A velocity jump
    # between samples splits its excess across the two neighbouring stencils
    # in proportion to the time on each side of the impact.
    step = _GRAVITY / fps**2
    excess = {i: z[i + 1] - 2 * z[i] + z[i - 1] + step for i in range(1, len(z) - 1)}
    tol = 0.12 / fps**2
    # Estimate gravity before testing it. Reversals are sparse outliers in
    # resolved flights, so use the median of all observed second differences.
    acceleration = [(2 * z[i] - z[i - 1] - z[i + 1]) * fps**2 for i in excess]
    gravity = median(acceleration) if acceleration else None
    resolved = sum(abs(a - gravity) <= 0.12 for a in acceleration)
    measurable = resolved >= 3 and max(z) - min(z) > 2 * _MM
    _check(
        checks,
        "free fall",
        name,
        abs(gravity - _GRAVITY) <= 0.12 if measurable else None,
        samples=resolved,
        gravity_m_s2=gravity if measurable else None,
        expected_m_s2=_GRAVITY,
        tolerance_m_s2=0.12,
    )
    if not excess:
        return
    i = min(excess, key=excess.get)
    _check(
        checks,
        "no downward impulse",
        name,
        excess[i] >= -tol,
        i + 1,
        min_acceleration_m_s2=excess[i] * fps**2 - _GRAVITY,
    )
    hits = []
    unresolved = []
    for impulse, indices in groupby(excess, lambda i: excess[i] > tol):
        if not impulse:
            continue
        run = list(indices)
        i, j = run[0], run[-1]
        if len(run) > 2:
            unresolved.append((i, j))
            continue
        if i == 1 or j == len(z) - 2:
            continue  # The other half of an impulse may be outside the take.
        jump = sum(excess[k] for k in run)
        u = (j - i) * excess[j] / jump
        incoming = (z[i] - z[i - 1] - step * (0.5 + u)) * fps
        outgoing = incoming + jump * fps
        level = z[i] + u * (z[i] - z[i - 1]) - step * u * (1 + u) / 2
        hits.append(
            {
                "frame": i + 1 + u,
                "support_z_m": level,
                "incoming_m_s": incoming,
                "outgoing_m_s": outgoing,
            }
        )
    _check(checks, "resolved rebounds", name, True if hits else None, impacts=hits)
    if hits:
        floor = median(h["support_z_m"] for h in hits)
        for h in hits:
            a, b = h["incoming_m_s"], h["outgoing_m_s"]
            _check(
                checks,
                "passive reversal",
                name,
                a < 0 < b <= -a + 0.03,
                h["frame"],
                incoming_m_s=a,
                outgoing_m_s=b,
            )
            if abs(h["support_z_m"] - floor) > 2 * _MM:
                _check(
                    checks,
                    "common rebound level",
                    name,
                    False,
                    h["frame"],
                    support_z_m=h["support_z_m"],
                    median_m=floor,
                )
        _limit(checks, "above inferred support", name, (max(0, floor - v) for v in z), 2 * _MM)
    for i, j in unresolved:
        # Rapid rebounds eventually alias into continuous support. They cannot
        # be counted individually. A sustained force aloft is a counterexample.
        near_floor = hits and max(abs(v - floor) for v in z[i : j + 1]) < step
        if near_floor:
            _check(
                checks,
                "near inferred support",
                name,
                True,
                i + 1,
                end_frame=j + 1,
                note="Individual rebounds unresolved at this frame rate",
            )
        else:
            _check(
                checks,
                "sustained upward force",
                name,
                False if max(z) - min(z) > 2 * _MM else None,
                i + 1,
                end_frame=j + 1,
            )


def _arc(checks, name, poses, fps, rolling, active):
    """Fit the circle by regressing squared distance on centred x and z."""
    x, z = mean(p.x for p in poses), mean(p.z for p in poses)
    offsets = [(p.x - x, p.z - z) for p in poses]
    xx = sum(a * a for a, b in offsets)
    zz = sum(b * b for a, b in offsets)
    xz = sum(a * b for a, b in offsets)
    det = xx * zz - xz * xz
    if len(poses) < 6 or det <= 1e-8 * (xx + zz):
        _check(
            checks,
            "circular path",
            name,
            False if xx > 0.05 and len(poses) >= 6 else None,
            reason="Insufficient measurable curvature",
        )
        return
    sx = sum(a * (a * a + b * b) for a, b in offsets) / 2
    sz = sum(b * (a * a + b * b) for a, b in offsets) / 2
    cx = x + (sx * zz - sz * xz) / det
    cz = z + (sz * xx - sx * xz) / det
    r = mean(hypot(p.x - cx, p.z - cz) for p in poses)
    _limit(
        checks,
        "fixed circular path",
        name,
        (abs(hypot(p.x - cx, p.z - cz) - r) for p in poses),
        _MM,
    )
    _check(
        checks,
        "centre above arc",
        name,
        cz > max(p.z for p in poses),
        radius_m=r,
        centre_xz_m=[cx, cz],
    )
    # Project acceleration onto the unit tangent. The radial constraint
    # force drops out. A rolling uniform ball adds I/(mr²) = 2/5 to inertia.
    inertia = 1.4 if rolling else 1
    samples = []
    for i in range(1, len(poses) - 1):
        if not all(active[i - 1 : i + 2]):
            continue
        a, b, c = poses[i - 1 : i + 2]
        s = (b.x - cx) / r
        t = (cz - b.z) / r
        force = inertia * fps**2 * ((a.x - 2 * b.x + c.x) * t + (a.z - 2 * b.z + c.z) * s)
        samples.append((i, s, force))
    weight = sum(s * s for _, s, _ in samples)
    if weight < 0.03 or len(samples) < 3:
        _check(checks, "tangential gravity", name, None, samples=len(samples))
        return
    gravity = -sum(s * f for _, s, f in samples) / weight
    error, i = max((abs(f + _GRAVITY * s), i) for i, s, f in samples)
    _check(
        checks,
        "tangential gravity",
        name,
        error < 0.15 and abs(gravity - _GRAVITY) < 0.3,
        i + 1,
        gravity_m_s2=gravity,
        peak_residual_m_s2=error,
        samples=len(samples),
    )


def _cradle(checks, tracks, fps, radii):
    names = list(tracks)
    if len(names) < 3:
        _check(checks, "cradle", names, None, reason="Missing middle bobs")
        return
    for name in names[1:-1]:
        fixed = tracks[name][0].center
        _limit(
            checks, "stationary middle", name, (dist(p.center, fixed) for p in tracks[name]), _MM
        )
    for a, b in pairwise(names[1:-1]):
        _limit(
            checks,
            "touching middle",
            [a, b],
            (abs(q.x - p.x - radii[a] - radii[b]) for p, q in zip(tracks[a], tracks[b])),
            2 * _MM,
        )
    gaps = []
    for side, name, neighbor in [(-1, names[0], names[1]), (1, names[-1], names[-2])]:
        rest = tracks[neighbor][0]
        poses = tracks[name]
        gap = [side * (p.x - rest.x) - radii[name] - radii[neighbor] for p in poses]
        gaps.append(gap)
        moving = [g > 2 * _MM for g in gap]
        _limit(
            checks,
            "outward swing from contact",
            name,
            (
                max(-g, rest.z - p.z, abs(p.z - rest.z) if not m else 0)
                for p, g, m in zip(poses, gap, moving)
            ),
            2 * _MM,
        )
        _arc(checks, name, poses, fps, False, moving)
    ref = tracks[names[1]][0]
    for name, poses in tracks.items():
        _limit(
            checks,
            "aligned cradle",
            name,
            (max(abs(p.y - ref.y), abs(p.z - ref.z) if name in names[1:-1] else 0) for p in poses),
            2 * _MM,
        )
    _limit(checks, "one active end", names, (min(a, b) for a, b in zip(*gaps)), 2 * _MM)
    # Extrapolate the last incoming and first outgoing increments to the
    # touching configuration. The two fractions must fill the elapsed time.
    transfers = 0
    motion = [
        (i, side)
        for i, values in enumerate(zip(*gaps))
        for side, g in enumerate(values)
        if g > 2 * _MM
    ]
    for (i, a), (j, b) in pairwise(motion):
        if a == b:
            if j > i + 1:
                _check(checks, "alternating ends", names, False, i + 1, end_frame=j + 1)
            continue
        if i == 0 or j == len(gaps[0]) - 1:
            continue
        incoming = gaps[a][i - 1] - gaps[a][i]
        outgoing = gaps[b][j + 1] - gaps[b][j]
        dt = gaps[a][i] / incoming + gaps[b][j] / outgoing if min(incoming, outgoing) > 0 else None
        ok = dt is not None and abs(dt - (j - i)) < 0.12 and outgoing <= 1.08 * incoming
        _check(
            checks,
            "impulse transfer",
            names,
            ok,
            i + 1,
            end_frame=j + 1,
            estimated_interval_frames=dt,
            incoming_m_s=incoming * fps,
            outgoing_m_s=outgoing * fps,
        )
        transfers += 1
    if not transfers:
        _check(checks, "impulse transfer", names, None, reason="No bracketed handoff")


def _separation(p, a, q, b, w, h, bevel):
    """Largest separating-axis gap of two rounded tiles in the tipping plane.

    A positive gap disproves contact. Near zero is consistent with face/edge
    contact under the fitted rectangular model, even if world boxes overlap.
    """

    def extent(angle):
        return (w / 2 - bevel) * abs(cos(angle)) + (h / 2 - bevel) * abs(sin(angle)) + bevel

    return max(
        abs((q.x - p.x) * cos(t) - (q.z - p.z) * sin(t)) - extent(t - a) - extent(t - b)
        for t in (a, b, a + pi / 2, b + pi / 2)
    )


def _domino(checks, tracks):
    names = list(tracks)
    if len(names) < 2:
        _check(checks, "impact chain", names, None, reason="Need adjacent tiles")
        return
    # Untipped followers supply the cross-section. With equal corner radii
    # the bevel cancels from X-Z = (H-W)(sin(theta)-cos(theta)).
    upright = tracks[names[-1]][0]
    w, h = upright.width, upright.height
    if h <= w:
        _check(checks, "upright reference", names[-1], None)
        return
    angles = {}
    estimates = []
    for name, poses in tracks.items():
        _limit(
            checks,
            "common support plane",
            name,
            (abs(p.bottom - upright.bottom) for p in poses),
            2 * _MM,
        )
        _limit(
            checks,
            "aligned tiles",
            name,
            (max(abs(p.y - upright.y), abs(p.depth - upright.depth)) for p in poses),
            2 * _MM,
        )
        angles[name] = []
        for p in poses:
            diff = (p.width - p.height) / (h - w)
            a = pi / 4 + asin(max(-1, min(1, diff)) / sqrt(2))
            angles[name].append(a)
            scale = sin(a) + cos(a)
            if scale > 1.1:
                estimates.append(((w + h) * scale - p.width - p.height) / (4 * (scale - 1)))
    bevel = max(0, min(w / 2, median(estimates))) if estimates else 0
    _check(
        checks,
        "rounded tile fit",
        names,
        True if estimates else None,
        thickness_m=w,
        height_m=h,
        estimated_bevel_m=bevel,
    )
    # Allow millimetres for the faceted edge and the inferred bevel.
    arm, base = h - 2 * bevel, w - 2 * bevel
    starts = []
    for name, poses in tracks.items():
        tilt = angles[name]
        starts.append(next((i for i, a in enumerate(tilt) if a > 0.002), None))
        _limit(
            checks,
            "rigid tilt",
            name,
            (
                max(
                    abs(p.width - 2 * bevel - base * cos(a) - arm * sin(a)),
                    abs(p.height - 2 * bevel - arm * cos(a) - base * sin(a)),
                )
                for p, a in zip(poses, tilt)
            ),
            5 * _MM,
        )
        pivots = [p.x + (base * cos(a) - arm * sin(a)) / 2 for p, a in zip(poses, tilt)]
        _limit(checks, "fixed lower edge", name, (abs(x - pivots[0]) for x in pivots), 6 * _MM)
        _limit(
            checks,
            "forward tilt",
            name,
            [0] + [max(0, a - b) * arm for a, b in pairwise(tilt)],
            2 * _MM,
        )
    for i, (left, right) in enumerate(pairwise(names)):
        start = starts[i + 1]
        if start is not None:
            _check(
                checks,
                "ordered onset",
                [left, right],
                starts[i] is not None and starts[i] < start,
                start + 1,
            )
        errors = []
        for j, (p, q) in enumerate(zip(tracks[left], tracks[right])):
            gap = _separation(p, angles[left][j], q, angles[right][j], w, h, bevel)
            # While the follower stands, separation is allowed. Once it
            # tips, the chain must remain in contact in this leaning model.
            errors.append(max(p.x - q.x, abs(gap) if start is not None and j >= start else -gap))
        _limit(checks, "leaning contact", [left, right], errors, 8 * _MM)
    _check(
        checks,
        "impact chain",
        names,
        True if starts[-1] is not None else None,
        first_tilt_frames=[None if i is None else i + 1 for i in starts],
    )


_MODES = {
    "bounce": ("Rebound", "Vertical free fall and passive impacts on inferred horizontal pads"),
    "pendulum": ("Bob", "Planar simple pendulums with a stationary touching middle"),
    "roll": ("Roller", "Uniform solid spheres on inferred circular tracks, assuming no slip"),
    "domino": (
        "Domino",
        "Forward tipping rounded tiles on a common inferred deck, allowing slow motion",
    ),
}


def audit(plan, geometry) -> dict:
    """Check sampled motion independently of the builder and framing verdict.

    Missing observations cannot establish a pass. A measured contradiction
    takes precedence over insufficient duration elsewhere in the take.
    """
    checks = []
    report = {
        "checks": checks,
        "limitations": [
            "Only sampled hero world bounds are observed. Supports and subframe contacts are inferred.",
            "Sphere spin and slip cannot be verified from bounds.",
        ],
    }
    try:
        (mode,) = plan["subjects"]
        if plan.get("family", "kinetic") != "kinetic" or mode not in _MODES:
            raise ValueError("Expected a kinetic shot")
        prefix, model = _MODES[mode]
        report.update(mode=mode, model=model)
        fps, tracks = _tracks(geometry, prefix)
        n = len(geometry["frames"])
        report.update(fps=fps, frames=n)
        if n < 2:
            raise ValueError("Need at least two frames")
        if n < 4:
            _check(checks, "time coverage", mode, None, reason="Too few samples to resolve motion")
        if mode == "domino":
            _domino(checks, tracks)
        else:
            radii = _spheres(checks, tracks)
            if mode == "pendulum":
                _cradle(checks, tracks, fps, radii)
            else:
                for name, poses in tracks.items():
                    if mode == "bounce":
                        _bounce(checks, name, poses, fps, radii[name])
                    else:
                        _arc(checks, name, poses, fps, True, [True] * n)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ArithmeticError) as exc:
        _check(checks, "observer evidence", "frames", None, reason=str(exc))
    failures = [row for row in checks if row["status"] == "fail"]
    missing = [row for row in checks if row["status"] == "inconclusive"]
    report.update(
        status="fail" if failures else "inconclusive" if missing else "pass",
        counterexamples=failures,
        inconclusive=missing,
    )
    return report
