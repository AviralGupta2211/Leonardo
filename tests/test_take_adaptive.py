"""Synthetic checks only. NumPy is optional for the base test environment."""

import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import take_adaptive as adaptive
from experiments import take_lattice

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "NumPy required for reconstruction")
class AdaptiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        phase = np.arange(256) / 256
        cls.table = np.zeros((256, 8))
        cls.table[:, 3] = 1 - phase
        cls.table[:, 4] = phase
        cls.plate = np.zeros((976, 1536, 3), dtype=np.uint8)

    def test_flat_rgb_and_shift_support(self):
        color = [0, 83, 255]
        pixels = np.full_like(self.plate, color)
        for xy in ((-58, 58), (58, -58), (0.125, -1.375)):
            result = adaptive.reconstruct(pixels, xy, self.table)
            self.assertEqual(result.size, (640, 360))
            self.assertTrue((np.asarray(result) == color).all())

    def test_diffusion_conserves_each_channel_and_limits_flux(self):
        a = np.zeros((3, 4, 3), dtype=np.float32)
        a[0, 0] = [0, 4, 128]
        b = adaptive._diffuse(a, 4, 0.75)
        np.testing.assert_allclose(a.sum((0, 1)), b.sum((0, 1)))
        self.assertTrue((b >= 0).all())
        self.assertTrue((b <= a.max((0, 1))).all())
        self.assertGreater(b[0, 1, 1], b[0, 1, 2])
        self.assertFalse(b[-1].any() or b[:, -1].any())

    def test_cached_and_independent_shifts(self):
        pixels = self.plate.copy()
        pixels[329:, 529:] = [255, 127, 0]
        # At zero shift the two half-phase centers straddle both steps.
        shifts = [(0, 0), (0.375, 0), (-1.25, 2.125)]
        images = list(adaptive._frames(pixels, shifts, self.table))
        a = np.asarray(images[0])
        # White expands to 765. Quarter coverage maps back to 127.5 codes.
        self.assertAlmostEqual(float(a[100, 200, 0]), 127.5, delta=1)
        self.assertAlmostEqual(float(a[100, 201, 0]), 191.25, delta=1)
        self.assertLess(a[99, 200, 0], 5)
        self.assertGreater(a[101, 201, 0], 250)
        for xy, image in zip(shifts[1:], images[1:], strict=True):
            np.testing.assert_array_equal(image, adaptive.reconstruct(pixels, xy, self.table))

    def test_rejects_unsafe_inputs(self):
        for xy in ((58.001, 0), (0, float("nan"))):
            with self.assertRaises(ValueError):
                adaptive.reconstruct(self.plate, xy, self.table)
        for value in (-1, 0.01, float("inf")):
            table = self.table.copy()
            table[0, 0] = value
            table[0, 1] = -value if value < 0 else 0
            with self.assertRaises(ValueError):
                adaptive.reconstruct(self.plate, (0, 0), table)

    def test_fixed_axis_reuse(self):
        rng = np.random.default_rng(32)
        pixels = rng.integers(0, 256, self.plate.shape, dtype=np.uint8)
        table = rng.random((256, 8))
        table /= table.sum(axis=1, keepdims=True)
        for axis in (0, 1):
            shifts = [(0.375, t) for t in (-58, 0.125, 58)]
            if axis:
                shifts = [(y, x) for x, y in shifts]
            with patch.object(adaptive, "_sample", wraps=adaptive._sample) as sample:
                images = list(adaptive._frames(pixels, shifts, table))
                self.assertEqual(sample.call_count, 1 + len(shifts))
            for shift, image in zip(shifts, images, strict=True):
                np.testing.assert_array_equal(image, adaptive.reconstruct(pixels, shift, table))

    def test_development_guard(self):
        from experiments import take_adaptive_check as check

        with patch.object(check.metrics, "_read") as read:
            with self.assertRaises(ValueError):
                check._reference(Path("evidence/21-atelier/plate"), 2)
            with self.assertRaises(ValueError):
                check._reference(Path("evidence/21-atelier/other"), 1)
            read.assert_not_called()

    def test_unlearned_control_unchanged(self):
        pixels = self.plate.copy()
        pixels[:, ::2] = 128
        xy = (0.125, -0.25)
        np.testing.assert_array_equal(
            adaptive.reconstruct(pixels, xy, None),
            take_lattice.reconstruct(pixels, xy, None),
        )
