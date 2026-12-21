"""Exercise the two public Forge plans without starting Blender."""

import json
import sys
from collections import Counter
from math import cos, hypot, sin, tau
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from experiments import alloy_extract, forge_wheels
from leonardo.transmission import design
from tests.test_alloy_extract import new_material

REQUESTS = Path(__file__).parents[1] / "experiments/transmission/requests.json"


def _plan(name):
    return json.loads(json.dumps(design(json.loads(REQUESTS.read_text())[name])))


def _check_solid(mesh):
    edges = Counter((face[i - 1], b) for face in mesh.faces for i, b in enumerate(face))
    assert all(count == 1 and edges[b, a] == 1 for (a, b), count in edges.items())
    assert len(mesh.vertices) == len(set(mesh.vertices))
    assert len(mesh.indices) == len(mesh.faces)
    assert set(mesh.indices) == set(mesh.slots.values())
    return len(mesh.vertices) - len(edges) // 2 + len(mesh.faces)


def test_involutes_and_open_web():
    for spec in _plan("original")["wheels"]:
        mesh = forge_wheels._wheel(spec)
        spokes = {"driver": 5, "idler": 6, "output": 7}[spec["id"]]
        # A bored wheel has genus one plus one handle for each through-port.
        assert _check_solid(mesh) == -2 * spokes
        for z in (0.0034, 0.15 - 0.0034):
            assert [[x, y] for x, y, h in mesh.vertices if h == z] == spec["profile"]
        assert min(z for x, y, z in mesh.vertices) > -0.016
        assert min(hypot(x, y) for x, y, z in mesh.vertices) > 0.065
        # Check both diagonals of horizontal quads, including the tight
        # corners near the cutter radii. Tooth fans must also face out.
        for face in mesh.faces:
            points = [mesh.vertices[i] for i in face]
            height = points[0][2]
            if height in (0, 0.031, 0.119, 0.15) and all(p[2] == height for p in points):
                for i, (x, y, z) in enumerate(points):
                    a, b, _ = points[i - 2]
                    c, d, _ = points[i - 1]
                    cross = (c - a) * (y - b) - (d - b) * (x - a)
                    assert cross * (z - 0.075) > 0

        # Vertical sight lines through each port clear the entire solid.
        radius = 0.60 * min(hypot(x, y) for x, y in spec["profile"])
        for j in range(spokes):
            angle = tau * (j + 0.5) / spokes
            x, y = radius * cos(angle), radius * sin(angle)
            for face in mesh.faces:
                xs = [mesh.vertices[i][0] - x for i in face]
                if min(xs) <= 0 <= max(xs):
                    ys = [mesh.vertices[i][1] - y for i in face]
                    if min(ys) <= 0 <= max(ys):
                        sides = [xs[k - 1] * ys[k] - ys[k - 1] * xs[k] for k in range(len(face))]
                        assert min(sides) < 0 < max(sides)


def test_fittings():
    for keyed in (True, False):
        shaft = forge_wheels._shaft(keyed)
        assert _check_solid(shaft) == 2
        assert max(hypot(x, y) for x, y, z in shaft.vertices) == pytest.approx(0.065)
        heights = [z for x, y, z in shaft.vertices]
        assert min(heights) == -0.16
        assert max(heights) == (0.36 if keyed else 0.258)
    assert _check_solid(forge_wheels._key()) == 2
    assert _check_solid(forge_wheels._retainer()) == 0


class _Object(dict):
    def __init__(self, name, mesh, parent):
        self.name = name
        self.mesh = mesh
        self.parent = parent
        self.rotation_euler = NS(z=0)
        self.keys_inserted = []
        curve = NS(keyframe_points=self.keys_inserted)
        self.animation_data = NS(action=NS(fcurves=[curve]))

    def keyframe_insert(self, path, index, frame):
        assert (path, index) == ("rotation_euler", 2)
        self.keys_inserted.append(NS(frame=frame, angle=self.rotation_euler.z))


@pytest.mark.parametrize("name, count", [("original", 11), ("edit", 8)])
def test_create_wheels(monkeypatch, name, count):
    plan = _plan(name)
    before = json.dumps(plan)
    objects = {}
    context = NS(scene=NS(frame_current_final=37))
    data = NS(materials=NS(new=new_material))
    monkeypatch.setitem(sys.modules, "bpy", NS(context=context, data=data))

    def attach(mesh, label, finishes, parent=None, bevel=0):
        assert label not in objects
        for slot in mesh.slots:
            surface = alloy_extract.material(finishes[slot])
            assert surface[-1] == (slot not in {"lock", "cut", "key"})
        objects[label] = _Object(label, mesh, parent)
        return objects[label]

    monkeypatch.setattr(forge_wheels._Mesh, "object", attach)
    wheels = forge_wheels.create_wheels(plan)
    assert json.dumps(plan) == before
    assert list(wheels) == [w["id"] for w in plan["wheels"]]
    assert len(objects) == count
    assert sum(len(f) - 2 for obj in objects.values() for f in obj.mesh.faces) < 100_000
    for spec in plan["wheels"]:
        wheel = wheels[spec["id"]]
        assert wheel.location == (*spec["center"], 0)
        assert wheel.parent is None
        assert wheel["teeth"] == spec["teeth"]
        assert wheel.rotation_euler.z == pytest.approx(spec["phase"] + spec["omega"] * 36 / 95)
        assert len(wheel.keys_inserted) == 96
        for frame, point in enumerate(wheel.keys_inserted, 1):
            assert point.frame == frame and point.interpolation == "LINEAR"
            assert point.angle == pytest.approx(spec["phase"] + spec["omega"] * (frame - 1) / 95)
        for part in ("Shaft", "Retainer", "Parallel key"):
            if part != "Parallel key" or wheel.name != "idler":
                child = objects[f"{wheel.name} | {part}"]
                assert child.parent is wheel and not child.keys_inserted
