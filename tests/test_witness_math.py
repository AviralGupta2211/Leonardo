"""Tiny synthetic frames only. No renderer or external image files."""

import json
from math import nextafter

import pytest
from PIL import Image

from experiments import rescue_metric, take_metrics
from experiments.witness_math import measure


def gray(size, value=128):
    return Image.new("RGB", size, (value,) * 3)


def test_identical_images_have_no_persistent_block():
    x = gray((17, 8))
    result = measure(x, x, x)
    assert json.loads(json.dumps(result, allow_nan=False)) == {
        "signed_mse": 0,
        "mse_xa": 0,
        "mse_xb": 0,
        "noise_floor": 0,
        "blocks": 2,
        "failures_xa": 0,
        "failures_xb": 0,
        "failures_ab": 0,
        "failures_both": 0,
        "failures_both_with_agreement": 0,
        "worst_persistent_xyxy": None,
        "worst_persistent_ssim": None,
    }


def test_signed_product_across_pixels_and_channels_can_be_negative():
    x = Image.frombytes("RGB", (2, 1), bytes([255, 20, 0, 0, 128, 0]))
    a = Image.frombytes("RGB", (2, 1), bytes([255, 0, 0, 0, 0, 0]))
    b = Image.frombytes("RGB", (2, 1), bytes([0, 30, 0, 0, 255, 0]))
    result = measure(x, a, b)
    scale = 6 * 255**2
    assert result["signed_mse"] == (20 * -10 + 128 * -127) / scale
    assert result["mse_xa"] == (20**2 + 128**2) / scale
    assert result["mse_xb"] == (255**2 + 10**2 + 127**2) / scale
    assert result["noise_floor"] == (2 * 255**2 + 30**2) / (2 * scale)


def test_disjoint_failures_and_control():
    x = gray((32, 16))
    a, b = x.copy(), x.copy()
    a.paste((0, 0, 0), (0, 0, 16, 16))
    b.paste((0, 0, 0), (16, 0, 32, 16))
    result = measure(x, a, b)
    assert result["signed_mse"] == 0
    assert result["failures_xa"] == result["failures_xb"] == 1
    assert result["failures_ab"] == 2
    assert result["failures_both"] == 0
    assert result["worst_persistent_xyxy"] is None
    assert result["worst_persistent_ssim"] is None


def test_partial_corner_counts_once_and_uses_actual_pixel_area():
    a = gray((19, 21), 0)
    x = a.copy()
    box = [16, 16, 19, 21]
    x.paste((255,) * 3, box)
    result = measure(x, a, a)
    assert result["signed_mse"] == result["mse_xa"] == result["mse_xb"] == 15 / (19 * 21)
    assert result["noise_floor"] == result["failures_ab"] == 0
    assert result["blocks"] == 4
    assert result["failures_both_with_agreement"] == 1
    assert result["failures_xa"] == result["failures_xb"] == result["failures_both"] == 1
    assert result["worst_persistent_xyxy"] == box
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_luma_threshold_and_partial_row_match_take_metrics():
    x = gray((32, 24))
    a = x.copy()
    # Equal mean, different population variance. +/-2 passes, +/-3 fails.
    for left, delta in ((0, 2), (16, 3)):
        a.paste((128 - delta,) * 3, (left, 16, left + 16, 20))
        a.paste((128 + delta,) * 3, (left, 20, left + 16, 24))
    # A chromatic change with unchanged Pillow luma must pass.
    a.paste((255, 88, 0), (0, 0, 16, 16))
    row, _ = take_metrics._measure(1, a, x, None)
    result = measure(x, a, a)
    assert result["failures_both"] == 1
    assert result["worst_persistent_xyxy"] == row["min_block_xyxy"] == [16, 16, 32, 24]
    assert result["worst_persistent_ssim"] == row["min_block_ssim"]


def test_exact_ssim_floor_passes_for_all_three_pairs(monkeypatch):
    # Isolate the comparison at adjacent floats without rounding image codes.
    scores = [0.92, nextafter(0.92, 0)]
    monkeypatch.setattr(rescue_metric, "scores", lambda left, right: scores)
    x = gray((32, 16))
    result = measure(x, x, x)
    assert result["failures_xa"] == result["failures_xb"] == 1
    assert result["failures_ab"] == result["failures_both"] == 1
    assert result["failures_both_with_agreement"] == 0
    assert result["worst_persistent_xyxy"] == [16, 0, 32, 16]


def test_worst_uses_better_score_then_row_major_order_and_is_symmetric():
    x = gray((32, 32))
    a, b = x.copy(), x.copy()
    # Top left has the lowest individual score. The other two failing
    # blocks are worse against both references together and tie each other.
    for box, ca, cb in [
        ((0, 0, 16, 16), 0, 64),
        ((16, 0, 32, 16), 40, 32),
        ((0, 16, 16, 32), 32, 40),
    ]:
        a.paste((ca,) * 3, box)
        b.paste((cb,) * 3, box)
    result = measure(x, a, b)
    assert result["failures_both"] == 3
    assert result["worst_persistent_xyxy"] == [16, 0, 32, 16]
    box = result["worst_persistent_xyxy"]
    row, _ = take_metrics._measure(1, a.crop(box), x.crop(box), None)
    assert result["worst_persistent_ssim"] == row["min_block_ssim"]
    swapped = measure(x, b, a)
    assert swapped == {**result, "mse_xa": result["mse_xb"], "mse_xb": result["mse_xa"]}


@pytest.mark.parametrize("bad", [gray((2, 1)), Image.new("L", (1, 1))])
def test_requires_nonempty_aligned_rgb(bad):
    valid = gray((1, 1))
    with pytest.raises(ValueError):
        measure(valid, bad, valid)


def test_rejects_empty_images():
    empty = gray((0, 1))
    with pytest.raises(ValueError):
        measure(empty, empty, empty)
