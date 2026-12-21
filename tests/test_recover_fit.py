"""Synthetic meshes only. No scene or Blender dependency."""

import math
import random
import struct

import pytest

from experiments import lathe_blend
from experiments.recover_fit import fit

CAP = [(0, -1), (1, -1), (2, -1), (2, 0), (1.8, 0), (1.8, 1), (0, 1)]
BORE = [(0.3, -1), (2, -1), (2, 0), (1.6, 0), (1.6, 1), (0.3, 1), (0.3, 0.5)]
TIP = [(0, 0), (1, 0), (0, 2)]


def mesh(profile):
    return lathe_blend.lathe(profile)[:2]


def shuffled(vertices, faces):
    rng = random.Random(68)
    order = list(range(len(vertices)))
    rng.shuffle(order)
    new = {old: i for i, old in enumerate(order)}
    polygons = []
    for face in faces:
        ids = [new[v] for v in face]
        if rng.randrange(2):
            ids.reverse()
        k = rng.randrange(len(ids))
        polygons.append(ids[k:] + ids[:k])
    rng.shuffle(polygons)
    return [vertices[i] for i in order], polygons


def rotate(q, point):
    w, i, j, k = q
    x, y, z = point
    a, b, c = 2 * (j * z - k * y), 2 * (k * x - i * z), 2 * (i * y - j * x)
    return (x + w * a + j * c - k * b, y + w * b + k * a - i * c, z + w * c + i * b - j * a)


def place(q, center, point):
    return tuple(a + b for a, b in zip(center, rotate(q, point)))


def check_profile(actual, expected, tol=1e-12):
    assert len(actual) == len(expected)
    assert all(isinstance(p, list) and len(p) == 2 for p in actual)
    assert any(
        all(math.dist(a, b) < tol for a, b in zip(actual, expected[i:] + expected[:i]))
        for i in range(len(actual))
    )


@pytest.mark.parametrize(
    "profile",
    [
        CAP,
        BORE,
        TIP,
        [(0, -1), (1, 0), (0, 1)],
        [(1e-5, 0), (1, 0), (1, 1), (1e-5, 1)],
        [(0, 0), (1, 0), (1, 1e-7), (0, 1e-7)],
    ],
)
def test_native_192(profile):
    vertices, faces = shuffled(*mesh(profile))
    result = fit(vertices, faces)
    assert result.keys() == {"profile", "center", "q", "sectors", "max_error"}
    assert result["sectors"] == 192
    assert result["max_error"] < 1e-12
    assert result["q"] == pytest.approx([1, 0, 0, 0], abs=1e-14)
    x, y, z = result["center"]
    assert math.hypot(x, y) < 1e-14
    check_profile([[r, h + z] for r, h in result["profile"]], profile)


def test_native_float32_spherical_bands():
    arc = [(math.sin(k * math.pi / 12), -math.cos(k * math.pi / 12)) for k in range(1, 12)]
    profile = [(0, -1), *arc, (0, 1)]
    vertices, faces = mesh(profile)
    vertices = [struct.unpack("fff", struct.pack("fff", *p)) for p in vertices]
    result = fit(*shuffled(vertices, faces))
    check_profile(result["profile"], profile, 1e-7)
    assert result["q"] == pytest.approx([1, 0, 0, 0], abs=1e-8)
    assert result["max_error"] < 1e-7


def test_unobservable_intermediate_axis_vertex():
    result = fit(*shuffled(*mesh([*TIP, (0, 1)])))
    z = result["center"][2]
    check_profile([[r, h + z] for r, h in result["profile"]], TIP)


@pytest.mark.parametrize("angle", [1e-7, 2.6])
def test_slender_tilted_axis(angle):
    profile = [(0, -10), (0.1, -10), (0.25, 2), (0, 50)]
    vertices, faces = mesh(profile)
    offset = math.fsum(p[2] for p in vertices) / len(vertices)
    q = (math.cos(angle / 2), 0, math.sin(angle / 2), 0)
    vertices = [rotate(q, p) for p in vertices]
    result = fit(*shuffled(vertices, faces))
    sign = 1 if math.cos(angle) >= 0 else -1
    axis = rotate(result["q"], (0, 0, 1))
    assert axis == pytest.approx([sign * math.sin(angle), 0, sign * math.cos(angle)], abs=1e-13)
    assert result["max_error"] < 1e-12
    restored = [[r, sign * h + offset] for r, h in result["profile"]]
    check_profile(restored[::sign], profile)


@pytest.mark.parametrize("profile", [CAP, BORE, TIP])
@pytest.mark.parametrize("float32", [False, True])
def test_rigid_transform(profile, float32):
    vertices, faces = mesh(profile)
    q = [a / math.sqrt(30) for a in (4, 1, -2, 3)]
    shift = (2.75, -4.5, 7.1)
    vertices = [place(q, shift, p) for p in vertices]
    if float32:
        vertices = [struct.unpack("fff", struct.pack("fff", *p)) for p in vertices]
    result = fit(*shuffled(vertices, faces))
    tol = 1e-6 if float32 else 1e-12
    assert math.hypot(*result["q"]) == pytest.approx(1)
    axis = rotate(q, (0, 0, 1))
    assert rotate(result["q"], (0, 0, 1)) == pytest.approx(axis, abs=tol)
    dz = sum((a - b) * d for a, b, d in zip(result["center"], shift, axis))
    check_profile([[r, z + dz] for r, z in result["profile"]], profile, tol)
    # The quaternion also preserves phase. Rebuild one full revolution
    # per profile point, with no dependence on vertex or face numbering.
    first = min(
        range(len(profile)),
        key=lambda i: math.dist(result["profile"][i], (profile[0][0], profile[0][1] - dz)),
    )
    ordered = result["profile"][first:] + result["profile"][:first]
    rebuilt, _ = mesh(ordered)
    rebuilt = [place(result["q"], result["center"], p) for p in rebuilt]
    errors = []
    start = 0
    for size in lathe_blend.ring_sizes(profile):
        ring = rebuilt[start : start + size]
        offset = min(range(size), key=lambda j: math.dist(vertices[start], ring[j]))
        errors.extend(
            math.dist(vertices[start + i], ring[(offset + i) % size]) for i in range(size)
        )
        start += size
    assert max(errors) == pytest.approx(result["max_error"], abs=1e-13)
    assert result["max_error"] < tol
    if float32:
        assert result["max_error"] > 0


def sectors(monkeypatch, n):
    monkeypatch.setattr(lathe_blend, "SEGMENTS", n)
    monkeypatch.setattr(lathe_blend, "CIRCLE", lathe_blend.circle(0))
    monkeypatch.setattr(lathe_blend, "MIDPOINTS", lathe_blend.circle(0.5))


@pytest.mark.parametrize("n", [3, 4, 9, 32])
def test_other_counts_and_horizontal_axis(monkeypatch, n):
    sectors(monkeypatch, n)
    vertices, faces = mesh(BORE)
    result = fit(*shuffled([(z, x, y) for x, y, z in vertices], faces))
    assert result["sectors"] == n
    assert abs(rotate(result["q"], (0, 0, 1))[0]) == pytest.approx(1)
    assert result["max_error"] < 1e-12


def test_multiple_valid_axes(monkeypatch):
    sectors(monkeypatch, 4)
    with pytest.raises(ValueError, match="ambiguous"):
        fit(*shuffled(*mesh([(0, -1), (1, 0), (0, 1)])))
    assert fit(*shuffled(*mesh(TIP)))["sectors"] == 4


@pytest.mark.parametrize(
    "vertices, faces",
    [
        ([], []),
        (None, []),
        ([(0, 1), (1, 2, 3)], []),
        ([(0, 1, 2), (2, 1, 0)], [(0, 1, 2.0)]),
        ([(0, 1, 2), (2, 1, 0)], None),
    ],
)
def test_malformed_inputs(vertices, faces):
    with pytest.raises(ValueError):
        fit(vertices, faces)


@pytest.mark.parametrize("damage", ["hole", "duplicate", "loose", "index", "bowtie", "repeat"])
def test_bad_topology(damage):
    vertices, faces = mesh(BORE)
    a, b, c, d = faces[0]
    if damage == "hole":
        faces.pop()
    elif damage == "duplicate":
        faces.append(faces[0][::-1])
    elif damage == "loose":
        vertices.append((0, 0, 0))
    elif damage == "index":
        faces[0] = a, b, c, -1
    elif damage == "bowtie":
        faces[0] = a, c, b, d
    else:
        faces[0] = a, a, c, d
    with pytest.raises(ValueError):
        fit(vertices, faces)


@pytest.mark.parametrize("damage", ["dent", "phase", "shift", "ellipse", "slide", "nan", "inf"])
def test_bad_samples(damage):
    vertices, faces = mesh(CAP)
    if damage == "dent":
        vertices[38] = (0, 0, 0)
    elif damage == "phase":
        # Perfect rings with a whole sector of twist. Point sets alone agree.
        vertices[1:193] = vertices[2:193] + vertices[1:2]
    elif damage == "shift":
        vertices[0] = (0.01, 0, -1)
    elif damage == "ellipse":
        vertices = [(x * 1.02, y, z) for x, y, z in vertices]
    elif damage == "slide":
        vertices[1] = (math.cos(0.003), math.sin(0.003), -1)
    else:
        vertices[0] = (0, float(damage), 0)
    with pytest.raises(ValueError):
        fit(*shuffled(vertices, faces))


def test_disconnected_mesh():
    vertices, faces = mesh(CAP)
    other = [(x, y, z + 4) for x, y, z in vertices]
    extra = [tuple(i + len(vertices) for i in face) for face in faces]
    with pytest.raises(ValueError):
        fit(vertices + other, faces + extra)


@pytest.mark.parametrize(
    "profile",
    [
        [(1, -1), (3, 1), (1, 1), (2, -1)],
        [(1, 0), (2, 0), (3, 0)],
        [(0, -1), (1, 0), (0, -1)],
        [(0, 0), (1, 0), (0.5, 0), (0.5, 1), (0, 1)],
    ],
)
def test_invalid_profile(profile):
    with pytest.raises(ValueError):
        fit(*mesh(profile))
