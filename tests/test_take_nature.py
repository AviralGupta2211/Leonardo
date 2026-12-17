"""Regression tests for the plain Python nature planner."""

import importlib.util
import json
import math
import sys
import unittest
from itertools import pairwise
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "experiments" / "take_nature.py"
SPEC = importlib.util.spec_from_file_location("take_nature", MODULE)
nature = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(nature)


class NaturePlanTests(unittest.TestCase):
    def check_plan(self, prompt, subject, **expected):
        spec = nature.plan(prompt)
        self.assertIsInstance(spec, dict)
        self.assertEqual(spec["subject"], subject)
        self.assertEqual(spec, json.loads(json.dumps(spec)))
        self.assertEqual(spec, nature.plan(prompt))
        self.assertIs(type(spec["score"]), int)
        self.assertTrue(1 <= spec["score"] <= 100)
        self.assertTrue(spec["requirements"])
        for key in ("requirements", "unhandled"):
            self.assertIsInstance(spec[key], list)
            self.assertTrue(all(isinstance(item, str) and item for item in spec[key]))
        for key, value in expected.items():
            self.assertEqual(spec[key], value, key)
        return spec

    def test_botany(self):
        for prompt, subject in [
            ("A daisy turns in a breeze", "daisy"),
            ("Poppies, close-up", "poppy"),
            ("Lavender in the morning sun", "lavender"),
            ("Purple tulip", "tulip"),
            ("Sunflower at sunset", "sunflower"),
            ("A mushroom in the damp forest", "mushroom"),
            ("Closeup of wet moss on the forest floor", "moss"),
            ("Blades of grass with tiny beads of dew", "grass blade"),
            ("Macro, backlit fern frond", "leaf"),
            ("One pink lotus in a pond", "lotus"),
        ]:
            with self.subTest(prompt=prompt):
                self.check_plan(prompt, subject, macro=True)

    def test_landscapes(self):
        for prompt, subject in [
            ("Alpine lake ringed by pines", "lake"),
            ("A creek flows through woodland", "river"),
            ("Long rolling ocean waves", "ocean"),
            ("Aerial panorama of snowy mountain peaks", "mountains"),
            ("Misty woods with falling leaves", "forest"),
            ("An old oak in a field", "tree"),
            ("Wide field of flowers", "meadow"),
            ("Windswept grassland", "meadow"),
            ("Rain on a puddle", "ripples"),
        ]:
            with self.subTest(prompt=prompt):
                self.check_plan(prompt, subject, macro=False)

    def test_drop(self):
        spec = self.check_plan(
            "A single dewdrop rolls off an emerald leaf at frame 58. Fixed camera.",
            "leaf",
            rolling=True,
            wet=True,
            motion="still",
            event=58,
            color="emerald",
        )
        self.assertGreaterEqual(spec["score"], 80)
        self.assertIn("moving drop", spec["requirements"])
        self.check_plan(
            "Drop hits water at 1.5 seconds, ripples widen", "ripples", event=36, impact=True
        )

    def test_timing_and_context(self):
        self.check_plan("White lotus unfolding in a pond at 2s", "lotus", bloom=True, event=48)
        self.check_plan(
            "Dew gliding off a blade of grass at frame 67. Locked camera.",
            "grass blade",
            event=67,
            rolling=True,
            dissolve=True,
            motion="still",
        )
        self.check_plan("Moist leaf after the rain", "leaf", wet=True, rain=False)
        self.check_plan("Emerald lake, no people or text", "lake", water_color="emerald")

    def test_composition(self):
        self.check_plan(
            "Macro of a crimson rose opening in golden backlight, gently orbiting camera",
            "rose",
            warm=True,
            bloom=True,
            color="crimson",
            motion="orbit",
        )
        self.check_plan(
            "Camera pushes slowly across a foggy pine forest in winter",
            "forest",
            motion="in",
            fog=True,
            pine=True,
            snow=True,
        )
        self.check_plan("A lone autumn leaf floating on the pond", "leaf", floating=True)
        self.check_plan("Aerial grassland at night", "meadow", night=True, aerial=True)

    def test_event_cues_are_separate_from_duration(self):
        for duration in (
            "Over four seconds",
            "In a 4-second clip",
            "For 4 seconds",
            "Over 96 frames",
        ):
            with self.subTest(duration=duration):
                self.check_plan(
                    f"{duration} a crocus opens", "crocus", timed=False, bloom=True, unhandled=[]
                )
        for cue, frame in (
            ("at two seconds", 48),
            ("after 1.25 s", 30),
            ("by frame 63", 63),
            ("at the three-second mark", 72),
            ("halfway through", 48),
        ):
            self.check_plan(
                f"A four second shot at 24 frames per second. A bud on a yellow lily opens {cue}.",
                "lily",
                color="yellow",
                timed=True,
                event=frame,
                bloom=True,
                unhandled=[],
            )
        self.assertIn("event outside shot", nature.plan("Red poppy closes at 5s")["unhandled"])
        self.assertIn(
            "multiple event timing", nature.plan("Two gusts buffet the wheat")["unhandled"]
        )

    def test_subject_and_camera_verbs(self):
        self.check_plan(
            "The camera slowly moves left as a dew drop clings to a leaf",
            "leaf",
            motion="across",
            direction=-1,
            rolling=False,
        )
        self.check_plan(
            "A leaf with dew at the tip, camera locked off", "leaf", motion="still", rolling=False
        )
        self.check_plan(
            "One dewdrop leaves the tip of a grass blade at frame 65",
            "grass blade",
            event=65,
            rolling=True,
            dissolve=True,
        )
        self.check_plan(
            "A lilac crocus closes under soft light from the right",
            "crocus",
            closing=True,
            soft=True,
            light_side=1,
            color="lilac",
        )
        self.check_plan(
            "Close-up of pink cosmos against a cloudless sky",
            "cosmos",
            clear=True,
            bloom=False,
            color="pink",
        )
        self.check_plan(
            "A low angle close shot of green cattails lit from behind",
            "grass blade",
            stand=True,
            cattail=True,
            backlit=True,
            low=True,
        )
        self.check_plan(
            "A single raindrop clings to an emerald fern after rain",
            "leaf",
            wet=True,
            rain=False,
            lone_drop=True,
        )
        self.check_plan(
            "A single white petal drifting across an emerald pond seen from above",
            "petal",
            floating=True,
            top=True,
            color="white",
            water_color="emerald",
        )

    def test_signed_impulse_and_recovery(self):
        for action, sign in (
            ("bent left", -1),
            ("blown to the right", 1),
            ("by wind from the right", -1),
        ):
            spec = self.check_plan(
                f"Steady closeup of amber barley {action} in a gust at 2s",
                "grass blade",
                motion="still",
                stand=True,
                plumes=True,
                color="amber",
                warm=False,
                gust=True,
                wind_dir=sign,
            )
            values = [sign * nature.wind_load(spec, f) for f in range(1, 97)]
            self.assertEqual(values.index(max(values)) + 1, 48)
            self.assertEqual(max(values[:20]), 0)
            self.assertLess(min(values[48:]), 0)
            self.assertLess(abs(values[-1]), 0.02 * max(values))
            self.assertEqual(sum(a <= 1 < b for a, b in pairwise(values)), 1)
        p = nature.plan("Reeds in a windless meadow")
        self.assertTrue(all(nature.wind_load(p, f) == 0 for f in range(1, 97)))

    def test_gust_onset_and_peak(self):
        p = self.check_plan(
            "In a four second take, a gust starts at 1s and bends the reeds left.",
            "grass blade",
            gust=True,
            gust_onset=True,
            event=24,
            wind_dir=-1,
        )
        self.assertEqual(nature.wind_load(p, 24), 0)
        self.assertLess(nature.wind_load(p, 37), -2)
        self.assertLess(abs(nature.wind_load(p, 96)), 0.02)

    def test_stem_inextensibility(self):
        for angle in (-0.92, 0, 0.74):
            curve = [nature.bend_point(0, 0, j / 100, angle) for j in range(131)]
            self.assertEqual(curve[0], (0, 0, 0))
            self.assertAlmostEqual(sum(math.dist(a, b) for a, b in pairwise(curve)), 1.30, places=4)
            if angle:
                self.assertGreater(curve[-1][0] * angle, 0.35)
                self.assertLess(curve[-1][2], 1.2)

    def test_drift_and_attachment(self):
        spec = self.check_plan(
            "Follow a rust colored oak leaf drifting left on a dark pool, overhead",
            "leaf",
            motion="track",
            floating=True,
            flow_dir=-1,
            top=True,
            oak=True,
            dark=True,
        )
        other = self.check_plan(
            "Track a floating petal on a pool as reflected branches move left",
            "petal",
            flow_dir=1,
            motion="track",
        )
        for p in (spec, other):
            pos = [nature.buoyancy(p, f)[0] for f in range(1, 97)]
            self.assertGreater((pos[-1][0] - pos[0][0]) * p["flow_dir"], 1)
            for frame, (x, y, z) in enumerate(pos, 1):
                self.assertAlmostEqual(z, nature.surface_height(p, x, y, frame))
        pad = self.check_plan(
            "Fixed overhead view of a tethered lily pad bobbing in rippling water",
            "lily pad",
            motion="still",
            anchored=True,
        )
        poses = [nature.buoyancy(pad, f) for f in range(1, 97)]
        self.assertTrue(all(pos[:2] == (0, 0) for pos, _ in poses))
        self.assertGreater(max(pos[2] for pos, _ in poses) - min(pos[2] for pos, _ in poses), 0.03)
        self.assertGreater(max(abs(rot[0]) for _, rot in poses), 0.02)

    def test_wave_arrival(self):
        p = self.check_plan(
            "A raindrop hits the water beside a rooted water lily at 1s",
            "lotus",
            nearby=True,
            event=24,
            anchored=True,
            impact=True,
            unhandled=[],
        )
        baseline = dict(p, nearby=False)
        x, y = nature.impact_position(p)

        def difference(a, b, f):
            return abs(nature.surface_height(p, a, b, f) - nature.surface_height(baseline, a, b, f))

        self.assertEqual(difference(x, y, 23), 0)
        self.assertGreater(difference(x, y, 24), 0.02)
        self.assertEqual(difference(0, 0, 34), 0)
        self.assertGreater(max(difference(0, 0, f) for f in range(48, 58)), 0.003)

    def test_drop_contact_then_release(self):
        p = self.check_plan(
            "Macro of one bead of rain sliding down a leaf and falling into a pond below at 2.5s",
            "leaf",
            drip_water=True,
            event=60,
            rolling=True,
            rain=False,
        )
        path = [nature.drop_phase(p, f) for f in range(1, 97)]
        self.assertGreater(path[59][0] - path[0][0], 0.7)
        self.assertGreater(path[59][0] - path[39][0], path[19][0] - path[0][0])
        self.assertEqual(path[59][1], 0)
        self.assertAlmostEqual(path[60][1], 1 / 24)
        self.assertEqual(path[-1][0], path[59][0])
        slide = self.check_plan(
            "A dew bead glides along an attached leaf", "leaf", attached=True, dissolve=False
        )
        self.assertEqual(nature.drop_phase(slide, 96)[1], 0)
        self.assertLess(nature.drop_phase(slide, 96)[0], 0.95)

    def test_partial_coverage(self):
        spec = self.check_plan("An oak leaf slowly sinks into a lake", "leaf")
        self.assertIn("submersion", spec["unhandled"])
        spec = self.check_plan("Close up of barley as seeds scatter in the wind", "grass blade")
        self.assertIn("seed or pollen dispersal", spec["unhandled"])
        self.check_plan(
            "A dewdrop slips off an attached leaf into a pool below",
            "leaf",
            attached=True,
            floating=False,
            drip_water=True,
        )

    def test_limits(self):
        spec = self.check_plan("Ocean with breaking waves and spray", "ocean")
        self.assertIn("fluid breakup and spray", spec["unhandled"])
        self.assertEqual(nature.plan("grass")["score"], 50)
        for prompt in [
            "",
            "   ",
            "copper kettle",
            "Floating soap bubbles, shallow depth of field",
            "Glass of water on the table",
            "A train enters the forest",
            "A bird lands on a leaf",
            "A butterfly on a rose",
            "Coffee poured into a cup",
            "A water bottle by the lake",
            "Flowers in a vase",
            "The flag waves slowly",
            "Abstract sine waves",
            "Product photo of a wristwatch on wet grass",
            "An electric field",
            "A car passes under autumn trees",
            "A waterfall in a gorge",
            "Perfume bottle and scarlet petals",
            "A metal sphere in a field",
        ]:
            with self.subTest(prompt=prompt):
                self.assertIsNone(nature.plan(prompt))


if __name__ == "__main__" and "bpy" in sys.modules:
    import bpy
    from bpy_extras.object_utils import world_to_camera_view

    if not bpy.app.background or "--factory-startup" not in sys.argv:
        raise RuntimeError("Use a fresh background factory session")

    class EvaluatedMotionTests(unittest.TestCase):
        def setup_scene(self, brief):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            scene = bpy.context.scene
            scene.render.engine = "CYCLES"
            scene.cycles.device = "CPU"
            scene.render.resolution_x, scene.render.resolution_y = 640, 360
            self.plan = nature.plan(brief)
            facts = nature.build(self.plan, "procedural", "")
            self.scene = scene
            self.assertEqual(facts["external"], [])
            return [scene.objects[name] for name in facts["hero"]]

        def project(self, world_point):
            return world_to_camera_view(self.scene, self.scene.camera, world_point)

        def test_root_and_tip(self):
            stems = self.setup_scene(
                "Locked low angle of a single barley stalk bent left in a gust"
            )
            stem = stems[0]
            verts = stem.data.vertices
            tip = max(range(len(verts)), key=lambda i: verts[i].co.z)
            samples = []
            for frame in (1, self.plan["event"], 96):
                self.scene.frame_set(frame)
                ob = stem.evaluated_get(bpy.context.evaluated_depsgraph_get())
                samples.append(self.project(ob.matrix_world @ ob.data.vertices[tip].co).x)
                self.assertLess((ob.data.vertices[0].co - verts[0].co).length, 1e-5)
            self.assertIsNone(self.scene.camera.animation_data)
            self.assertLess(samples[1], samples[0] - 0.08)
            self.assertAlmostEqual(samples[-1], samples[0], delta=0.02)

        def test_centered_drift(self):
            leaf = self.setup_scene("An oak leaf drifting right on a lake, tracked from above")[0]
            xs = []
            for frame in range(1, 97):
                self.scene.frame_set(frame)
                origin = leaf.matrix_world.translation
                xs.append(origin.x)
                center = self.project(origin)
                self.assertAlmostEqual(center.x, 0.5, delta=0.001)
                self.assertAlmostEqual(center.y, 0.5, delta=0.001)
            self.assertGreater(xs[-1] - xs[0], 0.05)

        def test_drip_and_water(self):
            self.setup_scene(
                "Static view of one raindrop sliding off a leaf into water below at 2s"
            )
            drop = self.scene.objects["Dewdrop"]
            start = self.project(drop.matrix_world.translation)
            self.scene.frame_set(48)
            end = self.project(drop.matrix_world.translation)
            self.assertGreater(end.x - start.x, 0.25)
            self.assertGreater(drop.scale.z, 1)
            self.scene.frame_set(50)
            self.assertLess(self.project(drop.matrix_world.translation).y, end.y)
            self.scene.frame_set(60)
            self.assertEqual(drop.scale.z, 0)
            self.assertIsNotNone(self.scene.objects["Water surface"].data.shape_keys)

    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Nature checks failed")
elif __name__ == "__main__":
    unittest.main()
