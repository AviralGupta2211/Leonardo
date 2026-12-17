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

    def test_surface_finish_and_trim_are_local(self):
        s = plan(
            "A glossy purple kettle with a satin green handle on a matte light-grey counter against a peach backdrop. Soft key light from the right."
        )
        self.assertEqual(s["colors"]["surface"], "light gray")
        self.assertEqual(s["colors"]["back"], "peach")
        self.assertEqual(s["colors"]["handle"], "green")
        self.assertIn("matte", s["finishes"]["surface"])
        self.assertTrue(s["flags"]["gloss"])
        self.assertFalse(s["flags"]["matte"] or s["flags"]["mirror"])
        self.assertEqual(s["lighting"]["side"], 1)
        self.assertTrue(s["lighting"]["soft"])

    def test_still_and_negative_instructions(self):
        s = plan(
            "Hold the viewpoint fixed on a charcoal insulated bottle with brushed steel cap. No camera rotation. Shift only the lens to the left."
        )
        self.assertEqual(s["motion"], {"lock": True, "spin": 0, "push": 0, "orbit": 0})
        self.assertEqual(s["unhandled"], [])
        self.assertTrue(s["flags"]["sensor"])
        self.assertFalse(
            any(s["flags"][k] for k in ("sweep", "open", "close", "press", "float", "rack"))
        )
        self.assertIn("brushed", s["finishes"]["trim"])
        self.assertFalse(s["flags"]["metal"])
        self.assertEqual(s["colors"]["trim"], "steel")
        self.assertIn("human interaction", plan("A hand lifts the mug from the table")["unhandled"])

    def test_view_angles(self):
        for phrase, angle in [
            ("turns from front on to three-quarter view", 45),
            ("turns a quarter-turn", 90),
            ("rotates 90 degrees", 90),
            ("turns half a turn", 180),
            ("turns three quarters of a turn", 270),
        ]:
            with self.subTest(phrase=phrase):
                s = plan(
                    f"A red mug {phrase} while a narrow highlight sweeps from right to left. Locked camera."
                )
                self.assertEqual(s["motion"]["spin"], -angle)
                self.assertTrue(s["flags"]["sweep"])
                self.assertEqual(s["lighting"]["travel"], -1)
        s = plan(
            "The camera orbits 25 degrees while a blue vase rotates 115 degrees. Light from the left."
        )
        self.assertEqual((s["motion"]["orbit"], s["motion"]["spin"]), (25, -115))

    def test_fan_and_reveal(self):
        s = plan(
            "Start close on the grille of a sage desk fan. Dolly straight back to reveal the whole object. Keep blades stationary."
        )
        self.assertEqual(s["subject"], "fan")
        self.assertFalse(s["flags"]["rotor"])
        self.assertEqual(s["motion"]["push"], -1)
        self.assertEqual(s["shot"]["feature"], "grille")
        self.assertTrue(s["shot"]["full"])
        self.assertTrue(s["shot"]["tight"])
        s = plan("A mint fan with rotating blades on a white table. Fixed camera.")
        self.assertTrue(s["flags"]["rotor"])
        self.assertFalse(s["motion"]["spin"])

    def test_plain_text_and_quoted_color(self):
        s = plan('A silver soda can labeled "RED" on white')
        self.assertEqual(s["title"], "RED")
        self.assertEqual(s["colors"]["body"], "silver")
        self.assertFalse(s["flags"]["plain"])
        self.assertTrue(plan("A soda can against a navy backdrop")["flags"]["plain"])
        self.assertTrue(plan("A blank perfume bottle without a logo")["flags"]["plain"])

    def test_palette_and_light_are_independent(self):
        s = plan(
            "A powder-blue task lamp with a brass base. Use a warm cream seamless sweep. A short shadow falls to the right."
        )
        self.assertEqual(s["subject"], "lamp")
        self.assertEqual(s["colors"]["body"], "powder blue")
        self.assertEqual(s["colors"]["base"], "brass")
        self.assertEqual(s["colors"]["surface"], "warm cream")
        self.assertEqual(s["colors"]["back"], "warm cream")
        self.assertFalse(s["flags"]["sweep"])
        self.assertEqual(s["lighting"]["side"], -1)
        self.assertEqual(s["lighting"]["height"], "high")
        s = plan("An analog watch with a green dial, gold hands and tan leather strap. Front view.")
        self.assertEqual(s["colors"]["dial"], "green")
        self.assertEqual(s["colors"]["strap"], "tan")
        self.assertEqual(s["colors"]["hands"], "gold")
        self.assertEqual(s["unhandled"], [])

    def test_closed_vessel_and_set(self):
        s = plan(
            "A cylindrical matte mauve flask with a polished gold cap on a black background. Hold a stationary view. A soft vertical reflection on the cap."
        )
        self.assertEqual(s["colors"]["back"], "black")
        self.assertTrue(s["flags"]["matte"])
        self.assertFalse(s["flags"]["gloss"])
        self.assertFalse(s["flags"]["mirror"])
        self.assertFalse(s["flags"]["sweep"])
        self.assertIn("gloss", s["finishes"]["trim"])
        self.assertTrue(s["lighting"]["strip"])
        self.assertEqual(s["unhandled"], [])

    def test_staging_and_limits(self):
        s = plan("A round glass vase on a square plinth. Studio still.")
        self.assertFalse(s["flags"]["square"])
        self.assertTrue(s["flags"]["round"])
        self.assertTrue(s["motion"]["lock"])
        self.assertTrue(s["glass"])
        self.assertIn("additional products", plan("Two red kettles on a turntable")["unhandled"])
        self.assertIn("head oscillation", plan("An oscillating desk fan")["unhandled"])
        self.assertTrue(
            plan("A photo of an orange mug with the handle to the left")["shot"]["reverse"]
        )


if __name__ == "__main__":
    unittest.main()
