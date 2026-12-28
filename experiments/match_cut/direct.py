"""An eyeline-preserving cutaway after impact. Coordinates are mm or HD pixels."""

from math import cos, exp, isfinite, radians, sin

LIVE_COUNT = 142
LAST = 129
DETAIL = 27
FIRST = 32
SECOND = 59
BEFORE = 28


def movement(t):
    """Use a smooth travelling head. One secondary oscillation continues the stroke."""
    if not isfinite(t) or not -2 <= t <= 30:
        raise ValueError("invalid camera sample")
    u = (t - 1) / 26
    near = sin(u * 3.141592653589793) ** 2
    # In the live-action view the ruby sits above the brass datum. Preserve
    # gaze location on the way in and out while revealing depth in the middle.
    target = (1416 + 3 * u - 335 * near, 638 - 95 * near)
    gate = 27.4 - 2.1 * u - 10.2 * near
    azimuth = radians(-10 + 19 * u)
    angle = radians(18 + 4 * u + 24 * near)
    distance = gate * 85 / 36
    xyz = (
        distance * cos(angle) * sin(azimuth),
        -distance * cos(angle) * cos(azimuth),
        1.38 + distance * sin(angle),
    )
    stroke = 0.978 + 0.09 * exp(-0.115 * t) * sin(0.83 * t - 1.1)
    return xyz, target, stroke, u


def edit(version):
    """Return all source addresses. Keep the immediate and delayed explanations distinct."""
    source = [("Live", i) for i in range(1, LAST + 1)]
    if version == "After":
        source[FIRST - 1 : SECOND - 1] = [("Detail", i) for i in range(1, DETAIL + 1)]
    elif version == "Before":
        source[BEFORE - 1 : BEFORE - 1] = [("Detail", i) for i in range(5, 45)]
    else:
        raise ValueError("unknown edit")
    return source


def cues(version, live):
    edit(version)
    if list(map(tuple, live)) != [
        (28, "press"),
        (65, "release"),
        (103, "press"),
        (106, "release"),
        (120, "press"),
        (123, "release"),
    ]:
        raise ValueError("incompatible live contact")
    if version == "Before":
        return [(59, "press"), *((f + 40, k) for f, k in live[1:])]
    return list(map(tuple, live))
