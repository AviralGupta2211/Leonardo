"""Vertical drop on one symmetric mode of a clamped, tensioned square.

All masses and forces are divided by ball mass. Both internal coordinates
point down from the unloaded cloth plane: y is the ball bottom, d the modal
depth at the centre. The gap is d - y. This models centre contact only.
"""

from itertools import groupby, product
from math import ceil, hypot, isfinite
from typing import NamedTuple

_G = 9.81
_RADIUS = 0.12
_START = 0.84

# Search controls for the centre mode, normalized to unit ball mass.
_MASS_RATIOS = (0.10, 0.16, 0.22)
_STIFFNESSES = (240.0, 300.0, 360.0)  # s^-2
_DAMPING_RATES = (10.0, 12.0, 14.0, 16.0, 18.0)  # s^-1


class _Mode(NamedTuple):
    mass_ratio: float
    stiffness_s2: float
    damping_s: float
    slip_speed_m_s: float = 0.45


def _simulate(mode, frames, fps, substeps):
    """Integrate the mode with RK4, splitting steps at contact and lift-off."""
    mass, k, c, slip = mode

    def force(d, u):
        # Linear pretension and smooth sliding friction. Damping saturates at
        # high speeds and dissipates c*u²*slip/hypot(slip,u) at every speed.
        return k * d + c * u * slip / hypot(slip, u)

    def acceleration(d, u):
        restoring = force(d, u)
        return (_G - restoring) / (1 + mass) if touching else -restoring / mass

    def advance(h):
        a1 = acceleration(d, u)
        u2 = u + h * a1 / 2
        a2 = acceleration(d + h * u / 2, u2)
        u3 = u + h * a2 / 2
        a3 = acceleration(d + h * u2 / 2, u3)
        u4 = u + h * a3
        a4 = acceleration(d + h * u3, u4)
        depth = d + h * (u + 2 * u2 + 2 * u3 + u4) / 6
        speed = u + h * (a1 + 2 * a2 + 2 * a3 + a4) / 6
        if touching:
            return depth, speed, depth, speed
        return y + h * (v + _G * h / 2), v + _G * h, depth, speed

    def margin(bottom, _, depth, speed):
        # In contact the normal reaction is (force + mass*g)/(1+mass).
        # Release at its first zero. In flight close the gap under gravity.
        return force(depth, speed) + mass * _G if touching else depth - bottom

    y = _RADIUS - _START
    v = d = u = 0.0
    touching = False
    events = []
    samples = [[_START, d]]
    dt = 1 / (fps * substeps)
    for step in range(1, (frames - 1) * substeps + 1):
        state = advance(dt)
        if margin(*state) < 0:
            lo, hi = 0.0, dt
            for _ in range(32):
                mid = (lo + hi) / 2
                if margin(*advance(mid)) < 0:
                    hi = mid
                else:
                    lo = mid
            y, v, d, u = advance(hi)
            touching = not touching
            events.append((step - 1) * dt + hi)
            if touching:
                # Inelastic normal impulse, conserving momentum. Rebound
                # energy comes from strain stored during compression.
                y = d
                v = u = (v + mass * u) / (1 + mass)
            state = advance(dt - hi)
        y, v, d, u = state
        if step % substeps == 0:
            z = _RADIUS - y
            samples.append([z, _RADIUS - z if touching else d])
    return samples, events


def _cost(mode):
    """Score sampled heights and separations, checking subframe events as well."""
    samples, events = _simulate(mode, 96, 24, 8)
    contacts, flights = [], []
    for touching, group in groupby(samples, lambda row: row[0] - _RADIUS + row[1] < 1e-8):
        if touching:
            contacts.append([d for _, d in group])
        elif contacts:  # omit the initial drop
            flights.append([z - _RADIUS + d for z, d in group])

    dips = [max(run) for run in contacts]
    heights = [max(run) for run in flights]
    sag = _G / mode.stiffness_s2
    residual = max(max(abs(z - _RADIUS + sag), abs(d - sag)) for z, d in samples[-24:])
    rejected = []
    if any(z - _RADIUS < -d for z, d in samples):
        rejected.append("ball below membrane")
    if len(events) != 5 or len(heights) != 2 or len(dips) != 3:
        rejected.append("expected three contacts and two releases")
    elif not (0.16 <= heights[0] < _START - _RADIUS and 0.05 <= heights[1] < 0.6 * heights[0]):
        rejected.append("unclear or non-decreasing rebounds")
    if any(len(run) < 4 for run in flights + contacts):
        rejected.append("undersampled contact or flight")
    if len(dips) != 3 or not (0.30 > dips[0] > dips[1] > dips[2] > sag):
        rejected.append("unresolved or excessive deflection")
    if residual > 0.001 or not 0.02 <= sag <= 0.055:
        rejected.append("unsettled or deep hollow")

    # Squared deviations in units of visually meaningful changes in metres.
    # Rank feasible trials first, then prefer readable arcs, dip and quiet rest.
    first, second = (heights + [0.0, 0.0])[:2]
    rebound = ((first - 0.30) / 0.05) ** 2 + ((second - 0.085) / 0.025) ** 2
    contact = ((max(dips, default=0.0) - 0.20) / 0.04) ** 2
    rest = ((sag - 0.035) / 0.01) ** 2 + (residual / 0.001) ** 2
    return {
        "settings": mode._asdict(),
        "viable": not rejected,
        "rejected": rejected,
        "score": rebound + contact + rest,
        "rebound": rebound,
        "contact": contact,
        "rest": rest,
        "peak_gaps_m": heights,
        "peak_depths_m": dips,
        "rest_error_m": residual,
    }


def _difference(a, b):
    return max(abs(x - y) for row, other in zip(a, b, strict=True) for x, y in zip(row, other))


def solve(frames=96, fps=24) -> dict:
    """Return [ball centre z, cloth depth] in metres at t=(frame-1)/fps.

    Cloth centre z is -depth, including recoil above the unloaded plane.
    Costs rank the same four-second 24 fps shot even for a preview or resample.
    The finest integration supplies the returned frames. Event times alternate
    impact and release, beginning with the first impact.
    """
    if type(frames) is not int or frames < 1:
        raise ValueError("frames must be a positive integer")
    if type(fps) not in (int, float) or not isfinite(fps) or fps <= 0:
        raise ValueError("fps must be a positive finite number")

    grid = product(_MASS_RATIOS, _STIFFNESSES, _DAMPING_RATES)
    costs = sorted(
        (_cost(_Mode(*params)) for params in grid),
        key=lambda row: (not row["viable"], row["score"]),
    )
    winner = costs[0]
    if not winner["viable"]:
        raise ValueError("No feasible cloth mode in search grid")
    mode = _Mode(**winner["settings"])
    n = ceil(192 / fps)
    coarse, _ = _simulate(mode, frames, fps, n)
    medium, _ = _simulate(mode, frames, fps, 2 * n)
    samples, events = _simulate(mode, frames, fps, 4 * n)
    viable = sum(row["viable"] for row in costs)
    first, second = winner["peak_gaps_m"]
    return {
        "samples": samples,
        "settings": mode._asdict(),
        "costs": costs,
        "diagnostic": (
            f"{viable}/{len(costs)} feasible modes at 24 fps over four seconds. "
            f"Peak gaps {first:.3f} and {second:.3f} m. "
            f"Final second within {1000 * winner['rest_error_m']:.3f} mm of equilibrium. "
            "One damped centre mode, inelastic impacts and gravity-only flights. "
            f"Static depth {_G / mode.stiffness_s2:.4f} m. Centre contact only."
        ),
        "convergence": {
            "substeps_per_frame": [n, 2 * n, 4 * n],
            "coarse_to_medium_m": _difference(coarse, medium),
            "medium_to_fine_m": _difference(medium, samples),
            "event_times_s": events,
        },
    }
