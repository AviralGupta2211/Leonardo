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

    def test_meltwater_cues(self):
        p = self.check_plan(
            "A single drop grows on a ridged icicle, stretches and falls at frame 56. "
            "Locked macro against a dark teal backdrop, slow motion.",
            "icicle",
            macro=True,
            condensing=True,
            dissolve=True,
            event=56,
            motion="still",
            backdrop="teal",
            time_scale=0.1,
            unhandled=[],
        )
        self.assertLess(p["backdrop_rgb"][1], nature.COLORS["teal"][1])
        self.check_plan(
            "Water gathers into a bead on a hanging ice tip by 2s, against #ff0000",
            "icicle",
            condensing=True,
            dissolve=False,
            event=48,
            backdrop_rgb=[1, 0, 0],
            unhandled=[],
        )
        self.check_plan("A clear icicle against black", "icicle", ice_drop=False, backdrop="black")
        self.check_plan("A bead clings to an icicle", "icicle", condensing=False, dissolve=False)
        for text in ("An ice cube", "A glass of ice water", "Icicles on a car"):
            self.assertIsNone(nature.plan(text))
        for text, miss in (
            ("A drop falls off an icicle into a lake", "drop impact"),
            ("Two drops fall from an icicle", "multiple event timing"),
            ("Frost crystals on an icicle", "ice crystals"),
            ("Icicle dripping at 5 seconds", "event outside shot"),
        ):
            self.assertIn(miss, nature.plan(text)["unhandled"])

    def test_pendant_volume_contact_and_gravity(self):
        for event in (24, 73):
            p = nature.plan(f"Water droplet detaches from an icicle at frame {event}")

            def sample(f, p=p):
                z, profile = nature.pendant(p, f)
                volume = math.pi * sum(
                    (h - k) * (a * a + a * b + b * b) / 3 for (a, h), (b, k) in pairwise(profile)
                )
                return z, z + profile[0][1], volume, profile[6][0]

            first, full, pinch = (sample(f) for f in (1, event - 3, event))
            self.assertLess(first[2], 0.02 * full[2])
            self.assertLess(pinch[3], 0.6 * full[3])
            _, profile = nature.pendant(p, event)
            self.assertLess(profile[7][0], min(profile[4][0], profile[12][0]))
            self.assertTrue(all(sample(f)[1] > 0 for f in range(1, event + 1)))
            for i in range(1, 8):
                z, top, volume, _ = sample(event + i)
                self.assertLess(top, 0)
                self.assertAlmostEqual(volume / full[2], 1, places=6)
                self.assertAlmostEqual(pinch[0] - z, 4.905 * (i * p["time_scale"] / 24) ** 2)

    def test_summit_pass(self):
        for phrase, sign in (("from the right", -1), ("left to right", 1)):
            p = self.check_plan(
                f"A cloud drifting {phrase} across a snowy mountain summit against blue sky "
                "at frame 37. Camera locked.",
                "mountains",
                summit_crossing=True,
                cloud_dir=sign,
                motion="still",
                event=37,
                unhandled=[],
            )
            x = [sign * nature.cloud_offset(p, f) for f in range(1, 97)]
            self.assertEqual(x, sorted(x))
            self.assertLess(x[0], -16)
            self.assertEqual(x[36], 0)
            self.assertGreater(x[-1], 16)
        self.assertIn("cloud travel", nature.plan("Clouds passing behind a mountain")["unhandled"])
        self.assertNotIn("summit_crossing", nature.plan("A mountain under cloudless skies"))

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
        self.assertIn(37, nature.samples(p, 5))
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

    def test_botanical_framing_and_camera_language(self):
        for name in ("daisy", "poppy", "sunflower", "tulip", "flower"):
            self.check_plan(
                f"A single red {name} with leaves in a meadow. Steady breeze. Slow push in, no zoom.",
                name,
                macro=True,
                color="red",
                motion="in",
                unhandled=[],
            )
        self.check_plan("A flower in a field, camera gradually moves in", "flower", motion="in")
        self.check_plan(
            "A still shot of a daisy. Wind pushes it gently left.",
            "daisy",
            motion="still",
            wind_dir=-1,
        )
        self.check_plan("Wide field of red poppies at dawn", "meadow", color="red", macro=False)
        self.check_plan("Tall meadow grass in waves of wind", "meadow", wildflowers=False)
        self.check_plan(
            "A single blade of grass in a gentle breeze", "grass blade", stand=True, one_stem=True
        )
        self.check_plan("A wide view of meadow grasses and wildflowers", "meadow", wildflowers=True)
        self.check_plan(
            "A slow push toward a dew bead on a leaf", "leaf", motion="in", rolling=False
        )
        self.check_plan("Wind pushes in from the left across a field", "meadow", motion="drift")
        self.check_plan("A flower sways with a steady breeze", "flower", motion="drift")
        self.check_plan("A close view of a white rose with green leaves", "rose", color="white")

    def test_shoot_composition_is_selective(self):
        for text, expected in (
            ("A flower sways in a breeze", True),
            ("Close up of a tulip on its long stalk", True),
            ("An overhead shot of a daisy bending left", False),
            ("A close-up of a rose opening", False),
            ("A poppy swaying without a visible stem", False),
            ("A floating lotus on its stem", False),
            ("A reed bends in a gust", False),
            ("A meadow of swaying flowers", False),
        ):
            with self.subTest(text=text):
                p = nature.plan(text)
                self.assertEqual(p["show_stem"], expected)
                self.assertEqual("visible flower stem" in p["requirements"], expected)

    def test_shoot_gate_through_motion(self):
        length = nature.SHOOT_LENGTH
        rest = nature.stem_frame(length, 1, -0.103, 0.065)[0]
        for text in (
            "A flower bends left in a gust. Camera pushes in.",
            "A lavender stem bends right in a gust. Camera pulls back.",
            "Low angle of a swaying poppy. Camera orbits.",
            "Side view of a rose on a stem. Fixed camera.",
        ):
            with self.subTest(text=text):
                p = nature.plan(text)
                self.assertTrue(p["show_stem"])
                pos, aim, lens, _ = nature.shoot_camera(p)
                distance = math.dist(pos, aim)
                c, s = (aim[1] - pos[1]) / distance, (pos[2] - aim[2]) / distance
                self.assertGreater(c, 0.9)
                for f in range(1, 97):
                    t = (f - 1) / 95 - 0.5
                    d = distance * (1 - t * nature.camera_travel(p["motion"]))
                    self.assertGreater(aim[2] + s * d, -rest[2])
                    angle = 0.66 * t if p["motion"] == "orbit" else 0
                    tip = nature.stem_frame(length, 1, *nature.flower_pose(p, f))[0]

                    def project(point, d=d, angle=angle, aim=aim, c=c, s=s, lens=lens):
                        x, y, z = (a - b - o for a, b, o in zip(point, rest, aim, strict=True))
                        back = y * math.cos(angle) - x * math.sin(angle)
                        depth = d + c * back - s * z
                        return 0.5 + (s * back + c * z) * lens / (20.25 * depth), depth

                    root_y, _ = project((0, 0, 0))
                    tip_y, depth = project(tip)
                    self.assertGreater(root_y, 0.025)
                    self.assertGreater(tip_y - root_y, 0.37)
                    # Allow for the head's physical radius, even at peak load.
                    radius = 1.41 if p["subject"] == "lavender" else 1.08
                    self.assertLess(tip_y + radius * lens / (20.25 * depth), 0.97)

    def test_stem_frames_and_leaf_growth(self):
        for dx, dy in ((0, 0), (0.000001, 0.0000002), (-0.53, 0.21), (0.29, -0.84)):
            frames = [nature.stem_frame(2.4, j / 120, dx, dy) for j in range(121)]
            self.assertEqual(frames[0][0], (0, 0, 0))
            # A finite chord subtends angle/120 and is shorter than its arc.
            half = math.hypot(dx, dy) / 240
            expected = 2.4 * (math.sin(half) / half if half else 1)
            self.assertAlmostEqual(
                sum(math.dist(a[0], b[0]) for a, b in pairwise(frames)), expected, places=9
            )
            for frame in frames[::10]:
                pos, axes = frame
                self.assertEqual(nature.on_stem(frame, (0, 0, 0)), pos)
                for i, a in enumerate(axes):
                    for j, b in enumerate(axes):
                        dot = sum(x * y for x, y in zip(a, b, strict=True))
                        self.assertAlmostEqual(dot, float(i == j))
                a = nature.on_stem(frame, (0.13, 0.27, -0.7))
                self.assertAlmostEqual(math.dist(a, pos), math.hypot(0.13, 0.27, 0.7))
            tangent = tuple((a - b) * 50 for a, b in zip(frames[61][0], frames[60][0], strict=True))
            self.assertLess(math.dist(tangent, frames[60][1][2]), 0.004)

        for droop in (-0.9, 0, 1.4):

            def leaf(t, v, droop=droop):
                return nature.lamina_point((1, 0, 1.5), 0.77, 0.8, 0.12, 0.48, droop, 0.62, t, v)

            points = [leaf(i / 120, 0) for i in range(121)]
            self.assertEqual(points[0], (1, 0, 1.5))
            self.assertAlmostEqual(sum(math.dist(a, b) for a, b in pairwise(points)), 0.8, places=5)
            self.assertGreater(math.dist(leaf(0.5, 1), leaf(0.5, -1)), 0.21)
            self.assertLess(math.dist(leaf(1, 1), leaf(1, -1)), 0.01)

    def test_bloom_sequence(self):
        for closing in (True, False):
            p = nature.plan("A crocus " + ("closes" if closing else "opens") + " at frame 66")
            first = [nature.bloom_fraction(p, f, 0) for f in range(1, 97)]
            last = [nature.bloom_fraction(p, f, 1) for f in range(1, 97)]
            self.assertEqual(last[0], int(closing))
            self.assertEqual(first[65:], [int(not closing)] * 31)
            self.assertEqual(last[65:], first[65:])
            self.assertGreater(first[32], last[32])
            self.assertEqual(last, sorted(last, reverse=closing))

    def test_spatial_wind_and_elastic_return(self):
        def history(p, x, y):
            phase = nature.wind_phase(p, x, y)
            return [nature.local_wind(p, f, phase) for f in range(1, 97)]

        for direction, sign in (("right", 1), ("left", -1)):
            p = nature.plan(f"A gust bends tall grass {direction} at 2s")
            upwind = history(p, -3 * sign, 0)
            middle = history(p, 0, 0)
            downwind = history(p, 3 * sign, 0)

            def peak(arr):
                return arr.index(max(arr, key=abs))

            self.assertLess(peak(upwind), peak(middle))
            self.assertLess(peak(middle), peak(downwind))
            self.assertEqual(peak(middle), 47)
        p = nature.plan("Meadow grass rippling in a breeze")
        base = history(p, 0, 0)
        self.assertLess(math.dist(base, history(p, 0.1, 0)), 0.6)
        self.assertGreater(math.dist(base, history(p, 3, 0)), 5)
        self.assertGreater(math.dist(base[:32], base[-32:]), 0.5)
        self.assertEqual(history(nature.plan("Windless meadow"), 1, 2), [0] * 96)
        self.assertLess(abs(nature.meadow_patch(0, 0) - nature.meadow_patch(0.01, 0.02)), 0.02)

    def test_field_morph_invariants(self):
        root = (-2, 5, 0.2)
        for q in (-1, -0.6, 0, 0.35, 1):
            left, right = nature.bend_weights(q)
            self.assertAlmostEqual(left + right, q * q)
            self.assertAlmostEqual(right - left, q)
            self.assertAlmostEqual(math.dist(root, nature.field_pose(root, root, 0.9, q)), 0)
            # A seed head keeps its dimensions as the culm turns.
            a = nature.field_pose((-2, 5, 1.1), root, 0.9, q)
            b = nature.field_pose((-2, 5, 1.25), root, 0.9, q)
            self.assertAlmostEqual(math.dist(a, b), 0.15)
            self.assertGreaterEqual((a[0] - root[0]) * q, 0)
            self.assertLessEqual(a[2], 1.1)

    def test_solar_transit(self):
        skyline = [0.05, 0.06, 0.07]
        p = nature.plan(
            "An orange sun already touching the hills sinks behind the mountains at sunset."
        )
        self.assertTrue(p["solar_tangent"] and p["orange_disc"])
        heights = [nature.solar_height(p, f, skyline) for f in (1, 2, 96)]
        self.assertEqual(heights[0], max(a + b for a, b in nature.solar_chords(skyline)))
        self.assertLess(nature.solar_visibility(heights[1], skyline), 1)
        self.assertEqual(nature.solar_visibility(heights[-1], skyline), 0)
        for action, sign in (("rises over", 1), ("sinks behind", -1)):
            p = self.check_plan(
                f"Sun {action} the mountains at frame 64",
                "mountains",
                solar=True,
                warm=True,
                unhandled=[],
            )
            altitude = [nature.solar_height(p, f, skyline) for f in range(1, 97)]
            self.assertEqual(altitude[63], skyline[1])
            self.assertTrue(all(sign * (b - a) > 0 for a, b in pairwise(altitude)))
            visible = [nature.solar_visibility(a, skyline) for a in altitude]
            self.assertAlmostEqual(visible[63], 0.5)
            self.assertEqual(visible[-1] - visible[0], sign)
        self.check_plan("Open ocean at sunset", "ocean", solar=False)
        p = nature.plan("The sun sets behind the hills by frame 76")
        self.assertAlmostEqual(
            nature.solar_visibility(nature.solar_height(p, 76, skyline), skyline), 0
        )
        self.assertIn("solar transit", nature.plan("Overhead lake, rising sun")["unhandled"])

    def test_culm_and_wind_endpoints(self):
        for prompt in (
            "A gust bends the wheat and it recovers by frame 70",
            "A barley field as the wind dies down at frame 70",
        ):
            p = nature.plan(prompt)
            for phase in (-3, 0, 3):
                motion = [nature.local_wind(p, f, phase) for f in range(1, 97)]
                self.assertGreater(max(motion), 0.5)
                self.assertEqual(motion[69:], [0] * 27)
        for a in (-1, 0, 0.83):
            base = nature.culm_point((0, 0, 0.4), a)
            tip = nature.culm_point((0.3, 0, 0.8), a, 0.4)
            self.assertAlmostEqual(math.dist(base, tip), 0.5)
        self.check_plan("Wide field of barley in a gust", "meadow", grain_field=True, unhandled=[])

    def test_condensation(self):
        p = self.check_plan(
            "One dewdrop forms on a leaf by frame 60", "leaf", condensing=True, unhandled=[]
        )
        radii = [nature.dew_scale(p, f) for f in range(1, 97)]
        self.assertLess(radii[0], 0.05)
        self.assertEqual(radii, sorted(radii))
        self.assertEqual(radii[59:], [1] * 37)
        self.assertIn("droplet accumulation", nature.plan("Dew forms on a rose")["unhandled"])

    def test_shore_coverage(self):
        p = self.check_plan(
            "White foam slides up wet sand on a beach. Locked shot.",
            "ocean",
            shoreline=True,
            motion="still",
            foam=True,
            unhandled=[],
        )
        self.assertIn("surface foam at the waterline", p["requirements"])
        self.check_plan("A lake shore with ripples", "lake", shoreline=False)
        self.check_plan("Small waves on a lake shore", "lake", shoreline=False)
        self.check_plan("A steady push in over the beach", "ocean", motion="in", shoreline=True)
        self.check_plan("Open ocean at sunset", "ocean", shoreline=False)
        for prompt, miss in [
            ("White foam in the open ocean", "fluid breakup and spray"),
            ("Foam and spray at the beach", "fluid breakup and spray"),
            ("Foam on wave crests near the beach", "fluid breakup and spray"),
            ("Waves breaking on wet sand", "fluid breakup and spray"),
            ("A rocky shoreline at dawn", "detailed shoreline"),
        ]:
            self.assertIn(miss, nature.plan(prompt)["unhandled"])

    def test_runup_and_contact(self):
        p = nature.plan("Waves on a sandy shore with foam")
        for x in (-5.4, -1, 0, 1.8, 4.3):
            excursion = []
            for f in range(1, 97, 3):
                _, y, z = nature.shore_point(p, x, 0, f)
                self.assertAlmostEqual(z, nature.beach_bed(x, y))
                excursion.append(y)
                for dist in (0.01, 0.07, 0.2, 0.9, 1.2, 2, 3.4, 6, 10, 24):
                    _, y1, z1 = nature.shore_point(p, x, dist, f)
                    self.assertGreater(y1, y)
                    self.assertGreater(z1, nature.beach_bed(x, y1))
                    y = y1
            self.assertGreater(max(excursion) - min(excursion), 1.25)
        self.assertLess(abs(nature.runup(p, 0, 1) - nature.runup(p, 0.05, 1)), 0.04)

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


if "bpy" in sys.modules:
    import bpy
    from bpy_extras.object_utils import world_to_camera_view

    class EvaluatedMotionTests(unittest.TestCase):
        def setup_scene(self, brief):
            if not bpy.app.background or "--factory-startup" not in sys.argv:
                raise RuntimeError("Use a fresh background factory session")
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

        def test_icicle_geometry(self):
            ice, drop = self.setup_scene(
                "A drop swells at the tip of a translucent icicle and breaks free at frame 54. "
                "Locked camera, high contrast against a purple backdrop."
            )
            self.assertIsNone(self.scene.camera.animation_data)
            self.assertEqual(self.scene.camera.data.dof.focus_object.parent, drop)
            self.assertIn("Entrained air", self.scene.objects)
            self.assertNotIn("Coppice", self.scene.objects)
            nodes = ice.data.materials[0].node_tree.nodes
            self.assertTrue(nodes["Principled BSDF"].inputs["Normal"].is_linked)
            self.assertGreater(
                nodes["Principled BSDF"].inputs["Transmission Weight"].default_value, 0.8
            )
            tip = min((ice.matrix_world @ v.co).z for v in ice.data.vertices)
            for f in (1, 43, 53, 54, 55, 56):
                self.scene.frame_set(f)
                ob = drop.evaluated_get(bpy.context.evaluated_depsgraph_get())
                top = ob.matrix_world @ ob.data.vertices[0].co
                bottom = ob.matrix_world @ ob.data.vertices[-1].co
                self.assertEqual(top.z >= tip, f <= 54)
                self.assertAlmostEqual(
                    ob.matrix_world.translation.z, nature.pendant(self.plan, f)[0]
                )
                self.assertTrue(0 < self.project(bottom).y < self.project(top).y < 1)

        def test_summit_sight_line(self):
            mountain, cloud = self.setup_scene(
                "A cloud passes right to left over a mountain summit against blue sky at 2s. Locked shot."
            )
            peak = mountain.matrix_world @ max(mountain.data.vertices, key=lambda v: v.co.z).co
            nodes = cloud.data.materials[0].node_tree.nodes
            output = nodes["Material Output"]
            self.assertFalse(output.inputs["Surface"].is_linked)
            scatter = output.inputs["Volume"].links[0].from_node
            self.assertTrue(scatter.inputs["Density"].is_linked)
            for f in (1, 48, 96):
                self.scene.frame_set(f)
                eye = self.scene.camera.matrix_world.translation
                aim = self.project(peak)
                self.assertAlmostEqual(aim.x, 0.5, places=4)
                self.assertAlmostEqual(aim.y, 0.5, places=4)
                # Aim just below the crest to avoid grazing an exact vertex.
                direction = peak - eye
                direction.z -= 0.06
                hit = self.scene.ray_cast(bpy.context.evaluated_depsgraph_get(), eye, direction)
                self.assertEqual(hit[4], cloud if f == 48 else mountain)
                if f == 48:
                    # Within the full-density core regardless of texture noise.
                    q = cloud.matrix_world.inverted() @ peak.lerp(eye, 0.16)
                    self.assertLess(q.length, 0.14)
                    self.assertLess((hit[1] - eye).length, (peak - eye).length)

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

        def test_rooted_flower(self):
            from mathutils import Vector

            ring = self.setup_scene(
                "A single yellow daisy bends left in a gust at 2s. Camera pushes in."
            )[0]
            self.assertIsNotNone(ring.data.attributes.get("Growth"))
            stem = self.scene.objects["Stem and bracts"]
            camera = self.scene.camera
            roots, centers, poses = [], [], []
            for f in (1, 25, 42, 48, 56, 96):
                self.scene.frame_set(f)
                graph = bpy.context.evaluated_depsgraph_get()
                stalk = stem.evaluated_get(graph)
                head = ring.evaluated_get(graph)
                poses.append(camera.matrix_world.copy())

                def center(start, stalk=stalk):
                    points = stalk.data.vertices
                    local = sum((points[i].co for i in range(start, start + 12)), Vector()) / 12
                    return stalk.matrix_world @ local

                roots.append(center(0))
                centers.append(self.project(head.matrix_world.translation))
                root_y = self.project(roots[-1]).y
                self.assertGreater(root_y, 0.025)
                self.assertGreater(centers[-1].y - root_y, 0.37)
                # Test line of sight as well as projection. A leaf can hide
                # the stem despite both ends falling inside the frame.
                eye = camera.matrix_world.translation
                visible = 0
                for j in range(2, 22, 2):
                    target = center(j * 12)
                    hit, point, _, _, obj, _ = self.scene.ray_cast(graph, eye, target - eye)
                    if hit and obj == stem and (point - target).length < 0.005:
                        visible += 1
                self.assertGreaterEqual(visible, 4, (f, visible))
                normal = head.matrix_world.to_3x3().col[2].normalized()
                sight = (
                    camera.matrix_world.translation - head.matrix_world.translation
                ).normalized()
                self.assertTrue(0.3 < normal.dot(sight) < 0.94)
                self.assertLess((center(288) - head.matrix_world.translation).length, 1e-6)
                self.assertLess((roots[-1] - roots[0]).length, 1e-6)
                # The corolla stays inside the gate during both gust and push.
                for i in range(0, len(head.data.vertices), 41):
                    v = head.data.vertices[i]
                    q = self.project(head.matrix_world @ v.co)
                    self.assertTrue(0 < q.x < 1 and 0 < q.y < 1, (f, q))
            self.assertLess(centers[3].x, centers[0].x - 0.08)
            self.assertLess(poses[-1].translation.length, poses[0].translation.length)
            self.assertLess(
                poses[0].to_quaternion().rotation_difference(poses[-1].to_quaternion()).angle, 0.001
            )

        def small_studio(self, text):
            if not bpy.app.background or "--factory-startup" not in sys.argv:
                raise RuntimeError("Use a fresh background factory session")
            bpy.ops.wm.read_factory_settings(use_empty=True)
            self.scene = bpy.context.scene
            self.plan = nature.plan(text)
            return nature.Studio(self.plan, "procedural", "")

        def test_occultation_and_light(self):
            studio = self.small_studio("Locked shot, sun rises over the sea at 2s")
            studio.camera((0, -6, 1.79), (0, 5, 1.16), 32, 8)
            water = nature.Batch(studio, "Horizon")
            water.grid(
                2,
                2,
                lambda u, v: (1600 * (u - 0.5), 772 * v + 17, -0.32),
                studio.mat("Water", (0.1, 0.2, 0.3)),
            )
            water.finish(studio.root)
            studio.solar_transit()
            scene = self.scene
            light = scene.objects["Raking light"]
            power = []
            for f, hits in ((1, 0), (48, 1), (96, 2)):
                scene.frame_set(f)
                eye = scene.camera.matrix_world.translation
                center = scene.objects["Sun"].matrix_world.translation
                self.assertTrue(0 < self.project(center).y < 1)
                direction = center - eye
                self.assertGreater(
                    direction.normalized().dot(light.matrix_world.col[2].xyz), 0.99999
                )
                graph = bpy.context.evaluated_depsgraph_get()
                self.assertEqual(
                    sum(
                        scene.ray_cast(graph, eye, direction + studio.vec((0, 0, z)))[4]
                        == scene.objects["Sun"]
                        for z in (-14, 14)
                    ),
                    hits,
                )
                power.append(light.data.energy)
            self.assertEqual(power[0], 0)
            self.assertTrue(0 < power[1] < power[2])

        def test_stand_phase_and_dew_contact(self):
            stems = self.setup_scene("Close up of barley in a gust to the right at 2s")
            far = self.scene.objects["Distant culm"]
            self.assertNotEqual(stems[0].data.shape_keys, far.data.shape_keys)
            self.scene.frame_set(42)

            def weights(ob):
                return [k.value for k in ob.data.shape_keys.key_blocks]

            self.assertNotEqual(weights(stems[0]), weights(far))
            self.setup_scene("Macro of one dew bead forming on a leaf by frame 60")
            bead = self.scene.objects["Dewdrop"]
            self.assertEqual(self.scene.camera.data.dof.focus_object.parent, bead)
            point = bead.location.copy()
            for frame in (1, 36, 60, 96):
                self.scene.frame_set(frame)
                self.assertEqual(bead.location, point)
                self.assertAlmostEqual(
                    bead.scale.z, nature.dew_scale(self.plan, frame), delta=0.002
                )

        def test_swatch_of_surf(self):
            studio = self.small_studio("Foam on a sandy beach")
            mat = studio.mat("Water", (0.01, 0.11, 0.14), glass=0.13)
            studio.shoreline(mat, 16, 19)
            sand = self.scene.objects["Foreshore"].data.materials[0]
            base = sand.node_tree.nodes["Principled BSDF"].inputs["Base Color"]
            band = base.links[0].from_node.inputs[1].links[0].from_node
            sediment = band.inputs[1].links[0].from_node
            self.assertEqual(sediment.blend_type, "MULTIPLY")
            grains = sediment.inputs[2].links[0].from_node.inputs[0].links[0].from_node
            self.assertEqual(grains.type, "TEX_NOISE")
            self.assertEqual(grains.inputs[0].links[0].from_socket.name, "Object")
            self.assertTrue(10 < grains.inputs["Scale"].default_value < 40)
            studio.haze()
            water = self.scene.objects["Water surface"]
            for f in (1, 16, 25, 46, 57, 96):
                self.scene.frame_set(f)
                ob = water.evaluated_get(bpy.context.evaluated_depsgraph_get())
                self.assertIsNotNone(ob.data.attributes.get("Shore distance"))
                for i in range(0, len(ob.data.vertices), 20):
                    x, y, z = ob.data.vertices[i].co
                    self.assertAlmostEqual(z, nature.beach_bed(x, y), delta=0.002)

        def test_meadow_is_independent_of_grain_color(self):
            studio = self.small_studio("A golden barley stalk sways against a green meadow.")
            self.assertTrue(studio.p["meadow_background"])
            self.assertFalse(studio.p["straw_background"])
            studio.stand()
            self.assertIn("Pasture floor", self.scene.objects)
            self.assertNotIn("Coppice", self.scene.objects)
            grass = bpy.data.materials["Pasture 1"].diffuse_color
            self.assertGreater(grass[1], 2 * grass[0])
            self.assertTrue(
                nature.plan("A green barley stalk against a dry meadow.")["straw_background"]
            )

        def test_grain_recovery(self):
            studio = self.small_studio("Wide field of barley in a gust from the right at frame 76")
            batch = nature.WindPatch(studio, "Grain", 0)
            stem = studio.mat("Straw", (0.5, 0.3, 0.1))
            ear = studio.mat("Spikelets", (0.8, 0.6, 0.2))
            studio.field_grain(batch, (0, 0, 0), 1, stem, ear, True)
            ob = batch.plant(studio.root)
            for f in (1, 76, 96):
                self.scene.frame_set(f)
                mesh = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
                self.assertLess((mesh.vertices[0].co - ob.data.vertices[0].co).length, 1e-6)
                dx = mesh.vertices[-1].co.x - ob.data.vertices[-1].co.x
                if f == 76:
                    self.assertLess(dx, -0.12)
                else:
                    self.assertAlmostEqual(dx, 0, places=5)

        def test_meadow_patch(self):
            studio = self.small_studio("A gust bends a meadow of wildflowers left at 2s")
            batch = nature.WindPatch(studio, "Meadow", 0)
            green = studio.mat("Leaf", (0.21, 0.42, 0.04))
            studio.tussock(batch, (0, 0, 0), 0.8, [green], 0, True)
            studio.field_flower(batch, (0, 0, 0), 1, 0.1, green, green, green, True)
            ob = batch.plant(studio.root)
            top = max(range(len(batch.v)), key=lambda j: batch.v[j][2])
            for f in (1, 48, 96):
                self.scene.frame_set(f)
                mesh = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
                self.assertLess((mesh.vertices[0].co - ob.data.vertices[0].co).length, 1e-6)
                dx = mesh.vertices[top].co.x - batch.v[top][0]
                if f == 48:
                    self.assertLess(dx, -0.13)
                else:
                    self.assertLess(abs(dx), 0.01)

        def test_upright_lamina(self):
            blade = self.setup_scene(
                "One blade of grass bends right in a gust at 2s. Camera locked."
            )[0]
            self.assertTrue(self.plan["blade_only"])
            self.assertIsNotNone(blade.data.attributes.get("Growth"))
            positions = []
            for f in (1, 48, 96):
                self.scene.frame_set(f)
                geo = blade.evaluated_get(bpy.context.evaluated_depsgraph_get())
                vertex = geo.data.vertices[0]
                self.assertLess((vertex.co - blade.data.vertices[0].co).length, 1e-6)
                tip = self.project(geo.matrix_world @ geo.data.vertices[52 * 25 + 12].co)
                self.assertTrue(0 < tip.x < 1 and 0 < tip.y < 1)
                positions.append(tip.x)
            self.assertGreater(positions[1], positions[0] + 0.07)
            self.assertAlmostEqual(positions[0], positions[-1], delta=0.015)

        def test_petal_flexion(self):
            ring = self.setup_scene("A single wet poppy in a breeze, camera locked")[0]
            dew = self.scene.objects["Petal dew"]
            self.assertIs(self.scene.camera.data.dof.focus_object.parent, ring.parent)
            self.assertIsNone(self.scene.camera.animation_data)
            displacements = []
            for f in (1, 24, 48, 72, 96):
                self.scene.frame_set(f)
                weights = [k.value for k in ring.data.shape_keys.key_blocks]
                self.assertEqual(weights, [k.value for k in dew.data.shape_keys.key_blocks])
                graph = bpy.context.evaluated_depsgraph_get()
                evaluated = ring.evaluated_get(graph).data
                self.assertLess((evaluated.vertices[0].co - ring.data.vertices[0].co).length, 1e-6)
                displacements.append(evaluated.vertices[20 * 27 + 13].co.z)
                bead = dew.evaluated_get(graph).data
                # The cap is translated with the petal, not stretched by flexion.
                self.assertAlmostEqual(
                    (bead.vertices[0].co - bead.vertices[15].co).length,
                    (dew.data.vertices[0].co - dew.data.vertices[15].co).length,
                )
            self.assertGreater(max(displacements) - min(displacements), 0.01)

        def test_wet_bloom(self):
            ring = self.setup_scene("Locked macro of a dewy tulip opening at 2s")[0]
            dew = self.scene.objects["Petal dew"]
            self.assertIsNone(self.scene.camera.animation_data)
            for f in (1, 24, 48):
                self.scene.frame_set(f)
                petal_weights = [k.value for k in ring.data.shape_keys.key_blocks]
                self.assertEqual(petal_weights, [k.value for k in dew.data.shape_keys.key_blocks])
                self.assertLessEqual(sum(petal_weights[1:3]), 1.00001)
            self.assertAlmostEqual(sum(petal_weights[1:]), 0, places=5)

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


if __name__ == "__main__" and "bpy" in sys.modules:
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Nature checks failed")
elif __name__ == "__main__":
    unittest.main()
