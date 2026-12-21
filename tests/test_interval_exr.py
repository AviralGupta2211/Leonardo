"""Optional tiny multilayer EXR round trip with OpenImageIO. No render or GPU."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from experiments import interval_film as film

HAS_EXR = all(importlib.util.find_spec(module) is not None for module in ("numpy", "OpenImageIO"))


@unittest.skipUnless(HAS_EXR, "Uses the optional OpenImageIO and NumPy bindings")
class TestFilmIO(unittest.TestCase):
    def test_opaque_float_exr_to_display_buffer(self):
        import numpy as np
        import OpenImageIO as oiio

        # Vary axes, row order, pass order, channel order and signed normals.
        names = ["Layer.Combined.A", "Layer.Denoising Depth.Z"]
        for label, axes in reversed(film.PASSES.items()):
            names.extend(f"Layer.{label}.{axis}" for axis in reversed(axes))
        data = np.zeros((5, 7, len(names)), dtype=np.float32)
        data[:, :, 0] = 1
        data[:, :, 1] = np.inf
        for i in range(2, len(names)):
            data[1:3, 2:4, i] = ((i, -i), (i + 1, 1000 * i))
        spec = oiio.ImageSpec(7, 5, len(names), oiio.FLOAT)
        spec.channelnames = names
        spec.alpha_channel = 0
        with tempfile.TemporaryDirectory() as scratch:
            path = str(Path(scratch) / "tiny.exr")
            writer = oiio.ImageOutput.create(path)
            self.assertTrue(writer.open(path, spec))
            self.assertTrue(writer.write_image(data))
            self.assertTrue(writer.close())
            actual = film.read_passes(path, (7, 5), "Layer")
            for label, axes in film.PASSES.items():
                wanted = np.stack([data[:, :, names.index(f"Layer.{label}.{c}")] for c in axes], 2)
                self.assertEqual(actual[label], wanted.tobytes())
            with self.assertRaises(ValueError):
                film.read_passes(path, (5, 7), "Layer")
        image = SimpleNamespace(size=(7, 5), pixels=Mock(), update=Mock(), save_render=Mock())
        film.save_display(image, None, actual["Combined"], "unused.png")
        rgba = image.pixels.foreach_set.call_args.args[0].reshape((5, 7, 4))
        self.assertTrue((rgba[:, :, 3] == 1).all())
        self.assertEqual(rgba[::-1, :, :3].tobytes(), actual["Combined"])
