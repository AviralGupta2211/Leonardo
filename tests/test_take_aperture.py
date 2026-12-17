"""Guard the numerical invariants and boundaries of the offline optical experiment."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from experiments import take_aperture as kernel

try:
    import numpy as np

    from experiments import take_aperture_fit as fit
except ModuleNotFoundError:
    np = None


@unittest.skipUnless(np is not None, "Optional NumPy experiment")
class ApertureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(__file__).resolve().parents[1] / "evidence" / "22-foundry"
        cls.config = json.loads((cls.path / "directional.json").read_text())

    def test_independent_closed_form_replay(self):
        data = self.config
        k, a, b = data["shapes"][data["selection"]]
        self.assertEqual(data["shapes"], [list(row) for row in fit.profiles()])
        self.assertEqual(data["program"], fit.expression(k, a, b))
        self.assertTrue(all(len(fit.expression(*row)) <= 63 for row in data["shapes"]))
        self.assertEqual(len(data["trials"]), 20 * len(data["shapes"]))
        self.assertEqual(
            min(data["trials"]), [data["objective"], data["selection"], data["bend"], data["rate"]]
        )
        grid = np.linspace(0, 1, 256)
        result = fit.expand((1 - grid) ** k / (1 + a * grid + b * grid**2))
        np.testing.assert_allclose(result, data["weights"], rtol=1e-10, atol=1e-13)
        np.testing.assert_allclose(result @ np.arange(-3, 5), np.arange(256) / 256, atol=1e-12)
        np.testing.assert_allclose(result.sum(axis=1), 1, atol=1e-13)
        for params in fit.profiles():
            k, a, b = params
            fit.expand((1 - grid) ** k / (1 + a * grid + b * grid**2))

    def test_perturbations_fail_closed(self):
        for change in (-1.0, 0.02, np.nan, np.inf):
            weights = kernel.linear()
            weights[25, 0] += change
            with self.assertRaises(ValueError):
                kernel.validate(weights)
        bad = kernel.linear()
        bad[23, 3] -= 0.03
        bad[23, 4] += 0.03
        with self.assertRaises(ValueError):
            kernel.validate(bad)
        with self.assertRaises(ValueError):
            fit.expand(np.zeros(256))

    def test_constant_plate_does_not_drift_at_boundaries(self):
        im = np.zeros((976, 1536, 3), dtype=np.uint8)
        im[:] = [0, 143, 255]
        for offsets in [[[-58, -58], [58, 58]], [[0, 58], [0, -58]], [[58, 0], [-58, 0]]]:
            for control in (False, True):
                images = list(kernel.frames(im, offsets, self.config, control=control))
                self.assertEqual(len(images), 2)
                for image in images:
                    self.assertEqual(image.size, (640, 360))
                    self.assertEqual(image.getextrema(), ((0, 0), (143, 143), (255, 255)))
        for offsets in ([], [[59, 0]], [[float("nan"), 0]], [[0]]):
            with self.assertRaises(ValueError):
                next(kernel.frames(im, offsets, self.config))

    def test_symmetric_flux_conserves_each_channel(self):
        arr = np.random.default_rng(51).uniform(0, 255, (32, 46, 3))
        corrected = kernel.finish(arr, 0.1875, transverse=0.0625, scale=20)
        other = kernel.finish(
            arr.swapaxes(0, 1), 0.1875, transverse=0.0625, scale=20, vertical=True
        )
        np.testing.assert_allclose(corrected, other.swapaxes(0, 1))
        np.testing.assert_allclose(corrected.sum(axis=(0, 1)), arr.sum(axis=(0, 1)))
        self.assertTrue((corrected >= 0).all() and (corrected <= 255).all())
        with self.assertRaises(ValueError):
            kernel.finish(arr, 0.4)

    def test_oblique_ray_sampling_and_fit_geometry_agree(self):
        rng = np.random.default_rng(444)
        rgb = rng.integers(0, 256, (976, 1536, 3), dtype=np.uint8)
        offset = (-22.31, 9.75)
        config = self.config
        weights = np.array(config["weights"], dtype=np.float32)
        actual = np.asarray(next(kernel.frames(rgb, [offset, (0, offset[1])], config)))
        x, p = fit.lattice.axis(offset[0])
        y, q = fit.lattice.axis(offset[1])
        i, j = 240, 192
        v, u = y + 2 * i - 5, x + 2 * j - 5
        patch = rgb[None, v : v + 42, u : u + 42].astype(np.float32)
        c = config["bend"] / 255
        value = fit.project(patch / (1 - c * patch), weights, [p], [q])
        projected = kernel.finish(
            value / (1 + c * value),
            config["rate"],
            transverse=config["transverse"],
            scale=config["scale"],
        )
        np.testing.assert_allclose(
            actual[i : i + 16, j : j + 16], np.floor(projected[0, 1:-1, 1:-1] + 0.5), atol=1
        )

    def test_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            source = path / "source.png"
            Image.new("RGB", kernel.SIZE, "orange").save(source)
            first = path / "frame_0001.png"
            first.write_bytes(b"master")
            with self.assertRaises(FileExistsError):
                kernel.develop(source, path, [(0, 0)] * 96, self.config)
            self.assertEqual(first.read_bytes(), b"master")
            with self.assertRaises(ValueError):
                kernel.develop(source, path, [(0, 0)] * 95, self.config)
