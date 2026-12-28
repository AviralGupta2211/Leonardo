"""One clock for a close-up over a mechanical switch. Frames start at one."""

import math

LENGTH = 74


def ease(t, a, b):
    u = max(0, min(1, (t - a) / (b - a)))
    return u * u * (3 - 2 * u)


def trip(f):
    # Snap over centre, overshoot, rebound and settle.
    if f <= 29:
        return 0.164 * ease(f, 7, 29)
    d = f - 36
    if d < 0:
        return 0.164 + (0.978 - 0.164) * ease(f, 29, 36)
    return 0.978 + 0.075 * math.exp(-0.19 * d) * math.sin(1.35 * d)


def pass_by():
    for f in range(-1, LENGTH + 3):
        u = (f - 1) / (LENGTH - 1)
        curve = ease(f, -22, 94)
        gate = 16 - 6.6 * ease(f, -10, 35) + 5.7 * ease(f, 40, 85)
        yield (f, u, -24 + 52 * curve, 24 + 38 * ease(f, -11, 65), gate, -1 + 1.91 * curve, trip(f))
