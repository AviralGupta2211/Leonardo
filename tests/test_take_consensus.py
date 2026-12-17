"""Synthetic checks only. No captures, renders or reference reads."""

import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import numpy as np
except ImportError:
    np = None
else:
    from experiments import take_consensus as tc


def timeline(axis=0):
    return {"axis": axis, "phase_count": 4, "offsets": [(0, 0)] * 96}


@unittest.skipIf(np is None, "NumPy required")
class TestConsensus(unittest.TestCase):
    def test_kernel_mass_and_center(self):
        for sigma, radius in [(1.2, 5), (0.8, 4)]:
            for p in (-232, -3.99, -1.5, -0.125, 0, 0.31, 2.75, 232):
                taps = tc._kernel(p, sigma, radius)
                self.assertTrue(all(w > 0 for _, w in taps))
                self.assertAlmostEqual(sum(w for _, w in taps), 1)
                self.assertAlmostEqual(sum(i * w for i, w in taps), p, delta=0.0005)

    def test_film_centers_and_negative_carry(self):
        # An affine ramp in expanded units gives an independent analytic answer.
        for axis in [0, 1]:
            length, fixed = (640, 360) if axis == 0 else (360, 640)

            def read(path, size, axis=axis):
                i = np.arange(size[axis], dtype=np.float32)
                if size == (768, 488):
                    i = i + int(path.stem[-1]) / 4
                else:
                    i = (i - 0.5) / 2
                z = tc._compress(10 + i / 4, 0.95)
                rows = z[None, :, None] if not axis else z[:, None, None]
                return np.broadcast_to(rows, (size[1], size[0], 3))

            with patch.object(tc, "_load", side_effect=read) as reader:
                planes = tc._bank(Path("bank"), axis, fixed)
                plate = tc._plate(Path("plate.png"), axis, fixed)
                self.assertEqual(
                    [c.args[0].name for c in reader.call_args_list],
                    [f"phase_{i}.png" for i in range(4)] + ["plate.png"],
                )
            for shift in (-58, -3.125, -0.01, 0, 0.87, 58):
                expected = 10 + (np.arange(length) + 64 + shift) / 4
                phase = tc._expand(tc._phase_frame(planes, shift, length), 0.95)
                high = tc._half(plate, shift, length)
                for got in [phase, high]:
                    self.assertEqual(got.shape, (length, fixed, 3))
                    np.testing.assert_allclose(got[:, -1, 1], expected, atol=0.0003)

    def test_constant_black_gray_white(self):
        c = np.array([0, 123, 255], dtype=np.float32)
        high = np.broadcast_to(tc._expand(c, 0.95), (488, 5, 3))
        for shift in [-58, -0.37, 0, 58]:
            result = tc._phase_frame([high] * 4, shift, 360)
            np.testing.assert_allclose(result, np.broadcast_to(c, result.shape), atol=5e-5)

    def test_shared_blend_factor_and_bounds(self):
        a = np.array([[12, 200, 0], [10, 20, 30]], dtype=np.float32)
        b = np.array([[120, 10, 90], [10, 20, 30]], dtype=np.float32)
        z = tc._fuse(a, b)
        t = (z[0] - b[0]) / (a[0] - b[0])
        np.testing.assert_allclose(t, t[0], atol=1e-6)
        self.assertTrue(0 < t[0] < 0.5)
        np.testing.assert_array_equal(z[1], b[1])

    def test_flux_conserves_energy_without_wraparound(self):
        a = np.zeros((6, 2, 3))
        a[0] = 128
        out = tc._finish(a)
        self.assertTrue(0 < out[1, 0, 0] < 128)
        np.testing.assert_allclose(out.sum(0), a.sum(0))
        np.testing.assert_array_equal(out[-1], 0)
        np.testing.assert_array_equal(a[1:], 0)

    def test_reject_before_io(self):
        for wrong in ({"axis": 2}, {"phase_count": 3}, {"offsets": [(0, 0)] * 95}):
            with self.assertRaises(ValueError):
                tc.develop(None, None, timeline() | wrong)
        for bad in [(0, 0.1), (59, 0), (float("nan"), 0), (0, float("inf")), (0,)]:
            meta = timeline()
            meta["offsets"][-1] = bad
            with self.assertRaises(ValueError):
                tc.develop(None, None, meta)
        with self.assertRaises(ValueError):
            tc.develop(None, None, timeline(), plate_only=True)

    def test_exclusive_create(self):
        with (
            patch.object(tc, "_bank", return_value=[None] * 4),
            patch.object(tc, "_phase_frame", return_value=np.zeros((640, 360, 3))),
            patch.object(Path, "open", side_effect=FileExistsError) as open_file,
        ):
            with self.assertRaises(FileExistsError):
                tc.develop(None, Path("dest"), timeline())
            open_file.assert_called_once_with("xb")
