import pytest
from PIL import Image

from leonardo.photometry import measure_frames


def test_sorted_frames_clipped_bottom_left_and_global_exposure(tmp_path):
    image = Image.new("RGB", (6, 4), "white")
    image.paste((32, 32, 32), (0, 2, 3, 4))
    image.save(tmp_path / "frame_0002.png")
    image.save(tmp_path / "frame_0010.png")

    rows = measure_frames(tmp_path, {10: [0.5, 0.5, 2, 2], 2: [-1, -1, 0.5, 0.5]})
    assert rows == [
        {"frame": 2, "p95": 32 / 255, "clip_fraction": 0.0, "p50": 32 / 255, "global_p95": 1.0},
        {"frame": 10, "p95": 1.0, "clip_fraction": 1.0, "p50": 1.0, "global_p95": 1.0},
    ]


def test_nearest_ranks_and_inclusive_clip_threshold(tmp_path):
    image = Image.new("L", (20, 1))
    image.putdata([0] * 9 + [64] + [128] * 7 + [249, 250, 255])
    image.save(tmp_path / "frame_0001.png")
    (row,) = measure_frames(tmp_path, {1: [0, 0, 1, 1]})
    assert row["p50"] == 64 / 255
    assert row["p95"] == row["global_p95"] == 250 / 255
    assert row["clip_fraction"] == 2 / 20


def test_subpixel_box_and_rgba_luma(tmp_path):
    image = Image.new("RGBA", (4, 4), "black")
    image.putpixel((1, 0), (255, 0, 0, 128))
    image.save(tmp_path / "frame_0001.png")
    (row,) = measure_frames(tmp_path, {1: [0.3, 0.8, 0.31, 0.81]})
    assert row["p50"] == row["p95"] == 76 / 255
    assert row["clip_fraction"] == 0.0


def test_16_bit_gray_is_scaled_before_measuring(tmp_path):
    Image.new("I;16", (1, 1), 32768).save(tmp_path / "frame_0001.png")
    (row,) = measure_frames(tmp_path, {1: [0, 0, 1, 1]})
    assert row["p50"] == row["global_p95"] == 128 / 255
    assert row["clip_fraction"] == 0.0


@pytest.mark.parametrize(
    "box",
    [
        [0, 0, 1],
        [0, 0, 1, float("nan")],
        [-float("inf"), 0, 1, 1],
        [0, "0", 1, 1],
        [0.3, 0, 0.3, 1],
        [0, 0.7, 1, 0.2],
        [1, 0, 2, 1],
    ],
)
def test_invalid_or_invisible_boxes(tmp_path, box):
    with pytest.raises(ValueError, match="Frame 1"):
        measure_frames(tmp_path, {1: box})


@pytest.mark.parametrize("frame", [0, -1, True, "1"])
def test_invalid_frame_ids(tmp_path, frame):
    with pytest.raises(ValueError, match="positive integer"):
        measure_frames(tmp_path, {frame: [0, 0, 1, 1]})


def test_missing_or_mislabeled_png(tmp_path):
    boxes = {1: [0, 0, 1, 1]}
    with pytest.raises(FileNotFoundError):
        measure_frames(tmp_path, boxes)
    Image.new("RGB", (1, 1)).save(tmp_path / "frame_0001.png", format="JPEG")
    with pytest.raises(OSError):
        measure_frames(tmp_path, boxes)
