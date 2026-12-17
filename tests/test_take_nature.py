"""Regression tests for the plain Python nature planner."""

import importlib.util
import json
import unittest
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


if __name__ == "__main__":
    unittest.main()
