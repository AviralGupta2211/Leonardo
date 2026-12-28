"""An art-directed launch. All offsets are relative to the author's moving bough.

Units are millimetres, degrees and frames. These curves describe weight,
not a physical simulation of any particular species.
"""

import math
from itertools import pairwise

RELEASE = 181
BEGIN = 168
END = 204
MODES = ("spring", "clarity", "flag")

# One-sided gravity cue. Preserve positive velocity through release instead
# of easing to a halt when the foot leaves the perch. Entries are frame,
# added height and added velocity, both relative to the original performance.
HEIGHT = (
    (173, 0.0, 0.0),
    (176.5, -1.02, 0.0),
    (181, 2.05, 0.84),
    (186, 4.65, 0.0),
    (197, 0.0, 0.0),
)


def transmittance(f):
    """A soft flag passes across the narrow backlight just before the exit."""
    return 1.0 - 0.88 * envelope(f, 191, 195, 196, 200)


def hermite(f, keys):
    if not math.isfinite(f):
        raise ValueError("finite sample time required")
    if f <= keys[0][0]:
        return keys[0][1]
    for (a, x, u), (b, y, v) in pairwise(keys):
        if a < f <= b:
            t = (f - a) / (b - a)
            return x + (y - x) * t * t * (3 - 2 * t) + (b - a) * t * (1 - t) * ((1 - t) * u - t * v)
    return keys[-1][1]


def ease(f, a, b):
    t = min(1, max(0, (f - a) / (b - a)))
    return t * t * (3 - 2 * t)


def envelope(f, a, b, c, d):
    return ease(f, a, b) * (1 - ease(f, c, d))


def action(f):
    z = hermite(f, HEIGHT)
    y = hermite(
        f, ((174, 0, 0), (176.75, -0.28, 0), (181, 0.49, 0.19), (185, 1.88, 0), (198, 0, 0))
    )
    # Small asymmetry. Return to the authored bank during the first recovery.
    bias = envelope(f, 179, 187.0, 187, 196)
    pitch = hermite(
        f, ((173, 0, 0), (176.5, -1.1, 0), (181, 3.3, 0.77), (184, 5.1, 0), (195, 0, 0))
    )
    return ((0.73 * bias, y, z), (pitch, -2.65 * bias, -2.4 * bias))


def optics(f):
    """Strength of focus pull and shutter duration as a fraction of a frame."""
    w = envelope(f, 174, 181, 191, 201)
    return w, 0.42 - 0.196 * envelope(f, 176, 182, 190, 200)


def follow(f, leg):
    if leg not in ("Hind.L", "Hind.R", "Mid.L", "Mid.R"):
        raise ValueError("limb")
    delay = 1.25 * leg.startswith("Hind") + 0.5 * leg.endswith("L")
    return ease(f, RELEASE, 186.5 + delay)
