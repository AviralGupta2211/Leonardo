"""Continuous pairwise interference for axis-aligned assemblies in metres.

All centres interpolate linearly in the same ease parameter s in [0, 1].
Full world-axis sizes are constant. The test is exact for ideal boxes up to
the spatial tolerance. It is conservative for spheres and cylinders: their
bounding boxes can interfere even when the actual solids are disjoint.
"""

from fractions import Fraction
from itertools import combinations
from math import nextafter
from sys import float_info

TOLERANCE_M = 1e-9  # Ignore up to one nanometre of penetration, including contact.
_TOL = Fraction(TOLERANCE_M)
_DIMENSIONS = {"box": (1, 2, 3), "sphere": (1,), "cylinder": (2,)}


def _xyz(part, field):
    values = part.get(field)
    if not (
        isinstance(values, (list, tuple))
        and len(values) == 3
        and all(type(x) in (int, float) and -float_info.max <= x <= float_info.max for x in values)
    ):
        raise ValueError(f"Invalid {field} for {part['id']}")
    # Preserve the supplied numbers exactly through differences and clipping.
    # In particular, a short crossing must not vanish in two rounded roots.
    return tuple(map(Fraction, values))


def _boxes(plan):
    parts = plan.get("parts") if isinstance(plan, dict) else None
    if not isinstance(parts, list) or not parts:
        raise ValueError("Expected a nonempty list of parts")
    boxes = {}
    for part in parts:
        name = part.get("id") if isinstance(part, dict) else None
        if not isinstance(name, str) or not name.strip() or name in boxes:
            raise ValueError("Invalid or duplicate part id")
        size = _xyz(part, "size")
        shape = part.get("shape")
        if (
            min(size) <= 0
            or not isinstance(shape, str)
            or len(set(size)) not in _DIMENSIONS.get(shape, ())
        ):
            raise ValueError(f"Invalid shape or size for {name}")
        boxes[name] = tuple(zip(size, _xyz(part, "start"), _xyz(part, "end")))
    return boxes


def _intersection(a, b):
    enter, leave = 0, 1
    axes = []
    for (width_a, a0, a1), (width_b, b0, b1) in zip(a, b):
        radius = (width_a + width_b) / 2
        limit = radius - _TOL
        offset = a0 - b0
        velocity = (a1 - b1) - offset
        # Clip against the open slab |offset + velocity*s| < limit.
        if limit <= 0:
            return None
        if velocity == 0:
            if abs(offset) >= limit:
                return None
        else:
            lo, hi = sorted(((-limit - offset) / velocity, (limit - offset) / velocity))
            enter, leave = max(enter, lo), min(leave, hi)
            if enter >= leave:
                return None
        axes.append((radius, offset, velocity))

    at = float((enter + leave) / 2)
    s = Fraction(at)
    depth = min(radius - abs(offset + velocity * s) for radius, offset, velocity in axes)
    if depth <= _TOL:
        raise ValueError("Collision too narrow for a floating-point witness")

    # Round outwards so even a sub-ulp crossing enclosing 'at' has distinct bounds.
    lo, hi = float(enter), float(leave)
    if lo > enter:
        lo = nextafter(lo, 0.0)
    if hi < leave:
        hi = nextafter(hi, 1.0)
    return {"enter": lo, "leave": hi, "at": at, "penetration": float(depth)}


def collisions(plan: dict) -> list[dict]:
    """Report all interfering pairs in lexicographic ID order, including nested parts.

    enter and leave bound the interval of penetration > TOLERANCE_M, clipped
    to [0, 1] and rounded outwards. They are ease values. At the witness 'at',
    penetration is the minimum translation in metres to separate the AABBs,
    without subtracting the tolerance. No temporal tolerance is applied.

    Only id, shape, size, start and end are used. Invalid geometry or an
    unrepresentable witness raises ValueError rather than certifying clearance.
    """
    boxes = _boxes(plan)
    hits = []
    for a, b in combinations(sorted(boxes), 2):
        hit = _intersection(boxes[a], boxes[b])
        if hit is not None:
            hits.append({"a": a, "b": b, **hit})
    return hits
