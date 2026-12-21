"""Exercise full-resolution scoring on short synthetic timelines."""

import json

import pytest
from PIL import Image

from experiments import take_metrics as metrics


@pytest.fixture
def pair(tmp_path, monkeypatch):
    reference, candidate = tmp_path / "reference", tmp_path / "candidate"
    reference.mkdir()
    candidate.mkdir()
    monkeypatch.setattr(metrics, "_NAMES", ("frame_0001.png", "frame_0002.png"))
    return reference, candidate


@pytest.mark.parametrize(
    "size,box,blocks",
    [
        ((640, 360), [624, 352, 640, 360], 920),
        ((1280, 720), [1264, 704, 1280, 720], 3600),
        ((1920, 1080), [1904, 1072, 1920, 1080], 8160),
    ],
)
def test_one_frame_bottom_edge_veto(pair, capsys, size, box, blocks):
    reference, candidate = pair
    width, height = size
    image = Image.new("RGB", size, (128,) * 3)
    # Exactly 5% white. Raising even one gray pixel moves the nearest-rank p95.
    image.paste((255,) * 3, (0, 0, width, height // 20))
    image.save(reference / "frame_0001.png")
    for path in (reference / "frame_0002.png", candidate / "frame_0001.png"):
        path.hardlink_to(reference / "frame_0001.png")

    # Blue +/-38 gives luma +/-4. Only the individual block should fail.
    x, y, right, bottom = box
    middle = (y + bottom) // 2
    image.paste((128, 128, 90), (x, y, right, middle))
    image.paste((128, 128, 166), (x, middle, right, bottom))
    image.save(candidate / "frame_0002.png")

    assert metrics.main([str(reference), str(candidate), "--size", f"{width}x{height}"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["size"] == list(size)
    assert report["thresholds"] == {
        "max_luma_mae": 0.025,
        "max_rgb_mae": 0.035,
        "max_tile_mae": 0.15,
        "max_temporal_mae": 0.020,
        "min_ssim": 0.92,
    }
    assert report["passed"] is report["protocol_passed"] is False
    assert report["defects"] == ["min_block_ssim"]
    assert report["worst_frame"] == report["min_block_frame"] == 2
    assert report["worst_frames"]["max_tile_mae"] == 2
    assert report["min_block_xyxy"] == report["worst_tile_xyxy"] == box
    assert report["min_block_xy"] == [x, y]
    assert report["worst_tile_channel"] == "B"
    assert report["max_tile_mae"] == 38 / 255
    area = (right - x) * (bottom - y)
    pixels = width * height
    assert report["max_rgb_mae"] == area * 38 / (pixels * 3 * 255)
    assert report["max_luma_mae"] == report["max_temporal_mae"] == area * 4 / (pixels * 255)
    c2 = (0.03 * 255) ** 2
    floor = c2 / (16 + c2)
    assert report["min_block_ssim"] == pytest.approx(floor)
    assert report["min_ssim"] == pytest.approx((blocks - 1 + floor) / blocks)
    row = report["frame_metrics"][1]
    assert row["reference_p95"] == 128 / 255
    assert row["p95"] == 132 / 255


def test_default_and_mixed_sizes(pair):
    reference, candidate = pair
    for folder in pair:
        for name in metrics._NAMES:
            (folder / name).touch()
    Image.new("RGB", (1280, 720)).save(reference / "frame_0001.png")
    with pytest.raises(metrics.InvalidTake, match=r"reference.*expected \(640, 360\)"):
        metrics.compare(reference, candidate)
    Image.new("RGB", (640, 360)).save(candidate / "frame_0001.png")
    with pytest.raises(metrics.InvalidTake, match=r"candidate.*expected \(1280, 720\)"):
        metrics.compare(reference, candidate, size=(1280, 720))


@pytest.mark.parametrize("size", [None, "1280x720", (720, 1280), (1280.0, 720), [1280, 720]])
def test_invalid_size_before_io(tmp_path, size):
    with pytest.raises(metrics.InvalidTake, match="width, height"):
        metrics.compare(tmp_path, tmp_path, size=size)


def test_hd_still_requires_complete_timeline(tmp_path):
    with pytest.raises(metrics.InvalidTake, match="frame_0096.png"):
        metrics.compare(tmp_path, tmp_path, size=(1920, 1080))


def test_keyword_only_and_strict_cli(tmp_path):
    with pytest.raises(TypeError):
        metrics.compare(tmp_path, tmp_path, (1280, 720))
    with pytest.raises(SystemExit) as error:
        metrics.main(["reference", "candidate", "--size", "800x600"])
    assert error.value.code == 2
