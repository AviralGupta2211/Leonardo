"""Host checks for the standalone product worker. No Blender installation needed."""

import runpy
import sys
from collections import Counter, defaultdict
from itertools import pairwise
from math import cos, hypot, isfinite, pi, remainder, tau
from pathlib import Path
from types import SimpleNamespace

import pytest


class _Mesh:
    def __init__(self, name):
        self.name = name
        self.materials = []

    def from_pydata(self, vertices, edges, faces, *, shade_flat):
        assert not edges and not shade_flat
        self.vertices = vertices
        self.faces = faces

    def update(self):
        self.updated = True


def _material(name):
    # Record sockets and links so we can inspect the actual build on the host.
    def node(kind):
        n = SimpleNamespace(kind=kind, inputs=defaultdict(SimpleNamespace))

        class Outputs:
            def __getitem__(self, socket):
                return n, socket

        n.outputs = Outputs()
        if kind == "ShaderNodeValToRGB":
            n.color_ramp = SimpleNamespace(elements=[SimpleNamespace(), SimpleNamespace()])
        return n

    class Nodes(dict):
        new = staticmethod(node)

    def link(source, target):
        target.source, target.output = source

    bsdf = node("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Anisotropic IOR Level"] = SimpleNamespace()
    nodes = Nodes({"Principled BSDF": bsdf})
    tree = SimpleNamespace(nodes=nodes, links=SimpleNamespace(new=link))
    return SimpleNamespace(name=name, node_tree=tree)


@pytest.fixture(scope="module")
def parts():
    folder = Path(__file__).resolve().parents[1] / "src" / "leonardo" / "studio"
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(folder))
        patch.setitem(sys.modules, "bpy", None)
        worker = runpy.run_module("tin")
        assert Path(worker["__file__"]).resolve() == folder / "tin.py"
        data = SimpleNamespace(
            meshes=SimpleNamespace(new=_Mesh),
            materials=SimpleNamespace(new=_material),
            objects=SimpleNamespace(new=lambda name, mesh: SimpleNamespace(name=name, data=mesh)),
        )
        patch.setitem(sys.modules, "bpy", SimpleNamespace(data=data))
        linked = []
        scene = SimpleNamespace(
            collection=SimpleNamespace(objects=SimpleNamespace(link=linked.append))
        )
        objects = worker["build"](scene)
        assert isinstance(objects, list) and objects == linked
        assert [obj.name for obj in objects] == ["Hero.Tin", "Hero.Soap", "Hero.Lid"]
        assert all(obj.data.updated for obj in objects)
        return objects


def _radius(obj):
    return max(hypot(x, y) for x, y, _ in obj.data.vertices)


def _heights(obj):
    z = [p[2] for p in obj.data.vertices]
    return min(z), max(z)


def test_layout_real_gap_and_budget(parts):
    body, soap, lid = parts
    assert body.location == soap.location == (-0.058, 0, 0)
    assert lid.location == (0.058, 0, 0)
    for metal in (body, lid):
        assert _radius(metal) == pytest.approx(0.053, abs=1e-12)
    right = max(x for x, _, _ in body.data.vertices) + body.location[0]
    left = min(x for x, _, _ in lid.data.vertices) + lid.location[0]
    assert (right, left) == pytest.approx((-0.005, 0.005), abs=1e-12)
    assert _heights(body) == pytest.approx((0, 0.028))
    assert _heights(lid) == pytest.approx((0, 0.012))
    assert sum(len(obj.data.vertices) for obj in parts) < 200_000


@pytest.mark.parametrize("index", range(3), ids=["tin", "soap", "lid"])
def test_closed_consistent_winding_and_shared_poles(parts, index):
    mesh = parts[index].data
    points = mesh.vertices
    assert all(isfinite(v) for p in points for v in p)
    assert len(set(points)) == len(points)
    edges = Counter()
    for face in mesh.faces:
        assert len(face) in (3, 4) and len(set(face)) == len(face)
        edges.update(pairwise((*face, face[0])))
    assert all(0 <= i < len(points) and n == edges[j, i] == 1 for (i, j), n in edges.items())
    assert len(points) - len(edges) // 2 + len(mesh.faces) == 2
    # Check lower and upper cap normals to rule out an entirely inside-out shell.
    for face, sign in [(mesh.faces[0], -1), (mesh.faces[-1], 1)]:
        a, b, c = (points[i] for i in face)
        assert sign * ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) > 0


def _section(obj):
    # The first vertex of each ring lies on the positive X axis.
    return [(x, z) for x, y, z in obj.data.vertices if y == 0 and x >= 0]


@pytest.mark.parametrize("index", [0, 2], ids=["tin", "lid"])
def test_rolled_sections_never_cross_the_return_wall(parts, index):
    def side(a, b, p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

    # A closed mesh can still intersect itself at a rolled hem. Check the
    # entire generating section, including the hidden underside of the lid.
    section = _section(parts[index])
    segments = list(pairwise(section))
    for i, (a, b) in enumerate(segments):
        for c, d in segments[i + 2 :]:
            if side(a, b, c) * side(a, b, d) < 0:
                assert side(c, d, a) * side(c, d, b) > 0
    # The upper roll turns back on itself with a visible inside shoulder.
    top = max(z for _, z in section)
    roll = [r for r, z in section if z > top - 0.0016]
    assert max(roll) == pytest.approx(0.053)
    assert min(roll) <= 0.050


def test_soap_contacts_floor_but_clears_wall_and_rolled_lip(parts):
    body, soap, _ = parts
    floor = body.data.vertices[-1][2]
    bottom, top = _heights(soap)
    assert bottom == pytest.approx(floor, abs=1e-12)
    rim = _heights(body)[1]
    radius = _radius(soap)
    assert 0.026 < top < rim - 0.0005
    assert 0.048 < radius < 0.049
    # Trace the inner section from the centre up to the rim. Allow for the
    # inscribed polygon, so even the middle of each chord clears the soap.
    profile = reversed(_section(body))
    segments = sum(len(face) == 3 and 0 in face for face in body.data.faces)
    for (r0, z0), (r1, z1) in pairwise(profile):
        if max(z0, z1) > floor + 1e-12:
            assert min(r0, r1) * cos(pi / segments) > radius
        if z1 == rim:
            break
    else:
        pytest.fail("No rolled rim above the soap")


def _top_rings(obj, threshold):
    rings = defaultdict(list)
    for x, y, z in obj.data.vertices:
        if z > threshold:
            rings[round(hypot(x, y), 8)].append(z)
    return sorted(rings.items())


def test_raised_spiral_winds_continuously_and_fades_into_round_shoulder(parts):
    rings = _top_rings(parts[1], 0.019)
    angles = []
    for radius, heights in rings:
        if 0.005 <= radius <= 0.038:
            assert 0.0028 < max(heights) - min(heights) < 0.0046
            angles.append(tau * heights.index(max(heights)) / len(heights))
            # Include the closing edge in the slope check.
            assert max(abs(a - b) for a, b in pairwise(heights + heights[:1])) < 0.00018
        if radius >= 0.046:
            assert max(heights) == min(heights)
    advances = [remainder(b - a, tau) for a, b in pairwise(angles)]
    assert all(0 < d < 0.32 for d in advances)
    assert 2.3 < sum(advances) / tau < 2.7
    shoulder = [max(z) for r, z in rings if r >= 0.0461]
    assert len(shoulder) >= 10 and all(a > b for a, b in pairwise(shoulder))


def test_circular_turning_is_in_the_lid_mesh(parts):
    rings = _top_rings(parts[2], 0.0115)
    panel = [z for radius, z in rings if 0.001 < radius < 0.046]
    assert len(panel) > 240
    assert all(max(z) == min(z) for z in panel)
    dz = [b[0] - a[0] for a, b in pairwise(panel)]
    assert 0.000003 < max(map(abs, dz)) < 0.000009
    assert sum(a * b < 0 for a, b in pairwise(dz)) > 80


def test_circular_anisotropy_and_mint_finish(parts):
    body, soap, lid = parts
    (metal,) = lid.data.materials
    assert body.data.materials[0] is metal
    inputs = metal.node_tree.nodes["Principled BSDF"].inputs
    assert inputs["Metallic"].default_value == 1
    assert 0.5 < inputs["Anisotropic IOR Level"].default_value < 0.8
    assert inputs["Anisotropic Rotation"].default_value == 0.25
    tangent = inputs["Tangent"].source
    assert (tangent.direction_type, tangent.axis) == ("RADIAL", "Z")
    rough = inputs["Roughness"].source
    assert rough.operation == "MULTIPLY_ADD"
    assert 0.15 < rough.inputs[2].default_value < 0.22
    assert rough.inputs[1].default_value + rough.inputs[2].default_value < 0.30
    grain = rough.inputs[0].source
    assert grain.noise_dimensions == "1D"
    radius = grain.inputs["W"].source
    assert radius.operation == "LENGTH"
    assert grain.inputs["W"].output == "Value"
    xy = radius.inputs[0].source
    assert xy.operation == "MULTIPLY"
    assert xy.inputs[0].output == "Object"
    assert xy.inputs[1].default_value == (1, 1, 0)
    assert rough.inputs[0].output == "Fac"
    assert inputs["Normal"].source.inputs["Height"].source is grain

    mint = soap.data.materials[0].node_tree.nodes["Principled BSDF"].inputs
    assert mint["Roughness"].default_value > 0.3
    assert 0 < mint["Subsurface Weight"].default_value < 0.3
    assert mint["Normal"].source.kind == "ShaderNodeBump"
    for stop in mint["Base Color"].source.color_ramp.elements:
        red, green, blue, _ = stop.color
        assert 0.2 < red < blue < green < 0.9
