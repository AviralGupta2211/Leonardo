import json

import pytest
from PIL import Image

from leonardo.evaluation import ArtifactError
from leonardo.studio.images import compare, observe

SIZE = (96, 54)


def scene(x=0, background=72, subject=184):
    image = Image.new("RGB", SIZE, (background,) * 3)
    image.paste((subject,) * 3, (8 + x, 16, 40 + x, 40))
    return image


def sequence(folder, *images):
    folder.mkdir(exist_ok=True)
    for i, image in enumerate(images, 1):
        image.save(folder / f"frame_{i:04d}.png")
    return folder


def check_json(report):
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert report["passed"] is (not report["defects"])
    assert all(isinstance(name, str) for name in report["defects"])
    assert 0 <= report["p95"] <= 1
    assert 1 <= report["worst_frame"] <= report["frames"]


def test_median_of_per_frame_nearest_ranks_in_display_luma(tmp_path):
    frames = []
    for level in (120, 140):
        image = Image.new("RGBA", (20, 1), (80, 80, 80, 255))
        image.paste((level, level, level, 120), (10, 0, 19, 1))
        image.putpixel((19, 0), (249, 249, 249, 255))
        frames.append(image)
    report = observe(sequence(tmp_path, *frames), 2, (20, 1))
    check_json(report)
    assert report["passed"]
    assert report["p95"] == pytest.approx(130 / 255)
    assert report["min_p95"] == 120 / 255
    assert report["max_p95"] == 140 / 255


@pytest.mark.parametrize(
    "image, defect",
    [
        (Image.new("RGB", SIZE, "gray"), "blank"),
        (scene(background=12, subject=44), "dark"),
        (scene(background=205, subject=248), "bright"),
        (scene(background=6, subject=72), "dark"),
        (scene(background=242, subject=228), "bright"),
        (scene(background=5), "dark"),
    ],
)
def test_still_frames_are_checked_even_when_motion_is_optional(tmp_path, image, defect):
    report = observe(sequence(tmp_path, image, image), 2, SIZE, moving=False)
    check_json(report)
    assert report["defects"] == [defect]


def test_clipped_highlights_below_the_p95_cutoff(tmp_path):
    image = scene()
    image.paste((250,) * 3, (0, 0, 16, 14))
    report = observe(sequence(tmp_path, image, image), 2, SIZE, moving=False)
    assert report["p95"] == 184 / 255
    assert report["defects"] == ["bright"]
    assert report["max_white_clip"] == 224 / (96 * 54)


def test_single_blank_frame_cannot_hide_in_the_median(tmp_path):
    frames = [scene(x) for x in range(5)]
    frames[2] = Image.new("RGB", SIZE, "black")
    report = observe(sequence(tmp_path, *frames), 5, SIZE)
    check_json(report)
    assert report["p95"] == 184 / 255
    assert {"blank", "dark"} <= set(report["defects"])
    assert report["worst_frame"] == 3


def test_motion_check_uses_decoded_pixels_and_allows_intentional_holds(tmp_path):
    frames = sequence(tmp_path, scene(), scene(1), scene(1).convert("RGBA"), scene(2))
    report = observe(frames, 4, SIZE)
    assert report["defects"] == ["frozen"]
    assert report["repeated_frames"] == [3]
    assert report["worst_frame"] == 3
    assert observe(frames, 4, SIZE, moving=False)["passed"]


def test_distinguish_sparse_noise_from_gradual_change(tmp_path):
    frames = []
    for i in range(5):
        image = scene()
        image.paste((72 + i,) * 3, (0, 0, 10, 10))
        frames.append(image)
    sequence(tmp_path, *frames[:2])
    frozen = observe(tmp_path, 2, SIZE)
    assert frozen["defects"] == ["frozen"] and not frozen["repeated_frames"]
    assert observe(tmp_path, 2, SIZE, moving=False)["passed"]

    report = observe(sequence(tmp_path, *frames), 5, SIZE)
    assert report["passed"]
    assert report["max_change"] < report["thresholds"]["min_drift"] < report["max_drift"]


def test_flash_and_repeated_frames_located_independently(tmp_path):
    still = scene()
    flash = scene(background=150)
    report = observe(sequence(tmp_path, still, still, flash, still, still), 5, SIZE)
    assert report["defect_frames"] == {"temporal": 3, "frozen": 2}
    assert report["worst_frame"] == 3


@pytest.mark.parametrize(
    "offsets, expected",
    [
        ([0, 1, 2, 3, 4], None),
        ([0, 40, 0], 2),
        ([0, 1, 40], 3),
        ([0, 1, 40, 41, 42], 3),
        ([0, 0, 40, 0, 0], 3),
    ],
)
def test_temporal_jumps_and_returns(tmp_path, offsets, expected):
    folder = sequence(tmp_path, *(scene(x) for x in offsets))
    report = observe(folder, len(offsets), SIZE, moving=False)
    check_json(report)
    if expected is None:
        assert report["passed"] and report["median_change"] > 0
    else:
        assert report["defects"] == ["temporal"]
        assert report["worst_frame"] == expected


@pytest.mark.parametrize("fault", ["stale", "extra", "missing", "size", "mode", "crc"])
def test_integrity_checks_apply_to_both_inputs(tmp_path, fault):
    good = sequence(tmp_path / "good", scene(), scene(1))
    bad = sequence(tmp_path / "bad", scene(), scene(1))
    path = bad / "frame_0002.png"
    if fault == "stale":
        path.rename(bad / "frame_0003.png")
    elif fault == "extra":
        scene().save(bad / "frame_0000.PNG")
    elif fault == "missing":
        path.unlink()
    elif fault == "size":
        scene().resize((95, 54)).save(path)
    elif fault == "mode":
        scene().convert("L").save(path)
    else:
        # Pillow alone can still decode a frame with a damaged IEND CRC.
        path.write_bytes(path.read_bytes()[:-1] + b"\x00")
    with pytest.raises(ArtifactError, match="frame_"):
        observe(bad, 2, SIZE)
    with pytest.raises(ArtifactError, match="frame_"):
        compare(good, bad, 2, SIZE)
    with pytest.raises(ArtifactError, match="frame_"):
        compare(bad, good, 2, SIZE)


@pytest.mark.parametrize(
    "count, size", [(1, SIZE), (241, SIZE), (True, SIZE), (2, (1, 0)), (2, None)]
)
def test_invalid_shot_settings(tmp_path, count, size):
    with pytest.raises(ValueError):
        observe(tmp_path, count, size)


def test_identical_and_slightly_different_matched_renders(tmp_path):
    reference = sequence(tmp_path / "ref", scene(), scene(1), scene(2))
    exact = compare(reference, reference, 3, SIZE)
    check_json(exact)
    assert exact["passed"] and exact["visual_review_required"]
    assert exact["mean_ssim"] == exact["min_ssim"] == 1
    assert exact["max_luma_mae"] == exact["max_temporal_mae"] == exact["max_tile_mae"] == 0
    candidate = sequence(tmp_path / "candidate", *(scene(x, 73, 185) for x in range(3)))
    close = compare(reference, candidate, 3, SIZE)
    check_json(close)
    assert close["passed"]
    assert close["p95"] == 185 / 255 and close["reference_p95"] == 184 / 255
    assert close["mean_luma_mae"] == pytest.approx(1 / 255)
    assert close["max_temporal_mae"] == 0


def test_local_error_in_one_frame_including_partial_edge_tile(tmp_path):
    original = Image.new("RGB", (194, 110), "gray")
    damaged = original.copy()
    damaged.paste("white", (192, 96, 194, 110))
    reference = sequence(tmp_path / "ref", *([original] * 5))
    candidate = sequence(tmp_path / "candidate", original, original, damaged, original, original)
    report = compare(reference, candidate, 5, original.size)
    check_json(report)
    assert report["defects"] == ["max_tile_mae"]
    assert report["max_tile_mae"] > report["thresholds"]["max_tile_mae"]
    assert report["worst_frame"] == 3
    assert report["worst_tile_xyxy"] == [192, 96, 194, 110]


def test_bad_first_frame_is_distinct_from_the_transition_out_of_it(tmp_path):
    image = scene()
    lighter = scene(background=104, subject=216)
    reference = sequence(tmp_path / "ref", image, image, image)
    candidate = sequence(tmp_path / "candidate", lighter, image, image)
    report = compare(reference, candidate, 3, SIZE)
    assert "max_luma_mae" in report["defects"]
    assert report["worst_frame"] == 1
    assert report["worst_frames"]["max_temporal_mae"] == 2


def test_equal_luma_does_not_hide_colour_changes(tmp_path):
    red = Image.new("RGB", SIZE, (255, 0, 0))
    green = Image.new("RGB", SIZE, (0, 130, 0))
    reference = sequence(tmp_path / "ref", red, red)
    candidate = sequence(tmp_path / "candidate", green, green)
    report = compare(reference, candidate, 2, SIZE)
    assert report["max_luma_mae"] == 0 and report["min_ssim"] == 1
    assert "max_rgb_mae" in report["defects"]


def test_structure_detects_inverted_low_contrast_detail(tmp_path):
    a = Image.new("RGB", SIZE, (100,) * 3)
    b = Image.new("RGB", SIZE, (106,) * 3)
    for x in range(0, SIZE[0], 2):
        a.paste((106,) * 3, (x, 0, x + 1, SIZE[1]))
        b.paste((100,) * 3, (x, 0, x + 1, SIZE[1]))
    reference = sequence(tmp_path / "ref", a, a)
    candidate = sequence(tmp_path / "candidate", b, b)
    report = compare(reference, candidate, 2, SIZE)
    assert report["defects"] == ["min_ssim"]
    c2 = (0.03 * 255) ** 2
    assert report["mean_ssim"] == pytest.approx((c2 - 18) / (c2 + 18))


def test_temporal_error_preserves_direction_at_every_transition(tmp_path):
    a = scene()
    b = scene(background=76, subject=188)
    reference = sequence(tmp_path / "ref", a, a, b, b)
    candidate = sequence(tmp_path / "candidate", b, b, a, a)
    report = compare(reference, candidate, 4, SIZE)
    check_json(report)
    assert report["defects"] == ["max_temporal_mae"]
    assert report["max_temporal_mae"] == pytest.approx(8 / 255)
    assert report["mean_temporal_mae"] == pytest.approx(8 / 255 / 3)
    assert report["worst_frame"] == 3


def test_temporal_error_does_not_saturate_at_one(tmp_path):
    black = Image.new("RGB", SIZE, "black")
    white = Image.new("RGB", SIZE, "white")
    reference = sequence(tmp_path / "ref", black, white)
    candidate = sequence(tmp_path / "candidate", white, black)
    report = compare(reference, candidate, 2, SIZE)
    check_json(report)
    assert report["max_temporal_mae"] == 2


def test_local_structure_cannot_hide_in_frame_average(tmp_path):
    marks = []
    for sign in (-1, 1):
        root = tmp_path / str(sign)
        root.mkdir()
        img = Image.new("RGB", (256, 144), (103, 103, 103))
        for row in range(16):
            for col in range(16):
                value = 103 + sign * (3 if col % 2 else -3)
                img.putpixel((col, row), (value,) * 3)
        for frame in (1, 2):
            img.save(root / f"frame_{frame:04}.png")
        marks.append(root)
    report = compare(*marks, 2, (256, 144))
    assert report["min_ssim"] > 0.99
    assert report["min_block_ssim"] < 0.54 and report["min_block_xy"] == [0, 0]
    assert not report["protocol_passed"]
