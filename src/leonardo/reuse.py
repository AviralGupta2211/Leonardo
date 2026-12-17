"""Infer a per-axis shadow cache key by testing pairs of synthetic poses."""

import math
from itertools import permutations, product
from random import Random

from .synthesis import OPS, _expression


def choose_key(seed=71):
    """Find a scalar code whose equality predicts equality of two angular footprints."""
    rng = Random(seed)
    rows, labels = [], []
    for i in range(16):
        lamp = rng.uniform(-3, 3)
        x = lamp if i == 0 else rng.uniform(-2, 2)
        size, depth, zoom = rng.uniform(0.3, 1.4), rng.uniform(2, 5), rng.uniform(0.7, 1.35)
        for dx, ds in ((zoom, zoom), (1, 1), (zoom, 1), (1, zoom), (0.8, 1.3)):
            observations = []
            for pos, radius in ((x, size), (lamp + (x - lamp) * dx, size * ds)):
                rows.append({"position": pos, "lamp": lamp, "size": radius})
                # Hold depth in units of local size constant. Test lateral changes.
                observations.append(
                    tuple((pos + sign * radius - lamp) / (radius * depth) for sign in (-1, 1))
                )
            labels.append(math.dist(*observations) < 1e-10)
    tried, hits = 0, []
    for a, b, c in permutations(rows[0]):
        for op, outer in product(OPS, repeat=2):
            for code in (f"{a} {b} {op} {c} {outer}", f"{c} {a} {b} {op} {outer}"):
                tried += 1
                try:
                    result = [_expression(code, row) for row in rows]
                except (ArithmeticError, ValueError):
                    continue
                if all(
                    (abs(x - y) < 1e-10) == same
                    for x, y, same in zip(result[::2], result[1::2], labels, strict=True)
                ):
                    hits.append(code)
    if not hits:
        raise ValueError("No discriminating cache key")
    return {
        "expression": min(hits),
        "seed": seed,
        "pairs": len(labels),
        "tested": tried,
        "matches": len(hits),
        "same": sum(labels),
    }


def signature(code, center, light, extent):
    """Caller also checks lamp, normalized basis, geometry and receiver interval."""
    if not math.isfinite(extent) or extent <= 0 or len(center) != 3:
        raise ValueError("Invalid object extent or center")
    return tuple(
        _expression(code, {"position": x, "lamp": l, "size": extent})
        for x, l in zip(center, light, strict=True)
    )
