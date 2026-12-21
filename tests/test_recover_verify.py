"""Synthetic polygon meshes only. No Blender runtime or recovery code."""

import json
import math
import random

import pytest

from experiments.lathe_blend import SEGMENTS, lathe
from experiments.recover_verify import verify

CAP = [[0, -1], [1, -1], [1, 0.4], [0.6, 0.4], [0, 1], [0, 0]]
SLEEVE = [[0.25, 1], [0.25, -1], [1, -1], [1, 1]]


def mesh(profile=CAP):
    vertices, faces, _ = lathe(profile)
    fit = {
        "profile": profile,
        "center": [0, 0, 0],
        "q": [1, 0, 0, 0],
        "sectors": SEGMENTS,
        "max_error": 0,
    }
    return vertices, faces, fit


def twist(point, angle):
    x, y, z = point
    c, s = math.cos(angle), math.sin(angle)
    return (c * x - s * y, s * x + c * y, z)


@pytest.mark.parametrize("profile", [CAP, SLEEVE, [[1, 0], [0, 1], [0, -1]]])
@pytest.mark.parametrize("scale", [1e-7, 1.0, 1e7])
def test_unlabelled_rigid_mesh(profile, scale):
    vertices, faces, fit = mesh([[scale * r, scale * z] for r, z in profile])
    # Rotate about (1,1,0) after applying an unpublished axial twist.
    angle = 1.31
    s, c = math.sin(angle), math.cos(angle)
    a = math.sin(angle / 2) / math.sqrt(2)
    fit["q"] = [-math.cos(angle / 2), -a, -a, 0]
    fit["center"] = [3 * scale, -7 * scale, scale]
    fit["profile"] = fit["profile"][1:] + fit["profile"][:1]
    fit["metadata"] = {"vertex_order": "wrong"}

    def transform(point):
        x, y, z = twist(point, 0.7631)
        cross = (z, -z, y - x)
        return tuple(
            c * v + s * k / math.sqrt(2) + (1 - c) * projection + offset
            for v, k, projection, offset in zip(
                (x, y, z), cross, ((x + y) / 2, (x + y) / 2, 0), fit["center"]
            )
        )

    rng = random.Random(68)
    order = list(range(len(vertices)))
    rng.shuffle(order)
    remap = {old: new for new, old in enumerate(order)}
    mixed = []
    for face in faces:
        k = rng.randrange(len(face))
        mixed.append(tuple(remap[i] for i in face[k:] + face[:k]))
    rng.shuffle(mixed)
    result = verify([transform(vertices[i]) for i in order], mixed, fit)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["passed"] is result["watertight"] is True
    assert result["sectors"] == 192
    assert result["poles"] == (0 if profile == SLEEVE else 2)
    assert result["vertices"] - result["edges"] + result["faces"] == result["euler_characteristic"]
    assert result["euler_characteristic"] == result["poles"]
    assert result["max_error"] < 1e-12 * scale


def test_small_revolution():
    vertices = [(0, 0, -1), (1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0), (0, 0, 1)]
    faces = [(0, b, a) for a, b in [(1, 2), (2, 3), (3, 4), (4, 1)]]
    faces += [(a, b, 5) for _, b, a in faces]
    fit = {
        "profile": [[0, -1], [1, 0], [0, 1]],
        "center": [0] * 3,
        "q": [1, 0, 0, 0],
        "sectors": 4,
        "max_error": 0,
    }
    assert verify(vertices, faces, fit)["faces"] == 8


def test_small_translated_mesh_keeps_independent_scale_limit():
    vertices, faces, fit = mesh([[r * 1e-7, z * 1e-7] for r, z in CAP])
    center = fit["center"] = (8, -4, 16)
    shifted = [tuple(v + c for v, c in zip(p, center)) for p in vertices]
    result = verify(shifted, faces, fit)
    assert result["tolerance"] <= 2e-12
    shifted[1] = (8 + 1.01e-7, -4, 16 - 1e-7)
    with pytest.raises(ValueError):
        verify(shifted, faces, fit | {"max_error": 1})


def test_face_integrity():
    vertices, faces, fit = mesh()
    a, b, c, d = faces[SEGMENTS]
    for bad in [
        faces[:-1],
        faces + [faces[-1]],
        faces[1:] + [faces[-1]],
        faces[1:] + [faces[0][::-1]],
        [f[::-1] for f in faces],
        faces[:SEGMENTS] + [(a, c, b, d)] + faces[SEGMENTS + 1 :],
        faces[:SEGMENTS] + [(a, b, c), (c, d, a)] + faces[SEGMENTS + 1 :],
    ]:
        with pytest.raises(ValueError):
            verify(vertices, bad, fit)


def test_closed_but_skew_band():
    vertices, faces, fit = mesh()
    # Shift only one side of one band. All edges still have opposite pairs.
    for j in range(SEGMENTS):
        a, b, c, _d = faces[j + SEGMENTS]
        faces[j + SEGMENTS] = a, b, 1 + SEGMENTS + (j + 2) % SEGMENTS, c
    with pytest.raises(ValueError, match="sector face"):
        verify(vertices, faces, fit)


def test_spurious_closed_faces_using_existing_vertices():
    vertices, faces, fit = mesh()
    # A tetrahedron on four non-neighbouring vertices passes edge pairing.
    a, b, c, d = 1, 49, 97, SEGMENTS + 145
    extra = [(a, b, c), (a, d, b), (b, d, c), (c, d, a)]
    with pytest.raises(ValueError, match="spurious"):
        verify(vertices, faces + extra, fit)


@pytest.mark.parametrize("index", [-1, 10**6, True, 1.0, None, 0])
def test_invalid_corner(index):
    vertices, faces, fit = mesh()
    faces[0] = (0, 2, index)
    with pytest.raises(ValueError):
        verify(vertices, faces, fit)


def test_incomplete_revolution():
    vertices, faces, fit = mesh()
    for wrong in [
        vertices[1:],
        vertices + [vertices[0]],
        vertices[:1] + [vertices[2]] + vertices[2:],
    ]:
        with pytest.raises(ValueError):
            verify(wrong, faces, fit)


def test_single_phase_required_even_with_perfect_radial_fit():
    vertices, faces, fit = mesh(SLEEVE)
    for count in (1, SEGMENTS):
        wrong = [twist(p, 0.001) for p in vertices[:count]] + vertices[count:]
        with pytest.raises(ValueError):
            verify(wrong, faces, fit)


def test_one_common_phase_can_satisfy_asymmetric_noise():
    vertices, faces, fit = mesh(SLEEVE)
    # A mean angle would put the last point outside tolerance, but a half
    # sector rotation accounts for all the vertices within the error budget.
    half = math.pi / SEGMENTS
    noisy = [twist(p, half + 1e-6) for p in vertices]
    noisy[-1] = twist(vertices[-1], half - 1e-6)
    result = verify(noisy, faces, fit | {"max_error": 1e-6})
    assert result["max_error"] <= result["tolerance"]
    with pytest.raises(ValueError):
        verify(noisy, faces, fit | {"max_error": 0.9e-6})


def test_error_budget_and_independent_scale_limit():
    vertices, faces, fit = mesh()
    vertices[1] = (1 + 1e-6, 0, -1)
    with pytest.raises(ValueError):
        verify(vertices, faces, fit | {"max_error": 1e-7})
    result = verify(vertices, faces, fit | {"max_error": 2e-6})
    assert result["max_error"] == pytest.approx(1e-6)
    assert result["relative_error"] == pytest.approx(5e-7)
    vertices[1] = (1.001, 0, -1)
    with pytest.raises(ValueError):
        verify(vertices, faces, fit | {"max_error": 1e6})


def test_folded_corner_inside_vertex_tolerance():
    # A tiny tangential displacement folds a thin ledge over itself.
    outer = 1 + 1e-7
    vertices, faces, fit = mesh([[0, -1], [1, -1], [1, 0], [outer, 0], [outer, 1], [0, 1]])
    fit["max_error"] = 2e-5
    assert verify(vertices, faces, fit)["passed"]
    index = 1 + 2 * SEGMENTS
    vertices[index] = twist(vertices[index], 1.5e-5)
    with pytest.raises(ValueError, match="folded"):
        verify(vertices, faces, fit)


@pytest.mark.parametrize(
    "changes",
    [
        {"q": [0, 0, 0, 0]},
        {"q": [1, 0, 0, 1]},
        {"q": [0, 1, 0, 0]},
        {"center": [0, 0, 0.1]},
        {"center": [math.nan, 0, 0]},
        {"sectors": 191},
        {"sectors": 192.0},
        {"sectors": True},
        {"max_error": -1},
        {"max_error": math.inf},
        {"max_error": False},
        {"profile": [[r * 1.1, z] for r, z in CAP]},
    ],
)
def test_bad_fit(changes):
    vertices, faces, fit = mesh()
    with pytest.raises(ValueError):
        verify(vertices, faces, fit | changes)


def test_invalid_input_raises_value_error():
    vertices, faces, fit = mesh()
    with pytest.raises(ValueError):
        verify(vertices, faces, {})
    for point in [(), (0, 0, math.inf), (0, 0, math.nan), (0, 0, 10**1000), ("0", 0, 0)]:
        vertices[0] = point
        with pytest.raises(ValueError):
            verify(vertices, faces, fit)


@pytest.mark.parametrize(
    "profile",
    [
        CAP[::-1],
        CAP + CAP[:1],
        [[-1, 0], [1, 0], [1, 1]],
        [[0, 0], [2, 0], [1, 0], [1, 1], [0, 1]],  # backtrack
        [[1, 0], [4, 0], [1, 2], [2, 2]],  # crossing with positive signed area
        [[1, 0], [3, 0], [3, 2], [2, 0], [1, 2]],  # non-adjacent touch
        [[0, 0], [1, -1], [1, 1]],  # isolated pole
    ],
)
def test_invalid_profile(profile):
    vertices, faces, fit = mesh()
    with pytest.raises(ValueError, match="profile|radius|pole"):
        verify(vertices, faces, fit | {"profile": profile})
