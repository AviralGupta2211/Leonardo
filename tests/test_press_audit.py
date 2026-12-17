"""Synthetic world-space measurements. No Blender, scene data or generator."""

import importlib.util
import json
import math
import unittest
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "experiments" / "press_audit.py"
spec = importlib.util.spec_from_file_location("press_audit", path)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class PressAuditTests(unittest.TestCase):
    def setUp(self):
        self.depths, self.rows = [], []
        for f in range(1, 97):
            t = min(1.0, max(0.0, (f - 12) / 16))
            d = t * t * (3 - 2 * t) if f <= 36 else 0.97 ** (f - 36)
            z = 3.2 - 1.6 * d
            gap = 2.4 * max(0.0, (12 - f) / 11, min(1.0, (f - 36) / 16))
            self.depths.append(d)
            self.rows.append(
                {
                    "frame": f,
                    "bottom": z + gap,
                    "surface": z,
                    "min_gap": gap,
                    "land_max_gap": gap,
                    "overlap": 0.0,
                    "land_contact_fraction": float(gap == 0),
                    "coverage": 1.0,
                    "support_error": 0.0,
                    "bounds_error": 0.0,
                    "flat_error": 0.0,
                    "shoulder": z + 0.6 * d,
                    "visible": True,
                    "editable": True,
                    "settings": True,
                }
            )

    def check(self):
        return audit.validate(self.depths, self.rows)

    def test_valid_and_serializable(self):
        result = self.check()
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["contact_frames"], list(range(12, 37)))
        self.assertEqual(result["moving_contact_frames"], list(range(13, 29)))
        self.assertEqual(result["union_fraction"], 0)
        json.dumps(result, allow_nan=False)

    def test_union_counts_each_frame_once(self):
        self.rows[12].update(land_max_gap=0.01, min_gap=-0.01, overlap=0.01)
        self.rows[13]["bottom"] += 0.01
        self.rows[14]["bottom"] -= 0.01
        self.rows[35]["overlap"] = 0.01
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertEqual(result["gap_frames"], [13, 14])
        self.assertEqual(result["intrusion_frames"], [13, 15])
        self.assertEqual(result["union_frames"], [13, 14, 15])
        self.assertEqual(result["union_fraction"], 3 / 16)
        self.assertTrue(any("frame 36 intrusion" in e for e in result["failures"]))

    def test_tolerance(self):
        self.rows[20].update(min_gap=-audit.EPS, overlap=audit.EPS, land_max_gap=audit.EPS)
        self.assertTrue(self.check()["passed"])
        self.rows[20]["overlap"] += 1e-7
        self.assertFalse(self.check()["passed"])

    def test_independent_checks(self):
        for key, value in {
            "visible": False,
            "editable": False,
            "settings": False,
            "coverage": 0.98,
            "shoulder": 1.6,
            "flat_error": 0.1,
            "bounds_error": 0.02,
            "support_error": 0.1,
            "land_contact_fraction": 0.9,
            "overlap": 0.03,
            "surface": 1.61,
        }.items():
            with self.subTest(field=key):
                old = self.rows[32][key]
                self.rows[32][key] = value
                self.assertFalse(self.check()["passed"])
                self.rows[32][key] = old

    def test_missing_first_step_even_if_expected(self):
        self.depths[12] = 0
        self.rows[12] = dict(self.rows[11], frame=13)
        self.assertIn("frame 13 descent stalled", self.check()["failures"])

    def test_profile_independent_of_supplied_depths(self):
        self.depths[12] = 0.02
        self.rows[12].update(surface=3.168, bottom=3.168)
        self.assertIn("frame 13 descent profile", self.check()["failures"])

    def test_world_scale_even_if_normalized_schedule_matches(self):
        for i in range(27, 36):
            self.depths[i] = 0.95
            self.rows[i].update(surface=1.68, bottom=1.68)
        self.assertIn("frame 28 full compression", self.check()["failures"])

    def test_timing_and_release(self):
        for f, target in [
            (11, "expected clearance"),
            (37, "lift stalled"),
            (52, "clearance"),
            (96, "residual recovery"),
        ]:
            with self.subTest(frame=f):
                old = self.rows[f - 1]
                self.rows[f - 1] = dict(self.rows[11 if f == 11 else f - 2], frame=f)
                self.assertIn(f"frame {f} {target}", self.check()["failures"])
                self.rows[f - 1] = old

    def test_malformed_input(self):
        for x in [True, -1.0, 1.1, math.nan, math.inf, None, "0"]:
            self.assertFalse(audit.validate([x] + self.depths[1:], self.rows)["passed"])
        for rows in (self.rows[:-1], self.rows[::-1], self.rows + [{}], [None] * 96):
            self.assertFalse(audit.validate(self.depths, rows)["passed"])
        self.rows[1]["surface"] = math.nan
        self.assertFalse(self.check()["passed"])


if __name__ == "__main__":
    unittest.main()
