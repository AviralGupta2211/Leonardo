"""Geometry checks for the AFTER RAIN perch, in local millimetres."""

from collections import Counter, defaultdict
from dataclasses import replace
from itertools import pairwise
from math import dist, floor, hypot

import pytest

from experiments.after_rain import leaf

CONTACTS = ((-6.2, 6.0), (6.2, 6.0), (-7.6, -9.2), (7.6, -9.2))


def _target(x, y):
    return 0.007 * x**2 + 0.009 * x - 0.0018 * y**2


@pytest.fixture(scope="module")
def blade():
    return leaf._blade()


@pytest.fixture(scope="module")
def surface(blade):
    return _projection(blade)


def _projection(blade):
    """Independent barycentric ray test. Index top triangles by 1 mm cells."""
    cells = defaultdict(list)
    for face in blade.faces:
        if len(face) != 3:  # The rolled lip is a strip of quads.
            continue
        a, b, c = (blade.points[i] for i in face)
        xs, ys, _ = zip(a, b, c)
        for i in range(floor(min(xs)), floor(max(xs)) + 1):
            for j in range(floor(min(ys)), floor(max(ys)) + 1):
                cells[i, j].append((a, b, c))

    def cast(x, y):
        for (ax, ay, az), (bx, by, bz), (cx, cy, cz) in cells[floor(x), floor(y)]:
            det = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            u = ((x - ax) * (cy - ay) - (y - ay) * (cx - ax)) / det
            v = ((y - ay) * (bx - ax) - (x - ax) * (by - ay)) / det
            if min(u, v, 1 - u - v) >= -1e-9:
                return az + u * (bz - az) + v * (cz - az)
        pytest.fail(f"No blade at {(x, y)}")

    return cast


def test_contact_patch_and_midrib(surface):
    for y in range(-12, 13):
        for x in range(-9, 10):
            if abs(x) >= 2:
                assert leaf.height(x, y) == pytest.approx(_target(x, y), abs=1e-14)
                assert abs(surface(x, y) - _target(x, y)) < 0.01
        assert 0.16 < surface(0, y) - _target(0, y) < 0.42


@pytest.mark.parametrize("x,y", CONTACTS)
def test_feet_on_triangles(surface, x, y):
    for dx, dy in ((0, 0), (-0.55, 0.25), (0.55, -0.25), (0.2, 0.62)):
        z = surface(x + dx, y + dy)
        assert abs(z - _target(x + dx, y + dy)) < 0.03


def test_contact_detects_local_dent_despite_unchanged_formula(blade):
    points = [(x, y, z - 0.075 if hypot(x + 7.6, y + 9.2) < 1 else z) for x, y, z in blade.points]
    dented = _projection(replace(blade, points=points))
    missed = [(x, y) for x, y in CONTACTS if abs(dented(x, y) - leaf.height(x, y)) > 0.03]
    assert missed == [(-7.6, -9.2)]


def test_blade_shape_and_winding(blade):
    assert len(blade.sap) == len(blade.veins) == len(blade.points)
    assert min(y for x, y, z in blade.points) == -113
    assert max(y for x, y, z in blade.points) == 36
    for y in (-9.2, 0, 6):
        assert 48 <= leaf._edge(y, 1) - leaf._edge(y, -1) <= 58
    for face in blade.faces:
        if len(face) == 3:
            (x, y, _), (a, b, _), (c, d, _) = (blade.points[i] for i in face)
            assert (a - x) * (d - y) > (b - y) * (c - x)


def _assert_closed(mesh):
    edges = Counter((a, b) for f in mesh.faces for a, b in zip(f, f[1:] + f[:1]))
    assert all(a != b and n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())
    # Reversing every face also pairs all edges but swaps air and water at a lens.
    volume = 0
    for face in mesh.faces:
        (x, y, z), *rest = (mesh.points[i] for i in face)
        for (a, b, c), (p, q, r) in pairwise(rest):
            volume += x * (b * r - c * q) + y * (c * p - a * r) + z * (a * q - b * p)
    assert volume > 0


def test_petiole_meets_blade_and_exposes_support_frame(surface):
    stalk = leaf._petiole()
    _assert_closed(stalk)
    junction, tangent = leaf.petiole_end()
    assert junction == pytest.approx((-12.572958, -148.7, -32.488453), abs=1e-6)
    assert hypot(*tangent) == pytest.approx(1)
    before, _ = leaf._stalk(1 - 1e-6)
    direction = tuple((b - a) / dist(before, junction) for a, b in zip(before, junction))
    assert direction == pytest.approx(tangent, abs=1e-6)
    for j in stalk.faces[-1]:
        delta = [v - c for v, c in zip(stalk.points[j], junction)]
        assert abs(sum(a * b for a, b in zip(delta, tangent))) < 1e-9
    heights = [z - surface(x, y) for x, y, z in (stalk.points[j] for j in stalk.faces[-2])]
    assert min(heights) < 0 < max(heights)


def _wet_quadrants(bead, cap, gaps):
    return {
        (x > bead.x, y > bead.y)
        for (x, y, _), gap in zip(cap.points, gaps)
        if gap < 0 and hypot(x - bead.x, y - bead.y) > 0.65 * bead.radius
    }


def test_dew_sealed_seated_and_clear_of_feet(blade, surface):
    drops = leaf._dew()
    assert drops == leaf._dew()
    assert sum(d.radius > 1 for d in drops) == 6
    assert sum(d.radius < 0.3 for d in drops) > 30
    for i, bead in enumerate(drops):
        cap = leaf._cap(blade, bead)
        _assert_closed(cap)
        for other in drops[:i]:
            assert hypot(bead.x - other.x, bead.y - other.y) > bead.reach + other.reach
        gaps = []
        for x, y, z in cap.points:
            assert hypot(x - bead.x, y - bead.y) < bead.reach
            assert all(hypot(x - a, y - b) > 2.5 for a, b in CONTACTS)
            gaps.append(z - surface(x, y))
        assert -0.05 < min(gaps) < 0
        assert 0.55 * bead.radius < max(gaps) < 1.55 * bead.radius
        # Look for the buried contact ring around the full drop, even on a slope.
        assert len(_wet_quadrants(bead, cap, gaps)) == 4
        for face in cap.faces:
            if all(gaps[j] < 0 for j in face):
                x, y, z = (sum(c) / len(face) for c in zip(*(cap.points[j] for j in face)))
                assert z < surface(x, y)


def test_dew_detects_lifted_rim_with_centre_still_touching(blade, surface):
    bead = leaf._dew()[0]
    cap = leaf._cap(blade, bead)
    gaps = [
        z + 0.1 * hypot(x - bead.x, y - bead.y) / bead.radius - surface(x, y)
        for x, y, z in cap.points
    ]
    assert min(gaps) < 0 < max(gaps)
    assert not _wet_quadrants(bead, cap, gaps)


def test_perch_mesh_budget(blade):
    meshes = [blade, leaf._petiole(), *(leaf._cap(blade, d) for d in leaf._dew())]
    assert sum(len(f) - 2 for m in meshes for f in m.faces) < 120_000


def test_blender_parenting_and_contact():
    bpy = pytest.importorskip("bpy")
    scene = bpy.context.scene
    state = (scene.camera, scene.frame_current, scene.render.engine, scene.world)
    root = bpy.data.objects.new("Perch probe", None)
    bpy.context.collection.objects.link(root)
    try:
        main = leaf.build(root)
        bpy.context.view_layer.update()
        assert main.parent == root
        assert len(root.children) == 9
        for obj in root.children:
            assert obj.type == "MESH" and not obj.animation_data
            assert not obj.data.validate()
            assert all(p.use_smooth for p in obj.data.polygons)
            assert obj.active_material.use_nodes
        assert main.data.attributes["Perch veins"].domain == "POINT"
        assert state == (scene.camera, scene.frame_current, scene.render.engine, scene.world)
        for x, y in CONTACTS:
            ok, hit, normal, _ = main.ray_cast((x / 1000, y / 1000, 0.02), (0, 0, -1))
            assert ok and normal.z > 0.9
            assert abs(hit.z * 1000 - _target(x, y)) < 0.03
    finally:
        materials = {obj.active_material for obj in root.children}
        for obj in tuple(root.children):
            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)
        for mat in materials:
            bpy.data.materials.remove(mat)
        bpy.data.objects.remove(root, do_unlink=True)
