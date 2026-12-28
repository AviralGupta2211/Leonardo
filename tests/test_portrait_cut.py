"""Synthetic controls for source identity, PCM alignment and picture reuse."""

import unittest
from dataclasses import FrozenInstanceError, replace

from experiments.portrait_cut import EditDiff, Frame, Shot, compile_edit, diff_edit, verify_edit

SHOTS = [Shot("open", 96), Shot("pass", 144)]
FULL = [("open", 0, 96), ("pass", 0, 144)]


class PortraitCutTests(unittest.TestCase):
    def test_full_parent(self):
        plan = compile_edit(SHOTS, FULL, fps=24, sample_rate=48_000)
        self.assertIsInstance(plan, tuple)
        self.assertEqual(len(plan), 240)
        for i, row in enumerate(plan):
            name, source = ("open", i) if i < 96 else ("pass", i - 96)
            self.assertEqual(row, Frame(i, name, source, i, 2000 * i, 2000 * (i + 1)))
        with self.assertRaises(FrozenInstanceError):
            plan[0].source = 1

    def test_trim_skip_and_fractional_samples_keep_one_output_clock(self):
        shots = [Shot("a", 5), Shot("b", 9), Shot("c", 4)]
        edit = [("a", 2, 3), ("c", 1, 3)]
        expected = (
            Frame(0, "a", 2, 2, 0, 3),
            Frame(1, "c", 1, 15, 3, 6),
            Frame(2, "c", 2, 16, 6, 10),
        )
        self.assertEqual(compile_edit(shots, edit, fps=3, sample_rate=10), expected)
        verify_edit(shots, edit, expected, fps=3, sample_rate=10)
        with self.assertRaises(ValueError):
            verify_edit(shots, edit, expected)

    def test_bad_catalog(self):
        for name in ("", ".", "../x", "a/b", "a b", "a\n", "-a", "é", None, True, 1):
            with self.subTest(name=name), self.assertRaises(ValueError):
                Shot(name, 1)
        for n in (0, -1, True, 1.0, "1"):
            with self.subTest(n=n), self.assertRaises(ValueError):
                Shot("ok", n)
        for shots in ([], [*SHOTS, SHOTS[0]], [*SHOTS, ("other", 2)], set(SHOTS)):
            with self.subTest(shots=shots), self.assertRaises(ValueError):
                compile_edit(shots, FULL)

    def test_bad_rates(self):
        for rate in (False, True, 0, -1, 24.0, "24"):
            for key in ("fps", "sample_rate"):
                with self.subTest(key=key, rate=rate), self.assertRaises(ValueError):
                    compile_edit(SHOTS, FULL, **{key: rate})
        with self.assertRaises(ValueError):
            compile_edit(SHOTS, FULL, fps=25, sample_rate=24)

    def test_bad_ranges_and_order(self):
        bounds = (
            (-1, 1), (0, 97), (3, 3), (2, 1), (False, 1), (0, True), (0.0, 2), (1, 2.0)
        )
        for edit in (
            [], None, set(FULL), FULL[::-1], [FULL[0], FULL[0]],
            [("open", 0, 3), ("open", 2, 4)], [("open", 0, 2), ("open", 3, 4)],
            [("open", 1)], [("unknown", 0, 1)], [([], 0, 1)],
            *([("open", a, b)] for a, b in bounds),
        ):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                compile_edit(SHOTS, edit)

    def test_verifier_checks_each_field_count_and_order(self):
        edit = [("pass", 0, 2)]
        a, b = compile_edit(SHOTS, edit)
        for plan in (
            (), (a,), (a, b, b), (a, a), (b, a), (a, None),
            compile_edit(SHOTS, [("pass", 1, 3)]),
        ):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                verify_edit(SHOTS, edit, plan)
        for field, values in {
            "frame": (2, True), "shot": ("open",), "source": (0, 1.0),
            "master": (1, 97.0), "sample_start": (1999, 2001, 2000.0),
            "sample_end": (4001, 4000.0),
        }.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    verify_edit(SHOTS, edit, (a, replace(b, **{field: value})))

    def test_trim_reuses_shifted_pictures_and_tracks_deleted_tail(self):
        cut = [("open", 0, 94), ("pass", 0, 144)]
        self.assertEqual(diff_edit(SHOTS, FULL, cut), EditDiff(((94, 240),), ()))
        self.assertEqual(diff_edit(SHOTS, cut, FULL), EditDiff(((94, 240),), ((94, 96),)))
        self.assertEqual(diff_edit(SHOTS, FULL, FULL), EditDiff((), ()))

    def test_rejoin_and_sparse_titles(self):
        before = [("open", 0, 3), ("pass", 0, 5)]
        after = [("open", 1, 4), ("pass", 0, 5)]
        delta = diff_edit(
            SHOTS, before, after,
            before_titles={1: "hold", 4: "old", 7: "remove"},
            after_titles={0: "hold", 4: "new", 5: "new"},
        )
        self.assertEqual(delta.changed, ((0, 3), (4, 6), (7, 8)))
        self.assertEqual(delta.rebuild, ((2, 3), (4, 6), (7, 8)))

    def test_invalid_diff_inputs(self):
        with self.assertRaises(TypeError):
            diff_edit(SHOTS, FULL, FULL, after_titles=[])
        for titles in ({False: "x"}, {1.0: "x"}, {-1: "x"}, {240: "x"}, {0: None}):
            with self.subTest(titles=titles), self.assertRaises(ValueError):
                diff_edit(SHOTS, FULL, FULL, after_titles=titles)
        with self.assertRaises(ValueError):
            diff_edit(SHOTS, FULL[::-1], FULL)
