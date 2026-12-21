"""Synthetic same-shot controls only. No render or saved take required."""

import json
from math import sqrt

import pytest

from experiments.lumen_risk import recommend


def pilot(n, frame=1, **metrics):
    return {
        "frame": frame,
        "samples": n,
        "max_tile_mae": 0.01,
        "min_block_ssim": 0.99,
        "rgb_mae": 0.002,
        "ssim": 0.999,
        **metrics,
    }


def test_predicts_unseen_count_before_synthetic_holdout():
    def tile(n):
        return 0.21 * sqrt(4 / n)

    rows = [pilot(n, max_tile_mae=tile(n)) for n in (4, 8)]
    result = recommend(rows, [32, 16, 12, 8, 4])
    assert result["samples"] == 16
    assert tile(12) > 0.8 * 0.15 >= tile(16)
    assert result["confidence"] == "low"
    assert "Extrapolating" in " ".join(result["reasons"])
    assert "passed" not in result
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_same_last_error_but_slower_decay_needs_more_samples():
    def select(exponent):
        rows = [pilot(n, max_tile_mae=0.1395 * (8 / n) ** exponent) for n in (2, 4, 8)]
        return recommend(rows, [8, 16, 32])

    assert select(0.5)["samples"] == 16
    slow = select(0.125)
    assert slow["samples"] == 32
    assert slow["diagnostics"]["candidates"][-1]["decay"] == pytest.approx(0.125)


def test_interpolation_tracks_slow_improvement_across_widely_spaced_pilots():
    rows = [pilot(4, max_tile_mae=0.15), pilot(64, max_tile_mae=0.1125)]
    result = recommend(rows, [16, 32, 64])
    assert result["diagnostics"]["candidates"][0]["ratio"] == pytest.approx(sqrt(0.75))
    assert result["samples"] == 64


def test_one_frame_needs_more_samples_despite_good_global_means():
    rows = [pilot(n, f) for f in (1, 10, 40) for n in (4, 8)]
    rows.extend(pilot(n, 75, min_block_ssim=1 - 0.1 * sqrt(8 / n)) for n in (4, 8))
    result = recommend(rows, [4, 8, 16, 32])
    assert result["samples"] == 32
    assert result["diagnostics"]["frames"] == 4
    assert all(item["frame"] == 75 for item in result["diagnostics"]["candidates"])


@pytest.mark.parametrize(
    "metric,value,limit_ratio",
    [
        ("max_tile_mae", 0.135, 0.9),
        ("min_block_ssim", 0.9, 1.25),
        ("rgb_mae", 0.035, 1.0),
        ("ssim", 0.92, 1.0),
    ],
)
def test_single_frame_plateau_vetoes_otherwise_easy_shot(metric, value, limit_ratio):
    rows = [pilot(n, f) for f in range(1, 6) for n in (4, 8, 16)]
    easy = recommend(rows, [4, 8, 16, 32])
    assert easy["samples"] == 4
    assert easy["confidence"] == "moderate"
    rows.extend(pilot(n, 80, **{metric: value}) for n in (4, 8, 16))
    result = recommend(rows, [4, 8, 16, 32])
    assert result["samples"] is None
    for item in result["diagnostics"]["candidates"]:
        assert (item["frame"], item["metric"]) == (80, metric)
        assert item["ratio"] == pytest.approx(limit_ratio)


def test_late_reversal_and_duplicate_seeds_cannot_hide_a_bad_block():
    rows = [pilot(4, min_block_ssim=0.89), pilot(8), pilot(16), pilot(16, min_block_ssim=0.91)]
    result = recommend(rows, [8, 16, 64])
    assert result["samples"] is None
    assert "Non-monotonic" in " ".join(result["reasons"])
    assert result["diagnostics"]["candidates"][-1]["decay"] == 0
    assert result == recommend(rows[::-1], [64, 16, 8, 8])


def test_lucky_zero_does_not_erase_earlier_error():
    rows = [pilot(4, max_tile_mae=0.21), pilot(8, max_tile_mae=0)]
    assert recommend(rows, [8, 16])["samples"] == 16


def test_uneven_coverage_no_backcast_or_long_range_forecast():
    rows = [pilot(2), pilot(4), pilot(8, 2), pilot(16, 2)]
    assert recommend(rows, [4, 32])["samples"] is None
    assert recommend(rows, [4, 16, 32])["samples"] == 16
    assert recommend(rows[:-1], [8, 16])["samples"] is None
    assert recommend([pilot(8), pilot(8)], [8])["samples"] is None
    assert recommend([pilot(1), pilot(2), pilot(16, 2), pilot(32, 2)], [16])["samples"] is None
    assert recommend([], [8])["samples"] is None


@pytest.mark.parametrize(
    "bad",
    [
        {},
        pilot(True),
        pilot(0),
        pilot(8, frame=1.5),
        pilot(8, max_tile_mae=float("nan")),
        pilot(8, ssim=float("inf")),
        pilot(8, min_block_ssim=1.01),
        pilot(8, rgb_mae=-0.1),
    ],
)
def test_bad_control_cannot_be_silently_dropped(bad):
    result = recommend([pilot(4), pilot(8), bad], [4, 8])
    assert result["samples"] is None
    assert result["reasons"]
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("options", [[], [0, 4], [True], [4.5]])
def test_invalid_options(options):
    assert recommend([pilot(4), pilot(8)], options)["samples"] is None
