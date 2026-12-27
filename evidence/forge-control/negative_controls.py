"""Fast negative controls for the standalone transfer. No Blender required."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class Control(unittest.TestCase):
    def test_only_the_supplied_checkout_can_generate_the_design(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for project in ("intended", "caller"):
                package = folder / project / "experiments"
                package.mkdir(parents=True)
                (package / "__init__.py").touch()
                (package / "requests.json").write_text(json.dumps({"original": 1, "edit": 2}))
                (package / "gear_trial.py").write_text(
                    "from pathlib import Path\nREQUESTS = Path(__file__).with_name('requests.json')\n"
                    "def design(q): return q\ndef save(path, data): path.write_text(str(data))\n")
                (package / "forge_design.py").write_text(
                    f"import sys\nprint('{project}', flush=True)\nsys.exit(23)\n")
            job = subprocess.run(["bash", str(HERE / "rebuild.sh"), str(folder / "intended"),
                                  str(folder / "out")], check=False, cwd=folder / "caller", env={**os.environ, "PYTHON": sys.executable})
            self.assertEqual(job.returncode, 23)
            self.assertEqual((folder / "out/design.log").read_text().strip(), "intended")

    def test_rerender_measurement_counts_every_channel_and_rejects_bad_sources(self):
        import compare_renders as replay

        with tempfile.TemporaryDirectory() as temp:
            first, second = Path(temp), Path(temp) / "other"
            second.mkdir()
            with self.assertRaisesRegex(ValueError, "two separate"):
                replay.compare(first, first)
            bad = second / "frame.png"
            bad.write_bytes(b"substituted")
            with self.assertRaisesRegex(ValueError, "changed PNG"):
                replay.rgb(bad, {"sha256": "0" * 64})

            def project(path, names):
                return {"identity": path.name, "backend": "CPU", "blender": "test",
                        "frames": dict.fromkeys(names)}, {"stage": 1}

            def rgb(path, _record):
                image = np.zeros((1, 2, 3), dtype=np.int16)
                if path == second / "Survey/0037.png":
                    image[0, 0] = [1, 2, 255]
                return image

            with patch.object(replay, "project", project), patch.object(replay, "rgb", rgb):
                check = replay.compare(first, second)
                self.assertEqual(check["channels_compared"], 99 * 6)
                self.assertEqual(check["pixel_identical_frames"], 98)
                self.assertEqual(check["absolute_difference_counts"], {0: 591, 1: 1, 2: 1, 255: 1})
                self.assertEqual(check["highest_mean_frame"], "Survey/0037.png")
                self.assertAlmostEqual(check["mean_absolute_difference"], 258 / 594)

    def test_wrong_handles_and_a_premature_cut_are_caught(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with patch.object(sys, "argv", ["finish.py", str(ROOT), temp, temp, temp]):
                import finish
            samples = {}
            for shot, first, end in (("Survey", 1, 39), ("Contact", 37, 72), ("Drive", 73, 96)):
                (folder / shot).mkdir()
                for n in range(first, end + 1):
                    sample = np.full((16, 32, 3), 2 * len(samples), np.uint8)
                    samples[shot, n] = sample
                    self.assertTrue(cv2.imwrite(str(folder / shot / f"{n:04d}.png"), sample))
            original = [samples["Survey" if i < 37 else "Contact" if i < 73 else "Drive", i] for i in range(1, 97)]
            with patch.object(finish.cv2, "VideoCapture") as open_video:
                def check(frames, cut):
                    open_video.return_value.read.side_effect = [(True, f) for f in frames] + [(False, None)]
                    return finish.check_order(folder, "movie.mp4", cut)
                self.assertEqual(check(original, 37)["unique_nearest_png"], 96)
                moved = original.copy()
                moved[36:39] = (samples["Survey", i] for i in range(37, 40))
                self.assertEqual(check(moved, 40)["unique_nearest_png"], 96)
                original[36:39] = original[37:39] + original[36:37]
                with self.assertRaisesRegex(AssertionError, "at 37"):
                    check(original, 37)
                with self.assertRaisesRegex(AssertionError, "at 37"):
                    check(moved, 37)


if __name__ == "__main__":
    unittest.main()
