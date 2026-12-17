"""Held-out geometric trials for motion under a point lamp."""

from itertools import product
from math import cos, dist, isfinite, sin, sqrt, tau
from random import Random

_TOLERANCE_MM = 1e-6
_OCTANTS = tuple(product((-1, 1), repeat=3))


def _along(point, direction, distance):
    return tuple(p + distance * d for p, d in zip(point, direction))


def _subtract(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _drift_mm(lamp, plane, normal, pairs):
    """Intersect both poses with the same plane, strictly beyond every vertex."""
    height = _dot(_subtract(plane, lamp), normal)
    worst = 0.0
    for pair in pairs:
        hits = []
        for vertex in pair:
            ray = _subtract(vertex, lamp)
            depth = _dot(ray, normal)
            if not 0 < depth < height:
                return None
            hits.append(_along(lamp, ray, height / depth))
        drift = 1000 * dist(*hits)
        if not isfinite(drift):
            return None
        worst = max(worst, drift)
    return worst


def evaluate(predict, seed=8041, cases=64):
    """Call predict(center, lamp, signed_metres) once per case for (new_center, scale).

    Positive strokes move away from the lamp. Maxima cover valid cases only
    (None if empty). Any invalid prediction fails the run. The displaced lamp
    measures sensitivity without affecting the verdict.
    """
    if type(cases) is not int or cases < 1 or type(seed) is not int:
        raise ValueError("Expected a positive integer case count and an integer seed")
    rng = Random(seed)
    valid = controls = 0
    max_travel = max_transverse = max_drift = max_control = 0.0
    for i in range(cases):
        center = tuple(rng.uniform(-3, 3) for _ in range(3))
        azimuth, z = rng.uniform(0, tau), rng.uniform(-1, 1)
        r = sqrt(1 - z * z)
        axis = (r * cos(azimuth), r * sin(azimuth), z)
        lateral = (-sin(azimuth), cos(azimuth), 0.0)
        distance = rng.uniform(2, 9)
        lamp = _along(center, axis, -distance)
        stroke = (-1 if i % 2 else 1) * distance * rng.uniform(0.01, 0.18)
        plane = _along(center, axis, rng.uniform(2.5, 5))
        normal = _along(axis, lateral, rng.uniform(0.2, 0.7))
        # One irregular vertex per octant. Draw all geometry before calling the predictor.
        offsets = [tuple(s * rng.uniform(0.05, 0.22) for s in signs) for signs in _OCTANTS]

        try:
            moved, scale = predict(center, lamp, stroke)
            if not isinstance(moved, tuple) or len(moved) != 3:
                continue
            if any(type(x) not in (int, float) or not isfinite(x) for x in (*moved, scale)):
                continue
            if scale <= 0:
                continue
        except (ArithmeticError, TypeError, ValueError):
            continue

        travel = _dot(_subtract(moved, center), axis)
        error = 1000 * abs(travel - stroke)
        transverse = 1000 * dist(moved, _along(center, axis, travel))
        if not isfinite(error) or not isfinite(transverse):
            continue
        pairs = [(_along(center, v, 1), _along(moved, v, scale)) for v in offsets]
        drift = _drift_mm(lamp, plane, normal, pairs)
        if drift is None:
            continue
        valid += 1
        max_travel = max(max_travel, error)
        max_transverse = max(max_transverse, transverse)
        max_drift = max(max_drift, drift)
        control = _drift_mm(_along(lamp, lateral, 0.6), plane, normal, pairs)
        if control is not None:
            controls += 1
            max_control = max(max_control, control)

    return {
        "seed": seed,
        "cases": cases,
        "positive_cases": cases - cases // 2,
        "negative_cases": cases // 2,
        "invalid_cases": cases - valid,
        "vertex_pairs": valid * len(_OCTANTS),
        "off_axis_pairs": controls * len(_OCTANTS),
        "tolerance_mm": _TOLERANCE_MM,
        "max_travel_error_mm": max_travel if valid else None,
        "max_transverse_mm": max_transverse if valid else None,
        "max_drift_mm": max_drift if valid else None,
        "off_axis_max_mm": max_control if controls else None,
        "passed": valid == cases and max(max_travel, max_transverse, max_drift) <= _TOLERANCE_MM,
    }
