"""Regression fixtures for the plain Python product planner."""

import json
import runpy
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "experiments" / "take_product.py"
plan = runpy.run_path(str(MODULE))["plan"]


class ProductTest(unittest.TestCase):
    def test_routing(self):
        for text, subject in [
            ("A frosted perfume bottle with a silver atomizer", "perfume"),
            ("A sage electric kettle with a gooseneck spout", "kettle"),
            ("The cap of a skincare serum dropper bottle lifts off", "serum"),
            ("Wireless earbuds in an ivory charging case", "earbuds"),
            ("Turntable ad for a matte teal insulated water bottle", "flask"),
            ("Brushed steel retro film camera on oak. Camera orbits.", "camera"),
            ("A pair of black over-ear headphones", "headphones"),
            ("A sleek wireless gaming mouse with a glowing wheel", "mouse"),
            ("A navy tube of hand cream", "tube"),
            ("A blue aluminum soda can covered in droplets", "can"),
            ("A white electric toothbrush on a plinth", "toothbrush"),
            ("A rose gold smartwatch on a stone table", "watch"),
            ("A leather strap wristwatch", "watch"),
            ("A ceramic coffee mug", "mug"),
            ("Smartphone showing its rear camera bump", "phone"),
            ("A portable Bluetooth speaker", "speaker"),
        ]:
            with self.subTest(text=text):
                spec = plan(text)
                self.assertEqual(spec["subject"], subject)
                self.assertEqual(json.loads(json.dumps(spec)), plan(text))
                self.assertTrue(75 <= spec["score"] <= 100)

    def test_declines(self):
        for text in [
            "",
            "  ",
            "A dog chases a ball",
            "I can see the moon",
            "The camera arcs around a polished sculpture",
            "A mouse eats cheese",
            "Watch the sun rise over the ocean",
            "A camera follows a running horse",
            "A bottle rocket flying across the sky",
            "A tiny robot opens a box",
            "A woman holds a perfume bottle",
            "A fox darts through a forest",
            "Camera pans across misty mountains",
            "A castle in the snow",
        ]:
            with self.subTest(text=text):
                self.assertIsNone(plan(text))
        self.assertEqual(plan("bottle")["score"], 50)

    def test_roles(self):
        s = plan("A matte teal bottle with a gold cap on a white pedestal against a navy backdrop")
        self.assertEqual(
            s["colors"], {"body": "teal", "trim": "gold", "surface": "white", "back": "navy"}
        )
        self.assertTrue(s["flags"]["matte"])
        self.assertTrue(s["flags"]["plinth"])
        self.assertFalse(s["flags"]["round"])

    def test_motion(self):
        s = plan("A red soda can spins 180 degrees clockwise from frames 12 to 76. Locked camera")
        self.assertEqual(s["window"], [12, 76])
        self.assertEqual(s["motion"]["spin"], -180)
        self.assertFalse(s["motion"]["orbit"])
        s = plan("Camera orbits 60° counterclockwise around a metal flask from 1s to 3s")
        self.assertEqual(s["motion"]["orbit"], -60)
        self.assertEqual(s["window"], [24, 72])
        s = plan("The perfume cap lifts off. Camera pushes in. Rack focus to the label")
        self.assertTrue(s["flags"]["rack"])
        self.assertTrue(s["flags"]["open"])
        self.assertEqual(s["motion"]["push"], 1)

    def test_independent_timing(self):
        s = plan(
            "A perfume bottle. Cap lifts from frames 12 to 44. Camera pushes in from frames 50 to 88."
        )
        self.assertEqual(s["windows"], {"joint": [12, 44], "camera": [50, 88]})
        self.assertIsNone(plan("Camera follows a car passing a bottle shop"))
        self.assertTrue(
            plan("A glass perfume bottle with a black cap that lifts vertically")["flags"]["open"]
        )

    def test_known_limits(self):
        s = plan('A can of soda labeled "TIDE" with a splash of water and ice cubes')
        self.assertIn("fluid or particle effects", s["unhandled"])
        self.assertIn("surrounding props", s["unhandled"])
        self.assertEqual(s["title"], "TIDE")
        self.assertTrue(plan("An unbranded bottle with no text")["flags"]["plain"])


if __name__ == "__main__":
    unittest.main()
