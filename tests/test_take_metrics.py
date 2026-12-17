"""Synthetic studio pairs. Requires only Pillow and the standard library."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageFile

from experiments import take_metrics as metrics


def gray(code):
    return Image.new("RGB", (640, 360), (code,) * 3)


def encoded(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class TakeMetricsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a = Path(temp.name) / "reference"
        self.b = Path(temp.name) / "candidate"
        self.original = encoded(gray(128))
        for folder in (self.a, self.b):
            folder.mkdir()
            for frame in range(1, 97):
                (folder / f"frame_{frame:04d}.png").write_bytes(self.original)

    def cli(self, status):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = metrics.main([str(self.a), str(self.b)])
        self.assertEqual(code, status)
        self.assertFalse((out if status == 2 else err).getvalue())
        return json.loads((err if status == 2 else out).getvalue())

    def test_identical_and_serializable(self):
        result = self.cli(0)
        self.assertIs(result["passed"], True)
        self.assertEqual(result["defects"], [])
        self.assertEqual(result["min_block_ssim"], 1)
        self.assertEqual(result["mean_ssim"], 1)
        self.assertEqual(result["max_temporal_mae"], 0)
        self.assertEqual(result["worst_frames"]["max_temporal_mae"], 2)
        self.assertEqual(result["min_block_xy"], [0, 0])
        rows = result["frame_metrics"]
        self.assertEqual([r["frame"] for r in rows], list(range(1, 97)))
        self.assertIsNone(rows[0]["temporal_mae"])
        self.assertGreater(result["timings"]["wall_s"], result["timings"]["verify_decode_s"])

    def test_last_partial_block_alone_vetoes_pair(self):
        image = gray(128)
        image.paste((124,) * 3, (624, 352, 640, 356))
        image.paste((132,) * 3, (624, 356, 640, 360))
        image.save(self.b / "frame_0096.png")
        result = metrics.compare(self.a, self.b)
        self.assertIs(result["passed"], False)
        self.assertEqual(result["defects"], ["min_block_ssim"])
        self.assertEqual(result["min_block_frame"], 96)
        self.assertEqual(result["min_block_xyxy"], [624, 352, 640, 360])
        self.assertEqual(result["worst_frame"], 96)
        c2 = (0.03 * 255) ** 2
        floor = c2 / (16 + c2)
        self.assertAlmostEqual(result["min_block_ssim"], floor)
        self.assertAlmostEqual(result["min_ssim"], (919 + floor) / 920)
        self.assertGreater(result["min_ssim"], 0.92)
        self.assertAlmostEqual(result["max_luma_mae"], 128 * 4 / (640 * 360 * 255))

    def test_tile_channel_and_partial_bounds(self):
        image = gray(128)
        image.paste((128, 128, 167), (32, 352, 48, 360))
        image.paste((166, 128, 128), (0, 0, 16, 16))
        image.save(self.b / "frame_0024.png")
        result = metrics.compare(self.a, self.b)
        self.assertEqual(result["defects"], ["max_tile_mae"])
        self.assertEqual(result["max_tile_mae"], 39 / 255)
        self.assertEqual(result["worst_tile_xyxy"], [32, 352, 48, 360])
        self.assertEqual(result["worst_tile_channel"], "B")
        self.assertEqual(result["worst_frames"]["max_tile_mae"], 24)
        self.assertEqual(result["max_rgb_mae"], (128 * 39 + 256 * 38) / (3 * 255 * 640 * 360))

    def test_signed_reversal_only_fails_temporal(self):
        gray(131).save(self.b / "frame_0040.png")
        gray(125).save(self.b / "frame_0041.png")
        result = self.cli(1)
        self.assertIs(result["passed"], False)
        self.assertEqual(result["defects"], ["max_temporal_mae"])
        self.assertEqual(result["worst_frame"], 41)
        self.assertEqual(result["frame_metrics"][40]["temporal_mae"], 6 / 255)
        self.assertAlmostEqual(result["mean_temporal_mae"], 12 / (255 * 95))

    def test_exact_temporal_limit_is_inclusive(self):
        # A mean step of 5.1 codes. Each block is constant, including the edge.
        image = gray(133)
        image.paste((134,) * 3, (0, 0, 64, 360))
        image.save(self.b / "frame_0002.png")
        result = metrics.compare(self.a, self.b)
        self.assertEqual(result["max_temporal_mae"], 0.020)
        self.assertEqual(result["worst_frames"]["max_temporal_mae"], 2)
        self.assertTrue(result["passed"])

    def test_negative_covariance_and_tile_rounding(self):
        a, b = gray(128), gray(128)
        a.paste((108,) * 3, (16, 16, 24, 32))
        a.paste((148,) * 3, (24, 16, 32, 32))
        b.paste((146,) * 3, (16, 16, 24, 32))
        b.paste((109,) * 3, (24, 16, 32, 32))
        row, _ = metrics._measure(1, a, b, None)
        c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
        lum = (2 * 128 * 127.5 + c1) / (128**2 + 127.5**2 + c1)
        expected = lum * (c2 - 2 * 20 * 18.5) / (c2 + 20**2 + 18.5**2)
        self.assertAlmostEqual(row["min_block_ssim"], expected)
        self.assertEqual(row["min_block_xyxy"], [16, 16, 32, 32])
        self.assertEqual(row["max_tile_mae"], 39 / 255)

    def test_opposite_motion_can_reach_two(self):
        for i, value in [(1, 0), (2, 255)]:
            gray(value).save(self.a / f"frame_{i:04d}.png")
            gray(255 - value).save(self.b / f"frame_{i:04d}.png")
        result = metrics.compare(self.a, self.b)
        self.assertEqual(result["max_temporal_mae"], 2)
        self.assertEqual(result["max_rgb_mae"], 1)
        self.assertEqual(result["max_luma_mae"], 1)
        self.assertIn("max_rgb_mae", result["defects"])
        self.assertIn("max_luma_mae", result["defects"])
        self.assertIn("min_ssim", result["defects"])

    def test_bad_timeline(self):
        (self.a / "frame_0096.png").rename(self.a / "extra.PNG")
        with self.assertRaisesRegex(metrics.InvalidTake, "frame_0096.png.*extra.PNG"):
            metrics.compare(self.a, self.b)
        self.assertIn("missing", self.cli(2)["error"])
        with self.assertRaises(metrics.InvalidTake):
            metrics.compare(self.b, self.a / "absent")

    def test_corrupt_or_wrong_format(self):
        path = self.b / "frame_0001.png"
        bad_crc = bytearray(self.original)
        bad_crc[-13] ^= 1  # Last IDAT CRC byte. Pixel data and IEND remain intact.
        for name, data in {
            "empty": b"",
            "truncated": self.original[:-1],
            "invalid_crc": bad_crc,
            "trailing_data": self.original + b"junk",
            "duplicate_end": self.original + self.original[-12:],
            "wrong_size": encoded(Image.new("RGB", (640, 359))),
            "alpha": encoded(gray(128).convert("RGBA")),
            "grayscale": encoded(gray(128).convert("L")),
        }.items():
            with self.subTest(name=name):
                path.write_bytes(data)
                with self.assertRaisesRegex(metrics.InvalidTake, "candidate.*frame_0001"):
                    metrics.compare(self.a, self.b)
        path.unlink()
        path.mkdir()
        with self.assertRaises(metrics.InvalidTake):
            metrics.compare(self.a, self.b)

    def test_refuses_lax_decoder(self):
        with (
            patch.object(ImageFile, "LOAD_TRUNCATED_IMAGES", True),
            self.assertRaises(metrics.InvalidTake),
        ):
            metrics.compare(self.a, self.b)


if __name__ == "__main__":
    unittest.main()
