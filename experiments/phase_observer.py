"""Read the periodic signal of spur teeth from RGB, without rendered object data."""

from cmath import phase, rect
from math import cos, floor, hypot, isfinite, remainder, sin, tau

from .phase_camera import project

TOLERANCE = 0.16
MIN_SIGNAL = 0.07
DENSITY = 24


def compact(plan):
    """Erase authored polygons and retain only the nominal mechanical specification."""
    return {
        "module": plan["module"],
        "wheels": [
            {k: wheel[k] for k in ("id", "center", "teeth", "phase", "omega")}
            for wheel in plan["wheels"]
        ],
    }


def _color(image, x, y):
    x, y = x - 0.5, y - 0.5
    left, top = floor(x), floor(y)
    if left < 0 or top < 0 or left + 1 >= image.width or top + 1 >= image.height:
        return None
    dx, dy = x - left, y - top
    pixels = image.load()
    a, b, c, d = (
        pixels[left, top],
        pixels[left + 1, top],
        pixels[left, top + 1],
        pixels[left + 1, top + 1],
    )
    return tuple(
        (1 - dy) * ((1 - dx) * a[j] + dx * b[j]) + dy * ((1 - dx) * c[j] + dx * d[j])
        for j in range(3)
    )


def difference(a, b):
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


def estimate(image, matrix, module, gear, neighbors):
    """Estimate a phase modulo one tooth without accessing the target rotation."""
    x, y = gear["center"]
    n = gear["teeth"]
    r = module * n * 0.5
    signal = 0j
    mass = 0
    used = 0
    for j in range(n * DENSITY):
        angle = tau * j / (n * DENSITY)
        dx, dy = cos(angle), sin(angle)
        # Avoid neighboring gears at the contact patches.
        if any(
            hypot(x + r * dx - ox, y + r * dy - oy) < rad + module * 2.5
            for ox, oy, rad in neighbors
        ):
            continue
        colors = []
        for offset in (-1.11, 0.15, 0.62, 1.38):
            radius = r + module * offset
            point = x + radius * dx, y + radius * dy, 0.15
            colors.append(_color(image, *project(matrix, point, *image.size)))
        if None in colors:
            continue
        inner, a, b, outer = colors
        # Similarity to neighboring alloy rather than to the background.
        positive = difference(a, outer) + difference(b, outer)
        negative = difference(a, inner) + difference(b, inner)
        signed = (positive - negative) / (positive + negative + 24)
        weight = 1.0 if matrix[3][0] * dx + matrix[3][1] * dy >= 0 else 0.35
        signal += rect(weight * signed, n * angle)
        mass += weight
        used += 1
    if not mass:
        return None, 0, 0
    return phase(signal) / tau, abs(signal) / mass, used


def observe(image, matrix, mechanism, frame):
    if image.mode != "RGB" or image.width * 9 != image.height * 16 or not 1 <= frame <= 96:
        raise ValueError("expected a 16:9 RGB frame and 1-based index")
    rows = []
    module = mechanism["module"]
    for gear in mechanism["wheels"]:
        neighbors = [
            (*w["center"], w["teeth"] * module * 0.5) for w in mechanism["wheels"] if w is not gear
        ]
        spec = {k: gear[k] for k in ("center", "teeth")}
        measured, strength, used = estimate(image, matrix, module, spec, neighbors)
        expected = (gear["phase"] + gear["omega"] * (frame - 1) / 95) * gear["teeth"] / tau
        delta = None if measured is None else remainder(measured - expected, 1.0)
        valid = (
            delta is not None
            and isfinite(delta)
            and strength >= MIN_SIGNAL
            and used >= 8 * gear["teeth"]
        )
        decision = ("slip" if abs(delta) > TOLERANCE else "aligned") if valid else "unknown"
        rows.append(
            {
                "wheel": gear["id"],
                "measured": measured,
                "nominal": expected % 1,
                "error": delta,
                "amplitude": strength,
                "samples": used,
                "decision": decision,
            }
        )
    return rows
