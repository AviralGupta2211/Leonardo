"""Development fixtures only. No model, Blender or Leonardo code is loaded."""

import importlib.util
import io
import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageChops

SCRIPT = Path(__file__).resolve().parents[1] / "experiments" / "motion_cases.py"
spec = importlib.util.spec_from_file_location("motion_cases", SCRIPT)
motion = importlib.util.module_from_spec(spec)
spec.loader.exec_module(motion)

DEV_SEED = 123


def pixels(row):
    return tuple(round(v * n) for v, n in zip(row["bbox"], (384, 216, 384, 216), strict=True))


def delta(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


class MotionCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.out = cls.root / "original"
        motion.generate(cls.out, DEV_SEED)
        cls.inputs = cls.out / "inputs"
        cls.cases = json.loads((cls.out / "truth.json").read_bytes())["cases"]
        cls.clean = next(k for k, v in cls.cases.items() if not v["frames"])
        cls.double = next(k for k, v in cls.cases.items() if len(v["frames"]) == 2)

    def perfect(self):
        return {
            k: {
                "frames": list(v["frames"]),
                "repair": {str(f): list(v["intended"][f - 1]) for f in v["frames"]},
            }
            for k, v in self.cases.items()
        }

    def test_private_key_public_schema_and_reproducible_cli(self):
        self.assertEqual({p.name for p in self.out.iterdir()}, {"truth.json", "inputs"})
        self.assertEqual(len(self.cases), 12)
        self.assertEqual({p.name for p in self.inputs.iterdir()}, set(self.cases))
        expected = {"track.json"} | {f"frame_{f:04d}.png" for f in range(1, 8)}
        for name, case in self.cases.items():
            self.assertRegex(name, r"^[0-9a-f]{32}$")
            folder = self.inputs / name
            self.assertEqual({p.name for p in folder.iterdir()}, expected)
            rows = json.loads((folder / "track.json").read_bytes())
            self.assertEqual([r["frame"] for r in rows], list(range(1, 8)))
            self.assertEqual([r["camera"] for r in rows], case["observed"])
            for r in rows:
                self.assertEqual(set(r), {"frame", "bbox", "camera"})
                left, top, right, bottom = r["bbox"]
                self.assertTrue(0 <= left < right <= 1 and 0 <= top < bottom <= 1)
                with Image.open(folder / f"frame_{r['frame']:04d}.png") as im:
                    im.load()
                    self.assertEqual((im.format, im.mode, im.size), ("PNG", "RGB", (384, 216)))
                    self.assertEqual(im.info, {})
        again = self.root / "copy"
        motion.main(["generate", str(again), "--seed", str(DEV_SEED)])
        for p in self.out.rglob("*"):
            if p.is_file():
                self.assertEqual(p.read_bytes(), (again / p.relative_to(self.out)).read_bytes())
        with self.assertRaises(FileExistsError):
            motion.generate(self.out, DEV_SEED + 1)

    def test_composition_linear_truth_and_unchanged_neighbors(self):
        counts = Counter()
        for case in self.cases.values():
            goal = case["intended"]
            self.assertEqual(len(goal), 7)
            self.assertEqual(len({delta(a, b) for a, b in pairwise(goal)}), 1)
            diffs = [delta(a, b) for a, b in zip(case["observed"], goal, strict=True)]
            bad = [i for i, d in enumerate(diffs, 1) if d != (0, 0)]
            self.assertEqual(bad, case["frames"])
            if not bad:
                counts["clean"] += 1
                continue
            self.assertTrue(2 <= min(bad) <= max(bad) <= 6)
            self.assertEqual(bad, list(range(min(bad), max(bad) + 1)))
            self.assertEqual(len(set(diffs)), 2)
            dx, dy = diffs[bad[0] - 1]
            self.assertNotEqual(dx == 0, dy == 0)
            self.assertTrue(0.12 <= abs(dx / 384 + dy / 216) <= 0.20)
            counts["x" if dx else "y", len(bad)] += 1
            counts["direction", dx > 0, dy > 0] += 1
            if len(bad) == 1 and abs(dx) == 48 and goal[0] == goal[-1]:
                counts["legacy", dx] += 1
        self.assertEqual(counts["clean"], 4)
        self.assertEqual([counts[a, n] for a in "xy" for n in (1, 2)], [4, 2, 1, 1])
        self.assertEqual([counts["legacy", x] for x in (-48, 48)], [1, 1])
        self.assertEqual(counts["direction", False, True], 1)

    def test_projected_bounds_and_pixels(self):
        moving = pans = 0
        for name, case in self.cases.items():
            folder = self.inputs / name
            rows = json.loads((folder / "track.json").read_bytes())
            images = []
            for f in range(1, 8):
                with Image.open(folder / f"frame_{f:04d}.png") as image:
                    images.append(image.copy())
            boxes = [pixels(r) for r in rows]
            if rows[0]["camera"] == rows[-1]["camera"] and boxes[0] != boxes[-1]:
                moving += 1
                self.assertFalse(case["frames"])
                self.assertTrue(all(r["camera"] == rows[0]["camera"] for r in rows))
                # Disjoint endpoint silhouettes let us reconstruct the clean background.
                self.assertTrue(boxes[0][2] <= boxes[-1][0] or boxes[-1][2] <= boxes[0][0])
                plate = images[0].copy()
                plate.paste(images[-1].crop(boxes[0]), boxes[0])
                for image, box in zip(images, boxes):
                    self.assertEqual(ImageChops.difference(image, plate).getbbox(), box)
                continue
            if not case["frames"] and rows[0]["camera"][0] != rows[-1]["camera"][0]:
                pans += 1
            for image, row, box in zip(images, rows, boxes):
                x, y = delta(row["camera"], rows[0]["camera"])
                self.assertEqual(delta(box, boxes[0]), (x, y, x, y))
                overlap = max(x, 0), max(y, 0), min(384, 384 + x), min(216, 216 + y)
                src = images[0].crop(delta(overlap, (x, y, x, y)))
                self.assertIsNone(ImageChops.difference(src, image.crop(overlap)).getbbox())
        self.assertEqual(moving, 1)
        self.assertGreaterEqual(pans, 1)

    def test_no_edits_and_perfect_score_are_independent_of_public_files(self):
        private = self.root / "key-only"
        private.mkdir()
        (private / "truth.json").write_bytes((self.out / "truth.json").read_bytes())
        empty = motion.score(private, {})["aggregate"]
        self.assertEqual(empty["missed_frames"], 11)
        self.assertEqual(empty["exact_localizations"], 4)
        self.assertEqual(empty["successful_repairs"], 0)
        self.assertEqual(empty["mean_affected_error_px"], empty["initial_mean_affected_error_px"])
        report = motion.score(private, self.perfect())
        self.assertEqual(report, json.loads(json.dumps(report, allow_nan=False)))
        scores = report["aggregate"]
        self.assertEqual(scores["successful_repairs"], 8)
        self.assertEqual(scores["exact_localizations"], 12)
        self.assertEqual(scores["mean_error_px"], 0)
        self.assertIsNone(report["cases"][self.clean]["repair_success"])

    def test_flags_do_not_change_repairs_or_vice_versa(self):
        data = self.perfect()
        data[self.clean]["frames"] = [7, 2]
        data[self.double]["frames"] = [1]
        report = motion.score(self.out, data)
        self.assertEqual(
            report["cases"][self.double]["missed_frames"], self.cases[self.double]["frames"]
        )
        scores = report["aggregate"]
        self.assertEqual(scores["exact_bad_localizations"], 7)
        self.assertEqual(scores["successful_repairs"], 8)
        self.assertEqual(scores["false_positive_frames"], 3)
        self.assertEqual(scores["clean_false_positive_cases"], 1)
        self.assertEqual(scores["clean_false_positive_frames"], 2)
        self.assertEqual(scores["collateral_edits"], 0)

    def test_absolute_replacements_partial_and_euclidean_boundary(self):
        data = self.perfect()
        row = data[self.double]
        a, b = map(str, row["frames"])
        row["frames"].reverse()
        x, y = row["repair"].pop(b)
        result = motion.score(self.out, data)["cases"][self.double]
        self.assertTrue(result["exact_localization"])
        self.assertFalse(result["repair_success"])
        self.assertGreater(result["error_px"][b], 25)
        self.assertEqual(result["error_px"][a], 0)
        for dx, dy, success in [(0, -1, True), (0.8, 0.8, False), (1.00001, 0, False)]:
            row["repair"][b] = [x + dx, y + dy]
            case = motion.score(self.out, data)["cases"][self.double]
            self.assertIs(case["repair_success"], success)

    def test_even_subpixel_collateral_fails_and_identity_is_harmless(self):
        data = self.perfect()
        for name in [self.double, self.clean]:
            x, y = self.cases[name]["observed"][0]
            data[name]["repair"]["1"] = [x + 0.01, y]
            data[name]["repair"]["7"] = self.cases[name]["observed"][-1]
        report = motion.score(self.out, data)
        self.assertEqual(report["cases"][self.double]["collateral_edits"], [1])
        scores = report["aggregate"]
        self.assertEqual(scores["exact_localizations"], 12)
        self.assertEqual(scores["clean_cases_edited"], 1)
        self.assertEqual(scores["collateral_edits"], 2)
        self.assertEqual(scores["successful_repairs"], 7)
        self.assertEqual(scores["mean_affected_error_px"], 0)
        self.assertGreater(scores["mean_error_px"], 0)

    def test_reject_malformed_predictions(self):
        for flags in [[0], [8], [2, 2], [True], [1.0], ["2"], None]:
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                motion.score(self.out, {self.clean: {"frames": flags, "repair": {}}})
        for edits in [
            {2: [1, 1]},
            {"02": [1, 1]},
            {"8": [1, 1]},
            {"3": [1]},
            {"3": [True, 0]},
            {"3": ["3", 2]},
            {"3": [float("nan"), 0]},
            {"1": [0, float("inf")]},
            {"1": [10**500, 0]},
            [],
        ]:
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                motion.score(self.out, {self.clean: {"frames": [], "repair": edits}})
        for data in [None, [], {"unknown": {}}, {self.clean: {"frames": []}}]:
            with self.assertRaises(ValueError):
                motion.score(self.out, data)

    def test_scoring_cli_only_reads_json_and_rejects_duplicate_keys(self):
        path = self.root / "predictions.json"
        path.write_text(json.dumps(self.perfect()))
        args = ["score", str(self.out), str(path)]
        with redirect_stdout(io.StringIO()) as output:
            motion.main(args)
        self.assertEqual(json.loads(output.getvalue()), motion.score(self.out, self.perfect()))
        path.write_text('{"x": {}, "x": {}}')
        with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            motion.main(args)
        self.assertIn("duplicate JSON key", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
