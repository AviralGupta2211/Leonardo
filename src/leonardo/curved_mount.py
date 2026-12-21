"""Post-solve contact for stationary spherical leaves on spherical parents.

Only the two centres' relative displacement matters. With shared affine
progress, a fixed relative vector at both endpoints holds throughout.
"""

from copy import deepcopy
from math import dist, sqrt

from leonardo import face_audit, swept
from leonardo.assembly import AXES
from leonardo.fitting import FACES, SCALE, parse

_ENDPOINTS = ("start", "end")


def _unsupported(reason):
    return {"status": "unsupported", "plan": None, "changes": [], "reason": reason}


def _seat(parent, child, choice, radius_mm):
    normal, sign = FACES[choice["face"]]
    radius = radius_mm / 1000
    u, v = choice["offset_mm"]
    # Calculate in the solver's mm units so a zero root stays zero even
    # for a Pythagorean triple that rounds differently in metres.
    square = radius_mm**2 - u**2 - v**2
    if square <= 0:
        raise ValueError(f"No positive normal root for {child['id']}")
    depth = sqrt(square) / 1000
    shift = [0.0, 0.0, 0.0]
    shift[normal] = -sign * (radius - depth)
    expected = [u / 1000, v / 1000]
    expected.insert(normal, sign * radius)
    target = expected.copy()
    target[normal] = sign * depth

    before, after = {}, {}
    for endpoint in _ENDPOINTS:
        p, q = parent[endpoint], child[endpoint]
        # inspect checks offsets/travel only for *passing* face endpoints.
        if dist([q[i] - p[i] for i in range(3)], expected) > face_audit.TOLERANCE_M:
            raise ValueError(f"Not the frozen face placement for {child['id']}")
        before[endpoint] = dist(p, q) - radius
        corrected = list(q)
        corrected[normal] = p[normal] + target[normal]
        child[endpoint] = corrected
        after[endpoint] = dist(p, corrected) - radius
        # Bound vector error, not just distance: two tangent endpoints
        # with different relative directions could cut through the sphere.
        delta = [corrected[i] - p[i] for i in range(3)]
        if dist(delta, target) > face_audit.TOLERANCE_M:
            raise ValueError(f"Cannot certify tangency for {child['id']}")

    return {
        "parent": parent["id"],
        "child": child["id"],
        "face": choice["face"],
        "axis": AXES[normal],
        "inward_m": radius - depth,
        "shift_xyz_m": shift,
        "separation_before_m": before,
        "separation_after_m": after,
    }


def repair(brief: str, result: dict) -> dict:
    """Return a corrected compiled plan, or no plan if any check fails.

    Changes report signed centre shifts and signed surface separations in
    metres. An already supported plan needs no changes. Never re-run search.
    """
    audit = face_audit.inspect(brief, result)
    if not audit["checked"]:
        return _unsupported(audit["gaps"][0]["error"])

    mounts = {m.name: m for m in parse(brief)}
    parents = {m.parent for m in mounts.values()}
    failed = {gap["child"] for gap in audit["gaps"]}
    choices = {d["id"]: d for d in result["decisions"]}
    plan = deepcopy(result["plan"])
    parts = {p["id"]: p for p in plan["parts"]}
    changes = []
    proven = set()
    try:
        for m in mounts.values():
            if m.name not in failed:
                continue
            parent, child = parts[m.parent], parts[m.name]
            if parent["shape"] != "sphere" or m.shape != "sphere":
                return _unsupported(f"Expected two spheres at {m.name}")
            if m.name in parents or any(m.moves):
                return _unsupported(f"Expected a stationary leaf at {m.name}")
            diameter_sum = mounts[m.parent].dims[0] + m.dims[0]
            radius_mm = diameter_sum * 1000 / (2 * SCALE)
            changes.append(_seat(parent, child, choices[m.name], radius_mm))
            proven.add(frozenset((m.parent, m.name)))

        for part in parts.values():
            bottom = min(part[e][2] for e in _ENDPOINTS) - part["size"][2] / 2
            if bottom < -swept.TOLERANCE_M:
                return _unsupported(f"Below floor: {part['id']}")
        overlaps = swept.collisions(plan)
        for hit in overlaps:
            if frozenset((hit["a"], hit["b"])) not in proven:
                return _unsupported(f"Swept collision: {hit['a']}, {hit['b']}")
    except (ValueError, OverflowError) as exc:
        return _unsupported(str(exc))

    return {
        "status": "verified",
        "plan": plan,
        "changes": changes,
        "proven_aabb_overlaps": overlaps,
        "limitations": "Ideal spheres only. Tessellated meshes may still show a gap.",
    }
