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
    def test_imperative_tracking(self):
        for text in (
            "A row of dominoes falls in sequence. Track alongside the falling row.",
            "Follow a ball rolling across the table.",
            "Track an ivory ball rolling along a wooden surface.",
            "A marble rolls down the ramp. Follow it.",
        ):
            with self.subTest(text=text):
                self.assertEqual(plan(text)["move"], "follow")
        for text in (
            "A ball rolls along a curved track. Fixed camera.",
            "A ball rolls along a curved track on the table.",
            "Follow the ball rolling along a table. Use a locked camera.",
        ):
            with self.subTest(text=text):
                self.assertEqual(plan(text)["move"], "locked")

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


class InteractionDynamics(unittest.TestCase):
    def test_duration_is_not_an_event_or_object_count(self):
        for duration in ("four seconds", "4s", "96 frames"):
            p = plan(
                f"Over {duration} a single pink rubber ball makes three distinct bounces on a lime court."
            )
            self.assertEqual((p["kind"], p["count"], p["bounces"]), ("bounce", 1, 3))
            self.assertAlmostEqual(p["t"]["end"], API["END"])
            self.assertFalse(p["t"]["hit_explicit"])
        p = plan("A four-second shot of two red and blue spheres that collide head on")
        self.assertEqual((p["count"], p["color"], p["othercolor"]), (2, "red", "blue"))
        self.assertTrue(p["headon"])

    def test_roles(self):
        p = plan(
            "On a black felt table a stationary cream cube is struck by a rolling teal marble from the right at two seconds."
        )
        self.assertEqual(
            (p["shape"], p["target"], p["color"], p["othercolor"], p["table_color"]),
            ("sphere", "cube", "teal", "cream", "black"),
        )
        self.assertTrue(p["reverse"])
        self.assertEqual(p["t"]["hit"], 2)
        p = plan("A white cue ball hits a stationary orange pool ball. The white cue ball stops.")
        self.assertEqual((p["kind"], p["color"], p["othercolor"]), ("collision", "white", "orange"))
        self.assertFalse(p["headon"])
        self.assertFalse(p["unhandled"])

    def test_color_scope(self):
        p = plan(
            "A purple ball with two narrow cream stripes rolls left over a red floor against a gold backdrop."
        )
        self.assertEqual(
            (p["color"], p["marking"]["color"], p["marking"]["count"]), ("purple", "cream", 2)
        )
        self.assertEqual((p["table_color"], p["backdrop"]), ("red", "gold"))
        self.assertTrue(p["reverse"])
        p = plan("A lime tennis ball with a curved red seam bounces once on a clay court.")
        self.assertEqual((p["mat"], p["table"], p["marking"]["style"]), ("felt", "clay", "wave"))
        self.assertFalse(p["unhandled"])
        self.assertEqual(plan("A basketball bounces twice")["marking"]["style"], "channels")

    def test_restitution_and_rest(self):
        for n in range(7):
            p = plan(
                f"A rubber cube falls and squashes against the floor with {n} rebounds then stops."
            )
            model = API["rebound_schedule"](p)
            events = model["events"]
            self.assertEqual(len(events), n + 1)
            self.assertAlmostEqual(events[0]["begin"], p["t"]["hit"])
            previous = model["drop_m"]
            for event in events:
                b, leave, land = (event[key] for key in ("begin", "leave", "land"))
                gap, scale = API["bounce_state"](model, (b + leave) / 2)
                self.assertEqual(gap, 0)
                self.assertLess(scale, 1)
                self.assertAlmostEqual(
                    API["bounce_state"](model, (leave + land) / 2)[0], event["apex_m"]
                )
                self.assertAlmostEqual(model["gravity"] * (land - leave) ** 2 / 8, event["apex_m"])
                self.assertLess(event["apex_m"], previous)
                previous = event["apex_m"]
            self.assertLess(events[-1]["leave"], API["END"])
        p = plan(
            "A red ball falls vertically. The ball flattens on contact and settles without bouncing."
        )
        self.assertEqual((p["kind"], p["bounces"]), ("bounce", 0))
        p = plan(
            "A rubber ball drops at frame 13, hits at frame 37, bounces twice and stops by frame 85"
        )
        self.assertEqual((p["t"]["start"], p["t"]["hit"], p["t"]["end"]), (0.5, 1.5, 3.5))

    def test_joins_and_suspension(self):
        p = plan("A green marble rolls down an oak ramp from right to left onto a blue floor.")
        self.assertTrue(p["runout"] and p["reverse"])
        self.assertEqual((p["ramp_color"], p["table_color"]), ("oak", "blue"))
        for s in (0.0, -0.16 * 0.285):
            x, z, theta = API["ramp_path"](s, 0.285)
            for d in (-1e-7, 1e-7):
                u, v, _ = API["ramp_path"](s + d, 0.285)
                self.assertAlmostEqual((u - x) / d, math.cos(theta), places=5)
                self.assertAlmostEqual((v - z) / d, -math.sin(theta), places=5)
        p = plan("A silver pendulum swings from the right and strikes a red wooden block.")
        self.assertTrue(p["swing_target"] and p["reverse"])
        self.assertEqual((p["count"], p["color"], p["othercolor"]), (1, "silver", "red"))
        self.assertEqual(plan("A copper pendulum swings through two full cycles")["cycles"], 2)

    def test_two_movers_and_explicit_holds(self):
        p = plan(
            "A red ball rolls left and a green ball rolls toward it from the left. They collide."
        )
        self.assertTrue(p["headon"] and p["reverse"])
        p = plan(
            "A sphere descends into a foam pad over the first second and lifts at two seconds."
        )
        self.assertEqual((p["t"]["hit"], p["t"]["release"]), (1, 2))
        p = plan("A cube sits still for half a second then slides right and stops by frame 72.")
        self.assertEqual((p["t"]["start"], p["t"]["end"]), (0.5, 71 / 24))
        p = plan("A blue ball rebounds twice with no further bounces.")
        self.assertEqual(p["bounces"], 2)

    def test_relief(self):
        p = plan(
            "A copper seal rises from a pool of green wax on ivory paper revealing a raised seven pointed star."
        )
        self.assertTrue(p["preloaded"] and p["impression"] and p["permanent"])
        self.assertEqual((p["soft"], p["padcolor"], p["table_color"]), ("wax", "green", "ivory"))
        self.assertEqual(p["motif"], {"shape": "star", "tips": 7, "raised": True})
        self.assertGreater(API["relief_mask"](p["motif"], 0, 0.55), 0.9)
        self.assertEqual(API["relief_mask"](p["motif"], 0, -0.55), 0)
        p = plan(
            "A bronze stamp presses into clay, holds for half a second and lifts revealing a recessed heart."
        )
        self.assertFalse(p["preloaded"] or p["motif"]["raised"])
        self.assertAlmostEqual(p["t"]["release"] - p["t"]["hit"], 0.5)
        self.assertTrue(plan("A stamp lifts from wax leaving a logo and letters.")["unhandled"])


def evaluated_dynamics(bpy):
    def at(t):
        f = 1 + 24 * t
        scene.frame_set(int(f), subframe=f - int(f))

    def top(pad, x=0):
        surface = pad.evaluated_get(bpy.context.evaluated_depsgraph_get())
        ok, v, _, _ = surface.ray_cast((x, 0, 0.25), (0, 0, -1))
        assert ok
        return v.z

    for raw in (
        "A teal tennis ball with a cream seam falls and bounces twice then rests on a pink court.",
        "A red ball drops onto a foam pad and rebounds twice.",
        "A bronze stamp presses into green clay then lifts revealing a raised heart.",
        "A round steel seal rises from crimson wax revealing a recessed diamond.",
        "A white ball rolls left down a wooden incline, then hits a blue ball on the flat table.",
        "A brass pendulum swings from the left and strikes a red cube.",
        "A rubber sphere rolls into a wall, squashes and rebounds.",
    ):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.cycles.device = "CPU"
        spec = plan(raw)
        facts = API["build"](spec, "procedural", "")
        json.dumps(facts, allow_nan=False)
        assert facts["phases"] and facts["contacts"] and not facts["unhandled"], raw
        contact = facts["contacts"][0]
        first, second = [scene.objects[n] for n in contact["bodies"]]
        at(contact["time_s"])
        if spec["impression"]:
            at(contact["peak_s"])
            die = first.matrix_world.translation.z
            center = top(second)
            shoulder = top(second, 0.038)
            assert abs(shoulder - die) < 0.0001
            assert abs(center - shoulder - facts["relief_m"]) < 0.0001
            at(API["END"])
            assert abs(top(second) - center) < 0.0001
            assert first.matrix_world.translation.z - center > 0.12
        elif "rebound_heights_m" in facts:
            assert len(facts["contacts"]) == 3
            for phase in facts["phases"]:
                if phase["name"] == "rebound":
                    at(phase["apex_s"])
                    assert abs(first.matrix_world.translation.z - 0.038 - phase["apex_m"]) < 0.0001
                if phase["name"] == "contact":
                    at(phase["peak_s"])
                    ground = top(second) if spec.get("soft_bounce") else 0.0
                    assert (
                        abs(
                            first.matrix_world.translation.z
                            - 0.038 * phase["normal_scale"]
                            - ground
                        )
                        < 0.0001
                    )
        elif spec["swing_target"]:
            assert (
                abs(
                    (first.matrix_world.translation - second.matrix_world.translation).length
                    - 0.044
                )
                < 0.0001
            )
            assert (
                abs(
                    (first.matrix_world.translation - first.parent.matrix_world.translation).length
                    - facts["suspension_m"]
                )
                < 0.0001
            )
        elif spec["runout"]:
            assert abs((first.location - second.location).length - 0.076) < 0.0001
            x = second.location.x
            at(contact["time_s"] - 0.1)
            assert abs(second.location.x - x) < 0.00001
            at(contact["time_s"] + 0.3)
            assert second.location.x < x
        else:
            at(contact["peak_s"])
            center = first.matrix_world.translation
            scale = first.parent.scale
            assert (
                scale.x < 1 and abs(center.x + scale.x * 0.038 - second.location.x + 0.022) < 0.0001
            )
        print("Evaluated", facts["family"], flush=True)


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
        evaluated_dynamics(sys.modules["bpy"])
    else:
        unittest.main()
