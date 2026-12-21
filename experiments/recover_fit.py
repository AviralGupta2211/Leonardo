"""Recover a lathe from its bare triangle fans and quadrilateral bands.

Topology supplies the cyclic samples and their correspondence, even across
coplanar bands. Geometry then has to explain *all* of them with one rigid frame.
"""

import math
from collections import defaultdict
from itertools import pairwise
from operator import index


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _edge(a, b):
    return (a, b) if a < b else (b, a)


def _topology(count, faces):
    incident = defaultdict(list)
    seed = None
    for face in faces:
        face = tuple(-1 if isinstance(i, bool) else index(i) for i in face)
        _require(len(face) in (3, 4) and len(set(face)) == len(face), "invalid face")
        _require(min(face) >= 0 and max(face) < count, "invalid vertex index")
        if seed is None or len(face) == 3:
            seed = face
        for a, b in pairwise(face + face[:1]):
            incident[_edge(a, b)].append(face)
    _require(seed and all(len(pair) == 2 for pair in incident.values()), "open or nonmanifold")
    return seed, incident


def _other(incident, a, b, previous):
    first, second = incident[_edge(a, b)]
    return second if first is previous else first


def _across(face, a, b):
    """Opposite vertices corresponding to a and b, independent of winding."""
    i = face.index(a)
    step = 1 if face[(i + 1) % len(face)] == b else -1
    return face[(i - step) % len(face)], face[(i + 2 * step) % len(face)]


def _trace(seed, incident, start, count):
    # Walk the first band, crossing spokes. On a triangle the first
    # endpoint of the spoke is our candidate pole and stays fixed.
    a, b = seed[start], seed[(start + 1) % len(seed)]
    face = seed
    left, right, band = [], [], []
    used = set()
    while True:
        _require(face not in used, "band does not close")
        used.add(face)
        left.append(a)
        right.append(b)
        band.append(face)
        c, b = _across(face, a, b)
        if len(seed) == 4:
            a = c
        face = _other(incident, a, b, face)
        _require(len(face) == len(seed), "mixed band")
        if face is seed:
            _require((a, b) == (left[0], right[0]), "twisted band")
            break

    n = len(right)
    _require(n >= 3, "too few sectors")
    if len(seed) == 3:
        left = left[:1]
    rings = [left]
    seen = set(left)
    _require(len(seen) == len(left), "repeated vertex")

    # Advance the entire frontier together. Consecutive quads must agree
    # on their shared next vertex; a triangle fan must end at one pole.
    while True:
        expected = len(seen) + n
        seen.update(right)
        _require(len(seen) == expected, "repeated ring vertex")
        rings.append(right)
        following, ends = [], []
        for i, (a, b) in enumerate(pairwise(right + right[:1])):
            face = _other(incident, a, b, band[i])
            _require(face not in used, "repeated face")
            used.add(face)
            band[i] = face
            c, d = _across(face, a, b)
            following.append(c)
            ends.append(d)
        _require(ends == following[1:] + following[:1], "inconsistent sector correspondence")
        if following == left:
            break
        if len(set(following)) == 1:
            _require(len(left) == 1 and following[0] not in seen, "invalid poles")
            rings.append(following[:1])
            seen.add(following[0])
            break
        right = following
    _require(len(seen) == count and 2 * len(incident) == sum(map(len, used)), "incomplete mesh")
    return rings, n


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return (y * w - z * v, z * u - x * w, x * v - y * u)


def _unit(v):
    length = math.hypot(*v)
    _require(length > 0, "degenerate frame")
    return tuple(x / length for x in v)


def _mean(points):
    return tuple(math.fsum(row) / len(points) for row in zip(*points))


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _separated(a, b, c, d, tol):
    """Test both bounding boxes and the supporting lines of the two segments."""
    for k in (0, 1):
        if max(a[k], b[k]) + tol < min(c[k], d[k]) or max(c[k], d[k]) + tol < min(a[k], b[k]):
            return True
    for p, q, r, s in ((a, b, c, d), (c, d, a, b)):
        margin = math.dist(p, q) * tol
        u, v = _turn(p, q, r), _turn(p, q, s)
        if min(u, v) > margin or max(u, v) < -margin:
            return True
    return False


def _orient(profile, tol):
    edges = list(pairwise(profile + profile[:1]))
    for i, (a, b) in enumerate(edges):
        _require(math.dist(a, b) > tol, "collapsed profile edge")
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            c, d = edges[j]
            _require(_separated(a, b, c, d, tol), "self-intersecting profile")
    area = math.fsum(_turn(profile[0], a, b) for a, b in edges)
    perimeter = math.fsum(math.dist(a, b) for a, b in edges)
    _require(abs(area) > tol * perimeter, "degenerate profile")
    if area < 0:
        profile.reverse()
    start = min(range(len(profile)), key=profile.__getitem__)
    return profile[start:] + profile[:start]


def _frame(axis, radial, n):
    # Resolve the sign even when a permutation reverses a horizontal ring.
    pivot = axis[2] if abs(axis[2]) > 1e-12 else max(axis[:2], key=abs)
    sign = 1 if pivot >= 0 else -1
    axis = tuple(sign * t for t in axis)
    # Shortest rotation from Z, then retain the sample phase modulo one
    # sector so the quaternion can also be used to rebuild the discrete mesh.
    x, y, z = axis
    w, i, j, _ = _unit((1 + z, -y, x, 0))
    u = (1 - 2 * j * j, 2 * i * j, -2 * w * j)
    v = _cross(axis, u)
    angle = math.atan2(_dot(radial, v), _dot(radial, u))
    step = math.tau / n
    offset = round(angle / step)
    phase = angle - offset * step
    c, s = math.cos(phase / 2), math.sin(phase / 2)
    q = [w * c, i * c + j * s, j * c - i * s, w * s]
    directions = []
    for k in range(n):
        theta = angle + sign * k * step
        c, s = math.cos(theta), math.sin(theta)
        directions.append(tuple(c * a + s * b for a, b in zip(u, v)))
    return axis, q, directions


def _measure(rows, centers, axis, radial, n, tol):
    axis, q, directions = _frame(axis, radial, n)
    profile = []
    error = 0.0
    for row, center in zip(rows, centers):
        h = _dot(center, axis)
        r = 0.0
        if len(row) != 1:
            r = math.fsum(_dot(p, d) for p, d in zip(row, directions)) / n
            _require(r > 0, "misaligned ring")
        profile.append([r, h])
        for (x, y, z), (a, b, c) in zip(row, directions):
            error = max(
                error,
                math.hypot(
                    x - h * axis[0] - r * a, y - h * axis[1] - r * b, z - h * axis[2] - r * c
                ),
            )
        _require(error <= tol, "nonuniform or misaligned samples")
    # A float32 acceptance ceiling should not erase thin features in much
    # more precise inputs. Use the actual residual to bound feature resolution.
    # On a sector bisector the faceted radius is r*cos(pi/n). Two
    # nonadjacent bands may each move inward by a full vertex residual.
    resolution = max(32 * math.ulp(1.0), 2 * error) / math.cos(math.pi / n)
    smallest = min(r for r, _ in profile if r)
    _require(2 * smallest * math.sin(math.pi / n) > resolution, "unresolved ring")
    return _orient(profile, resolution), q, error


def _solve(vertices, rings, n, tol):
    rows = [[vertices[i] for i in ring] for ring in rings]
    centers = [_mean(row) for row in rows]
    # The first circular harmonic averages over a full revolution. Local
    # triples are poorly conditioned on dense and float32-quantized rings.
    largest = max(rows, key=lambda row: math.dist(row[0], row[n // 2]) if len(row) > 1 else 0)
    angles = [math.tau * k / n for k in range(n)]

    def harmonic(fn):
        weights = list(map(fn, angles))
        return tuple(math.fsum(a * b for a, b in zip(coord, weights)) for coord in zip(*largest))

    radial, tangent = harmonic(math.cos), harmonic(math.sin)
    normal = _cross(radial, tangent)
    if all(p[2] == row[0][2] for row in rows for p in row):
        # Native local Z survives float32 storage exactly, even for thin
        # parts, spherical meshes, and flat annuli with many concentric rings.
        axis = (0, 0, math.copysign(1, normal[2]))
    else:
        axis = _unit(normal)
        # For slender objects, widely separated centers give a longer baseline.
        low = min(centers, key=lambda p: _dot(p, axis))
        high = max(centers, key=lambda p: _dot(p, axis))
        if math.dist(low, high) > 4 * math.hypot(*radial) / n:
            axis = _unit(_sub(high, low))
    return _measure(rows, centers, axis, radial, n, tol)


def fit(vertices, faces) -> dict:
    """Fit one closed lathe to xyz vertices and zero-based face index loops.

    The CCW [radius, height] profile is relative to center, the vertex
    centroid in mesh coordinates. q rotates local Z to the inferred axis
    and preserves azimuth modulo one sector, in [w,x,y,z] order. The axis
    points toward +Z unless horizontal. max_error is the largest 3D sample
    residual in mesh units.

    Raise ValueError unless there is a unique decomposition into connected
    quad bands and optional triangle fans. Face order, starting corners and
    winding are immaterial. Points omitted along the axis leave no evidence.
    """
    try:
        points = []
        for point in vertices:
            x, y, z = point
            _require(
                all(math.isfinite(t) and not isinstance(t, bool) for t in (x, y, z)),
                "invalid vertex",
            )
            points.append((float(x), float(y), float(z)))
        _require(points, "empty mesh")
        origin = _mean(points)
        points = [_sub(p, origin) for p in points]
        scale = max(math.hypot(*p) for p in points)
        _require(0 < scale < math.inf, "degenerate mesh")
        points = [tuple(x / scale for x in p) for p in points]
        # Allow float32 coordinates, with limited extra slack for translations.
        tol = min(1e-5, max(1e-6, 1.5e-7 * max(map(abs, origin)) / scale))
        seed, incident = _topology(len(points), faces)
    except (TypeError, OverflowError) as exc:
        raise ValueError("invalid mesh data") from exc

    solution = None
    # A quad has two possible grid directions. A triangle has three
    # possible poles (all three can work on a regular octahedron).
    for start in range(3 if len(seed) == 3 else 2):
        try:
            rings, n = _trace(seed, incident, start, len(points))
            profile, q, error = _solve(points, rings, n, tol)
        except ValueError:
            continue
        _require(solution is None, "ambiguous revolution axis")
        solution = {
            "profile": [[r * scale, z * scale] for r, z in profile],
            "center": list(origin),
            "q": q,
            "sectors": n,
            "max_error": error * scale,
        }
    _require(solution is not None, "unrecognized or incomplete lathe")
    return solution
