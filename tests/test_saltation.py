"""Host regressions for the isolated dune worker. No Blender or renders."""

import runpy
from collections import defaultdict
from math import sin
from random import getstate
from statistics import mean
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from leonardo.studio import saltation as sand


def ridge(x):
    return 0.13 * sin(2 * x), 2.18 + 0.30 * x + 0.024 * sin(3 * x)


def height(x, y):
    cy, cz = ridge(x)
    return cz - 0.55 * abs(y - cy)


def test_standalone_worker_import():
    with patch.dict("sys.modules", bpy=None):
        worker = runpy.run_path(sand.__file__)
    assert callable(worker["build"])


@pytest.mark.parametrize("layer", sand._SHEETS, ids=lambda layer: layer.name)
def test_sheets_launch_on_exact_crest_then_shear_and_detach(layer):
    faces, weights, flow, positions = sand._sheet(layer, ridge)
    first = layer.opacity[0][0]
    launch = list(positions(first))
    assert len(flow) == 3 * len(launch) == 3 * len(weights)
    assert all((y, z) == ridge(x) for x, y, z in launch)
    # Outside edges must disappear, even with maximum texture contrast.
    for k, weight in enumerate(weights):
        j, i = divmod(k, sand._NX + 1)
        if i in (0, sand._NX) or j in (0, sand._NV):
            assert weight == 0
    assert 0.8 < max(weights) <= 1
    assert all(len(set(face)) == 4 and max(face) < len(weights) for face in faces)
    early, late = list(positions(first + 6)), list(positions(first + 24))
    shifts = [a[0] - b[0] for a, b in zip(early, late)]
    assert min(shifts) > 0.65
    assert max(shifts) - min(shifts) > 0.6
    assert min(z - height(x, y) for x, y, z in late) > 0.02
    assert max(abs(y - ridge(x)[0]) for x, y, z in late) > 0.14


def _project(x, y, z):
    # Horizontal sensor fit, 16:9. Return fractions from left and bottom.
    slope = 0.53 / 7
    depth = 7 + y - slope * (z - 2.75)
    scale = 43 / (36 * depth)
    return (
        0.5 + scale * x * (1 + slope**2) ** 0.5,
        0.5 + scale * (z - 2.75 + slope * (7 + y)) * 16 / 9,
    )


@pytest.mark.parametrize("layer", sand._SHEETS, ids=lambda layer: layer.name)
def test_eddies_turn_the_texture_and_stretch_neighbouring_parcels(layer):
    faces, weights, flow, positions = sand._sheet(layer, ridge)
    # Follow edges along the wind in the opaque interior. Rolled filaments
    # double back locally, while neighbouring parcels converge and separate.
    edges = [(a, b) for a, b, _, _ in faces if min(weights[a], weights[b]) > 0.38]
    assert sum(flow[3 * b] < flow[3 * a] for a, b in edges) > 0.05 * len(edges)
    before, after = list(positions(57)), list(positions(74))
    dx = [q[0] - p[0] for p, q in zip(before, after)]
    stretch = [dx[b] - dx[a] for a, b in edges]
    assert min(stretch) < -0.002 and max(stretch) > 0.002
    assert max(dx) < 0


@pytest.mark.parametrize("layer", sand._SHEETS, ids=lambda layer: layer.name)
def test_projected_rolls_keep_quads_unfolded_after_launch(layer):
    faces, _, _, positions = sand._sheet(layer, ridge)

    def area(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])

    for frame in range(layer.opacity[0][0] + 1, layer.opacity[-1][0] + 1):
        points = [_project(*p) for p in positions(frame)]
        for i, j, k, m in faces:
            a, b, c, d = points[i], points[j], points[k], points[m]
            # Either diagonal may be used to triangulate a quad.
            assert min(area(a, b, c), area(a, c, d), area(a, b, d), area(b, c, d)) > 0


def test_high_fines_lead_the_veil_over_a_grounded_foot():
    sheets = {layer.name: sand._sheet(layer, ridge) for layer in sand._SHEETS}

    def visible(name, frame):
        _, weights, _, positions = sheets[name]
        for (x, y, z), weight in zip(positions(frame), weights):
            if weight > 0.5:
                screen_x, screen_z = _project(x, y, z)
                yield screen_x, screen_z - _project(x, *ridge(x))[1]

    for frame in (64, 74):
        feather = list(visible("Feather", frame))
        front = min(x for x, _ in visible("Veil", frame))
        assert min(x for x, _ in feather) < front - 0.03
        assert min(gap for x, gap in feather if x < front) > 0.08
        assert 0 < min(gap for _, gap in visible("Spindrift", frame)) < 0.02


def test_locked_camera_has_a_broad_but_thin_sky_silhouette_moving_left():
    def straight(x):
        return 0.0, 2.18 + 0.30 * x

    x0, z0 = _project(-3, *straight(-3))
    x1, z1 = _project(3, *straight(3))

    def visible(frame):
        for layer in sand._SHEETS:
            _, weights, _, positions = sand._sheet(layer, straight)
            for point, w in zip(positions(frame), weights):
                if w > 0.38:
                    x, z = _project(*point)
                    gap = z - (z0 + (z1 - z0) * (x - x0) / (x1 - x0))
                    yield x, gap, point[1]

    x, gap, depth = zip(*visible(64))
    assert 0 < min(x) < max(x) < 1
    assert max(x) - min(x) > 0.55
    assert 0 < min(gap) < 0.02 and 0.20 < max(gap) < 0.30
    assert 0.05 < mean(gap) < 0.12
    assert min(depth) < -0.12 and max(depth) > 0.22
    assert mean(p[0] for p in visible(57)) - mean(p[0] for p in visible(77)) > 0.18


def test_sparse_reproducible_grains_land_on_surface_and_follow_gravity():
    state = getstate()
    faces, _, _, positions = sand._grains(ridge, height)
    assert list(positions(61)) == list(sand._grains(ridge, height)[-1](61))
    assert getstate() == state
    for frame in (46, 86):
        verts = list(positions(frame))
        for face in faces:
            assert len({verts[i] for i in face}) == 1
            x, y, z = verts[face[0]]
            assert z == pytest.approx(height(x, y))

    samples = [list(positions(f)) for f in (60, 61, 62)]
    flying = 0
    for a, b, c, d in faces:
        if all(points[a] != points[c] for points in samples):
            flying += 1
            before, middle, after = [points[b][0] for points in samples]
            assert before > middle > after
            z = [(points[b][2] + points[d][2]) / 2 for points in samples]
            assert (z[0] - 2 * z[1] + z[2]) * 24**2 == pytest.approx(-9.81)
    assert 25 < flying < 85


class _Keyed:
    def __init__(self):
        self.keys = {}

    def keyframe_insert(self, path, *, frame):
        self.keys[frame] = getattr(self, path)


def test_build_links_only_editable_gust_meshes_with_keyed_surface_opacity():
    linked = []
    scene = SimpleNamespace(collection=SimpleNamespace(objects=SimpleNamespace(link=linked.append)))
    bpy = MagicMock()
    data = bpy.data
    data.meshes.new.side_effect = lambda name: MagicMock()

    def make_object(name, mesh):
        obj = MagicMock(data=mesh)
        obj.poses = {}
        obj.visibility = {}
        obj.keyframe_insert.side_effect = lambda path, frame: obj.visibility.update(
            {frame: getattr(obj, path)}
        )

        def shape(name, from_mix):
            assert not from_mix
            key = _Keyed()
            key.data = MagicMock()
            obj.poses[name] = key
            return key

        obj.shape_key_add.side_effect = shape
        return obj

    data.objects.new.side_effect = make_object

    # Trace real socket links to the output, including the animated value.
    def material(name):
        tree = MagicMock()
        tree.graph = []

        def make_node(kind):
            node = _Keyed()
            node.kind = kind
            node.inputs = defaultdict(SimpleNamespace)
            node.outputs = defaultdict(lambda: node)
            tree.graph.append(node)
            return node

        tree.nodes.new.side_effect = make_node
        tree.links.new.side_effect = lambda src, dst: setattr(dst, "source", src)
        return SimpleNamespace(node_tree=tree, surface_render_method="DITHERED")

    data.materials.new.side_effect = material
    with patch.dict("sys.modules", bpy=bpy):
        objects = sand.build(scene, ridge, height)
    assert objects == linked and len(objects) == 4
    assert [call.args[0] for call in data.objects.new.call_args_list] == [
        "Gust.Feather",
        "Gust.Veil",
        "Gust.Spindrift",
        "Gust.Grains",
    ]
    veil = objects[1]

    def mean_x(frame):
        coords = veil.poses[f"Frame {frame}"].data.foreach_set.call_args.args[1]
        return mean(coords[::3])

    assert mean_x(55) - mean_x(70) > 1.0
    for obj, timing in zip(objects, [s.opacity for s in sand._SHEETS] + [sand._HOPS]):
        first, last = timing[0][0], timing[-1][0]
        assert not obj.visible_shadow and not obj.visible_diffuse
        assert obj.shape_key_add.call_count == last - first + 1
        assert obj.visibility == {1: True, first: False, last: True}
        pose = obj.poses["Frame 59"]
        assert pose.keys == {58: 0, 59: 1, 60: 0}
        coords = pose.data.foreach_set.call_args.args[1]
        basis = obj.data.from_pydata.call_args.args[0]
        assert len(coords) == len(basis) * 3
        assert coords != [c for vertex in basis for c in vertex]
        mat = obj.data.materials.append.call_args.args[0]
        tree = mat.node_tree
        kinds = [call.args[0] for call in tree.nodes.new.call_args_list]
        assert "ShaderNodeVolumeScatter" not in kinds
        assert kinds.count("ShaderNodeTexNoise") == (0 if obj is objects[-1] else 2)
        assert mat.surface_render_method == "BLENDED"
        output = tree.graph[-1]
        assert output.kind == "ShaderNodeOutputMaterial" and "Volume" not in output.inputs
        mix = output.inputs["Surface"].source
        assert mix.kind == "ShaderNodeMixShader"
        assert mix.inputs[1].source.kind == "ShaderNodeBsdfTransparent"
        assert mix.inputs[2].source.kind == "ShaderNodeEmission"
        alpha = mix.inputs[0].source
        assert alpha.operation == "MULTIPLY"
        animated = alpha.inputs[1].source
        assert animated.kind == "ShaderNodeValue"
        assert animated.keys == dict(timing)
        assert 46 <= first < last <= 92 and animated.keys[first] == animated.keys[last] == 0
        peak = max(animated.keys, key=animated.keys.get)
        assert 60 <= peak <= 70 and 0.4 < animated.keys[peak] < 0.7
