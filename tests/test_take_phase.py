"""Geometry, photometry and native replay for the one-axis phase table."""

import json
import math
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from experiments import capsule

HAS_NUMPY = find_spec("numpy") is not None
if HAS_NUMPY:
    import numpy as np

    from experiments import take_phase as phase


@unittest.skipUnless(HAS_NUMPY, "phase discovery requires NumPy")
class PhaseTests(unittest.TestCase):
    def test_dense_addresses(self):
        self.assertEqual(phase.address(-0.125), (-1, 128))
        self.assertEqual(phase.address(-0.25), (-1, 0))
        self.assertEqual(phase.address(-1 / 2048), (0, 0))
        self.assertEqual(phase.address(0.25 - 1 / 4096), (1, 0))
        for invalid in (45.01, -45.01, float("nan")):
            with self.assertRaises(ValueError):
                phase.address(invalid)
        for offset in np.linspace(-45, 45, 1025):
            base, row = phase.address(offset)
            self.assertTrue(0 <= row < 256)
            self.assertLessEqual(abs((base + row / 256) / 4 - offset), 1 / 2048)
            for extent in (768, 488):
                for p in (0, extent - 129):
                    for tap in range(-2, 4):
                        dense = 4 * (p + 64) + base + tap
                        pixel, capture = divmod(dense, 4)
                        self.assertTrue(0 <= pixel < extent)
                        self.assertEqual(pixel + capture / 4, dense / 4)

    def test_controls_join_with_matching_slopes(self):
        controls = phase._controls([0.01, 0.002, -0.115, -0.04, -0.01])
        np.testing.assert_allclose(controls.sum(1), 1, atol=1e-14, rtol=0)
        np.testing.assert_allclose(controls @ phase._TAPS, np.arange(6) / 5, atol=1e-14, rtol=0)
        start, end = np.diff(controls, axis=0)[[0, -1]]
        np.testing.assert_array_equal(np.r_[0, start], np.r_[end, 0])

    def test_strict_validation(self):
        table = np.maximum(0, 1 - abs(phase._TAPS - phase._PHASE[:, None]))
        phase._validate(table)
        for delta, reason in (([2e-14, 0], "DC"), ([-0.001, 0.001], "moment")):
            damaged = table.copy()
            damaged[63, 2:4] += delta
            with self.assertRaisesRegex(ArithmeticError, reason):
                phase._validate(damaged)
        table[0, 0] = np.nan
        with self.assertRaises(ArithmeticError):
            phase._validate(table)

    def test_exact_linear_both_sides(self):
        t = np.array([[-0.001, 0.0, 0.25, 0.999]])
        src = np.broadcast_to(np.array([0, 0.1, 0.5, 0.7, 0, 0]), (1, 4, 1, 6))
        prediction = phase._predict(None, (src, None, t))
        np.testing.assert_allclose(prediction.ravel(), [0.4996, 0.5, 0.55, 0.6998])

    def test_overlapping_captures_and_ssim(self):
        src, y, t = phase._profiles(408, 1)
        self.assertEqual(src.shape, (256, 12, 11, 6))
        self.assertTrue(((0 <= y) & (y <= 1)).all())
        self.assertLessEqual(abs(t - phase._PHASE[:, None]).max(), 1 / 512)
        np.testing.assert_array_equal(src[:, :, 1:, :2], src[:, :, :-1, 4:])
        np.testing.assert_allclose(phase._ssim(y, y), 1, atol=1e-14, rtol=0)
        flat = np.full(11, 0.5)
        expected = (0.25 + 0.0001) / (0.3125 + 0.0001)
        self.assertAlmostEqual(phase._ssim(flat, flat / 2), expected)

    def test_no_fallback_or_check_data_on_worker_failure(self):
        with (
            patch.object(phase, "_profiles", return_value=None) as profiles,
            patch.object(capsule.Capsule, "__enter__", side_effect=RuntimeError("unavailable")),
            self.assertRaisesRegex(RuntimeError, "unavailable"),
        ):
            phase.learn()
        profiles.assert_called_once_with(phase._DEV, 2)


@unittest.skipUnless(HAS_NUMPY, "phase discovery requires NumPy")
@unittest.skipUnless(
    sys.platform == "darwin"
    and Path(capsule._SANDBOX).is_file()
    and Path(capsule._CLANG).is_file()
    and Path(capsule.__file__).with_suffix(".c").is_file(),
    "native replay requires macOS, clang, sandbox-exec and the Capsule C source",
)
class NativePhaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(json.dumps(phase.learn(), allow_nan=False))
        cls.table = np.array(cls.report["weights"])

    def test_receipt_and_replay(self):
        proof = self.report["proof"]
        self.assertEqual(proof["sandbox"], "sandbox-exec/deny-default")
        for key in (*capsule._CHECKS, "arithmetic_checked"):
            self.assertIs(proof[key], True)
        with capsule.Capsule() as box:
            half = np.array(box.run(self.report["programs"], [j / 256 for j in range(129)])).T
        np.testing.assert_array_equal(half, self.table[:129])
        np.testing.assert_array_equal(half[127:0:-1, ::-1], self.table[129:])

    def test_all_rows(self):
        w = self.table
        phase._validate(w)
        self.assertEqual(self.report["taps"], [-2, -1, 0, 1, 2, 3])
        self.assertEqual(np.count_nonzero(w[128]), 6)
        self.assertLessEqual(np.maximum(-w, 0).sum(1).max(), 0.18)
        for row in w:
            self.assertLessEqual(abs(math.fsum(row) - 1), 1e-14)
        for base in (-180, -1, 0, 179):
            ramp = 0.5 + (base + np.arange(-2, 4)) / 512
            expected = 0.5 + (base + np.arange(256) / 256) / 512
            np.testing.assert_allclose(w @ ramp, expected, rtol=0, atol=1e-14)

    def test_independent_scores(self):
        r = self.report
        self.assertNotEqual(r["dev_seed"], r["held_out_seed"])
        self.assertEqual(r["dev_objective"], min(step["best"] for step in r["search"]))
        src, target, t = phase._profiles(r["held_out_seed"], 6)
        self.assertEqual(t.size, r["held_out_windows"])
        left = np.floor(t).astype(int)
        fraction = (t - left)[..., None]
        lower = np.take_along_axis(src, (left + 2)[..., None, None], axis=-1)[..., 0]
        upper = np.take_along_axis(src, (left + 3)[..., None, None], axis=-1)[..., 0]
        linear = (1 - fraction) * lower + fraction * upper
        selected = (src * self.table[:, None, None, :]).sum(-1)
        for key, values in (("linear", linear), ("selected", selected)):
            score = r["held_out"][key]
            self.assertAlmostEqual(np.abs(values - target).mean(), score["mae"])
            self.assertAlmostEqual(phase._ssim(values, target).mean(), score["ssim"])
        self.assertGreater(r["mae_reduction"], 0)
        self.assertGreater(r["ssim_gain"], 0)


if __name__ == "__main__":
    unittest.main()
