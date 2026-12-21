"""Synthetic full frames and injected local composite defects."""

import json

import pytest
from PIL import Image

from experiments.lumen_critic import assess

BOUNDS = (16, 8, 64, 40)  # Bottom left. PIL box is (16, 56, 64, 88).


def frame():
    return Image.new("RGB", (128, 96), (100, 100, 100))


def test_clean_and_static_are_flat_json():
    a = frame()
    a.paste((0, 255, 70), (0, 0, 16, 96))
    a.paste("white", (16, 56, 64, 88))
    b = a.copy()
    row = assess(a, b, BOUNDS)
    assert row["suspect_freeze"] is row["frozen_pixels"] is None
    assert row["suspicious"] is False
    assert row["rgb_mae"] == row["clipped_channels"] == row["missing_highlight_pixels"] == 0
    assert all(v is None or isinstance(v, (int, float, bool)) for v in row.values())
    assert json.loads(json.dumps(row, allow_nan=False)) == row
    static = assess(a, b, BOUNDS, previous=(a, b))
    assert static["suspect_freeze"] is static["suspicious"] is False
    assert static["reference_crop_motion"] == static["candidate_crop_motion"] == 0


def test_bottom_left_orientation_and_disjoint_means():
    a, b = frame(), frame()
    b.paste((190, 100, 100), (24, 64, 32, 72))
    row = assess(a, b, BOUNDS)
    assert row["crop_rgb_mae"] == 64 * 90 / (3 * 255 * 48 * 32)
    assert row["interior_rgb_mae"] == 64 * 90 / (3 * 255 * 44 * 28)
    assert row["background_rgb_mae"] == row["seam_rgb_mae"] == 0
    assert row["suspect_interior"] and row["suspicious"]
    flipped = assess(a, b, (16, 56, 64, 88))
    assert flipped["crop_rgb_mae"] == flipped["seam_rgb_mae"] == 0
    assert flipped["background_rgb_mae"] == 64 * 90 / (3 * 255 * (128 * 96 - 48 * 32))
    assert flipped["suspect_background"]
    assert flipped["rgb_mae"] == pytest.approx(row["rgb_mae"])


@pytest.mark.parametrize(
    "line", [(15, 64, 16, 72), (63, 64, 64, 72), (24, 56, 32, 57), (24, 88, 32, 89)]
)
def test_thin_seam_on_either_side_of_cut(line):
    a, b = frame(), frame()
    b.paste((100, 110, 100), line)
    row = assess(a, b, BOUNDS)
    assert row["rgb_mae"] < 0.00001
    assert row["interior_rgb_mae"] == 0
    assert row["seam_segment_peak"] == 10 / 255
    assert row["suspect_seam"] and row["suspicious"]


@pytest.mark.parametrize("red", [135, 155])
def test_shifted_patch_and_wrong_vertical_placement(red):
    a = frame()
    a.paste((red, 120, 100), (24, 64, 40, 80))
    for y in (64, 8):
        b = frame()
        b.paste((red, 120, 100), (25, y, 41, y + 16))
        row = assess(a, b, BOUNDS)
        assert row["suspect_wrong_crop"] and row["suspicious"]
        assert row["suspect_background"] == (y == 8)


def test_missing_glint_even_with_replacement_and_equal_histograms():
    a, b = frame(), frame()
    a.putpixel((40, 60), (245,) * 3)
    b.putpixel((42, 60), (245,) * 3)
    assert a.histogram() == b.histogram()
    row = assess(a, b, BOUNDS)
    assert row["missing_highlight_pixels"] == 1
    assert row["suspect_missing_highlight"] and row["suspicious"]
    assert not row["suspect_clipping"]


def test_clipped_channels_at_both_rails_without_large_luma_change():
    a, b = frame(), frame()
    a.putpixel((40, 60), (245, 8, 0))
    b.putpixel((40, 60), (255, 0, 0))
    row = assess(a, b, BOUNDS)
    assert row["clipped_channels"] == 2
    assert row["suspect_clipping"] and row["suspicious"]
    assert not row["suspect_crop"]


def test_local_freeze_despite_motion_elsewhere_and_equal_luma():
    prior = frame()
    a, b = frame(), frame()
    a.paste((140, 80, 100), (24, 64, 32, 72))
    assert a.convert("L").tobytes() == prior.convert("L").tobytes()
    for current in (a, b):
        current.paste("white", (0, 0, 128, 48))
    previous = (prior, prior.copy())
    assert not assess(a, a.copy(), BOUNDS, previous)["suspicious"]
    row = assess(a, b, BOUNDS, previous)
    assert row["reference_crop_motion"] == 64 * 40 / (255 * 48 * 32)
    assert row["candidate_crop_motion"] == 0
    assert row["frozen_pixels"] == 64
    assert row["suspect_freeze"] and row["suspicious"]


def test_small_freeze_across_tile_boundary_and_low_level_noise():
    a, b = frame(), frame()
    a.paste((102, 99, 100), (0, 0, 128, 96))
    assert not assess(a, b, BOUNDS, (b, b))["suspicious"]
    a.paste((124, 100, 100), (30, 62, 34, 66))
    row = assess(a, b, BOUNDS, (b, b))
    assert row["frozen_pixels"] == 16
    assert row["suspect_freeze"] and row["suspicious"]


def test_frame_edges_and_tiny_bounds():
    a, b = frame(), frame()
    b.putpixel((0, 95), (150, 100, 100))
    full = assess(a, b, (0, 0, 128, 96))
    assert full["seam_rgb_mae"] == full["background_rgb_mae"] == 0
    assert full["interior_rgb_mae"] == full["rgb_mae"]
    tiny = assess(a, b, (0, 0, 1, 1))
    assert tiny["background_rgb_mae"] == tiny["interior_rgb_mae"] == 0
    assert tiny["crop_rgb_mae"] == 50 / (3 * 255)


@pytest.mark.parametrize(
    "bounds", [(-1, 0, 2, 3), (1, 1, 1, 2), (0, 0, 128, 97), (0.5, 1, 2, 3), (1, 2, 3)]
)
def test_invalid_bounds(bounds):
    with pytest.raises(ValueError, match="bounds"):
        assess(frame(), frame(), bounds)


def test_invalid_images_and_history():
    a = frame()
    for bad in (a.convert("RGBA"), a.resize((96, 128))):
        with pytest.raises(ValueError, match="RGB"):
            assess(a, bad, BOUNDS)
        with pytest.raises(ValueError, match="RGB"):
            assess(a, a, BOUNDS, (bad, a))
    with pytest.raises(ValueError, match="previous"):
        assess(a, a, BOUNDS, (a,))
