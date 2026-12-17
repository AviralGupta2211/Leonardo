"""Offline regressions for the opt-in draft compiler. No renderer or model."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from leonardo.studio import intent, language
from leonardo.studio.draft import compile_brief

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"


class TestStudioDraft(unittest.TestCase):
    def test_disclosed_development_cases(self):
        briefs = json.loads((EVIDENCE / "10-direction/fresh.json").read_text())
        shots = {}
        for key, brief in briefs.items():
            with self.subTest(case=key):
                report = compile_brief(brief, seed=0)
                self.assertEqual(report["coverage"], "partial")
                self.assertTrue(report["unresolved"])
                self.assertTrue(report["method"])
                plan = report["plan"]
                self.assertEqual(plan["brief"], brief)
                self.assertEqual(plan["seed"], 0)
                self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
                self.assertIs(language.validate(plan), plan)
                self.assertNotIn("frames", plan)
                self.assertTrue(
                    any("24 fps" in r.get("render_timing", []) for r in report["requirements"])
                )
                shots[key] = plan

        mug = shots["p1"]
        self.assertEqual(
            mug["art"], {"palette": {"mug": "yellow"}, "surface": "stone", "sun": "left"}
        )
        self.assertEqual((mug["camera"], mug["speed"]), ("push", 0.6))
        self.assertEqual(mug["effects"], {"steam": True})
        pair = shots["p2"]
        self.assertEqual(pair["subjects"], ["bottle", "vase"])
        self.assertEqual(pair["effects"], {"cap": "black", "overlap": True})
        self.assertEqual(
            pair["art"], {"surface": "pale", "sky": "blue", "palette": {"vase": "peach"}}
        )
        self.assertEqual((pair["camera"], pair["light"]), ("orbit", "sunset"))
        stream = shots["n1"]
        self.assertEqual(stream["subjects"], ["river", "forest"])
        self.assertEqual(stream["effects"], {"waterfall": True})
        self.assertEqual((stream["camera"], stream["speed"], stream["direction"]), ("pan", 1.0, -1))
        lake = shots["n2"]
        self.assertEqual(lake["subjects"], ["mountain", "lake"])
        self.assertEqual(lake["art"], {"still_water": True, "sky": "pink"})
        self.assertEqual((lake["camera"], lake["light"]), ("pull", "sunset"))
        ball = shots["k1"]
        self.assertEqual((ball["camera"], ball["count"], ball["light"]), ("locked", 1, "sunset"))
        self.assertEqual(ball["effects"], {"settle": True})
        self.assertEqual(
            ball["art"],
            {
                "eye": "low",
                "surface": "pale_wood",
                "bare_ground": True,
                "palette": {"bounce": "cobalt"},
            },
        )
        row = shots["k2"]
        self.assertEqual((row["camera"], row["light"]), ("locked", "moonlight"))
        self.assertEqual(row["effects"], {"hook": True, "overhead": True, "terminal": "orange"})
        self.assertEqual(row["art"]["palette"], {"domino": "ivory"})
        self.assertEqual(row["art"]["surface"], "green_felt")

    def test_preserve_directed_controls_and_review_omissions(self):
        briefs = json.loads((EVIDENCE / "09-study/initial/sealed.json").read_text())
        for brief in briefs.values():
            self.assertEqual(compile_brief(brief)["plan"], intent.parse(brief))
        brief = "A red mug. Turn the handle to the left."
        result = compile_brief(brief)
        self.assertEqual(result["method"], "directed")
        self.assertIn("handle to the left", " ".join(result["unresolved"]))
        self.assertEqual(compile_brief("A red mug")["coverage"], "unverified")

    def test_mixed_clauses_do_not_silently_drop_details(self):
        brief = "  Pan left over a glassy pond. Add three swans; keep every feather sharp.\nOrbit right! "
        result = compile_brief(brief)
        self.assertEqual(result["plan"]["brief"], brief)
        self.assertEqual(result["plan"]["direction"], -1)
        self.assertTrue(result["plan"]["art"]["still_water"])
        self.assertEqual(len(result["requirements"]), 4)
        for phrase in ("glassy", "three swans", "every feather sharp", "Orbit right"):
            self.assertIn(phrase, " ".join(result["unresolved"]))

    def test_timing_counts_speed_and_moving_light(self):
        shot = compile_brief(
            "A 6.5-second clip at thirty frames per second. "
            "Pan slowly to the left past two teal spheres bouncing. Sunlight sweeps right."
        )["plan"]
        self.assertEqual((shot["count"], shot["speed"], shot["direction"]), (2, 0.6, -1))
        self.assertTrue(shot["moving_light"])
        self.assertEqual(shot["art"]["palette"], {"bounce": "teal"})
        shot = compile_brief("Orbit at 1.25x around two rolling marbles in closeup.")["plan"]
        self.assertEqual((shot["count"], shot["speed"]), (2, 1.25))
        self.assertNotIn("direction", shot)

    def test_new_combinations(self):
        pair = compile_brief(
            "At twilight, circle a silver flask overlapping a navy urn on walnut. "
            "Paint the cap crimson. A lavender backdrop."
        )["plan"]
        self.assertEqual(pair["effects"], {"cap": "red", "overlap": True})
        self.assertEqual(pair["art"]["palette"], {"bottle": "silver", "vase": "navy"})
        self.assertEqual(pair["art"]["sky"], "lavender")
        tiles = compile_brief(
            "Top-down shot of a hooked line of blue tiles toppling. The last tile is gold."
        )["plan"]
        self.assertEqual(tiles["effects"], {"hook": True, "terminal": "gold", "overhead": True})
        self.assertEqual(tiles["art"]["palette"], {"domino": "blue"})
        mug = compile_brief(
            "Steam rises above an old chipped green teacup. Soft light from the right."
        )["plan"]
        self.assertEqual(mug["effects"], {"steam": True})
        self.assertEqual(mug["art"]["sun"], "right")

    def test_context_and_negation(self):
        for brief, subjects in (
            ("Among the pine trees, show a steaming demitasse.", ["mug"]),
            ("In a forest put a red mug on the ground.", ["mug"]),
            ("A forest green kettle on a pine table.", ["teapot"]),
            ("A gold bob swings over a brass base.", ["pendulum"]),
            ("A still pond amid rolling hills.", ["lake", "mountain"]),
        ):
            with self.subTest(brief=brief):
                self.assertEqual(compile_brief(brief)["plan"]["subjects"], subjects)
        for brief in (
            "A mug without steam.",
            "A lake with steam.",
            "No waterfall. Show a river.",
            "A row of dominoes with overhead lighting.",
            "A bottle without a blue cap.",
        ):
            self.assertNotIn("effects", compile_brief(brief)["plan"])

    def test_unsupported_main_subjects_and_invalid_inputs(self):
        for brief in (
            None,
            "",
            "\0mug",
            "A train",
            "A cat by a lake",
            "A robot holding a cup",
            "Orbit a blue spaceship above the mountains",
            "In a forest, a tiger runs",
            "A bicycle rolling through the woods",
            "A camera roll",
            "No mug",
            "A sparrow bounces",
            "Film a car. A lake in the background.",
        ):
            with self.subTest(brief=brief), self.assertRaises(ValueError):
                compile_brief(brief)
        for seed in (True, -1, 1_000_001):
            with self.assertRaises(ValueError):
                compile_brief("A steaming cup", seed=seed)

    def test_secondary_requests_and_conflicts(self):
        result = compile_brief(
            "A new cinematic style. Pan right over a lake then pan left very fast. "
            "Show a butterfly."
        )
        self.assertNotIn("direction", result["plan"])
        self.assertEqual(result["plan"]["speed"], 1.0)
        self.assertIn("butterfly", " ".join(result["unresolved"]))
        self.assertIn("pan left", " ".join(result["unresolved"]))
        tiles = compile_brief("Dominoes. The final domino is black.")["plan"]
        self.assertEqual(tiles["effects"], {"terminal": "black"})
        self.assertNotIn("palette", tiles.get("art", {}))
        self.assertEqual(tiles["hue"], "default")

    def test_strict_fallback_and_independent_edits(self):
        with patch.object(intent, "parse", side_effect=ValueError):
            result = compile_brief("A vase")
        self.assertEqual(result["method"], "strict")
        original = compile_brief("A steaming blue mug")
        edited = original["plan"]
        edited["effects"]["steam"] = False
        edited["art"]["palette"]["mug"] = "rust"
        self.assertIs(language.validate(edited), edited)
        self.assertNotEqual(edited, compile_brief(edited["brief"])["plan"])
