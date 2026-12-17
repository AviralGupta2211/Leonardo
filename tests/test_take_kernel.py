"""Test numerical routines independently of the native macOS Capsule."""

import json
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from experiments import capsule

HAS_NUMPY = find_spec("numpy") is not None
if HAS_NUMPY:
    import numpy as np

    from experiments import take_kernel as kernel


@unittest.skipUnless(HAS_NUMPY, "kernel discovery requires NumPy")
@unittest.skipUnless(
    sys.platform == "darwin"
    and Path(capsule._SANDBOX).is_file()
    and Path(capsule._CLANG).is_file(),
    "native Capsule requires macOS, sandbox-exec and Apple clang",
)
class TakeKernelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = kernel.learn()
        cls.table = np.array(cls.report["weights"])

    def test_json_and_capsule_receipt(self):
        report = json.loads(json.dumps(self.report, allow_nan=False))
        self.assertEqual(self.table.shape, (256, 8))
        self.assertTrue(all(type(x) is float for row in report["weights"] for x in row))
        for key in (
            "arithmetic_checked",
            "read_denied",
            "write_denied",
            "network_denied",
            "fork_denied",
            "limits_checked",
        ):
            self.assertIs(report["proof"][key], True)
        self.assertEqual(report["proof"]["sandbox"], "sandbox-exec/deny-default")
        self.assertGreater(report["seconds"]["candidate_batches"], 0)
        self.assertGreater(report["seconds"]["discovery"], report["seconds"]["candidate_batches"])

    def test_normalization_and_alignment(self):
        w = self.table
        self.assertTrue(np.isfinite(w).all())
        self.assertTrue((w >= 0).all())
        self.assertIn(int(np.count_nonzero(w[128])), (6, 8))
        np.testing.assert_allclose(w.sum(1), 1, atol=1e-14, rtol=0)
        self.assertEqual(w[0].argmax(), 3)
        self.assertEqual(w[0, -1], 0)
        np.testing.assert_allclose(w[0, :-1], w[0, -2::-1], atol=1e-14, rtol=0)
        np.testing.assert_allclose(w[1:], w[:0:-1, ::-1], atol=1e-14, rtol=0)
        # Every phase including f=0, f=1/2 and a negative source coordinate.
        for base in (-6, 0, 9):
            ramp = 19 + 3 * (base + np.arange(-3, 5))
            expected = 19 + 3 * (base + np.arange(256) / 256)
            np.testing.assert_allclose(w @ ramp, expected, atol=1e-12, rtol=0)

    def test_motion_through_a_step(self):
        # Sweep past all tap boundaries, including 255 -> 0 with an index carry.
        indices = np.arange(-5, 6)[:, None] + np.arange(-3, 5)
        curve = ((indices >= 0) @ self.table.T).ravel()
        self.assertAlmostEqual(curve[0], 0)
        self.assertAlmostEqual(curve[-1], 1)
        self.assertGreaterEqual(np.diff(curve).min(), -1e-13)
        self.assertLess(np.diff(curve).max(), 1.5 / 256)

    def test_native_replay(self):
        programs = self.report["programs"]
        self.assertEqual(len(programs), 8)
        for program in programs:
            self.assertLessEqual(len(program), 63)
            for token in program:
                if type(token) is str:
                    self.assertIn(token, ("x", "+", "-", "*", "/"))
                else:
                    self.assertIn(type(token), (float, int))
                    self.assertLessEqual(abs(token), 100000)
        with capsule.Capsule() as box:
            rows = box.run(programs, [j / 256 for j in range(129)])
        half = np.maximum(0, np.asarray(rows).T)
        half /= half.sum(1, keepdims=True)
        np.testing.assert_allclose(half, self.table[:129], atol=1e-15, rtol=0)
        np.testing.assert_allclose(half[127:0:-1, ::-1], self.table[129:], atol=1e-15, rtol=0)

    def test_dev_selection_and_independent_metrics(self):
        r = self.report
        self.assertNotEqual(r["dev_seed"], r["held_out_seed"])
        self.assertEqual(len(r["families"]), 6)
        self.assertEqual(r["selected"], min(r["families"], key=lambda k: r["families"][k]["dev"]))
        self.assertEqual(r["dev_objective"], r["families"][r["selected"]]["dev"])
        source, target = kernel._profiles(r["held_out_seed"], 16, 48)
        self.assertEqual(target.shape, (256, 128))
        for name, table in [("selected", self.table), *kernel._baselines()]:
            e = (source * table[:, None, :]).sum(-1) - target
            score = np.abs(e).mean() + 0.25 * np.sqrt(np.mean(e**2))
            self.assertAlmostEqual(r["held_out"][name]["objective"], score)
            if name != "selected":
                expected = 1 - r["held_out"]["selected"]["objective"] / score
                self.assertAlmostEqual(r["relative_gain"][name], expected)
        self.assertGreater(r["relative_gain"]["bilinear"], 0)
        self.assertGreater(r["relative_gain"]["area_box"], 0)


@unittest.skipUnless(HAS_NUMPY, "synthetic profile calculations require NumPy")
class ProfileTests(unittest.TestCase):
    def test_quadrature_convergence(self):
        # Separate fixture from either fit or measurement.
        for coarse, fine in zip(kernel._profiles(437, 2, 48), kernel._profiles(437, 2, 96)):
            self.assertTrue(((coarse >= 0) & (coarse <= 255)).all())
            self.assertLess(np.abs(coarse - fine).mean(), 0.01)

    def test_fail_closed(self):
        with (
            patch.object(capsule.Capsule, "__enter__", side_effect=RuntimeError("unavailable")),
            self.assertRaisesRegex(RuntimeError, "unavailable"),
        ):
            kernel.learn()


if __name__ == "__main__":
    unittest.main()
