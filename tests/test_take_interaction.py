"""Run with unittest or execute in a factory Blender process for native checks."""

import json
import math
import runpy
import unittest
from pathlib import Path

API = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "experiments" / "take_interaction.py")
)
plan = API["plan"]


class Grammar(unittest.TestCase):
    def test_decline(self):
        for raw in (
            "",
            "A street in the rain",
            "A gleaming brass ball on black velvet",
            "A glass shatters",
            "A camera glides past a green marble",
            "A dog chases a ball rolling down the hill",
            "A brass rod strikes a bell",
            "A stack of blocks falls over",
        ):
            with self.subTest(raw=raw):
                self.assertIsNone(plan(raw))

    def test_score_and_schema(self):
        self.assertEqual(plan("a ball rolls")["score"], 50)
        parsed = plan("A matte blue rubber ball bounces twice on an oak table")
        self.assertGreaterEqual(parsed["score"], 80)
        self.assertEqual(parsed["bounces"], 2)
        self.assertEqual(
            (parsed["mat"], parsed["color"], parsed["table_color"]), ("rubber", "blue", "oak")
        )
        self.assertEqual(parsed, json.loads(json.dumps(parsed)))
        self.assertTrue(parsed["requirements"])
        self.assertFalse(parsed["unhandled"])

    def test_pairs(self):
        s = plan("A brass sphere rolls into a red wooden block from the right.")
        self.assertEqual(
            (s["kind"], s["target"], s["othermat"], s["othercolor"]),
            ("collision", "cube", "wood", "red"),
        )
        self.assertTrue(s["reverse"])
        self.assertEqual(plan("A row of eleven dominoes topples")["count"], 11)
        self.assertEqual(plan("A copper coin spins on concrete")["kind"], "spin")
        self.assertTrue(plan("A ball bearing rolls down a ramp")["slope"])

    def test_pad(self):
        s = plan("At frame 24 a steel sphere presses into lilac foam and lifts at frame 48")
        self.assertEqual(s["padcolor"], "lilac")
        self.assertAlmostEqual(s["t"]["hit"], 23 / 24)
        self.assertAlmostEqual(s["t"]["release"], 47 / 24)
        source, fn = API["recovery_function"](s)
        self.assertEqual(source, "exponential")
        self.assertEqual(fn(0), 1)
        self.assertLess(fn(2), fn(1))
        s["recovery"] = [1 - i / 59 for i in range(60)]
        source, fn = API["recovery_function"](s)
        self.assertEqual(source, "solver")
        self.assertAlmostEqual(fn(1.25), 0.5)
        self.assertEqual(fn(3.0), 0)
        s["recovery"] = [1.0, 0.0]
        self.assertEqual(API["recovery_function"](s)[0], "exponential")
        clay = plan("A roller rolls across soft clay leaving a groove")
        self.assertEqual(API["recovery_function"](clay)[0], "none")
        self.assertTrue(clay["transit"])

    def test_limited(self):
        p = plan("A red ball rolls down stairs")
        self.assertTrue(p is None or p["unhandled"])
        p = plan("Raindrops send ripples across a pond")
        self.assertTrue(p["unhandled"])
        self.assertEqual(plan("A droplet falls into still water")["kind"], "water")


def native():
    import bpy

    for prompt in (
        "A rubber ball bounces twice on a concrete floor",
        "A brass coin spins on a desk",
        "A wooden cube slides down an incline. Camera tracks the motion",
        "A red ball hits a blue ball on a felt table",
        "A row of six dominoes topples in sequence",
        "Newton's cradle swings with five steel balls",
        "A heavy chrome sphere compresses a white foam pad at frame 25 then lifts at frame 49",
        "A wooden block slides across a sponge and the groove recovers",
        "A raindrop hits water and creates ripples",
    ):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        spec = plan(prompt)
        spec["recovery"] = [1 - i / 59 for i in range(60)]
        facts = API["build"](spec, "procedural", "")
        family = spec["kind"]
        assert scene.camera and scene.frame_end == 96 and scene.render.fps == 24
        assert not facts["external"]
        assert facts["hero"] and facts["animated"]
        for name in facts["hero"] + facts["animated"]:
            assert name in scene.objects
        for name in facts["animated"]:
            o = scene.objects[name]
            assert o.animation_data or o.data.shape_keys.animation_data
        for frame in (1, 25, 49, 73, 96):
            scene.frame_set(frame)
            for name in facts["hero"]:
                o = scene.objects[name]
                assert all(math.isfinite(x) for row in o.matrix_world for x in row)
        if family == "collision":
            f = 1 + spec["t"]["hit"] * 24
            scene.frame_set(int(f), subframe=f - int(f))
            first, second = [scene.objects[n] for n in facts["hero"]]
            assert abs((second.location - first.location).length - 0.076) < 0.00001
        if family == "pad" and not spec["transit"]:
            assert facts["recovery_source"] == "solver"
            obj, pad = [scene.objects[n] for n in facts["hero"]]

            def sample(frame, scene=scene, pad=pad):
                scene.frame_set(frame)
                surf = pad.evaluated_get(bpy.context.evaluated_depsgraph_get())
                ok, point, _, _ = surf.ray_cast((0, 0, 0.2), (0, 0, -1))
                assert ok
                return point.z

            rest = sample(1)
            loaded = sample(25)
            gap = abs(obj.location.z - 0.043 - loaded)
            residual = (rest - sample(79)) / (rest - loaded)
            print("Evaluated gap in metres", gap, "Residual fraction", residual, flush=True)
            assert gap < 0.0005 and abs(residual - 0.5) < 0.012
        elif family != "pad":
            assert facts["recovery_source"] == "none"
        print("Checked", family, json.dumps(facts), flush=True)


if __name__ == "__main__":
    import sys

    if "bpy" in sys.modules:
        native()
    else:
        unittest.main()
