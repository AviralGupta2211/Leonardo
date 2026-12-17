"""Host checks for the tabletop effects. No Blender or render is involved."""

from collections import Counter, defaultdict
from copy import deepcopy
from math import cos, dist, sin
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from leonardo.studio import tabletop as table
from leonardo.studio.inspect_scene import _expected_heroes
from leonardo.studio.pigment import rgb


class _Location:
    xy = (0, 0)
    z = 0

    def __isub__(self, parent):
        self.xy = tuple(a - b for a, b in zip(self.xy, parent))
        self.z -= parent[2]
        return self


class _Socket:
    source = None

    def __init__(self):
        self.keys = {}

    def keyframe_insert(self, path, *, index, frame):
        self.keys[frame] = getattr(self, path)[index]


class _Node:
    def __init__(self, kind):
        self.kind = kind
        self.inputs = defaultdict(_Socket)
        self.outputs = defaultdict(lambda: self)

    def upstream(self):
        yield self
        for socket in self.inputs.values():
            if socket.source:
                yield from socket.source.upstream()


class _Nodes(dict):
    def new(self, kind):
        return _Node(kind)

    def remove(self, node):
        del self[node.kind]


def _build(plan, frames=96):
    """Keep the actual lathed meshes, transforms and shader connections."""
    scene = NS(objects=[], frame_start=1, frame_end=frames, render=NS(fps=24))
    objects = {}

    def mesh(name, verts, faces, mat, smooth=True):
        obj = Mock(verts=verts, faces=faces, mat=mat, location=_Location())
        objects[name] = obj
        scene.objects.append(obj)
        return obj

    bpy = Mock()
    bpy.data.objects.new.side_effect = lambda name, data: NS(name=name)
    tree = bpy.data.materials.new.return_value.node_tree
    tree.nodes = _Nodes({k: _Node(k) for k in ("Principled BSDF", "Material Output")})
    tree.links.new.side_effect = lambda src, dst: setattr(dst, "source", src)
    tree.animation_data.action.fcurves = [NS(keyframe_points=[NS(), NS()])]
    original = deepcopy(plan)
    with (
        patch.dict("sys.modules", bpy=bpy),
        patch.multiple(
            table,
            mesh=mesh,
            tube=Mock(),
            trim=Mock(),
            material=lambda name, color, *args: color,
            finish=lambda mat, *args: mat,
            _glaze=lambda color, name: color,
            _glass=lambda color, tinted: (color, tinted),
            _walnut=Mock(),
        ),
    ):
        view = table.build(scene, plan)
    assert plan == original
    assert {k for k in objects if k.startswith("Hero.")} == _expected_heroes(plan)
    return view, objects


def _plan(*subjects):
    return {
        "family": "tabletop",
        "subjects": list(subjects),
        "camera": "orbit",
        "speed": 1.0,
        "hue": "default",
        # Explicit key light selects the directed set independently of sky edits.
        "art": {"sky": "navy", "sun": "right"},
    }


def _project(obj, view, angle):
    """Rotate the eye about the target, then project on the 36 mm sensor."""
    target, eye, lens = view
    distance = dist(target, eye)
    ct, st = -eye[1] / distance, (eye[2] - target[2]) / distance
    x0, y0, _ = obj.parent.location
    for u, v, w in obj.verts:
        x, y, z = u + x0, v + y0, w + obj.location.z - target[2]
        across = x * cos(angle) + y * sin(angle)
        away = y * cos(angle) - x * sin(angle)
        scale = lens / (distance + ct * away - st * z) / 36
        yield 0.5 + scale * across, 0.5 + scale * (ct * z + st * away) * 16 / 9


def _section(obj, view, angle, row):
    points = list(_project(obj, view, angle))
    for face in obj.faces:
        for i, j in zip(face, face[1:] + face[:1]):
            x, y = points[i]
            u, v = points[j]
            if min(y, v) <= row < max(y, v):
                yield x + (u - x) * (row - y) / (v - y)


class VaporTests(TestCase):
    def test_one_closed_volume_stays_on_the_coffee_and_in_frame(self):
        plan = dict(_plan("mug"), camera="push", speed=2.0)
        old_view, plain = _build(plan)
        for effects in ({}, {"steam": False}):
            view, objects = _build(dict(plan, effects=effects))
            self.assertEqual(view, old_view)
            self.assertEqual(objects.keys(), plain.keys())
        view, objects = _build(dict(plan, effects={"steam": True}))
        self.assertEqual(objects.keys() - plain.keys(), {"Coffee steam"})
        plume = objects["Coffee steam"]
        self.assertIs(plume.parent, objects["Coffee"].parent)
        self.assertEqual(plume.location.xy, (0, 0))
        clearance = plume.location.z - objects["Coffee"].verts[-1][2]
        self.assertTrue(0 < clearance < 0.001)
        edges = Counter((i, j) for f in plume.faces for i, j in zip(f, f[1:] + f[:1]))
        self.assertTrue(all(n == edges[j, i] == 1 for (i, j), n in edges.items()))
        self.assertLess(len(plume.verts), 100)
        target, eye, lens = view
        self.assertEqual(lens, 58)
        nearest = tuple(t + 0.88 * (e - t) for t, e in zip(target, eye))
        for obj in (plume, objects["Hero.Mug"]):
            for x, y in _project(obj, (target, nearest, lens), 0):
                self.assertTrue(0.015 < min(x, y) and max(x, y) < 0.985)

    def test_scattering_and_eddies_share_an_updraft_in_real_seconds(self):
        plan = dict(_plan("mug"), camera="locked", effects={"steam": True})
        for frames in (12, 96):
            _, objects = _build(plan, frames)
            tree = objects["Coffee steam"].mat.node_tree
            self.assertNotIn("Principled BSDF", tree.nodes)
            output = tree.nodes["Material Output"]
            self.assertIsNone(output.inputs["Surface"].source)
            scatter = output.inputs["Volume"].source
            self.assertEqual(scatter.kind, "ShaderNodeVolumeScatter")
            self.assertGreater(scatter.inputs["Anisotropy"].default_value, 0)
            nodes = set(scatter.inputs["Density"].source.upstream())
            (noise,) = [n for n in nodes if n.kind == "ShaderNodeTexNoise"]
            (curl,) = [n for n in nodes if getattr(n, "operation", None) == "SINE"]
            flow = noise.inputs["Vector"].source
            self.assertIn(flow, curl.upstream())
            keys = flow.inputs[1].keys
            self.assertEqual(keys[1], 0)
            self.assertAlmostEqual(-keys[frames] * 24 / (frames - 1), 0.060)
            phase = curl.inputs[0].source
            kx, ky, kz = phase.inputs[1].default_value
            self.assertTrue(kx > 0 and ky > 0 and kx != ky and kz == 0)
            for key in tree.animation_data.action.fcurves[0].keyframe_points:
                self.assertEqual(key.interpolation, "LINEAR")

    def test_cap_changes_only_the_stopper(self):
        plan = _plan("bottle", "vase")
        plan["art"]["palette"] = {"bottle": "teal", "vase": "peach"}
        old_view, old = _build(plan)
        view, new = _build(dict(plan, effects={"cap": "lavender"}))
        self.assertEqual(old_view, view)
        self.assertEqual(new.keys(), old.keys())
        self.assertEqual(new["Hero.Stopper"].mat, rgb("lavender"))
        self.assertEqual(new["Hero.Bottle"].mat, (rgb("teal"), True))
        for name in ("Hero.Atomizer", "Hero.Bottle", "Hero.Vase", "Backdrop"):
            self.assertEqual(new[name].mat, old[name].mat)
        _, staged = _build(dict(plan, effects={"cap": "lavender", "overlap": True}))
        self.assertEqual(staged["Hero.Bottle"].mat, new["Hero.Bottle"].mat)
        self.assertEqual(staged["Hero.Stopper"].mat, new["Hero.Stopper"].mat)

    def test_reveal_across_a_common_image_row(self):
        for pair in (("bottle", "vase"), ("vase", "bottle")):
            plan = _plan(*pair)
            view, objects = _build(dict(plan, effects={"overlap": True}))
            self.assertEqual(objects.keys(), _build(plan)[1].keys())
            self.assertEqual(view[2], 58)
            self.assertEqual(objects["Backdrop"].mat, rgb("navy"))
            b, v = objects["Hero.Bottle"], objects["Hero.Vase"]
            self.assertEqual(b.mat, ((1.0, 1.0, 1.0), False))
            self.assertLess(b.parent.location[1], v.parent.location[1])
            self.assertGreater(dist(b.parent.location, v.parent.location), 0.121)
            gaps = [
                min(_section(v, view, a, 0.44)) - max(_section(b, view, a, 0.44))
                for a in (-0.19, 0, 0.19)
            ]
            self.assertTrue(-0.03 < gaps[0] < -0.005, gaps)
            self.assertTrue(0.005 < gaps[-1] < 0.03, gaps)
            self.assertTrue(gaps[0] < gaps[1] < gaps[2])
            # At the end even the widest parts at different heights clear.
            left = max(x for x, _ in _project(b, view, 0.19))
            right = min(x for x, _ in _project(v, view, 0.19))
            self.assertGreater(right - left, 0.005)

    def test_speed_edit_keeps_reveal_staging(self):
        pair = dict(_plan("bottle", "vase"), effects={"overlap": True})
        original = table._reveal_layout(pair)
        self.assertIsNotNone(original)
        self.assertEqual(table._reveal_layout(dict(pair, speed=0.5)), original)

    def test_unsupported_moves_and_groups_retain_their_layout(self):
        pair = _plan("bottle", "vase")
        for plan in (
            dict(pair, camera="push"),
            dict(pair, direction=-1),
            dict(pair, art={"eye": "high"}),
            _plan("bottle", "vase", "mug"),
            _plan("bottle", "bowl"),
        ):
            self.assertIsNone(table._reveal_layout(dict(plan, effects={"overlap": True})))
