"""Run with unittest or execute in a factory Blender process for native checks."""

import json
import math
import runpy
import unittest
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from unittest.mock import Mock

API = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "experiments" / "take_interaction.py")
)
plan = API["plan"]


class GuidedContacts(unittest.TestCase):
    def test_capture_law(self):
        capture = API["capture_state"]
        for gap, start, hit in ((0.1, 0.5, 2.5), (0.041, 0, 1.2)):
            self.assertEqual(capture(-1, start, hit, gap), (gap, 0))
            states = [capture(start + (hit - start) * i / 80, start, hit, gap) for i in range(80)]
            for (a, u), (b, v) in pairwise(states):
                self.assertGreater(a, b)
                self.assertLess(u, v)
                self.assertGreater(b, 0)
            for time in (hit, hit + 0.001, API["END"]):
                self.assertEqual(capture(time, start, hit, gap), (0, 0))
        with self.assertRaises(ValueError):
            capture(1, 1, 1, 0.1)

    def test_magnetic_roles(self):
        desk = plan(
            "A paper clip on a smooth wooden desk slides toward a magnet and sticks. The paper clip remains still."
        )
        self.assertEqual(desk["table"], "wood")
        sheet = plan("A paper clip on white paper slides toward a red bar magnet.")
        self.assertEqual(sheet["table"], "paper")
        s = plan(
            "Overhead, a glossy blue horseshoe magnet with brushed steel tips attracts a silver paper clip across a matte maple desk. It slides from the right at frame 13 and sticks at frame 55."
        )
        self.assertEqual(s, json.loads(json.dumps(s)))
        self.assertFalse(s["unhandled"])
        self.assertEqual(
            (s["kind"], s["shape"], s["color"], s["mat"]), ("magnet", "clip", "silver", "metal")
        )
        self.assertEqual(
            (s["othercolor"], s["table_color"], s["pole_color"]), ("blue", "maple", "steel")
        )
        self.assertEqual(
            [s["finishes"][role] for role in ("receiver", "table", "pole")],
            ["glossy", "matte", "satin"],
        )
        self.assertEqual((s["t"]["start"], s["t"]["hit"], s["view"]), (0.5, 2.25, "overhead"))
        self.assertTrue(s["reverse"])
        for noun, shape in (
            ("paperclip", "clip"),
            ("steel washer", "ring"),
            ("iron block", "cube"),
            ("ball bearing", "sphere"),
        ):
            s = plan(f"A {noun} is drawn to a green bar magnet over two seconds.")
            self.assertEqual(
                (s["shape"], s["magnet_form"], s["othercolor"]), (shape, "bar", "green")
            )
            self.assertFalse(s["unhandled"])
        self.assertIsNone(plan("A camera moves over a stationary paper clip and magnet."))
        self.assertTrue(plan("A magnet attracts three paper clips.")["unhandled"])
        timed = plan("A steel paperclip is pulled to a red magnet over two seconds.")
        self.assertEqual(timed["t"]["hit"] - timed["t"]["start"], 2)
        reverse = plan("On the left a red horseshoe magnet attracts a clip on the right.")
        self.assertTrue(reverse["reverse"])

    def test_thread_clearance_and_impacts(self):
        for noun in (
            "thick painted orange wooden ring",
            "thin steel washer",
            "glossy blue plastic hoop",
        ):
            s = plan(
                f"A {noun} is released at frame 13 over a tall brass spindle and lands at frame 61 on a matte walnut base on a white stone table. Slightly elevated camera."
            )
            self.assertFalse(s["unhandled"])
            self.assertEqual(
                (s["othercolor"], s["base"], s["table_color"]),
                ("brass", ["wood", "walnut"], "white"),
            )
            self.assertEqual((s["finishes"]["base"], s["elevation"]), ("matte", 19))
            self.assertEqual((s["t"]["start"], s["t"]["hit"]), (0.5, 2.5))
            model = API["thread_schedule"](s)
            gap = API["thread_gap"]
            self.assertGreater(model["clearance"], 0)
            self.assertGreater(model["support"], 0)
            self.assertGreater(gap(model, 0), model["height"])
            self.assertAlmostEqual(gap(model, model["enter"]), model["height"])
            self.assertAlmostEqual(
                gap(model, model["through"]), model["height"] - model["thickness"]
            )
            self.assertAlmostEqual(gap(model, 1.5), 0.75 * model["drop"])
            self.assertEqual(gap(model, 2.5), 0)
            self.assertEqual(gap(model, API["END"]), 0)
            with self.assertRaises(ValueError):
                API["thread_schedule"]({**s, "peg_height_m": 0.001})
        s = plan("A red ring drops over a dowel, bounces once and settles at frame 73.")
        model = API["thread_schedule"](s)
        hit, rest = model["impacts"]
        self.assertAlmostEqual(rest, 3)
        painted = plan("A wooden ring painted red drops over a peg from frame 13 to frame 49.")
        self.assertEqual((painted["color"], painted["painted"]), ("red", True))
        self.assertEqual((painted["t"]["start"], painted["t"]["hit"]), (0.5, 2))
        self.assertAlmostEqual(
            API["thread_gap"](model, (hit + rest) / 2), model["drop"] * s["restitution"] ** 2
        )
        self.assertTrue(
            plan("A ring drops over a peg at frame 50 and lands at frame 20.")["unhandled"]
        )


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


class ContactAndFraming(unittest.TestCase):
    def test_frame_sampled_arcs(self):
        for kind in ("rubber", "metal", "felt", "stone"):
            for count in range(1, 7):
                s = plan(f"A {kind} ball drops and bounces {count} times then settles.")
                with self.subTest(kind=kind, count=count):
                    self.assertFalse(s["unhandled"])
                    model = API["rebound_schedule"](s)
                    heights = [API["bounce_state"](model, i / 24)[0] for i in range(96)]
                    # Count separated runs in the actual cadence, excluding the drop.
                    runs = sum(a == 0 and b > 0 for a, b in pairwise(heights))
                    self.assertEqual(runs, count)
                    prev = model["drop_m"]
                    for e in model["events"][:-1]:
                        peak = heights[e["apex_frame"] - 1]
                        self.assertAlmostEqual(peak, e["sampled_apex_m"])
                        self.assertLess(peak, prev)
                        self.assertGreater(peak, 0.01)
                        self.assertAlmostEqual(heights[e["contact_frame"] - 1], 0)
                        prev = peak
                    self.assertEqual(heights[-1], 0)

    def test_retiming_preserves_cues_or_flags_conflict(self):
        p = plan("A ball hits the floor at frame 49 and bounces four times.")
        model = API["rebound_schedule"](p)
        self.assertEqual(model["events"][0]["begin"], 2)
        self.assertGreater(model["start"], 0)
        self.assertFalse(p["unhandled"])
        p = plan("A ball drops at frame 1, hits at frame 80 and rebounds five times by frame 89.")
        self.assertEqual(p["t"]["start"], 0)
        self.assertTrue(p["unhandled"])
        self.assertTrue(
            plan("A ball drops at frame 35 and hits the ground at frame 20.")["unhandled"]
        )
        self.assertTrue(plan("A ball hits at frame 25 and bounces again at frame 60.")["unhandled"])

    def test_timed_transfer_and_cascade(self):
        s = plan(
            "A red ball rolls across a smooth floor into a stationary blue ball at frame 36. "
            "The first ball stops and the blue ball rolls away."
        )
        self.assertEqual((s["count"], s["t"]["start"], s["t"]["hit"]), (2, 0, 35 / 24))
        self.assertFalse(s["unhandled"])
        self.assertTrue(s["stop_mover"])
        s = plan("A small stone falls into water at 1.5 seconds, creating ripples.")
        self.assertEqual((s["t"]["start"], s["t"]["hit"]), (0, 1.5))
        s = plan(
            "A row of 12 white dominoes. The first is tipped at 0.5s and the last falls at 3.5s."
        )
        model = API["cascade_schedule"](s)
        self.assertEqual(model["times"][0], 0.5)
        self.assertAlmostEqual(model["settled"], 3.5)
        self.assertEqual(
            plan("At frame 12 a row of six upright dominoes begins falling.")["count"], 6
        )
        self.assertTrue(plan("A curved line of ten dominoes topples.")["unhandled"])

    def test_timed_runout_and_direction(self):
        s = plan("A glass ball drops straight down, bounces twice and then slides for one second.")
        self.assertTrue(s["vertical_drop"] and s["after_roll"])
        self.assertFalse(s["unhandled"] or s["rolling"] or s["t"]["hit_explicit"])
        model = API["rebound_schedule"](s)
        self.assertAlmostEqual(model["events"][-1]["leave"], s["t"]["end"] - 1)
        for speed in (-0.2, 0.0, 0.3):
            braking = API["braking"]
            self.assertEqual(braking(speed, -0.1, 2), 0)
            self.assertAlmostEqual(braking(speed, 0.000001, 2) * 1e6, speed, places=6)
            self.assertAlmostEqual(braking(speed, 2.1, 2), speed)
        self.assertEqual(braking(0, 0, 0), 0)
        s = plan(
            "A ball falls from frame 1, strikes at frame 25 and rebounds twice, settling at frame 85."
        )
        self.assertAlmostEqual(API["rebound_schedule"](s)["events"][-1]["leave"], 3.5)

    def test_energy_and_count(self):
        self.assertEqual(plan("A ball falls and hits the ground three times.")["bounces"], 2)
        self.assertEqual(plan("A ball bounces on the table twice then rests.")["bounces"], 2)
        for phrase, ratio in (
            ("half as high", 0.5),
            ("losing 30% of its height", 0.7),
            ("coefficient of restitution 0.8", 0.64),
        ):
            s = plan(f"A ball bounces three times, {phrase}.")
            model = API["rebound_schedule"](s)
            prev = model["drop_m"]
            for event in model["events"][:-1]:
                self.assertAlmostEqual(event["apex_m"] / prev, ratio)
                prev = event["apex_m"]
        heavy, light = [
            API["rebound_schedule"](plan(f"A rubber ball makes two {word} damped bounces."))[
                "restitution"
            ]
            for word in ("heavily", "lightly")
        ]
        self.assertLess(heavy, light)

    def test_constrained_cascade(self):
        for n in (2, 7, 20):
            for spacing in ("closely spaced", "widely spaced"):
                s = plan(f"A row of {n} {spacing} red dominoes topples from right to left.")
                self.assertTrue(s["reverse"])
                model = API["cascade_schedule"](s)
                pose = API["cascade_angles"]
                self.assertEqual(len(model["times"]), n)
                self.assertLessEqual(model["settled"], s["t"]["end"] + 1e-8)
                for i, t in enumerate(model["times"][1:], 1):
                    angles = pose(model, t)
                    self.assertAlmostEqual(angles[i - 1], model["onset"])
                    self.assertAlmostEqual(angles[i], 0)
                    self.assertGreater(pose(model, t + 0.0001)[i], 0)
                    self.assertAlmostEqual(
                        API["TILE_HEIGHT"] * math.sin(angles[i - 1]) + API["TILE_DEPTH"],
                        model["pitch"],
                    )
                for f in range(96):
                    angles = pose(model, f / 24)
                    for a, b in pairwise(angles):
                        # Separating axes of both tilted faces.
                        gap1 = (
                            model["pitch"] * math.cos(b)
                            - API["TILE_DEPTH"]
                            - API["TILE_HEIGHT"] * max(0, math.sin(a - b))
                        )
                        gap2 = model["pitch"] * math.cos(a) - API["TILE_DEPTH"] * math.cos(a - b)
                        self.assertGreaterEqual(max(gap1, gap2), -1e-8)
                self.assertAlmostEqual(pose(model, API["END"])[-1], math.pi / 2)

    def test_tile_roles(self):
        members = plan(
            "Four tall wooden blocks stand in a line. The first block tips into the "
            "second block and knocks the rest over. Show all four blocks from the side."
        )
        self.assertEqual(
            (members["kind"], members["shape"], members["count"]), ("domino", "tile", 4)
        )
        self.assertFalse(members["unhandled"])
        for subject in ("three wooden blocks in a row", "three wooden slabs placed in a line"):
            p = plan(f"Stand {subject}. Each tips into the next, knocking it over.")
            self.assertEqual(
                (p["kind"], p["plain_tiles"], p["count"], p["tilemat"]),
                ("domino", True, 3, "wood"),
            )
        p = plan("A row of eight wooden blocks falls one after another.")
        self.assertEqual(
            (p["kind"], p["plain_tiles"], p["count"], p["tilemat"]), ("domino", True, 8, "wood")
        )
        p = plan("A red ball hits a line of nine alternating white and black dominoes at frame 25.")
        self.assertEqual(p["tile_colors"], ["white", "black"])
        self.assertAlmostEqual(API["cascade_schedule"](p)["times"][0], 1)
        self.assertEqual(p["color"], "red")

    def test_tile_face_language(self):
        p = plan(
            "A short row of plain black dominoes topples on pale wood. Camera tracks alongside."
        )
        self.assertEqual((p["count"], p["tilecolor"], p["move"]), (6, "black", "follow"))
        self.assertEqual((p["table"], p["table_color"]), ("wood", "cream"))
        self.assertTrue(p["plain_tiles"])
        self.assertFalse(p["unhandled"])
        for text in (
            "Eight blank dominoes fall.",
            "Solid black dominoes fall.",
            "Plain, matte black dominoes fall.",
            "Dominoes with plain faces fall.",
            "A line of dominoes without any white pips falls.",
            "A blue ball hits a row of pip-free black dominoes.",
            "The dominoes are all plain black and topple in sequence.",
        ):
            with self.subTest(text=text):
                self.assertTrue(plan(text)["plain_tiles"])
        p = plan("A short row of eight black dominoes topples on a plain white table.")
        self.assertEqual(p["count"], 8)
        self.assertFalse(p["plain_tiles"])
        p = plan("Black, blank dominoes topple on glossy white ceramic tiles.")
        self.assertEqual((p["tilecolor"], p["plain_tiles"]), ("black", True))
        self.assertEqual((p["finishes"]["tile"], p["finishes"]["table"]), ("", "glossy"))
        self.assertFalse(plan("Plain black dominoes with white pips fall.")["plain_tiles"])
        self.assertFalse(plan("Red dominoes fall on a plain tile floor.")["plain_tiles"])
        self.assertFalse(plan("Red dominoes fall against a blank backdrop.")["plain_tiles"])
        self.assertIn("specific markings", plan("Numbered dominoes topple.")["unhandled"])

    def test_uniform_tile_shader(self):
        stage = Mock(s=plan("Plain black dominoes topple."), surfaces={})
        material = stage.b.data.materials.new.return_value
        nodes = material.node_tree.nodes
        inputs = defaultdict(Mock)
        nodes.get.return_value.inputs = inputs
        make = API["Stage"].mat
        make(stage, "ceramic", "black", role="tile")
        self.assertGreaterEqual(material.roughness, 0.6)
        self.assertEqual(inputs["Coat Weight"].default_value, 0)
        self.assertLess(inputs["Specular IOR Level"].default_value, 0.5)
        self.assertLess(max(inputs["Base Color"].default_value[:3]), 0.02)
        nodes.new.assert_not_called()
        stage.s = plan("Glossy black plastic dominoes topple on a matte floor.")
        make(stage, stage.s["tilemat"], stage.s["tilecolor"], role="tile")
        self.assertLess(material.roughness, 0.15)
        self.assertGreater(inputs["Coat Weight"].default_value, 0)

    def assert_in_frame(self, dx, dy, dz, yaw, pitch, distance):
        horizontal = dx * math.cos(yaw) + dy * math.sin(yaw)
        toward = dx * math.sin(yaw) - dy * math.cos(yaw)
        vertical = dz * math.cos(pitch) - toward * math.sin(pitch)
        depth = distance - dz * math.sin(pitch) - toward * math.cos(pitch)
        self.assertGreater(depth, 0)
        self.assertLessEqual(
            max(abs(horizontal), abs(vertical) * 16 / 9) * 59 / (36 * depth), 0.425001
        )

    def test_cascade_tracking(self):
        h, d = API["TILE_HEIGHT"], API["TILE_DEPTH"]
        for n, spacing, direction, striker in (
            (3, "closely spaced", 1, False),
            (6, "", 1, False),
            (6, "", -1, True),
            (8, "widely spaced", -1, False),
            (10, "", 1, False),
            (20, "widely spaced", -1, False),
        ):
            row = f"{n} {spacing} plain black dominoes"
            text = (
                f"A ball rolls into {row}. Low camera tracks the cascade."
                if striker
                else f"A row of {row} topples. Track the cascade."
            )
            s = plan(text)
            stage = Mock(s=s, direction=direction, facts={}, envelopes=[])
            ball = Mock()
            stage.prop.return_value = ball, 0.025, 0.025
            API["domino_scene"](stage)
            if striker:
                stage.prop.assert_called_once()
                _, push, _ = stage.animate.call_args.args
                radius = stage.prop.call_args.args[3]
                push(ball, s["t"]["hit"])
                pivot = stage.box.call_args_list[0].args[1][0]
                self.assertAlmostEqual(direction * (pivot - ball.location[0]), d + radius)
            self.assertEqual(stage.box.call_count, n)
            stage.ball.assert_not_called()
            path = API["camera_path"](
                s,
                stage.width,
                stage.center,
                stage.yaw,
                stage.elevation,
                stage.follow,
                stage.envelopes,
            )
            self.assertEqual(len({p[3] for p in path}), 1)
            gate = path[0][3] * 36 / 59
            self.assertLess(gate, 0.8)
            aims = [direction * p[0][0] for p in path]
            self.assertGreater(aims[-1] - aims[0], 0.12 * gate)
            self.assertTrue(all(b >= a - 1e-9 for a, b in pairwise(aims)))
            model = API["cascade_schedule"](s)
            for frame, (aim, yaw, pitch, distance) in enumerate(path):
                t = frame / API["FPS"]
                if striker:
                    push(ball, t)
                    for corner in range(8):
                        delta = [
                            v - aim[j] + (radius if corner & (1 << j) else -radius)
                            for j, v in enumerate(ball.location)
                        ]
                        self.assert_in_frame(*delta, yaw, pitch, distance)
                angles = API["cascade_angles"](model, t)
                active = max((i for i, at in enumerate(model["times"]) if at <= t), default=0)
                # Project the actual rotating tile corners, independently of the
                # camera envelope. Long chains must retain both sides of a hit.
                for i, theta in enumerate(angles):
                    if n > 10 and abs(i - active) > 1:
                        continue
                    _, pivot, (_, width, _), *_ = stage.box.call_args_list[i].args
                    for corner in range(8):
                        x = -d if corner & 1 else 0
                        y = width / 2 if corner & 2 else -width / 2
                        z = h if corner & 4 else 0
                        dx = (
                            pivot[0]
                            + direction * (x * math.cos(theta) + z * math.sin(theta))
                            - aim[0]
                        )
                        dz = z * math.cos(theta) - x * math.sin(theta) - aim[2]
                        self.assert_in_frame(dx, y, dz, yaw, pitch, distance)

    def test_coupled_skid(self):
        p = plan("A green sphere slides for half a second then rolls to a stop on smooth ice.")
        self.assertTrue(p["slip_to_roll"] and p["rolling"])
        self.assertEqual(p["slip_span"], 0.5)
        self.assertTrue(plan("A ball rolls without sliding.")["rolling"])
        self.assertFalse(plan("A ball slides without rolling.")["rolling"])
        for inertia in (0.4, 0.5):

            def motion(t, inertia=inertia):
                return API["skid_motion"](t, 0.3, inertia, True)

            x, arc = motion(0.3)
            self.assertGreater(x, arc)
            self.assertAlmostEqual(motion(1)[0], 1)
            self.assertAlmostEqual(motion(1)[0] - motion(1)[1], x - arc)
            for index in (0, 1):
                self.assertAlmostEqual(
                    (motion(0.3)[index] - motion(0.299999)[index]) * 1e6,
                    (motion(0.300001)[index] - motion(0.3)[index]) * 1e6,
                    places=4,
                )

    def test_rail_contact(self):
        r = 0.038
        for i in range(-12, 9):
            d = i * 0.01
            x, z, theta = API["rail_pose"](d, 0.285, r, r, True)
            x0, z0, _ = API["ramp_path"](d - r * theta, 0.285)
            self.assertAlmostEqual(math.hypot(x - x0, z - z0), r)
            x, z, theta = API["rail_pose"](d, 0.285, r, r, False)
            for side in (-1, 1):
                xx = x - r * math.sin(theta) + side * r * math.cos(theta)
                zz = z - r * math.cos(theta) - side * r * math.sin(theta)
                if xx < -0.16 * math.sin(0.285):
                    surface = 0.16 * (1 - math.cos(0.285)) - (
                        xx + 0.16 * math.sin(0.285)
                    ) * math.tan(0.285)
                else:
                    surface = 0.16 - math.sqrt(0.16**2 - min(0, xx) ** 2)
                self.assertAlmostEqual(zz, surface, places=7)

    def test_contact_and_impulse(self):
        r = 0.038
        h = r * 0.115
        span, z = API["contact_span"]("sphere", "cylinder", r, r, h)
        self.assertLess(span, 2 * r)
        x = API["strike_offset"](span, r, h, r)
        self.assertAlmostEqual(math.hypot(x, r - z), r)
        self.assertAlmostEqual(x + API["strike_offset"](span, h, r, r), span)
        self.assertLessEqual(z, 2 * h)
        edge = h * 0.15
        self.assertAlmostEqual(math.hypot(span - r + edge, r - 2 * h + edge), r + edge)
        for name, mass in (("ball", 1), ("wooden block", 6 / math.pi)):
            p = plan(f"A ball rolls into a stationary {name}.")
            u, v = API["collision_speeds"](p, False, False, 0.24)
            self.assertAlmostEqual(u + mass * v, 0.24)
            self.assertLess(u * u + mass * v * v, 0.24**2)

    def test_independent_surfaces(self):
        p = plan(
            "A shiny red ball rolls into a matte blue cube on a rough white stone floor. A low camera tracks the ball at floor level."
        )
        self.assertEqual(
            (p["table_color"], p["table"], p["view"], p["move"]),
            ("white", "stone", "low", "follow"),
        )
        self.assertEqual(
            [p["finishes"][k] for k in ("mover", "receiver", "table")], ["glossy", "matte", "rough"]
        )
        p = plan("A blue marble rolls down a polished oak ramp onto a matte black floor.")
        self.assertEqual((p["ramp_color"], p["table_color"]), ("oak", "black"))
        self.assertEqual((p["finishes"]["ramp"], p["finishes"]["table"]), ("glossy", "matte"))
        p = plan("A blue sphere bounces twice on polished marble.")
        self.assertFalse(p["unhandled"])
        self.assertEqual(p["table"], "stone")

    def test_perspective_safety(self):
        for move in ("follow", "locked", "in", "orbit"):
            s = {"move": move, "view": "low", "kind": "bounce"}

            def follow(t):
                return (0.2 * math.cos(t), 0.12 + 0.09 * math.cos(7 * t))

            def bounds(t, follow=follow):
                x, z = follow(t)
                return ((x, 0, z), (0.04, 0.04, 0.04))

            path = API["camera_path"](s, 0.3, (0, 0, 0.12), 12, 20, follow, [bounds])
            for i, (center, yaw, pitch, dist) in enumerate(path):
                (x, y, z), _ = bounds(i / 24)
                for corner in range(8):
                    dx, dy, dz = [
                        v - center[j] + (0.04 if corner & (1 << j) else -0.04)
                        for j, v in enumerate((x, y, z))
                    ]
                    self.assert_in_frame(dx, dy, dz, yaw, pitch, dist)
            if move == "follow":
                self.assertNotEqual(path[0][0], path[-1][0])
                self.assertEqual(len({sample[3] for sample in path}), 1)

    def test_water_response(self):
        p = plan("A drop falls into a blue pool, producing gentle ripples without a splash.")
        self.assertFalse(p["splash"])
        self.assertEqual(p["water_color"], "blue")
        wave = API["water_response"]
        self.assertEqual(wave(0, -0.001), 0)
        self.assertEqual(wave(0.3, 0.1), 0)
        self.assertLess(wave(0, 0.105), 0)
        self.assertGreater(wave(0, 0.418), 0)
        self.assertGreater(wave(0.113, 1), wave(0.226, 2))
        for drop in (True, False):

            def bottom(t, drop=drop):
                z, _, scale = API["entry_state"](t, 0, 1, 0.011, 0.059, drop)
                return z - 0.011 * scale

            self.assertAlmostEqual(bottom(1), 0)
            self.assertAlmostEqual(bottom(0.999999), -bottom(1.000001), places=10)
            self.assertGreater(bottom(4), -0.059)


SKID_HIT = (
    "A blue ball skids for half a second then rolls into a red ball at frame 49. "
    "Coefficient of restitution 0.6. Low tracking camera."
)
ROW = (
    "A row of sixteen white dominoes topples right to left. The third tile is red "
    "and the last is polished brass. The fourth tile falls at frame 25. "
    "Track the cascade and keep the whole row in frame."
)
SWING = (
    "A polished brass pendulum swings into a matte red cube at frame 25 "
    "on a black marble base. Low side view."
)
GROUP = (
    "Newton's cradle with five steel balls on a walnut base and a brushed brass frame. "
    "Release the two rightmost balls."
)


class DirectedContact(unittest.TestCase):
    def test_member_attributes(self):
        s = plan(
            "Two balls collide. The first ball is brushed steel, the second ball is matte red rubber."
        )
        self.assertEqual(
            (s["count"], s["mat"], s["othermat"], s["othercolor"]), (2, "metal", "rubber", "red")
        )
        self.assertEqual((s["finishes"]["mover"], s["finishes"]["receiver"]), ("satin", "matte"))
        s = plan(ROW)
        self.assertEqual(s["count"], 16)
        self.assertEqual(s["table"], "wood")
        self.assertEqual([m["index"] for m in s["member_styles"]], [2, 15])
        self.assertTrue(s["reverse"] and s["full_frame"])
        self.assertEqual(s, json.loads(json.dumps(s)))
        self.assertTrue(plan(ROW + " The 17th domino is green.")["unhandled"])

    def test_contact_clock(self):
        schedule = API["cascade_schedule"]
        s = plan(ROW + " At 2 seconds the ninth tile tips.")
        self.assertFalse(s["unhandled"])
        model = schedule(s)
        for i, time in [(3, 1), (8, 2)]:
            self.assertAlmostEqual(model["times"][i], time)
            angles = API["cascade_angles"](model, time)
            self.assertAlmostEqual(angles[i - 1], model["onset"])
            self.assertAlmostEqual(angles[i], 0)
        conflict = plan(ROW + " The 8th domino falls at frame 15.")
        self.assertTrue(conflict["unhandled"])
        self.assertTrue(all(a < b for a, b in pairwise(schedule(conflict)["times"])))

    def test_sliding_impulse(self):
        s = plan(SKID_HIT)
        self.assertFalse(s["unhandled"])
        self.assertTrue(s["slip_to_roll"])
        self.assertEqual((s["t"]["hit"], s["slip_span"]), (2, 0.5))
        for head in (False, True):
            u, v = API["collision_speeds"](s, False, head, 1)
            self.assertAlmostEqual(v - u, 1.2 if head else 0.6)
            self.assertAlmostEqual(v + u, 0 if head else 1)
        self.assertTrue(plan(SKID_HIT.replace("half a second", "3 seconds"))["unhandled"])

    def test_group_release_and_support(self):
        s = plan(GROUP)
        self.assertEqual((s["released"], s["count"], s["reverse"]), (2, 5, True))
        self.assertEqual(s["arch"], ["metal", "brass"])
        self.assertEqual(s["finishes"]["arch"], "satin")
        self.assertTrue(plan(GROUP.replace("two", "three"))["unhandled"])
        s = plan(SWING)
        self.assertEqual(
            (s["color"], s["othercolor"], s["finishes"]["receiver"]), ("brass", "red", "matte")
        )
        self.assertEqual(s["plinth"], ["stone", "black"])
        self.assertEqual(s["t"]["hit"], 1)


def evaluated_directed_contacts(bpy):
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    for text in (SKID_HIT, ROW, SWING, GROUP):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.cycles.device = "CPU"
        scene.render.resolution_x, scene.render.resolution_y = 640, 360
        facts = API["build"](plan(text), "procedural", "")
        assert not facts["unhandled"], facts["unhandled"]
        objects = scene.objects
        heroes = [objects[name] for name in facts["hero"]]
        if text == SKID_HIT:
            mover, receiver = heroes
            scene.frame_set(49)
            assert abs(receiver.location.x - mover.location.x - 0.076) < 1e-6
            assert facts["rolling_onset_s"] == 0.5
            scene.frame_set(13)
            slip = mover.location.x - 0.038 * mover.rotation_euler.y
            scene.frame_set(1)
            assert slip > mover.location.x
            scene.frame_set(48)
            assert abs(mover.location.x - 0.038 * mover.rotation_euler.y - slip) < 1e-6
        elif text == SWING:
            scene.frame_set(25)
            bob = objects["Pendulum 1"].matrix_world.translation
            cube = objects["Receiver"]
            assert abs(cube.location.x - bob.x - 0.044) < 1e-6
            rail = objects["Receiver rail"]
            assert abs(cube.location.z - 0.022 - rail.location.z - rail.dimensions.z / 2) < 1e-6
            scene.frame_set(96)
            assert cube.location.x + 0.022 < rail.location.x + rail.dimensions.x / 2
            assert (
                abs(
                    cube.location.x
                    - 0.044
                    - 0.5 * facts["receiver_speed_m_s"] * (facts["settled_s"] - 1)
                )
                < 1e-6
            )
        elif text == GROUP:
            assert facts["contacts"][0]["bodies"] == ["Pendulum 2", "Pendulum 3"]
            scene.frame_set(1)
            assert heroes[0].matrix_world.translation.z > heroes[2].matrix_world.translation.z
            assert (
                abs(
                    (heroes[0].matrix_world.translation - heroes[1].matrix_world.translation).length
                    - 0.044
                )
                < 1e-6
            )
        else:
            scene.frame_set(25)
            assert abs(heroes[3].rotation_euler.y) < 1e-6
            assert "brass" in heroes[-1].active_material.name
            assert "red" in heroes[2].active_material.name
        for frame in range(1, 97, 5):
            scene.frame_set(frame)
            for ob in heroes:
                for corner in ob.bound_box:
                    v = world_to_camera_view(scene, scene.camera, ob.matrix_world @ Vector(corner))
                    assert v.z > 0 and 0.01 < v.x < 0.99 and 0.01 < v.y < 0.99, (
                        text,
                        frame,
                        ob.name,
                        tuple(v),
                    )


def evaluated_contacts(bpy):
    """Small CPU geometry probes, no rendering, saving or external assets."""
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    def sample(scene, t):
        frame = 1 + 24 * t
        scene.frame_set(int(frame), subframe=frame - int(frame))

    for description in (
        "Low camera follows a glossy rubber ball bouncing five times on a matte black floor.",
        "A row of five blank wooden dominoes topples right to left in side view.",
        "A black puck slides across white ice and hits a red ball.",
        "A low camera follows a glass marble rolling down an oak ramp onto a flat table.",
        "A white ball rolls left down a wooden incline, then hits a blue ball on the flat table.",
    ):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.cycles.device = "CPU"
        scene.render.resolution_x, scene.render.resolution_y = 640, 360
        s = plan(description)
        facts = API["build"](s, "procedural", "")
        json.dumps(facts, allow_nan=False)
        assert not facts["unhandled"], facts["unhandled"]
        heroes = [scene.objects[name] for name in facts["hero"]]
        if s["kind"] == "bounce":
            assert heroes[0].active_material.roughness < 0.15
            assert scene.objects["Worktop"].active_material.roughness > 0.6
            assert len(facts["contacts"]) == 6
            for event in facts["contacts"]:
                sample(scene, event["peak_s"])
                hero = heroes[0]
                assert abs(hero.location.z - 0.038 * hero.scale.z) < 0.00005
        if s["kind"] == "domino":
            for event in facts["contacts"][:-1]:
                sample(scene, event["time_s"])
                first, second = [scene.objects[n] for n in event["bodies"]]
                tip = first.matrix_world @ Vector((0, 0, API["TILE_HEIGHT"]))
                local = second.matrix_world.inverted() @ tip
                assert abs(local.x - API["TILE_DEPTH"]) < 0.00001
                assert abs(second.rotation_euler.y) < 0.00001
        if s["kind"] == "collision":
            onset = facts["contacts"][0]["time_s"]
            sample(scene, onset)
            span = abs(heroes[1].location.x - heroes[0].location.x)
            if s["runout"]:
                assert abs(span - 0.076) < 1e-5
                x = heroes[1].location.x
                sample(scene, onset + 0.1)
                assert heroes[1].location.x < x
            else:
                assert abs(span - facts["contact_span_m"]) < 1e-5 and span < 0.076
        for frame in (1, 9, 23, 41, 60, 78, 96):
            scene.frame_set(frame)
            for hero in heroes:
                for corner in hero.bound_box:
                    v = world_to_camera_view(
                        scene, scene.camera, hero.matrix_world @ Vector(corner)
                    )
                    assert v.z > 0 and 0.01 < v.x < 0.99 and 0.01 < v.y < 0.99, (
                        description,
                        frame,
                        tuple(v),
                    )
        print("Checked geometry", s["kind"], flush=True)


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


def evaluated_guided_contacts(bpy):
    """Measure evaluated surfaces and the camera gate without rendering."""
    from mathutils import Vector

    for prompt in (
        "Overhead, a red horseshoe magnet with bare tips pulls a silver paper clip across an oak desk. It sticks at frame 53.",
        "A steel paperclip slides from the right to a blue bar magnet. Camera follows it.",
        "A steel bearing rolls to a horseshoe magnet and sticks. Low side view.",
        "A thick painted yellow wooden ring drops over a wooden peg onto a round base. Slightly elevated view.",
        "A blue plastic hoop falls down a brass spindle onto a square walnut base. Orbit around the scene.",
        "A thin iron washer slides over a post and lands on the base. Overhead push in.",
        "Track a green ring falling over an oak peg and landing on a base. Low angle.",
    ):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        s = plan(prompt)
        assert not s["unhandled"], (prompt, s["unhandled"])
        facts = API["build"](s, "procedural", "")
        scene = bpy.context.scene
        bodies = [scene.objects[n] for n in facts["hero"]]
        mover, fixed = bodies[:2]
        assert not facts["external"] and facts["contacts"]
        magnetic = s["kind"] == "magnet"
        hit = facts["contacts"][0]["frame"]
        graph = bpy.context.evaluated_depsgraph_get()

        def vertices(obj, graph=graph):
            evaluated = obj.evaluated_get(graph)
            return [evaluated.matrix_world @ v.co for v in evaluated.data.vertices]

        if magnetic:
            assert len(fixed.data.materials) == 2 and fixed.data.materials[1].metallic == 1
            assert any(p.material_index == 1 for p in fixed.data.polygons)
            assert abs(min(v.z for v in vertices(fixed))) < 1e-6
        else:
            assert min(math.hypot(v.x, v.y) for v in vertices(mover)) > max(
                math.hypot(v.x, v.y) for v in vertices(fixed)
            )
            assert abs(min(v.z for v in vertices(bodies[2]))) < 1e-6
        for frame in sorted({1, 17, 34, 72, 96, hit, hit - 0.5, hit + 0.25}):
            scene.frame_set(int(frame), subframe=frame - int(frame))
            camera = scene.camera.matrix_world.inverted()
            for ob in bodies:
                obj = ob.evaluated_get(graph)
                for corner in obj.bound_box:
                    p = camera @ (obj.matrix_world @ Vector(corner))
                    assert max(abs(p.x), abs(p.y) * 16 / 9) < -p.z * 18 / 59, (prompt, frame, p)
            points = vertices(mover)
            if magnetic:
                sign = 1 if s["reverse"] else -1
                assert abs(min(p.z for p in points)) < 1e-6
                gap = min(sign * p.x for p in points) - max(sign * p.x for p in vertices(fixed))
            else:
                gap = min(p.z for p in points) - max(p.z for p in vertices(bodies[2]))
            assert gap > 1e-6 if frame < hit else abs(gap) < 1e-6, (prompt, frame, gap)
        point = Vector(facts["contacts"][0]["point_m"])
        for ob in (mover, bodies[-1]):
            obj = ob.evaluated_get(graph)
            local = obj.matrix_world.inverted() @ point
            ok, closest, _, _ = obj.closest_point_on_mesh(local)
            assert ok and (closest - local).length < 1e-6, (prompt, ob.name, closest, local)
        print("Checked guided contact", prompt, flush=True)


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
        evaluated_contacts(sys.modules["bpy"])
        evaluated_dynamics(sys.modules["bpy"])
        evaluated_directed_contacts(sys.modules["bpy"])
        evaluated_guided_contacts(sys.modules["bpy"])
    else:
        unittest.main()
