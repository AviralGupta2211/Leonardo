"""Independent point-light trials on randomly oriented, unoccluded triangles."""

import math
import random


def _vector(rng, bound):
    return tuple(rng.uniform(-bound, bound) for _ in range(3))


def _offset(center, delta, scale):
    return tuple(c + scale * d for c, d in zip(center, delta))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _scene(rng):
    center = _vector(rng, 4)
    z, phi = rng.uniform(-1, 1), rng.uniform(0, math.tau)
    r = math.sqrt(1 - z * z)
    toward_lamp = (r * math.cos(phi), r * math.sin(phi), z)
    lamp = _offset(center, toward_lamp, rng.uniform(2, 9))

    # Offsets sum to zero. Reject small areas and grazing or backlit faces.
    while True:
        x, y, z = _vector(rng, 0.4)
        u, v, w = _vector(rng, 0.4)
        cross = (y * w - z * v, z * u - x * w, x * v - y * u)
        length = math.hypot(*cross)
        if length > 0.05 and _dot(cross, toward_lamp) > 0.25 * length:
            offsets = ((x, y, z), (u, v, w), (-x - u, -y - v, -z - w))
            return center, lamp, offsets, tuple(c / length for c in cross)


def _observe(point, lamp, normal):
    ray = tuple(light - p for light, p in zip(lamp, point))
    distance = math.hypot(*ray)
    if not math.isfinite(distance) or distance == 0:
        raise ValueError("Undefined lamp direction")
    direction = tuple(x / distance for x in ray)
    return direction, max(0.0, _dot(normal, direction)) / distance**2


def evaluate(predict, seed=955, cases=64):
    """Test predict(center, lamp, gain) -> (new_center, uniform_scale) per triangle.

    Errors are absolute flux ratio error and distance between unit directions.
    Invalid cases fail the run and contribute no vertex pairs to the maxima.
    """
    if type(seed) is not int or type(cases) is not int or cases < 1:
        raise ValueError("Expected an integer seed and a positive integer case count")
    rng = random.Random(seed)
    worst_flux = worst_angle = 0.0
    valid = 0
    for _ in range(cases):
        center, lamp, offsets, normal = _scene(rng)
        gain = rng.uniform(0.78, 1.28)
        try:
            moved, scale = predict(center, lamp, gain)
            if not isinstance(moved, tuple) or len(moved) != 3:
                continue
            if any(type(x) not in (int, float) or not math.isfinite(x) for x in (*moved, scale)):
                continue
            if scale <= 0:
                continue

            # Positive uniform scaling preserves the face normal.
            flux_error = angle_error = 0.0
            for delta in offsets:
                ray, flux = _observe(_offset(center, delta, 1.0), lamp, normal)
                new_ray, new_flux = _observe(_offset(moved, delta, scale), lamp, normal)
                error = abs(new_flux / flux - gain)
                if not math.isfinite(error):
                    raise ValueError("Undefined flux ratio")
                flux_error = max(flux_error, error)
                angle_error = max(angle_error, math.dist(ray, new_ray))
        except (ArithmeticError, TypeError, ValueError):
            continue
        valid += 1
        worst_flux = max(worst_flux, flux_error)
        worst_angle = max(worst_angle, angle_error)

    return {
        "passed": valid == cases and max(worst_flux, worst_angle) <= 1e-9,
        "max_flux_error": worst_flux if valid else None,
        "max_angular_error": worst_angle if valid else None,
        "cases": cases,
        "vertex_pairs": 3 * valid,
        "invalid_cases": cases - valid,
    }
