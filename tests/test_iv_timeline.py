"""Timeline contracts only. No footage, renderer or audio device is required."""

import json
import unittest
from itertools import pairwise

from experiments.iv_timeline import _cg_motion, make_timeline


class TimelineTests(unittest.TestCase):
    def test_default_timebase_and_json_round_trip(self):
        edit = make_timeline()
        self.assertEqual(json.loads(json.dumps(edit, allow_nan=False)), edit)
        self.assertEqual((edit["fps"], edit["sample_rate"]), (24, 48_000))
        self.assertEqual((edit["contact"], edit["cut"], edit["cue_sample"]), (48, 48, 96_000))
        self.assertIs(type(edit["cue_sample"]), int)
        self.assertIs(type(edit["cut"]), int)
        self.assertEqual(len(edit["frames"]), 96)
        for frame, row in enumerate(edit["frames"]):
            self.assertIs(type(row["frame"]), int)
            self.assertEqual(row["frame"], frame)
            self.assertEqual(row["source_frame"], frame)
            for field in ("source_frame", "cg_frame", "cg_speed"):
                self.assertIs(type(row[field]), float)
        self.assertEqual(
            [row["shot"] for row in edit["frames"]],
            ["plate"] * 48 + ["insert"] * 24 + ["plate"] * 24,
        )

    def test_all_edits_preserve_motion_and_sync(self):
        for contact in range(32, 57):
            baseline = make_timeline(contact)["frames"]
            for offset in range(-3, 4):
                for variant in ("cut", "continuous"):
                    with self.subTest(contact=contact, offset=offset, variant=variant):
                        edit = make_timeline(contact, offset, variant)
                        cut = contact + offset
                        self.assertEqual(edit["variant"], variant)
                        self.assertEqual(edit["cut_offset"], offset)
                        self.assertEqual(edit["cut"], cut)
                        self.assertEqual(edit["contact"], contact)
                        self.assertEqual(edit["cue_sample"], contact * 2_000)
                        shots = ["composite"] * 96
                        if variant == "cut":
                            shots = ["plate"] * cut + ["insert"] * 24 + ["plate"] * (72 - cut)
                        expected = [
                            dict(row, shot=shot) for row, shot in zip(baseline, shots, strict=True)
                        ]
                        self.assertEqual(edit["frames"], expected)

    def test_ramp_is_smooth_and_pins_contact_and_endpoints(self):
        for contact in range(32, 57):
            with self.subTest(contact=contact):
                rows = make_timeline(contact)["frames"]
                positions = [row["cg_frame"] for row in rows]
                speeds = [row["cg_speed"] for row in rows]
                self.assertEqual((positions[0], positions[-1]), (0.0, 95.0))
                self.assertEqual(positions[contact], contact)
                self.assertEqual(speeds[contact], 0.5)
                self.assertEqual(speeds.count(min(speeds)), 1)
                self.assertEqual(min(speeds), speeds[contact])
                self.assertLess(max(speeds), 1.33)
                for frame in range(96):
                    if abs(frame - contact) >= 24:
                        self.assertEqual((positions[frame], speeds[frame]), (frame, 1.0))
                steps = [b - a for a, b in pairwise(positions)]
                self.assertTrue(all(0.5 <= step < 1.33 for step in steps))
                self.assertTrue(all(abs(b - a) < 0.09 for a, b in pairwise(steps)))

    def test_speed_matches_instantaneous_motion_including_ramp_joins(self):
        # Whole-frame differences average speed over too long an interval near joins.
        h = 0.0001
        for row in make_timeline(contact=48)["frames"]:
            frame = row["frame"]
            before = _cg_motion(frame - h, 48)[0]
            after = _cg_motion(frame + h, 48)[0]
            self.assertAlmostEqual(row["cg_speed"], (after - before) / (2 * h), delta=1e-8)

    def test_repeated_calls_are_deterministic_and_independently_editable(self):
        first = make_timeline(35, -2, "continuous")
        snapshot = json.dumps(first, allow_nan=False)
        second = make_timeline(35, -2, "continuous")
        first["frames"][35]["cg_frame"] = 0.0
        self.assertEqual(json.dumps(second, allow_nan=False), snapshot)
        self.assertEqual(make_timeline(35, -2, "continuous"), second)
        self.assertEqual(first["frames"][35]["cg_frame"], 0.0)

    def test_reject_invalid_controls_without_coercion(self):
        for key, values in {
            "contact": (31, 57, 48.0, True, "48", None),
            "cut_offset": (-4, 4, 0.0, False, "1", None),
            "variant": ("", "CUT", "plate", None, []),
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, key):
                    make_timeline(**{key: value})
