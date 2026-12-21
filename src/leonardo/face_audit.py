"""Audit declared face mounts on ideal axis-aligned boxes, spheres and cylinders.

This excludes bevels, mesh tessellation, deformation and other rendering details.
For fixed orientations the relative translations giving contact on a chosen face
form a convex set (the difference of the two convex supporting sets). Thus both
endpoints suffice for any common easing in [0, 1], including inherited travel.
"""

from math import hypot, isfinite

from leonardo.fitting import FACES, SCALE, parse

TOLERANCE_M = 1e-9


def _index(rows, names):
    if not isinstance(rows, list) or len(rows) != len(names):
        raise ValueError("Missing or extra records")
    indexed = {row["id"]: row for row in rows}
    if indexed.keys() != names:
        raise ValueError("Invalid or duplicate ids")
    return indexed


def _vector(values, length):
    if not (
        isinstance(values, (list, tuple))
        and len(values) == length
        and all(type(x) in (int, float) and isfinite(x) for x in values)
    ):
        raise ValueError("Invalid numeric vector")
    return tuple(values)


def _validate(mounts, result):
    if result["status"] != "verified":
        raise ValueError("Expected a verified solve result")
    names = {m.name for m in mounts}
    dimensions = {m.name: m.dims for m in mounts}
    parts = _index(result["plan"]["parts"], names)
    decisions = _index(result["decisions"], names)
    for m in mounts:
        part, choice = parts[m.name], decisions[m.name]
        size = _vector(part["size"], 3)
        if part["shape"] != m.shape or size != tuple(d / SCALE for d in m.dims):
            raise ValueError(f"Geometry disagrees with brief for {m.name}")
        _vector(part["start"], 3)
        _vector(part["end"], 3)
        if type(choice["line"]) is not int or choice["line"] != m.line:
            raise ValueError(f"Wrong decision line for {m.name}")
        if choice["face"] not in (m.faces or ("ground",)):
            raise ValueError(f"Undeclared face for {m.name}")
        offsets = _vector(choice["offset_mm"], 2)
        normal = FACES[choice["face"]][0] if m.parent else 2
        tangent = [i for i in range(3) if i != normal]
        for offset, options, axis in zip(offsets, m.slots or ((0,), (0,)), tangent, strict=True):
            if options is None:
                gap = max(dimensions[m.parent][axis] - m.dims[axis], 0)
                options = tuple(k * (gap // 4) for k in range(-2, 3))
            if offset * 4 not in options:
                raise ValueError(f"Undeclared offset for {m.name}")
    return parts, decisions


def _support(part, normal, tangent):
    """Return in-plane rectangle half-widths and a disk expansion radius."""
    size = part["size"]
    if part["shape"] == "box":
        return tuple(size[i] / 2 for i in tangent), 0
    if part["shape"] == "sphere":
        return (0, 0), 0
    # Only the axial dimension differs from the two equal diameters.
    axis = next(i for i in range(3) if size.count(size[i]) == 1)
    if normal == axis:
        return (0, 0), size[tangent[0]] / 2
    return tuple(size[i] / 2 if i == axis else 0 for i in tangent), 0


def _gaps(parent, child, mount, choice):
    face = choice["face"]
    normal, sign = FACES[face]
    tangent = [i for i in range(3) if i != normal]
    a, ra = _support(parent, normal, tangent)
    b, rb = _support(child, normal, tangent)
    distance = (parent["size"][normal] + child["size"][normal]) / 2
    for t, endpoint in enumerate(("start", "end")):
        p, q = parent[endpoint], child[endpoint]
        plane = abs(sign * (q[normal] - p[normal]) - distance)
        delta = [q[i] - p[i] for i in tangent]
        separation = [max(0, abs(delta[j]) - a[j] - b[j]) for j in range(2)]
        gap = max(0.0, hypot(*separation) - (ra + rb))
        if not isfinite(plane) or not isfinite(gap):
            raise ValueError("Unrepresentable gap")
        if plane > TOLERANCE_M or gap > TOLERANCE_M:
            yield {
                "parent": mount.parent,
                "child": mount.name,
                "face": face,
                "endpoint": endpoint,
                "normal_gap_m": plane,
                "tangent_gap_m": gap,
            }
        else:
            # Even a touching plan must agree with the selected offsets and travel.
            for j, offset in enumerate(choice["offset_mm"]):
                expected = offset / 1000 + t * mount.moves[j] / SCALE
                if abs(delta[j] - expected) > TOLERANCE_M:
                    raise ValueError(f"Plan disagrees with decision or travel for {mount.name}")


def inspect(brief: str, result: dict) -> dict:
    """Count mounts once and report each failed endpoint in metres.

    Touch counts within 1 nm in the normal and tangent directions separately.
    Invalid inputs return a failed report with zero checks and an error entry.
    """
    try:
        if not isinstance(brief, str):
            raise TypeError("Expected a text brief")
        mounts = parse(brief)
        parts, decisions = _validate(mounts, result)
        gaps = []
        for m in mounts[1:]:
            gaps.extend(_gaps(parts[m.parent], parts[m.name], m, decisions[m.name]))
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        return {"passed": False, "checked": 0, "gaps": [{"error": str(exc)}]}
    return {"passed": not gaps, "checked": len(mounts) - 1, "gaps": gaps}
