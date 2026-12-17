"""Standalone component tests. Load only the evaluator, without package discovery."""

import importlib.util
import itertools
import json
import math
import unittest
from pathlib import Path

source = Path(__file__).resolve().parents[1] / "experiments" / "relaxation_check.py"
spec = importlib.util.spec_from_file_location("relaxation_check", source)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def reference(x):
    # Independent expression in decay rates, with fractional weights.
    return (
        0.08 * math.exp(-25 * x / 4)
        + 0.15 * math.exp(-25 * x / 9)
        + 0.24 * math.exp(-5 * x / 4)
        + 0.25 * math.exp(-5 * x / 8)
        + 0.18 * math.exp(-5 * x / 16)
        + 0.10 * math.exp(-5 * x / 32)
    )


def reference_path():
    return (
        [0.0] * 12
        + [i**2 * (24 - i) / 2048 for i in range(1, 17)]
        + [1.0] * 8
        + [reference((frame - 36) / 15) for frame in range(37, 97)]
    )


class RelaxationTests(unittest.TestCase):
    def setUp(self):
        self.xs = check.validation_x()
        self.ys = list(map(reference, self.xs))

    def test_frozen_grids_and_calibration(self):
        xs, ys = check.calibration()
        self.assertEqual(xs, [4 * (i / 32) ** 2 for i in range(33)])
        self.assertEqual(len(ys), 33)
        self.assertEqual(ys[0], 1.0)
        self.assertAlmostEqual(ys[-1], 0.12723760502437823, places=14)
        for x, y in zip(xs, ys):
            self.assertAlmostEqual(y, reference(x), places=14)
        self.assertTrue(all(a > b for a, b in itertools.pairwise(ys)))
        self.assertEqual(len(self.xs), 162)
        self.assertEqual(self.xs, sorted(set(self.xs)))
        self.assertEqual((self.xs[0], self.xs[-1]), (0, 4))
        self.assertEqual(set(xs) & set(self.xs), {0, 4})
        for i, (a, b) in enumerate(itertools.pairwise(xs)):
            for j in range(5):
                self.assertAlmostEqual(self.xs[1 + 5 * i + j], a + (j + 0.5) * (b - a) / 5)
        xs.clear()
        ys.clear()
        self.xs.clear()
        self.assertEqual(tuple(map(len, check.calibration())), (33, 33))
        self.assertEqual(len(check.validation_x()), 162)

    def test_reference_and_small_errors_pass(self):
        for fn, values in ((check.audit, self.ys), (check.audit_path, reference_path())):
            report = fn(iter(values))
            self.assertIs(report["passed"], True)
            self.assertLess(report["max_error"], 1e-14)
            json.dumps(report, allow_nan=False)
        report = check.audit([self.ys[0]] + [y - 0.005 for y in self.ys[1:]])
        self.assertTrue(report["passed"])
        self.assertAlmostEqual(report["rmse"], 0.005 * math.sqrt(161 / 162))

    def test_each_error_limit_alone_can_fail(self):
        peak = check.audit(
            [y - 0.016 * max(0, 1 - abs(x - 0.5) / 0.1) for x, y in zip(self.xs, self.ys)]
        )
        spread = check.audit([y - 0.008 * min(1, 10 * x, 4 - x) for x, y in zip(self.xs, self.ys)])
        for result in (peak, spread):
            self.assertTrue(
                result["strictly_descending"] and result["end_ok"] and result["start_ok"]
            )
            self.assertFalse(result["passed"])
        self.assertGreater(peak["max_error"], 0.015)
        self.assertLess(peak["rmse"], 0.006)
        self.assertLess(spread["max_error"], 0.015)
        self.assertGreater(spread["rmse"], 0.006)

    def test_endpoints_plateau_and_reversal(self):
        for index, value in (
            (0, 0.99999),
            (-1, self.ys[-1] - 0.007),
            (2, self.ys[1]),
            (2, self.ys[1] + 0.0001),
        ):
            values = self.ys.copy()
            values[index] = value
            result = check.audit(values)
            self.assertLess(result["rmse"], 0.006)
            self.assertLess(result["max_error"], 0.015)
            self.assertFalse(result["passed"])

    def test_frame_boundaries_and_release_scoring(self):
        path = reference_path()
        self.assertEqual(path[19], 0.5)
        self.assertAlmostEqual(path[36], 0.9132423652206744)
        for frame in (1, 12, 13, 20, 28, 29, 36):
            altered = path.copy()
            altered[frame - 1] += 0.0001 if frame < 28 else -0.0001
            self.assertFalse(check.audit_path(altered)["passed"])
        for index, value in ((36, 1.0), (-1, path[-1] - 0.007), (-2, path[-1])):
            altered = path.copy()
            altered[index] = value
            self.assertFalse(check.audit_path(altered)["passed"])
        altered = path.copy()
        altered[37] -= 0.016
        report = check.audit_path(altered)
        self.assertFalse(report["passed"])
        self.assertTrue(report["strictly_descending"])
        self.assertAlmostEqual(report["rmse"], 0.016 / math.sqrt(60))
        self.assertAlmostEqual(report["max_error"], 0.016)

    def test_invalid_inputs_fail_with_finite_json(self):
        for fn, values in ((check.audit, self.ys), (check.audit_path, reference_path())):
            bad = [None, [], values[:-1], values + [0], dict.fromkeys(values)]
            for value in (math.nan, math.inf, -math.inf, True, "1", -1e-9, 1 + 1e-9, 10**500):
                bad.append([value, *values[1:]])
            for invalid in bad:
                report = fn(invalid)
                self.assertIs(report["passed"], False)
                self.assertIn("error", report)
                json.dumps(report, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
