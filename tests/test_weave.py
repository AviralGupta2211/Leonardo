"""Host-side contact, geometry and animation checks for the controlled membrane."""

import runpy
from itertools import pairwise
from math import cos, hypot, pi, sin, sqrt
from pathlib import Path
from types import SimpleNamespace

import pytest

from leonardo.studio import weave as w


def test_standalone_worker_and_observer_index(monkeypatch):
    path = Path(w.__file__)
    monkeypatch.syspath_prepend(str(path.parent))
    worker = runpy.run_path(str(path))
    vertices, faces = worker["_grid"]()
    assert worker["CENTER_INDEX"] == 4704
    assert vertices[4704] == (0, 0, 0)
    assert vertices[0] == (-0.65, -0.65, 0)
    assert vertices[-1] == (0.65, 0.65, 0)
    assert len(vertices) == 97**2 and len(faces) == 96**2
    assert len(set(faces)) == len(faces)
    for a, b, c, d in faces:
        assert (b, c, d) == (a + 1, a + 98, a + 97)
        assert vertices[b][0] > vertices[a][0] and vertices[d][1] > vertices[a][1]


@pytest.mark.parametrize("depth", [-0.038, 0, 0.035, 0.21, 0.28])
def test_signed_depth_symmetry_and_clamps(depth):
    assert w.fabric_z(0, 0, depth) == pytest.approx(-depth, abs=1e-14)
    vertices, _ = w._grid()
    for x, y, _ in vertices:
        z = w.fabric_z(x, y, depth)
        if abs(x) == 0.65 or abs(y) == 0.65 or not depth:
            assert z == 0.0
        assert min(0, -depth) - 1e-14 <= z <= max(0, -depth) + 1e-14
        assert abs(z - w.fabric_z(-y, x, depth)) < 1e-14
        assert abs(z - w.fabric_z(x, -y, depth)) < 1e-14


def test_compression_folds_taper_outside_contact_and_at_clamp():
    folds = [w._modes(x, y)[1] for x, y, _ in w._grid()[0]]
    assert -0.007 < min(folds) < -0.004
    assert 0.004 < max(folds) < 0.007
    assert abs(w._modes(0.64, 0)[1]) < 0.00004
    assert w._weights(-0.04)[1] == w._weights(0)[1] == 0
    assert 0 < w._weights(0.035)[1] < w._weights(0.21)[1] < w._weights(0.28)[1]


def test_analytic_contact_through_full_travel():
    for mm in range(0, 281, 5):
        depth = mm / 1000
        for i in range(61):
            r = i * 0.002
            underside = 0.12 - depth - sqrt(max(0, 0.12**2 - r**2))
            for j in range(9):
                angle = pi * j / 32
                z = w.fabric_z(r * cos(angle), r * sin(angle), depth)
                assert z <= underside + 1e-14


def test_entire_faces_clear_sphere_for_either_triangulation():
    # The lower sphere rises at least r²/(2R) from contact. On a grid
    # square, any barycentric interpolation of r² exceeds the true r² by
    # at most h²/2 (the two coordinate variances, each <= h²/4).
    # Check that margin at every corner, except for the flat central patch.
    # Rise scales linearly with depth here, so full load bounds all samples.
    vertices, faces = w._grid()
    h = vertices[1][0] - vertices[0][0]
    flat = 0
    for face in faces:
        points = [vertices[i] for i in face]
        if min(hypot(x, y) for x, y, _ in points) > 0.12:
            continue
        for x, y, _ in points:
            sag, folds = w._modes(x, y)
            assert folds == 0
            if 4704 in face:
                assert sag == -0.28
            else:
                assert sag + 0.28 <= (x * x + y * y - h * h / 2) / 0.24
        flat += 4704 in face
    assert flat == 4


def test_mitres_clamp_all_sides_and_legs_meet_floor(monkeypatch):
    parts = {}

    def capture(scene, name, geometry, mat, *, bevel):
        part = SimpleNamespace(
            vertices=geometry[0], rotation_euler=SimpleNamespace(z=0), bevel=bevel
        )
        parts[name] = part
        return part

    monkeypatch.setattr(w, "_mesh", capture)
    monkeypatch.setattr(w, "_oak", lambda name, stretch: None)
    w._frame(None)
    assert len(parts) == 8
    joins = []
    feet = set()
    for i, side in enumerate(("Front", "Right", "Back", "Left"), 1):
        rail = parts["Rail." + side]
        angle = rail.rotation_euler.z
        a, b = cos(angle), sin(angle)
        corners = [
            (round(a * x - b * y, 6), round(b * x + a * y, 6)) for x, y, _ in rail.vertices[:4]
        ]
        assert {abs(v) for p in corners[:2] for v in p} == {0.695}
        assert {abs(v) for p in corners[2:] for v in p} == {0.65}
        joins.append(((corners[0], corners[3]), (corners[1], corners[2])))
        bottom, top = sorted({z for _, _, z in rail.vertices})
        assert bottom < 0 < top - rail.bevel
        leg = parts[f"Leg.{i}"]
        x, y, z = leg.location
        feet.add((x, y))
        assert abs(x) == abs(y) == pytest.approx(0.6725)
        assert {z + dz for _, _, dz in leg.vertices} == {-0.43, bottom}
    assert len(feet) == 4
    assert all(joins[i][1] == joins[(i + 1) % 4][0] for i in range(4))

    vertices, _ = w._sweep()
    profile = [(y, z) for _, y, z in vertices[::2]]
    assert profile[0][0] < -0.695 < 0.695 < profile[1][0]
    assert profile[0][1] == profile[1][1] == -0.43
    assert profile[-1][0] == profile[-2][0] and profile[-1][1] > 1
    assert all(y1 >= y0 and z1 >= z0 for (y0, z0), (y1, z1) in pairwise(profile))


@pytest.mark.parametrize(
    "invalid", [[0.08, 0.039], [0.5, 0.281], [float("nan"), 0], [0.2, float("inf")]]
)
def test_invalid_sample_rejected_before_assembly(invalid):
    with pytest.raises(ValueError, match="frame 2"):
        w.build(None, [[0.84, 0], invalid])


def test_build_preserves_release_and_contact_on_editable_curves(monkeypatch):
    # Stand in for the three animated Blender channels, including slider limits.
    def channel():
        point = SimpleNamespace(interpolation="BEZIER")
        curve = SimpleNamespace(keyframe_points=[point])
        action = SimpleNamespace(fcurves=[curve])
        return SimpleNamespace(animation_data=SimpleNamespace(action=action), point=point, keys=[])

    ball, keys = channel(), channel()
    ball.location = SimpleNamespace(z=0)
    ball.keyframe_insert = lambda data_path, index, frame: ball.keys.append(
        (frame, data_path, index, ball.location.z)
    )
    blocks = []

    def add_key(name, from_mix):
        assert not from_mix
        data = [SimpleNamespace(co=SimpleNamespace(z=0)) for _ in range(97**2)]
        block = SimpleNamespace(data=data, id_data=keys, keys=[], slider_min=0)

        def insert(data_path, frame):
            assert data_path == "value" and block.slider_min <= block.value <= 1
            block.keys.append((frame, block.value))

        block.keyframe_insert = insert
        blocks.append(block)
        return block

    class Fabric(dict):
        shape_key_add = staticmethod(add_key)

    fabric = Fabric()
    monkeypatch.setattr(w, "_ball", lambda scene: ball)
    monkeypatch.setattr(w, "_mesh", lambda scene, name, grid, mat: fabric)
    monkeypatch.setattr(w, "_fabric_material", lambda: None)
    monkeypatch.setattr(w, "_frame", lambda scene: None)
    monkeypatch.setattr(w, "_cove", lambda scene: None)
    samples = [[0.84, 0], [-0.16, 0.28], [0.17, -0.038]] + [[0.085, 0.035]] * 93
    assert w.build(None, samples) is None
    assert ball.point.interpolation == keys.point.interpolation == "LINEAR"
    basis, sag, folds = blocks
    center = fabric["center_index"]
    assert center == 4704 and basis.data[center].co.z == folds.data[center].co.z == 0
    for i, ((z, depth), transform, (frame, load), (f, compression)) in enumerate(
        zip(samples, ball.keys, sag.keys, folds.keys, strict=True), 1
    ):
        assert transform == (i, "location", 2, z)
        assert frame == f == i
        assert load * sag.data[center].co.z == pytest.approx(-depth, abs=1e-14)
        assert (load, compression) == w._weights(depth)
