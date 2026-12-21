"""Synthetic card comparisons, with no render or external assets."""

import hashlib
import json

import pytest
from PIL import Image, ImageFile

from experiments import cards_metrics as cards


@pytest.fixture
def pair(tmp_path):
    a, b = tmp_path / "private-reference", tmp_path / "private-candidate"
    a.mkdir()
    b.mkdir()
    return a, b, tmp_path / "receipt.json"


def run(pair, frames):
    return cards.main([*map(str, pair), "--height", "360", "--frames", frames])


def test_sparse_local_error_and_receipt(pair):
    a, b, out = pair
    gray = Image.new("RGB", (640, 360), (128,) * 3)
    for folder in (a, b):
        gray.save(folder / "frame_0001.png")
        gray.save(folder / "frame_0002.png")
        (folder / "frame_0096.png").write_bytes(b"unselected")
    gray.paste((128, 128, 188), (624, 352, 640, 360))
    gray.save(b / "frame_0002.png")
    assert run(pair, "2,1") == 0
    data = out.read_text()
    assert "private-" not in data and str(out.parent) not in data
    result = json.loads(data)
    assert result["size"] == [640, 360]
    assert result["scoring"] == "unscored_sparse"
    assert result["passed"] is result["protocol_passed"] is None
    assert result["temporal_pairs"] == 0
    assert result["mean_temporal_mae"] is result["max_temporal_mae"] is None
    assert result["frame_numbers"] == [1, 2]
    assert [row["temporal_mae"] for row in result["frame_metrics"]] == [None, None]
    assert result["mean_rgb_mae"] == 128 * 60 / (2 * 3 * 640 * 360 * 255)
    assert result["max_tile_mae"] == 60 / 255
    assert result["worst_tile_channel"] == "B"
    assert result["worst_tile_xyxy"] == result["min_block_xyxy"] == [624, 352, 640, 360]
    assert result["min_block_frame"] == result["worst_frames"]["max_tile_mae"] == 2
    assert result["min_block_ssim"] < result["min_ssim"] < result["mean_ssim"]
    for arm, folder in (("reference", a), ("candidate", b)):
        assert result["png_sha256"][arm] == [
            hashlib.sha256((folder / f"frame_{n:04}.png").read_bytes()).hexdigest() for n in (1, 2)
        ]
    assert result["timings"]["wall_s"] >= result["timings"]["verify_decode_s"] >= 0
    assert run(pair, "1") == 2
    assert out.read_text() == data


def test_sobel_separates_displaced_edge_and_color_bias():
    a = Image.new("RGB", (10, 8), (150,) * 3)
    a.paste((50,) * 3, (0, 0, 5, 8))
    b = a.copy()
    b.paste((50,) * 3, (5, 1, 6, 7))
    shift = cards._diagnostic(a, b)
    assert shift["edge"]["pixels"] == 12
    assert shift["edge"]["abs_rgb_sum_codes"] == 6 * 3 * 100
    assert shift["edge"]["signed_rgb_mean_codes"] == [-50] * 3
    assert shift["interior"]["rgb_mae"] == 0
    assert shift["edge_error_fraction"] == 1

    b = Image.new("RGB", a.size, (153, 148, 150))
    b.paste((53, 48, 50), (0, 0, 5, 8))
    for ref, cand in (
        (a, b),
        (a.transpose(Image.Transpose.TRANSPOSE), b.transpose(Image.Transpose.TRANSPOSE)),
    ):
        bias = cards._diagnostic(ref, cand)
        assert bias["signed_rgb_mean_codes"] == [3, -2, 0]
        assert bias["interior"]["signed_rgb_mean_codes"] == [3, -2, 0]
        assert bias["edge_error_fraction"] == bias["edge_pixel_fraction"] == 12 / 80
        assert bias["edge"]["rgb_mae"] == bias["interior"]["rgb_mae"] == 5 / (3 * 255)


def test_sobel_inclusive_threshold_both_directions():
    # A vertical step of 16 codes gives a horizontal Sobel response of 64.
    for step, pixels in ((15, 0), (-15, 0), (16, 6), (-16, 6)):
        ref = Image.new("RGB", (6, 5), (100,) * 3)
        ref.paste((100 + step,) * 3, (3, 0, 6, 5))
        assert cards._edges(ref).histogram()[255] == pixels


def test_changed_or_non_rgb_input_leaves_no_receipt(pair, monkeypatch):
    a, b, out = pair
    name = "frame_0001.png"
    rgb = Image.new("RGB", (640, 360))
    rgb.save(a / name)
    rgb.convert("RGBA").save(b / name)
    assert run(pair, "1") == 2
    assert not out.exists()
    rgb.save(b / name)
    read = cards.take._read

    def replace_after_read(path, size):
        image = read(path, size)
        if path == b / name:
            path.write_bytes(b"changed before hashing")
        return image

    monkeypatch.setattr(cards.take, "_read", replace_after_read)
    assert run(pair, "1") == 2
    assert not out.exists()


def test_single_flat_frame_and_invalid_inputs(pair, monkeypatch):
    a, b, out = pair
    for selection in ("", "0", "97", "1,1", "1,", "1,-2", "full", "1"):
        assert run(pair, selection) == 2
        assert not out.exists()
    for folder in (a, b):
        Image.new("RGB", (640, 360), "white").save(folder / "frame_0048.png")
    with pytest.raises(ValueError):
        cards.compare(a, b, height=720, frames="48")
    with monkeypatch.context() as patch:
        patch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)
        assert run(pair, "48") == 2
    assert not out.exists()
    assert run(pair, "48") == 0
    result = json.loads(out.read_text())
    row = result["frame_metrics"][0]
    assert row["frame"] == 48
    assert row["diagnostic"]["edge"]["pixels"] == 0
    assert row["diagnostic"]["edge"]["rgb_mae"] is None
    assert row["diagnostic"]["edge_error_fraction"] is None
    assert result["mean_signed_rgb_codes"] == [0, 0, 0]


def test_full_timeline_signed_reversal(pair, monkeypatch):
    # Exercise the real timeline, PNG reader and pixel limits on tiny frames.
    a, b, out = pair
    size = (32, 18)
    monkeypatch.setitem(cards._SIZES, 360, size)
    for frame in range(1, 97):
        name = f"frame_{frame:04}.png"
        code = {95: 131, 96: 125}.get(frame, 128)
        Image.new("RGB", size, (128,) * 3).save(a / name)
        Image.new("RGB", size, (code,) * 3).save(b / name)
    extra = b / "extra.PNG"
    extra.write_bytes(b"")
    assert run(pair, "full") == 2
    assert not out.exists()
    extra.unlink()
    assert run(pair, "full") == 0
    result = json.loads(out.read_text())
    assert result["scoring"] == "full_pixel_limits"
    assert result["temporal_pairs"] == 95
    assert result["passed"] is result["protocol_passed"] is False
    assert result["defects"] == ["max_temporal_mae"]
    assert result["worst_frame"] == 96
    assert result["max_temporal_mae"] == 6 / 255
    assert result["mean_temporal_mae"] == pytest.approx(9 / (255 * 95))
    rows = result["frame_metrics"]
    assert rows[0]["temporal_mae"] is None
    assert rows[-1]["diagnostic"]["signed_rgb_mean_codes"] == [-3] * 3
    assert result["mean_signed_rgb_codes"] == [0, 0, 0]
