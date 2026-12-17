"""Host checks for the draft river. Projection here cannot measure occlusion."""

import importlib.util
import math
import sys
import unittest
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock, patch


def _load():
    path = Path(__file__).resolve().parents[1] / "src/leonardo/studio/landscape.py"
    spec = importlib.util.spec_from_file_location("landscape", path)
    module = importlib.util.module_from_spec(spec)
    stubs = {"bpy": NS(), "mathutils.noise": NS(noise=lambda point: 0.0)}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


land = _load()


def _plan(seed=7, **changes):
    plan = {"seed": seed, "subjects": ["river"], "camera": "pan", "effects": {"waterfall": True}}
    return {**plan, **changes}


def _project(camera, point, phase):
    """film.camera's horizontal pan on a 36 mm sensor at framing 1."""
    target, eye, lens = camera
    pitch = (eye[2] - target[2]) / (target[1] - eye[1])
    yaw = 0.052 * phase * math.hypot(1, pitch)
    flat = math.hypot(1, yaw)
    norm = math.hypot(flat, pitch)
    x, y, z = (a - b for a, b in zip(point, eye))
    right = (x - yaw * y) / flat
    up = (pitch * (yaw * x + y) / flat + flat * z) / norm
    depth = (yaw * x + y - pitch * z) / norm
    return 0.5 + right * lens / (36 * depth), 0.5 + up * lens / (20.25 * depth)


class CascadeTests(unittest.TestCase):
    def test_only_explicit_river_flag(self):
        original = {"seed": 7, "subjects": ["river"]}
        for plan in (original, _plan(effects={}), _plan(effects={"waterfall": False})):
            valley = land._Valley(plan)
            self.assertIsNone(valley.cascade)
            self.assertEqual(valley.camera(), ((0, 79, 9.125), (0, 0, 19), 32))
        self.assertIsNone(land._Valley(_plan(subjects=["lake"])).cascade)

    def test_brink_and_landing_project_inside_the_pan(self):
        for seed in (0, 1, 41, 125, 1000000):
            for art in ({}, {"eye": "high"}, {"eye": "side"}, {"eye": "low"}):
                for subjects in (["river", "forest"], ["river", "mountain", "lake"]):
                    valley = land._Valley(_plan(seed, subjects=subjects, art=art, direction=-1))
                    fall = valley.cascade
                    self.assertEqual(valley.camera()[2], 32)
                    self.assertGreater(fall.vx, 0)
                    for phase in (1, 0, -1):
                        for t in (0, fall.flight):
                            x, y, z = fall.jet(t)
                            px, py = _project(valley.camera(), (x, y, z), phase)
                            self.assertTrue(0 < px < 0.5 and 0 < py < 1, (px, py))

    def test_local_section_gravity_and_downstream_foam(self):
        valley = land._Valley(_plan())
        fall = valley.cascade
        with patch.object(land, "noise", return_value=0.45):
            narrow = land._Valley(_plan()).cascade
        self.assertLess(narrow.span, fall.span)
        self.assertLess(narrow.height, fall.height)
        self.assertLess(fall.vx, 0)
        self.assertEqual(fall.level(fall.x, fall.y), fall.height)
        x, y, z = fall.jet(fall.flight)
        self.assertLess(y, fall.y)
        self.assertAlmostEqual(z, fall.level(x, y))
        self.assertLess(valley.ground(x, y), 0)
        vertices, faces, flow = fall.sheet(valley)
        self.assertLess(len(faces), 3000)
        self.assertEqual(len(flow), 3 * len(vertices))
        self.assertEqual(set(range(len(vertices))), {i for face in faces for i in face})
        centre = [(p, t) for p, u, t in zip(vertices, flow[::3], flow[1::3]) if u == 0]
        for (a, start), (b, end) in pairwise(centre):
            self.assertLess(b[1], a[1])
            self.assertGreater(end, start)
            if 0 <= start <= fall.flight:
                self.assertAlmostEqual(a[2], fall.height - 9.81 * start**2 / 2)
        self.assertTrue(any(p[2] > 0 for p, t in centre if t > fall.flight))
        self.assertLess(centre[-1][0][2], 0)

    def test_full_drop_fits_normal_framing_with_irregular_banks(self):
        def terrain(point):
            return 0.55 * math.sin(sum(point) * 1.67)

        for seed in (0, 5, 16, 41, 90):
            with patch.object(land, "noise", terrain):
                valley = land._Valley(_plan(seed, direction=-1))
            fall = valley.cascade
            vertices, _, flow = fall.sheet(valley)
            drop = [p for p, t in zip(vertices, flow[1::3]) if 0 <= t <= fall.flight]
            for phase in (1, -1):
                camera = valley.camera()
                xs, ys = zip(*(_project(camera, point, phase) for point in drop))
                for bounds in (xs, ys):
                    self.assertGreater(min(bounds), 0)
                    self.assertLess(max(bounds), 1)
                    self.assertGreater(max(bounds) - min(bounds), 0.09)

    def test_build_keeps_water_depth_and_hero_and_keys_linked_spray(self):
        plan = _plan(art={"bare_ground": True})
        fall = land._Valley(plan).cascade
        scene = NS(frame_start=5, frame_end=52, render=NS(fps=24, fps_base=1.0))
        bed = [(fall.x + dx, fall.y + dy, -2) for dx, dy in ((0, -5), (1, 0), (0, 1))]
        objects = []

        def mesh(name, vertices, faces, materials):
            return NS(vertices=vertices, attributes=Mock())

        def place(scene, name, data):
            curve = NS(modifiers=Mock(), keyframe_points=[NS()])
            obj = NS(name=name, data=data, keys=[], animation_data=NS(action=NS(fcurves=[curve])))
            obj.keyframe_insert = lambda path, frame: obj.keys.append((frame, obj.location))
            objects.append(obj)
            return obj

        surface = MagicMock()
        shader = surface.return_value
        clock = shader.node.return_value.inputs[1]
        keys = []
        clock.keyframe_insert.side_effect = lambda *a, **kw: keys.append(
            (kw["frame"], clock.default_value[1])
        )
        with patch.multiple(
            land,
            _grid=Mock(return_value=(bed, [(0, 1, 2)])),
            _range=Mock(),
            _mesh=mesh,
            _place=place,
            _Surface=surface,
            _terrain_material=Mock(),
            _water_material=Mock(),
        ):
            self.assertEqual(land.build(scene, plan), land._Valley(plan).camera())
        self.assertEqual(keys, [(5, 0), (52, 47 / 24)])
        self.assertEqual([o.name for o in objects if o.name.startswith("Hero.")], ["Hero.River"])
        ground, river = objects[:2]
        self.assertEqual([p[2] for p in river.data.vertices], [0, fall.height, fall.height])
        for a, b in zip(ground.data.vertices, river.data.vertices):
            self.assertEqual(b[2] - a[2], 2)
        river.data.attributes.new.return_value.data.foreach_set.assert_called_once_with(
            "value", [2, 2, 2]
        )
        stones = [o for o in objects if o.name == "Cascade.Boulder"]
        self.assertEqual(len(stones), 2)
        for stone in stones:
            heights = [p[2] for p in stone.data.vertices]
            self.assertLess(min(heights), 0)
            self.assertGreater(max(heights), fall.height)
        spray = [o for o in objects if o.name == "Cascade.Spray"]
        self.assertTrue(0 < len(spray) <= 32)
        for obj in spray:
            self.assertIs(obj.data, spray[0].data)
            first, last = obj.keys[0], obj.keys[-1]
            self.assertLess(first[0], scene.frame_start)
            self.assertGreater(last[0], scene.frame_start)
            self.assertLess(last[1][1], first[1][1])
            self.assertLess(first[1][2] + obj.scale[2], 0)
            self.assertLess(last[1][2] + obj.scale[2], 0)
            self.assertGreater(max(p[2] for _, p in obj.keys), 0)
            curve = obj.animation_data.action.fcurves[0]
            curve.modifiers.new.assert_called_once_with("CYCLES")
            self.assertEqual(curve.keyframe_points[0].interpolation, "LINEAR")


if __name__ == "__main__":
    unittest.main()
