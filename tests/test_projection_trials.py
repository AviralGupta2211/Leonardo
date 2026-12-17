import json
from math import dist, hypot, inf, nan, sqrt
from unittest import TestCase

from leonardo.projection_trials import _drift_mm, evaluate


def _dilate(center, lamp, stroke):
    scale = 1 + stroke / dist(center, lamp)
    return tuple(p + scale * (c - p) for c, p in zip(center, lamp)), scale


class ProjectionTrials(TestCase):
    def test_seeded_trials_and_displaced_lamp(self):
        calls = []

        def predict(center, lamp, stroke):
            calls.append((center, lamp, stroke))
            return _dilate(center, lamp, stroke)

        report = evaluate(predict)
        self.assertIs(report["passed"], True)
        self.assertEqual(report, evaluate(_dilate, seed=8041, cases=64))
        self.assertEqual(len(calls), report["cases"])
        self.assertEqual(report["positive_cases"], 32)
        self.assertEqual(report["negative_cases"], 32)
        self.assertEqual(sum(s < 0 for _, _, s in calls), 32)
        for center, lamp, stroke in calls:
            distance = dist(center, lamp)
            self.assertTrue(2 <= distance <= 9)
            self.assertTrue(0 < abs(stroke) <= 0.18 * distance)
        self.assertEqual(report["vertex_pairs"], 512)
        self.assertEqual(report["off_axis_pairs"], 512)
        self.assertLess(report["max_drift_mm"], 1e-8)
        self.assertGreater(report["off_axis_max_mm"], 1)
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)

    def test_rigid_motion_only_preserves_center_projection(self):
        report = evaluate(lambda c, lamp, s: (_dilate(c, lamp, s)[0], 1))
        self.assertFalse(report["passed"])
        self.assertLess(report["max_travel_error_mm"], 1e-8)
        self.assertLess(report["max_transverse_mm"], 1e-8)
        self.assertGreater(report["max_drift_mm"], 1)

    def test_stationary_object_has_zero_drift_under_either_lamp(self):
        report = evaluate(lambda center, lamp, stroke: (center, 1), cases=2)
        self.assertFalse(report["passed"])
        self.assertGreater(report["max_travel_error_mm"], report["tolerance_mm"])
        self.assertEqual(report["max_drift_mm"], 0)
        self.assertEqual(report["off_axis_max_mm"], 0)

    def test_reversed_stroke_preserves_projection_but_fails_travel(self):
        strokes = []

        def reverse(center, lamp, stroke):
            strokes.append(abs(stroke))
            return _dilate(center, lamp, -stroke)

        report = evaluate(reverse, seed=19, cases=7)
        self.assertFalse(report["passed"])
        self.assertLess(report["max_drift_mm"], 1e-8)
        self.assertAlmostEqual(report["max_travel_error_mm"], 2000 * max(strokes))

    def test_transverse_motion_is_measured_separately(self):
        def sideways(center, lamp, stroke):
            (x, y, z), scale = _dilate(center, lamp, stroke)
            dx, dy = center[0] - lamp[0], center[1] - lamp[1]
            factor = 0.003 / hypot(dx, dy)
            return (x - dy * factor, y + dx * factor, z), scale

        report = evaluate(sideways, cases=5)
        self.assertFalse(report["passed"])
        self.assertAlmostEqual(report["max_transverse_mm"], 3)
        self.assertLess(report["max_travel_error_mm"], 1e-8)

    def test_tilted_plane_distance_and_invalid_intersections(self):
        def drift(vertex):
            return _drift_mm((0, 0, 0), (0, 0, 4), (1, 0, 1), [((0, 0, 2), vertex)])

        # Hits on x + z = 4 are (0, 0, 4) and (2, 0, 2).
        self.assertAlmostEqual(drift((1, 0, 1)), 1000 * sqrt(8))
        for vertex in [(0, 0, 0), (-1, 0, 1), (0, 0, -1), (0, 0, 4), (0, 0, 5)]:
            self.assertIsNone(drift(vertex))

    def test_one_invalid_prediction_fails_the_run(self):
        for bad in [None, ((1, 2), 1), ((nan, 0, 0), 1), ((1e308, 0, 0), 1)]:
            with self.subTest(bad=bad):
                report = evaluate(
                    lambda c, lamp, s, bad=bad: bad if s < 0 else _dilate(c, lamp, s), cases=3
                )
                self.assertIs(report["passed"], False)
                self.assertEqual(report["invalid_cases"], 1)
                self.assertEqual(report["vertex_pairs"], 16)
                json.dumps(report, allow_nan=False)

    def test_bad_scales_and_unprojectable_shapes(self):
        for scale in (0, -1, True, "1", nan, inf, 1e308):
            with self.subTest(scale=scale):
                report = evaluate(lambda c, lamp, s, scale=scale: (c, scale), cases=2)
                self.assertFalse(report["passed"])
                self.assertEqual(report["invalid_cases"], 2)
                self.assertIsNone(report["max_drift_mm"])
                json.dumps(report, allow_nan=False)
        self.assertEqual(evaluate(lambda c, lamp, s: (lamp, 1), cases=1)["invalid_cases"], 1)

    def test_invalid_trial_parameters(self):
        for cases in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                evaluate(_dilate, cases=cases)
        with self.assertRaises(ValueError):
            evaluate(_dilate, seed=nan)
