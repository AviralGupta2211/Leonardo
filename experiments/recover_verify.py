"""Independent certificate for a closed, polygonal surface of revolution.

The profile is implicitly closed. Positive radii give regular rings, and a run
along the axis closes the two ends with triangle fans. All other bands are
quads. One common rotation about the fitted axis is unobservable.
"""

import math
from itertools import pairwise


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def _vector(row, size):
    _require(
        isinstance(row, (list, tuple)) and len(row) == size and all(map(_number, row)),
        f"expected {size} finite coordinates",
    )
    return tuple(map(float, row))


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _intersect(a, b, c, d):
    for i in (0, 1):
        if max(a[i], b[i]) < min(c[i], d[i]) or max(c[i], d[i]) < min(a[i], b[i]):
            return False
    return _turn(a, b, c) * _turn(a, b, d) <= 0 and _turn(c, d, a) * _turn(c, d, b) <= 0


def _profile(rows):
    points = [_vector(p, 2) for p in rows]
    _require(len(points) >= 3 and len(set(points)) == len(points), "invalid profile vertices")
    _require(all(r >= 0 for r, _ in points), "negative profile radius")
    bottom = min(z for _, z in points)
    scale = max(2 * max(r for r, _ in points), max(z for _, z in points) - bottom)
    _require(math.isfinite(scale) and scale > 0, "invalid scale")
    points = [(r / scale, (z - bottom) / scale) for r, z in points]
    edges = list(pairwise(points + points[:1]))
    area = math.fsum(r * h - z * s for (r, z), (s, h) in edges)
    _require(area > 0, "profile must be CCW with positive area")
    for i, (a, b) in enumerate(edges):
        prev = points[i - 1]
        if _turn(prev, a, b) == 0:
            dot = (a[0] - prev[0]) * (b[0] - a[0]) + (a[1] - prev[1]) * (b[1] - a[1])
            _require(dot > 0, "backtracking profile")
        for j in range(i + 2, len(edges)):
            if i or j != len(edges) - 1:
                _require(not _intersect(a, b, *edges[j]), "self-intersecting profile")

    # A lone visit to the axis would join two fans at a non-manifold vertex.
    # Points strictly inside an axis run generate no surface.
    rings = []
    for i, (a, b) in enumerate(edges):
        if a[0] == 0:
            _require(not (points[i - 1][0] and b[0]), "pinched pole")
            if not (points[i - 1][0] or b[0]):
                continue
        rings.append(a)
    _require(sum(r == 0 for r, _ in rings) in (0, 2), "disconnected axis runs")
    return rings, bottom, scale


def _clearance(rings, sectors, worst):
    # Project onto (maximum dot with sector midpoint normals, height).
    # This projection is 1-Lipschitz. An ideal polygonal band maps to
    # its meridian segment with radii reduced to apothems. Disjoint
    # tubes of radius worst exclude contact under vertex perturbations.
    c = math.cos(math.pi / sectors)
    points = [(r * c, z) for r, z in rings]
    segments = list(pairwise(points + points[:1]))
    bound = 2 * worst + 32 * math.ulp(1.0)

    def distance(p, a, b):
        v = (b[0] - a[0], b[1] - a[1])
        t = ((p[0] - a[0]) * v[0] + (p[1] - a[1]) * v[1]) / (v[0] ** 2 + v[1] ** 2)
        t = max(0.0, min(1.0, t))
        return math.dist(p, (a[0] + t * v[0], a[1] + t * v[1]))

    for i, (a, b) in enumerate(segments):
        _require(math.dist(a, b) > bound, "unresolved band")
        for j in range(i + 2, len(segments)):
            if i == 0 and j == len(segments) - 1:
                continue
            d, e = segments[j]
            _require(
                min(distance(a, d, e), distance(b, d, e), distance(d, a, b), distance(e, a, b))
                > bound,
                "unresolved wall clearance",
            )


def _frame(q):
    norm = math.hypot(*q)
    _require(abs(norm - 1) <= 1e-5, "expected unit quaternion")
    w, x, y, z = (v / norm for v in q)
    # Rows of the inverse rotation, taking mesh coordinates into the fit frame.
    return (
        (1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)),
        (2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)),
        (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)),
    )


def _match(local, rings, sectors, tolerance):
    polar = [(math.hypot(x, y), math.atan2(y, x), z) for x, y, z in local]
    step = math.tau / sectors
    # Unwrap modulo one sector around a point on the outermost ring.
    anchor = math.remainder(max(polar)[1], step)
    low, high = anchor - step / 2, anchor + step / 2
    slots = [[None] * (sectors if r else 1) for r, _ in rings]
    for index, (r, theta, z) in enumerate(polar):
        point = (r, z)
        ring = min(range(len(rings)), key=lambda i: math.dist(point, rings[i]))
        radius, height = rings[ring]
        error = math.hypot(r - radius, z - height)
        _require(error <= tolerance, "vertex outside profile tolerance")
        slot = 0
        if radius:
            # Squared 3D error = error² + 4*r*radius*sin(delta/2)². Intersect
            # the allowed phase intervals, keeping sector assignments distinct.
            _require(r > 0, "collapsed ring")
            remaining = math.sqrt((tolerance - error) * (tolerance + error))
            half = 2 * math.asin(min(1, remaining / (2 * math.sqrt(r * radius))))
            half = min(half, step / 4)
            k = round((theta - anchor) / step)
            offset = theta - k * step
            low, high = max(low, offset - half), min(high, offset + half)
            _require(low <= high, "no common angular phase within tolerance")
            slot = k % sectors
        _require(slots[ring][slot] is None, "duplicate vertex or incomplete revolution")
        slots[ring][slot] = index

    # Equal counts and injectivity imply every expected slot was populated.
    phase = (low + high) / 2
    worst = 0.0
    for (r, z), row in zip(rings, slots):
        for j, index in enumerate(row):
            angle = phase + j * step
            target = (r * math.cos(angle), r * math.sin(angle), z)
            worst = max(worst, math.dist(local[index], target))
    _require(worst <= tolerance, "vertex outside fit tolerance")
    return slots, phase, worst


def _cycle(face):
    start = face.index(min(face))
    return face[start:] + face[:start]


def _topology(faces, count):
    cycles, directed = set(), set()
    for row in faces:
        _require(isinstance(row, (tuple, list)) and len(row) in (3, 4), "invalid face")
        face = tuple(row)
        _require(all(type(i) is int and 0 <= i < count for i in face), "invalid index")
        _require(len(set(face)) == len(face), "repeated face corner")
        for edge in pairwise(face + face[:1]):
            _require(edge not in directed, "duplicate directed edge or inconsistent winding")
            directed.add(edge)
        cycles.add(_cycle(face))
    _require(all((b, a) in directed for a, b in directed), "mesh is not watertight")
    return cycles, len(directed) // 2


def _check_corners(local, face, nx, ny, nz):
    """Require convex, outward corners even on bands thinner than the tolerance."""
    for m, index in enumerate(face):
        x, y, z = local[index]
        ax, ay, az = local[face[(m + 1) % len(face)]]
        bx, by, bz = local[face[m - 1]]
        ux, uy, uz = ax - x, ay - y, az - z
        vx, vy, vz = bx - x, by - y, bz - z
        dot = nx * (uy * vz - uz * vy) + ny * (uz * vx - ux * vz) + nz * (ux * vy - uy * vx)
        _require(dot > 0, "folded or degenerate face")


def _check_bands(local, cycles, rings, slots, phase, sectors):
    step = math.tau / sectors
    midpoints = [phase + (j + 0.5) * step for j in range(sectors)]
    for i, (s, h) in enumerate(rings):
        r, z = rings[i - 1]
        if not (r or s):
            continue
        a, b = slots[i - 1], slots[i]
        for j, angle in enumerate(midpoints):
            k = (j + 1) % sectors
            face = (a[j], a[k]) if r else (a[0],)
            face += (b[k], b[j]) if s else (b[0],)
            key = _cycle(face)
            _require(key in cycles, "missing sector face or wrong winding")
            cycles.remove(key)
            # The faceted ring apothem is r*cos(step/2).
            nx = (h - z) * math.cos(angle)
            ny = (h - z) * math.sin(angle)
            nz = (r - s) * math.cos(step / 2)
            _check_corners(local, face, nx, ny, nz)
    _require(not cycles, "spurious faces")


def verify(vertices, faces, fit):
    """Check an unlabelled lathe mesh. Raise ValueError on any mismatch.

    max_error is an absolute 3D vertex error budget in mesh units. Allow
    roundoff of 1e-12 of the larger of height and diameter or four ULPs of
    the translation, whichever is larger. Cap the total at 1e-5 of that scale.
    """
    try:
        rings, bottom, scale = _profile(fit["profile"])
        center = _vector(fit["center"], 3)
        frame = _frame(_vector(fit["q"], 4))
        sectors, budget = fit["sectors"], fit["max_error"]
        _require(type(sectors) is int and sectors >= 3, "invalid sector count")
        _require(_number(budget) and budget >= 0, "invalid max_error")
        resolution = max(map(math.ulp, (*center, bottom)))
        tolerance = min(budget / scale + max(1e-12, 4 * resolution / scale), 1e-5)
        poles = sum(r == 0 for r, _ in rings)
        count = (len(rings) - poles) * sectors + poles
        _require(len(vertices) == count, "vertex count does not cover the revolution")
        local = []
        for vertex in vertices:
            x, y, z = (v - c for v, c in zip(_vector(vertex, 3), center))
            u, v, w = (a * x + b * y + c * z for a, b, c in frame)
            point = (u / scale, v / scale, (w - bottom) / scale)
            _require(math.hypot(*point) < 2, "mesh outside profile scale")
            local.append(point)
        slots, phase, worst = _match(local, rings, sectors, tolerance)
        cycles, edges = _topology(faces, count)
        face_count = len(cycles)
        _check_bands(local, cycles, rings, slots, phase, sectors)
        _clearance(rings, sectors, worst)
    except (TypeError, KeyError, ArithmeticError) as exc:
        raise ValueError("invalid mesh or fit") from exc
    return {
        "passed": True,
        "vertices": count,
        "edges": edges,
        "faces": face_count,
        "euler_characteristic": count - edges + face_count,
        "sectors": sectors,
        "rings": len(rings) - poles,
        "poles": poles,
        "scale": scale,
        "max_error": worst * scale,
        "relative_error": worst,
        "tolerance": tolerance * scale,
        "phase_rad": phase,
        "watertight": True,
    }
