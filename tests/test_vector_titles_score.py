"""Synthetic controls independent of the vector layout and raster producer."""

import json
from importlib import import_module

import pytest

np = pytest.importorskip("numpy")
Series = import_module("experiments.vector_titles.score").Series


def _compare(reference, candidate):
    series = Series()
    series.add(277, reference, candidate)
    return series.report()


def _title():
    image = np.zeros((20, 40, 4), dtype=np.uint8)
    image[4:12, 5:7] = [255, 0, 0, 255]
    image[14:16, 20:22] = [0, 0, 255, 255]
    return image


def test_exact_composites_and_transparent_padding():
    ref = np.array([[[255, 0, 127, 128]]], dtype=np.uint8)
    got = np.array([[[0, 255, 127, 64]]], dtype=np.uint8)
    black = [128 / 255, 64 / 255, 64 * 127 / 255**2]
    white = [64 / 255, 128 / 255, 64 * 128 / 255**2]
    for margin in (0, 64):
        pad = ((margin, margin), (margin, margin), (0, 0))
        report = _compare(np.pad(ref, pad), np.pad(got, pad))
        assert report["pixels"] == report["changed_pixels"] == 1
        assert report["mean_alpha"] == 64 / 255
        assert report["mean_black_rgb"] == black
        assert report["mean_white_rgb"] == white
        assert report["mean_black"] == sum(black) / 3
        assert report["mean_white"] == sum(white) / 3
        assert report["peak"] == 128 / 255
        assert report["mean_time_residual"] is None
        assert report["frames"][0]["diff_bbox"] == [margin, margin, margin + 1, margin + 1]


def test_wrong_ink_at_one_code_of_alpha_and_hidden_rgb():
    ref = np.zeros((1, 2, 4), dtype=np.uint8)
    ref[0, 0, 3] = 1
    got = ref.copy()
    got[0, 1, :3] = 255
    assert _compare(ref, got)["peak"] == 0
    got[0, 0, 1] = 1
    report = _compare(ref, got)
    assert report["mean_alpha"] == 0
    assert report["peak"] == 1 / 255**2
    assert report["mean_black_rgb"] == report["mean_white_rgb"] == [0, 1 / 255**2, 0]
    row = report["frames"][0]
    assert row["candidate"]["rgb"] == [0, 1 / 255, 0]
    assert row["displacement"] == [0, 0]


def test_swapped_inks_with_identical_average_colour_and_shape():
    ref = np.array([[[255, 0, 0, 255], [0, 0, 255, 255]]], dtype=np.uint8)
    series = Series()
    series.add(277, ref, ref[:, ::-1])
    series.add(278, ref, ref[:, ::-1])
    series.add(279, ref, ref)
    first, hold, fixed = series.report()["frames"]
    assert first["candidate"] == first["reference"]
    assert first["mean_alpha"] == 0
    assert first["mean_black_rgb"] == first["mean_white_rgb"] == [1, 0, 1]
    assert hold["time_residual"] == 0 and fixed["time_residual"] == 0.5


def test_faint_haze_cannot_dilute_relative_error():
    ref = np.zeros((10, 10, 4), dtype=np.uint8)
    ref[0, 0] = 255
    got = ref.copy()
    got[0, 0, 3] = 127
    clean = _compare(ref, got)
    got[..., 3] |= 1
    hazy = _compare(ref, got)
    assert hazy["mean_alpha"] < clean["mean_alpha"]
    assert clean["relative_error"] == 128 / 255
    assert hazy["relative_error"] == (128 + 99) / (255 + 99) > clean["relative_error"]


def test_fully_clear_series_has_no_geometry():
    blank = np.zeros((2, 3, 4), dtype=np.uint8)
    series = Series()
    for frame in (277, 278):
        series.add(frame, blank, blank)
    report = series.report()
    assert report["pixels"] == report["peak"] == report["relative_error"] == 0
    assert report["mean_time_residual"] == 0
    assert report["frames"][0]["reference"] == {
        "ink": 0,
        "bbox": None,
        "centroid": None,
        "rgb": None,
    }
    json.dumps(report, allow_nan=False)


def test_shift_weight_halo_and_missing_dot():
    ref = _title()
    assert _compare(ref, ref)["peak"] == 0
    shifted = np.roll(ref, (-2, 3), axis=(0, 1))
    row = _compare(ref, shifted)["frames"][0]
    assert row["reference"]["bbox"] == [5, 4, 22, 16]
    assert row["candidate"]["bbox"] == [8, 2, 25, 14]
    assert row["reference"]["ink"] == row["candidate"]["ink"] == 20
    assert row["displacement"] == pytest.approx([3, -2])
    assert row["mean_alpha"] == row["peak"] == 1

    bold = ref.copy()
    bold[4:12, 7] = [255, 0, 0, 255]
    weight = _compare(ref, bold)
    assert weight["mean_alpha"] == 8 / 28
    assert weight["frames"][0]["candidate"]["ink"] == 28

    halo = ref.copy()
    halo[4:12, 7] = [255, 255, 255, 1]
    fringe = _compare(ref, halo)
    assert fringe["peak"] == 1 / 255
    assert 0 < fringe["mean_alpha"] < weight["mean_alpha"]
    assert fringe["mean_black"] > 0 and fringe["mean_white"] == 0

    missing = ref.copy()
    missing[14:16, 20:22] = 0
    dot = _compare(ref, missing)
    assert dot["mean_alpha"] == 4 / 20
    assert dot["frames"][0]["diff_bbox"] == [20, 14, 22, 16]
    assert dot["frames"][0]["candidate"]["ink"] == 16


def test_one_frame_delay_including_empty_holds():
    title = _title()
    blank = np.zeros_like(title)
    sequence = [blank, title, blank, blank, blank]
    exact, late = Series(), Series()
    for i, image in enumerate(sequence):
        exact.add(277 + i, image, image)
        late.add(277 + i, image, sequence[i - 1])
    assert exact.report()["peak_time_residual"] == 0
    report = late.report()
    rows = report["frames"]
    assert [row["time_residual"] for row in rows] == [None, 0.5, 1, 0.5, 0]
    assert report["mean_time_residual"] == 0.5
    assert report["peak_time_residual"] == 1
    assert report["worst_frame"] == 278
    assert report["worst_time_frame"] == 279
    assert report["pixels"] == report["changed_pixels"] == 40
    assert rows[1]["candidate"]["centroid"] is rows[2]["reference"]["bbox"] is None
    assert all(row["displacement"] is None for row in rows)
    assert rows[3]["diff_bbox"] is None and rows[3]["pixels"] == 0
    assert rows[3]["time_bbox"] == [5, 4, 22, 16]
    assert rows[4]["time_bbox"] is None
    json.dumps(report, allow_nan=False)


def test_sparse_spatial_and_temporal_errors_against_dense_composites():
    def channels(image):
        rgba = image / 255
        alpha = rgba[..., 3:]
        over_black = rgba[..., :3] * alpha
        return np.concatenate((alpha, over_black, over_black + (1 - alpha)), axis=2)

    rng = np.random.default_rng(255)
    series = Series()
    previous = None
    for frame in range(277, 285):
        ref, got = rng.integers(0, 256, (2, 9, 17, 4), dtype=np.uint8)
        for image in (ref, got):
            image[..., 3] *= rng.random(image.shape[:2]) < 0.2
        series.add(frame, ref, got)
        row = series.report()["frames"][-1]
        residual = channels(got) - channels(ref)
        active = (ref[..., 3] > 0) | (got[..., 3] > 0)
        means = np.abs(residual[active]).mean(axis=0)
        assert row["mean_alpha"] == pytest.approx(means[0])
        assert row["mean_black_rgb"] == pytest.approx(means[1:4])
        assert row["mean_white_rgb"] == pytest.approx(means[4:])
        assert row["peak"] == pytest.approx(np.abs(residual).max())
        if previous is not None:
            old, old_active = previous
            temporal = np.abs(residual - old).max(axis=2)[active | old_active] / 2
            assert row["time_residual"] == pytest.approx(temporal.mean())
            assert row["time_peak"] == pytest.approx(temporal.max())
        previous = residual, active


def test_reused_strided_crops_over_full_reveal_distinguish_peak_from_worst_mean():
    ref, got = np.zeros((2, 600, 810, 4), dtype=np.uint8)[:, :, 5:-5]
    series = Series()
    for frame in range(277, 361):
        ref[100:110, 300:500] = [255, 0, 0, min(255, 15 * (frame - 277))]
        got[100:110, 300:500] = ref[100:110, 300:500]
        if frame == 300:
            got[100, 300, 0] = 0
        if frame == 350:
            got[100:110, 300:500, 2] = 1
        series.add(frame, ref, got)
    report = series.report()
    assert report["count"] == 84
    assert report["peak"] == 1 and report["peak_frame"] == 300
    assert report["worst_frame"] == 350
    assert report["mean_alpha"] == 0 and report["changed_pixels"] == 2001
    assert report["mean_black_rgb"] == [1 / (83 * 2000), 0, 1 / (83 * 255)]
    assert report["frames"][300 - 277]["time_peak"] == 0.5
    assert report["frames"][301 - 277]["time_peak"] == 0.5
    json.dumps(report, allow_nan=False)


def test_invalid_pairs_do_not_advance_series():
    series = Series()
    with pytest.raises(ValueError, match="no frames"):
        series.report()
    ref = _title()
    with pytest.raises(TypeError):
        series.add(True, ref, ref)
    series.add(277, ref, ref)
    for bad in (ref[..., :3], ref.astype(float), ref[:0], ref[1:]):
        with pytest.raises(ValueError, match="RGBA"):
            series.add(278, ref, bad)
    with pytest.raises(ValueError, match="RGBA"):
        series.add(278, ref[1:], ref[1:])
    with pytest.raises(ValueError, match="consecutive"):
        series.add(279, ref, ref)
    series.add(278, ref, ref)
    assert series.report()["count"] == 2
