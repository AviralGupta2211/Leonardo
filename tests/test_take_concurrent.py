import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import take_pair as pair
from experiments.take_check_cost import fingerprint


class TestConcurrent(unittest.TestCase):
    def test_reject_non_aperture(self):
        with self.assertRaises(ValueError):
            pair.paired(None, None, None, concurrent=True)

    def test_fingerprint(self):
        report = {
            "verification_s": 2,
            "independent": {"timings": {}, "frame_metrics": [{"ssim": 0.99}]},
        }
        test = copy.deepcopy(report)
        test["verification_s"] = 1
        test["independent"]["timings"]["wall_s"] = 2
        self.assertEqual(fingerprint(report), fingerprint(test))
        test["independent"]["frame_metrics"][0]["ssim"] = 0.98
        self.assertNotEqual(fingerprint(report), fingerprint(test))
        self.assertNotEqual(fingerprint({**report, "bool": False}), fingerprint(report))

    def test_join_and_failure(self):
        dirs = [Path(k) for k in ("a", "b", "c")]

        def verify(path, mode):
            return {"probes": [], "frames": []}, {
                "renderer": {"offsets": []},
                "capture": str(path),
                "aperture_sha256": "digest",
            }

        def score(*args, **kwargs):
            return {"mean_luma_mae": 0.04, "mean_ssim": 0.99, "passed": True}

        with (
            patch.object(pair, "verify", verify),
            patch.object(
                pair,
                "read",
                side_effect=lambda path: (
                    {"offsets": []} if path.name == "gate.json" else {"weights": []}
                ),
            ),
            patch.object(pair, "sha", return_value="digest"),
            patch.object(pair, "measure_path", return_value=0),
            patch.object(pair.take_metrics, "compare", side_effect=score),
            patch.object(pair, "_ablation", side_effect=score),
            patch.object(pair, "_replay") as replay,
        ):
            baseline = pair.paired(*dirs, aperture=True)
            other = pair.paired(*dirs, aperture=True, concurrent=True)
            self.assertEqual(fingerprint(baseline), fingerprint(other))
            self.assertEqual(replay.call_count, 2)
            replay.side_effect = ValueError("cannot reproduce candidate")
            with self.assertRaisesRegex(ValueError, "cannot reproduce"):
                pair.paired(*dirs, aperture=True, concurrent=True)
            replay.side_effect = None
            with (
                patch.object(pair, "_control", side_effect=ValueError("invalid control")),
                self.assertRaisesRegex(ValueError, "invalid control"),
            ):
                pair.paired(*dirs, aperture=True, concurrent=True)
