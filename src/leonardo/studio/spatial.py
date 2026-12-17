"""Sampled world-space evidence for two opt-in kinetic drafts.

Use the same observer records, units and ballistic tests as contacts, without
assuming a straight tipping plane or including a stationary tail in a fit to
free fall. No builder, plan prose, aggregate motion or render verdict is used.
"""

from itertools import pairwise
from math import atan2, ceil, degrees, dist, hypot
from statistics import median

from .contacts import _GRAVITY, _MM, _bounce, _check, _limit, _spheres, _tracks

_SUPPORT = 2 * _MM


def _settle(checks, name, poses, fps, radius, ground, incomplete):
    z = [p.bottom for p in poses]
    floor = 0.0 if ground else min(z)
    if ground:
        _limit(checks, "above ground", name, (max(0, -v) for v in z), _SUPPORT)

    # Below one frame's gravitational second difference, a complete arc
    # spans fewer than three intervals. Don't count these as resolved hits.
    step = _GRAVITY / fps**2
    resolution = max(_SUPPORT, step)
    end = max((i + 1 for i, v in enumerate(z) if v > floor + resolution), default=0)
    flight = []
    if end >= 3:
        _bounce(flight, name, poses[:end], fps, radius)
        checks.extend(flight)
    else:
        _check(checks, "free fall", name, incomplete, samples=end)
    # The flight test covers only the resolved prefix. Check lateral drift
    # even during an otherwise motionless hold.
    _limit(
        checks, "fixed horizontal position", name, (dist(p[:2], poses[0][:2]) for p in poses), _MM
    )
    hits = [hit for c in flight for hit in c.get("impacts", [])]
    peaks = [h["outgoing_m_s"] ** 2 / (2 * _GRAVITY) for h in hits]
    decreasing = all(a - b > _MM for a, b in pairwise(peaks))
    _check(
        checks,
        "descending rebound heights",
        name,
        decreasing if len(peaks) >= 2 else incomplete,
        minimum_drop_m=_MM,
        fitted_apices_m=peaks,
        flight_frames=end,
        resolution_m=resolution,
    )
    if len(z) > 1:
        _check(checks, "initial descent", name, z[1] < z[0] if z[1] != z[0] else incomplete)
    # Even unresolved contacts can only add upward impulse. Check every
    # second difference omitted from the flight fit, including its boundary.
    start = max(1, end - 1)
    if start < len(z) - 1:
        excess, i = min(
            (z[i + 1] - 2 * z[i] + z[i - 1] + step, i) for i in range(start, len(z) - 1)
        )
        _check(
            checks,
            "landing continuity",
            name,
            excess >= -_MM,
            i + 1,
            excess_m=excess,
            tolerance_m=_MM,
        )
    # Compare the measured resting bottom with impact levels reconstructed
    # *between* samples, not just with the lowest sampled point in flight.
    support = median(h["support_z_m"] for h in hits) if hits else None
    if ground:
        support = 0.0
    if support is not None:
        if not ground:
            _limit(
                checks,
                "inferred support clearance",
                name,
                (max(0, support - h) for h in z),
                _SUPPORT,
            )
        for hit in hits:
            _check(
                checks,
                "impact on support",
                name,
                abs(hit["support_z_m"] - support) <= _SUPPORT,
                hit["frame"],
                support_z_m=support,
                impact_z_m=hit["support_z_m"],
                tolerance_m=_SUPPORT,
            )
    hold = max(4, 1 + ceil(fps / 8))
    if support is not None:
        # Sampling can miss the contacts between two short arcs. Reject
        # persistent hover, or renewed lift after stable support. Single
        # height spikes are covered by the landing continuity check.
        duration = 1 + ceil(fps * (8 * resolution / _GRAVITY) ** 0.5)
        above = on = 0
        rested = False
        for i, value in enumerate(z[end:], start=end):
            if abs(value - support) <= _SUPPORT:
                above = 0
                on += 1
                rested = rested or on >= hold
            else:
                on = 0
                above += 1
                if (rested and above >= 2) or above > 2 * duration:
                    _check(
                        checks,
                        "unresolved support",
                        name,
                        False,
                        i + 1,
                        unsupported_samples=above,
                        after_rest=rested,
                    )
                    break
    tail = z[-hold:]
    resting = (
        support is not None
        and len(tail) == hold
        and max(tail) - min(tail) <= _MM
        and max(abs(v - support) for v in tail) <= _SUPPORT
    )
    _check(
        checks,
        "rest on support",
        name,
        True if resting else incomplete,
        required_frames=hold,
        tail_range_m=max(tail) - min(tail),
        final_bottom_m=z[-1],
        support_z_m=support,
        tolerance_m=_SUPPORT,
    )


def _hook_shape(checks, opening, height):
    steps = [(b.x - a.x, b.y - a.y) for a, b in pairwise(opening)]
    pitch = [hypot(*v) for v in steps]
    turns = [degrees(atan2(x * v - y * u, x * u + y * v)) for (x, y), (u, v) in pairwise(steps)]
    # A hook turns back on itself. Exclude zigzags, discontinuous jumps
    # and isolated reversals. Either handedness and any world yaw are valid.
    bend = abs(sum(turns))
    _check(
        checks,
        "hook layout",
        "domino",
        90 <= bend <= 270
        and sum(map(abs, turns)) - bend <= 30
        and max(map(abs, turns)) <= 90
        and min(pitch) > _SUPPORT
        and max(pitch) < height,
        signed_turns_deg=turns,
        pitch_m=pitch,
    )


def _tilt_error(first, pose, arm, base):
    """Fit a rounded block rotating about its lower leading edge at fixed yaw.

    Along the tipping axis the centre moves half the sum of arm*sin(t)
    and base*(1-cos(t)). The footprint grows by their difference. The
    vertical extent gives a second, independent observation of cos(t).
    """
    dx, dy = abs(pose.x - first.x), abs(pose.y - first.y)
    shift = hypot(dx, dy)
    dw, dd = pose.width - first.width, pose.depth - first.depth
    growth = hypot(dw, dd)
    sine = (shift + growth / 2) / arm
    cosine = 1 + (pose.height - first.height - base * sine) / arm
    return max(
        arm * abs(hypot(sine, cosine) - 1),
        abs(shift - growth / 2 - base * (1 - cosine)),
        hypot(dw - growth * dx / shift, dd - growth * dy / shift) if shift else growth,
    )


def _retreat(progress):
    peak = 0.0
    for d in progress:
        peak = max(peak, d)
        yield peak - d


def _hook(checks, tracks, incomplete):
    if len(tracks) < 4:
        raise ValueError("Need enough adjacent tiles to resolve a bend")
    opening = [poses[0] for poses in tracks.values()]
    height = median(p.height for p in opening[1:])
    deck = median(p.bottom for p in opening)
    _hook_shape(checks, opening, height)
    # The terminal quarter turn exposes the core dimensions even with
    # unknown bevel and yaw. Only use this fit once it has landed flat.
    last_name = next(reversed(tracks))
    terminal = tracks[last_name][-1]
    growth = dist(terminal[3:5], opening[-1][3:5])
    shift = dist(terminal[:2], opening[-1][:2])
    arm, base = shift + growth / 2, shift - growth / 2
    error = abs(growth + terminal.height - height)
    flat = (
        terminal.height < 0.25 * height
        and error <= 0.01 * height
        and 0 < base <= terminal.height + _SUPPORT
    )
    _check(
        checks,
        "flat terminal tile",
        last_name,
        True if flat else incomplete,
        error_m=error,
        tolerance_m=0.01 * height,
        final_height_m=terminal.height,
    )
    starts = []
    for i, (name, poses) in enumerate(tracks.items()):
        first, last = poses[0], poses[-1]
        _limit(checks, "common deck", name, (abs(p.bottom - deck) for p in poses), _SUPPORT)
        if i:
            _check(
                checks,
                "upright follower",
                name,
                abs(first.height - height) <= _SUPPORT,
                height_m=first.height,
                reference_m=height,
            )
        travel = [dist(p[:2], first[:2]) for p in poses]
        start = next((j for j, d in enumerate(travel) if d > _SUPPORT), None)
        starts.append(start)
        # Detect reorientation or shrinking in place before a measurable tilt.
        _limit(
            checks,
            "stationary before tipping",
            name,
            (dist(p[3:], first[3:]) for p in poses[:start]),
            3 * _SUPPORT,
        )
        if start is None:
            continue
        if flat:
            _limit(
                checks,
                "rigid tip",
                name,
                (_tilt_error(first, p, arm, base) for p in poses),
                6 * _MM,
            )
        _limit(checks, "no retreat", name, _retreat(travel), _SUPPORT)
        dx, dy = last.x - first.x, last.y - first.y
        if travel[-1] > _SUPPORT:
            # Reflection through the opening centre preserves both radial
            # travel and collinearity. Project onto the oriented tipping axis.
            progress = (((p.x - first.x) * dx + (p.y - first.y) * dy) / travel[-1] for p in poses)
            _limit(checks, "signed progress", name, _retreat(progress), _SUPPORT)
            _limit(
                checks,
                "fixed tipping direction",
                name,
                (abs((p.x - first.x) * dy - (p.y - first.y) * dx) / travel[-1] for p in poses),
                _SUPPORT,
            )
        # The last tile should continue along the incoming path.
        a, b = (first, opening[i + 1]) if name != last_name else (opening[i - 1], first)
        toward = dx * (b.x - a.x) + dy * (b.y - a.y)
        _check(checks, "along the row", name, toward >= 0.7 * travel[-1] * dist(a[:2], b[:2]))
        growth = hypot(last.width - first.width, last.depth - first.depth)
        intermediate = any(0.1 * travel[-1] < d < 0.9 * travel[-1] for d in travel)
        tipped = (
            intermediate
            and travel[-1] > 0.2 * height
            and growth > 0.25 * height
            and last.height < 0.8 * height
        )
        _check(
            checks,
            "tile tipped",
            name,
            True if tipped else incomplete,
            travel_m=travel[-1],
            final_height_m=last.height,
            footprint_change_m=growth,
            intermediate_pose=intermediate,
        )
    _handoffs(checks, tracks, starts, incomplete)


def _handoffs(checks, tracks, starts, incomplete):
    for (a, b), (left, right) in zip(pairwise(tracks), pairwise(starts)):
        if right is None:
            continue
        _check(checks, "ordered onset", [a, b], left is not None and left < right, right + 1)
        # Compare with the follower's standing footprint. Overlap alone
        # cannot prove contact around a bend, and a delayed start may
        # leave the predecessor already stationary. Allow two samples.
        p, q = tracks[a][right], tracks[b][0]
        previous = tracks[a][max(0, right - 2)]
        advance = dist(p[:2], previous[:2])
        _check(
            checks,
            "moving predecessor",
            [a, b],
            advance > _SUPPORT,
            right + 1,
            travel_m=advance,
            threshold_m=_SUPPORT,
        )
        gap = max(
            abs(p.x - q.x) - (p.width + q.width) / 2, abs(p.y - q.y) - (p.depth + q.depth) / 2, 0
        )
        _check(
            checks,
            "reach at handoff",
            [a, b],
            gap <= _SUPPORT,
            right + 1,
            gap_m=gap,
            tolerance_m=_SUPPORT,
        )
    _check(
        checks,
        "cascade coverage",
        "domino",
        True if None not in starts else incomplete,
        first_motion_frames=[None if i is None else i + 1 for i in starts],
    )


def audit(plan, geometry) -> dict:
    """Audit only explicit hook and settle variants of a validated plan."""
    checks = []
    report = {
        "checks": checks,
        "limitations": [
            "Sampled hero bounds cannot establish mesh contact, subframe motion or exact orientation.",
            "Camera composition, color, materials and support meshes are outside this audit.",
            "One second is the minimum for a pass. Missing end states fail from two seconds onward.",
        ],
    }
    try:
        (mode,) = plan["subjects"]
        effect, prefix = {"domino": ("hook", "Domino"), "bounce": ("settle", "Rebound")}[mode]
        if (
            plan.get("family", "kinetic") != "kinetic"
            or plan.get("effects", {}).get(effect) is not True
        ):
            raise ValueError("Expected an opted-in kinetic draft")
        fps, tracks = _tracks(geometry, prefix)
        n = len(geometry["frames"])
        report.update(mode=mode, effect=effect, fps=fps, frames=n)
        if geometry.get("family", "kinetic") != "kinetic":
            raise ValueError("Expected kinetic observations")
        if geometry.get("frame_start", 1) != 1 or geometry.get("frame_step", 1) != 1:
            raise ValueError("Expected consecutive samples starting at frame one")
        # A short preview may end before later handoffs or impacts. Keep
        # observed contradictions, but don't infer the missing end state.
        incomplete = None if n < 2 * fps else False
        if n < fps or n < 4:
            _check(
                checks, "time coverage", mode, None, reason="Less than one second or four frames"
            )
        if effect == "hook":
            report["limitations"].append(
                "The fit assumes equal upright rounded tiles. Box overlap cannot prove impulse transfer."
            )
            _hook(checks, tracks, incomplete)
        else:
            if plan.get("count", len(tracks)) != len(tracks):
                raise ValueError("Ball count disagrees with plan")
            report["limitations"].append(
                "Spin is unobservable. Rapid final rebounds may be unresolved. Pad height is inferred."
            )
            ground = plan.get("art", {}).get("bare_ground", False)
            radii = _spheres(checks, tracks)
            for name, poses in tracks.items():
                _settle(checks, name, poses, fps, radii[name], ground, incomplete)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ArithmeticError) as exc:
        _check(checks, "observer evidence", "frames", None, reason=str(exc))
    failures = [c for c in checks if c["status"] == "fail"]
    missing = [c for c in checks if c["status"] == "inconclusive"]
    report.update(
        status="fail" if failures else "inconclusive" if missing else "pass",
        counterexamples=failures,
        inconclusive=missing,
    )
    return report
