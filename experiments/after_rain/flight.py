"""One continuous high-speed take sampled by four cameras.

Dimensions are in millimetres. Angles are in degrees until sent to Blender.
The release uses a slow camera clock. This is a motion design, not CFD.
"""

import math
from dataclasses import dataclass
from itertools import pairwise

RELEASE = 181
PERIOD = 19.0
SHOTS = ((1, 48, "Shelter"), (49, 104, "Camouflage"), (105, 168, "Blue"), (169, 240, "Departure"))


def frames(shot):
    a, b, _ = SHOTS[shot - 1]
    return range(max(a - 4, 1), min(b + 4, 240) + 1)


def ramp(t, a, b):
    if not b > a:
        raise ValueError("empty interval")
    t = max(0, min(1, (t - a) / (b - a)))
    return t * t * (3 - 2 * t)


def dwell(t, points):
    if t <= points[0][0]:
        return points[0][1]
    for (a, x), (b, y) in pairwise(points):
        if t <= b:
            return x + (y - x) * ramp(t, a, b)
    return points[-1][1]


def stroke(frame, side):
    if side not in (-1, 1):
        raise ValueError("wing side")
    t = frame - RELEASE
    if t <= 0:
        settled = dwell(
            frame,
            (
                (-4, 84.0),
                (19, 81.8),
                (34, 83.0),
                (38, 81.3),
                (41, 82.3),
                (52, 81.4),
                (68, 78.9),
                (86, 82.6),
                (109, 80.8),
                (115, 78.9),
                (140, 9.2),
                (149, 18.8),
                (164, 12.3),
                (172, 12.9),
                (181, 81.0),
            ),
        )
        return settled + side * (0.56 + 0.34 * math.sin(0.185 * t)) * (1 - ramp(t, -9, 0))
    phase = math.tau * t / PERIOD
    # The mid-stroke speeds up as the distal membrane falls behind.
    p = phase - 0.115 * math.sin(2 * phase)
    pitch = 24.5 + 56.5 * math.cos(p)
    return pitch + side * 2.1 * math.sin(phase) * ramp(t, 0, 8)


@dataclass(frozen=True)
class Stroke:
    angle: float
    bend: float
    cup: float
    twist: float


def shape(frame, side):
    """Command the hinge and three small deflections expressed in mm."""
    angle = stroke(frame, side)
    omega = math.radians(stroke(frame + 0.1, side) - stroke(frame - 0.1, side)) / 0.2
    impulse = -0.39 * 60 * omega
    wing = math.radians(angle)
    return Stroke(
        angle,
        impulse + 0.31 * math.cos(wing),
        2.2 + 1.1 * math.sin(wing),
        -0.38 * impulse + 0.47 * math.sin(frame * 0.17 + side),
    )


def plant(frame):
    """A flexible petiole, with a small preparatory load and damped recoil."""
    f = frame
    shake = max(0, f - RELEASE)
    recoil = 2.6 * math.exp(-0.056 * shake) * math.sin(0.361 * shake)
    pressure = ramp(f, 174, 181) * (1 - ramp(f, 181, 188))
    wind = 0.55 * math.sin((f - 12) * 0.069) + 0.37 * math.sin(0.115 * f - 0.67)
    return (
        (wind * 0.86, wind * 0.55, wind + 0.88 * recoil - 1.3 * pressure + 2 * ramp(f, 181, 189)),
        (
            wind * 0.45 + 0.73 * recoil - pressure,
            0.48 * math.sin(f * 0.066) - 0.15 * recoil,
            wind * 0.7,
        ),
    )


def ascent(frame):
    """Takeoff relative to the moving leaf. Feet remain planted until release."""
    t = max(0, frame - RELEASE)
    if t == 0:
        return ((0.0, 0.0, 11.0), (0.0, 0.0, 0.0))
    # Velocity grows continuously from rest over about the first 25 ms.
    launch = t - 2.35 * (1 - math.exp(-t / 2.35))
    lift = math.tau * t / PERIOD
    drift = ramp(t, 0, 9)
    bank = ramp(t, 6, 42)
    x = 0.065 * launch * launch + drift * 2.7 * math.sin(lift * 0.75)
    y = 4.1 * launch + 0.048 * launch * launch
    z = 11 + 5.0 * launch + drift * (2.4 * math.sin(lift - 1.0) - 1.8 * math.sin(lift * 2))
    pitch = drift * (21 - 9 * bank + 6 * math.sin(lift - 1.2))
    roll = drift * (10 * bank + 3.1 * math.sin(lift * 0.76))
    yaw = drift * (-19 * bank + 2.7 * math.sin(lift))
    return ((x, y, z), (pitch, roll, yaw))


def ticks():
    """Extra controls around the fast release bracket the shutter samples."""
    yield from range(-4, 171)
    for i in range(171 * 4, 245 * 4 + 1):
        yield i / 4
