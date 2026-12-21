"""Exercise both case layouts and their editable geometry without starting Blender."""

import json
import sys
from collections import Counter
from math import dist, hypot, isfinite
from types import SimpleNamespace

import pytest

from experiments import alloy_extract
from experiments import forge_housing as housing
from experiments.gear_trial import REQUESTS
from leonardo.transmission import design
from tests.test_alloy_extract import new_material


@pytest.fixture(scope="module", params=["original", "edit"])
def build(request):
    plan = design(json.loads(REQUESTS.read_text())[request.param])
    before = json.dumps(plan)
    parts = list(housing._geometry(plan))
    assert json.dumps(plan) == before
    return plan, parts


def _edges(loop):
    return [(loop[i - 1], v) for i, v in enumerate(loop)]


def _side(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _check_flat_polygon(points):
    # Blender triangulates the large concave deck and cage spans on import.
    # Check those boundaries for crossings before they reach the tessellator.
    assert len({p[2] for p in points}) == 1
    edges = sorted(sorted(edge) for edge in _edges(points))
    for i, (a, b) in enumerate(edges):
        for j in range(i + 1, len(edges)):
            c, d = edges[j]
            if c[0] > b[0]:
                break
            if a == c or a == d or b == c or b == d:
                continue
            if max(a[1], b[1]) < min(c[1], d[1]) or max(c[1], d[1]) < min(a[1], b[1]):
                continue
            assert _side(a, b, c) * _side(a, b, d) > 0 or _side(c, d, a) * _side(c, d, b) > 0


def test_alloy_materials(build, monkeypatch):
    _, parts = build
    data = SimpleNamespace(materials=SimpleNamespace(new=new_material))
    monkeypatch.setitem(sys.modules, "bpy", SimpleNamespace(data=data))
    surfaces = {k: alloy_extract.material(m) for k, m in housing._materials().items()}
    assert surfaces.keys() == {f for part, _, _ in parts for f in part.finishes}
    for part, _, _ in parts:
        turned = any(surfaces[key][-1] for key in set(part.finishes))
        assert turned == part.name.endswith(" race")


def test_closed_solids_and_budget(build):
    _, parts = build
    assert len(parts) < 90
    # Leave headroom for the live pin bevels.
    assert sum(len(f) - 2 for p, _, _ in parts for f in p.faces) < 240_000
    for part, _, _ in parts:
        assert len(part.faces) == len(part.finishes)
        assert all(isfinite(x) for vertex in part.vertices for x in vertex)
        assert len(set(part.vertices)) == len(part.vertices)
        if part.name == "Studio tabletop":
            continue
        edges = Counter()
        for face in part.faces:
            assert len(face) >= 3 and len(set(face)) == len(face)
            edges.update(_edges(face))
            if len(face) > 4:
                _check_flat_polygon([part.vertices[i] for i in face])
        assert all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items()), part.name


def test_case_registers_and_recesses(build):
    plan, parts = build
    by_name = {p.name: p.vertices for p, _, _ in parts}
    case = by_name["Lower case"]
    assert min(z for _, _, z in case) == -0.42
    assert max(z for _, _, z in case) == -0.065
    assert all(-0.421 < z < -0.42 for _, _, z in by_name["Studio tabletop"])
    assert max(z for _, _, z in by_name["Socket caps"]) < -0.065
    screws = next(p for p, _, _ in parts if p.name == "Socket caps")
    sockets = [face for face in screws.faces if len(face) == 6]
    assert len(sockets) == 4 + 2 * len(plan["wheels"])
    for socket in sockets:
        assert all(screws.vertices[v][2] == -0.103 for v in socket)
        assert all(
            dist(screws.vertices[i], screws.vertices[j]) == pytest.approx(0.021)
            for i, j in _edges(socket)
        )
    for wheel in plan["wheels"]:
        center = tuple(wheel["center"])
        assert min(dist(center, (x, y)) for x, y, z in case if z >= -0.16) > 0.065
        assert min(dist(center, (x, y)) for x, y, z in case if z == -0.065) == pytest.approx(
            0.856 * wheel["teeth"] * plan["module"] / 2 - 0.006
        )
        for name in ("Socket caps", "Locating dowels"):
            assert min(dist(center, (x, y)) for x, y, _ in by_name[name]) > (
                plan["module"] * (wheel["teeth"] / 2 + 1)
            )
        bearings = [p for p, _, _ in parts if p.center == center]
        assert len(bearings) == 3
        assert max(z for p in bearings for _, _, z in p.vertices) == -0.016
        inner, outer, cage = sorted(bearings, key=lambda p: p.name)
        assert min(hypot(x, y) for x, y, _ in inner.vertices) > 0.065
        assert "Champagne" in cage.finishes
        for z in (-0.050, -0.058):
            radii = [hypot(x, y) for x, y, h in cage.vertices if h == z]
            assert min(radii) > max(hypot(x, y) for x, y, h in inner.vertices if h == -0.059)
            assert max(radii) < min(hypot(x, y) for x, y, h in outer.vertices if h == -0.059)


def test_race_and_separator_motion(build):
    plan, parts = build
    moving = [(p, spec, speed) for p, spec, speed in parts if spec]
    assert len(moving) == 2 * len(plan["wheels"])
    for part, spec, speed in moving:
        assert part.center == tuple(spec["center"])
        if part.name.endswith("inner race"):
            assert speed == 1
        else:
            assert 0 < speed < 0.5
        keys = {}
        curve = SimpleNamespace(keyframe_points=[SimpleNamespace(), SimpleNamespace()])
        obj = SimpleNamespace(
            rotation_euler=SimpleNamespace(),
            animation_data=SimpleNamespace(action=SimpleNamespace(fcurves=[curve])),
        )

        def insert(path, index, frame, obj=obj, keys=keys):
            assert (path, index) == ("rotation_euler", 2)
            keys[frame] = obj.rotation_euler.z

        obj.keyframe_insert = insert
        housing._animate(obj, spec, speed, 37)
        assert all(k.interpolation == "LINEAR" for k in curve.keyframe_points)
        assert keys == pytest.approx(
            {1: speed * spec["phase"], 96: speed * (spec["phase"] + spec["omega"])}
        )
        assert obj.rotation_euler.z == pytest.approx(keys[1] + (keys[96] - keys[1]) * 36 / 95)
