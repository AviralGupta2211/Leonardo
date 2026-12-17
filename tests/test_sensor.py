"""Check lens scans with exhaustive integer fits, pinhole cameras and synthetic PNGs."""

import math
from itertools import combinations, pairwise

import pytest
from PIL import Image

from leonardo.studio.sensor import check_projection, expand, offsets, validate_reuse


def assert_scan(scan, frames, radius):
    assert len(scan) == frames
    assert all(type(x) is int for x in scan)
    assert (scan[0], scan[-1]) == (-radius, radius)
    assert all(a < b for a, b in pairwise(scan))


@pytest.mark.parametrize(
    "radius, frames", [(r, f) for r in range(1, 9) for f in range(2, 2 * r + 2)]
)
def test_offsets_attain_brute_force_minimum_for_every_feasible_length(radius, frames):
    # At 45% speed each 32 pixels contributes 1.008 pixels of radius.
    scan = offsets(32 * radius, frames, 0.45)
    assert_scan(scan, frames, radius)

    # Scale the cubic 2 * (3t² - 2t³) - 1 by n³ for exact integer costs.
    n = frames - 1
    scale = n**3
    targets = [radius * (6 * i**2 * n - 4 * i**3 - scale) for i in range(1, n)]

    def error(interior):
        return sum((x * scale - y) ** 2 for x, y in zip(interior, targets, strict=True))

    candidates = combinations(range(-radius + 1, radius), frames - 2)
    assert error(scan[1:-1]) == min(map(error, candidates))


@pytest.mark.parametrize(
    "width, speed, radius",
    [(256, 0.2, 4), (640, 0.5, 22), (1280, 1.0, 90), (1920, 1.0, 134), (4096, 2.0, 573)],
)
def test_offsets_are_repeatable_and_symmetric_across_studio_frame_counts(width, speed, radius):
    for frames in range(2, min(240, 2 * radius + 1) + 1):
        scan = offsets(width, frames, speed)
        assert_scan(scan, frames, radius)
        assert scan == [-x for x in reversed(scan)]
        assert scan == offsets(width, frames, speed)


def test_offsets_round_half_pixel_ties_to_even_after_subtracting_frame_index():
    # The first interior targets after subtraction are -6.5 and -17.5.
    assert offsets(256, 5, 0.45) == [-8, -5, 0, 5, 8]
    assert offsets(256, 5, 1.35) == [-24, -17, 0, 17, 24]


def test_offsets_require_one_pixel_per_transition():
    assert offsets(256, 9, 0.2) == list(range(-4, 5))
    with pytest.raises(ValueError, match="one pixel"):
        offsets(256, 10, 0.2)
    with pytest.raises(ValueError, match="one pixel"):
        offsets(256, 240, 1.0)


def perspective(width, height, cx, cy, focal=320):
    """First two projection rows from a focal length and principal point in pixels."""
    return [
        [2 * focal / width, 0, 1 - 2 * cx / width, 0],
        [0, 2 * focal / height, 1 - 2 * cy / height, 0],
    ]


@pytest.mark.parametrize("width, border, focal", [(256, 0, 137), (320, 17, 500), (4096, 573, 3800)])
def test_projection_matches_every_horizontal_crop_of_an_off_axis_camera(width, border, focal):
    height = width * 9 // 16
    large = width + 2 * border
    cx, cy = large / 2 + 3.25, height / 2 - 2.5
    atlas = perspective(large, height, cx, cy, focal)
    for left in range(2 * border + 1):
        view = perspective(width, height, cx - left, cy, focal)
        error = check_projection(view, atlas, width, border, left - border)
        assert error == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("border, displacement", [(32, -12), (32, 11), (31, 12)])
def test_projection_rejects_wrong_crop_geometry(border, displacement):
    view = perspective(256, 144, 128 - 12, 72)
    atlas = perspective(320, 144, 160, 72)
    with pytest.raises(ValueError, match="projection"):
        check_projection(view, atlas, 256, border, displacement)


@pytest.mark.parametrize("axis", [0, 1])
@pytest.mark.parametrize("sign", [-1, 1])
def test_projection_checks_the_worst_edge_even_when_the_centre_matches_tolerance(axis, sign):
    view = perspective(256, 144, 128, 72)
    atlas = perspective(320, 144, 160, 72)
    source, destination = (256, 320) if axis == 0 else (144, 144)
    # A scale error of ±0.001 px at the edges adds to the translation on just one side.
    atlas[axis][axis] *= 1 + 2 * 0.001 / source
    atlas[axis][2] = sign * 2 * 0.0009 / destination
    assert check_projection(view, atlas, 256, 32, 0) == pytest.approx(0.0019, abs=1e-10)

    atlas[axis][2] = sign * 2 * 0.0011 / destination
    with pytest.raises(ValueError, match="projection"):
        check_projection(view, atlas, 256, 32, 0)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("matrix, row, column", [(0, 0, 2), (0, 1, 1), (1, 0, 0), (1, 1, 2)])
def test_projection_rejects_nonfinite_camera_terms(matrix, row, column, value):
    view = perspective(256, 144, 128, 72)
    atlas = perspective(320, 144, 160, 72)
    (view, atlas)[matrix][row][column] = value
    with pytest.raises(ValueError, match="projection"):
        check_projection(view, atlas, 256, 32, 0)


STATIC_SCAN = {"family": "tabletop", "moving_light": False, "camera": "scan"}


def test_reuse_accepts_a_static_tabletop_scan():
    plan = STATIC_SCAN.copy()
    validate_reuse(plan)
    assert plan == STATIC_SCAN


@pytest.mark.parametrize(
    "change",
    [
        {"family": "kinetic"},
        {"family": "landscape"},
        {"family": "unknown"},
        {"moving_light": True},
        {"camera": "locked"},
        {"camera": "pan"},
        {"camera": "orbit"},
        {"camera": "push"},
        {"camera": "pull"},
        {"camera": "scan "},
    ],
)
def test_reuse_rejects_each_incompatible_plan_change(change):
    with pytest.raises(ValueError, match="static tabletop"):
        validate_reuse({**STATIC_SCAN, **change})


SIZE = (64, 36)
PLATE_WIDTH = 80


def pixel(x, y):
    return x, y, (37 * x + 131 * y) % 256


@pytest.fixture
def take(tmp_path):
    (tmp_path / "frames").mkdir()
    with Image.new("RGB", (PLATE_WIDTH, SIZE[1])) as plate:
        plate.putdata([pixel(x, y) for y in range(plate.height) for x in range(plate.width)])
        plate.save(tmp_path / "plate.png")
    return tmp_path


@pytest.mark.parametrize("left", [[0, 1, 2, 3, 6, 8, 10, 13, 14, 15, 16], [2, 7, 8, 12]])
def test_expand_preserves_every_rgb_pixel_and_numbers_frames_from_one(take, left):
    original = (take / "plate.png").read_bytes()
    expand(take, {"width": PLATE_WIDTH, "left": left.copy()}, SIZE, len(left))
    assert (take / "plate.png").read_bytes() == original
    paths = sorted((take / "frames").iterdir())
    for i, (path, start) in enumerate(zip(paths, left, strict=True), 1):
        assert path.name == f"frame_{i:04d}.png"
        with Image.open(path) as frame:
            assert (frame.format, frame.mode, frame.size) == ("PNG", "RGB", SIZE)
            for y in range(frame.height):
                for x in range(frame.width):
                    assert frame.getpixel((x, y)) == pixel(start + x, y)


@pytest.mark.parametrize("frames", [2, 4])
def test_expand_rejects_short_or_long_scans_before_writing(take, frames):
    with pytest.raises(ValueError, match="scan length"):
        expand(take, {"width": PLATE_WIDTH, "left": [0, 8, 16]}, SIZE, frames)
    assert not any((take / "frames").iterdir())


@pytest.mark.parametrize(
    "mode, size", [("RGB", (79, 36)), ("RGB", (80, 37)), ("RGBA", (80, 36)), ("L", (80, 36))]
)
def test_expand_rejects_mismatched_plate_size_or_mode(tmp_path, mode, size):
    (tmp_path / "frames").mkdir()
    Image.new(mode, size).save(tmp_path / "plate.png")
    with pytest.raises(ValueError, match="raster"):
        expand(tmp_path, {"width": PLATE_WIDTH, "left": [0, 1]}, SIZE, 2)
    assert not any((tmp_path / "frames").iterdir())


def test_expand_cannot_fill_missing_pixels_from_a_truncated_plate(take):
    path = take / "plate.png"
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])
    with pytest.raises(OSError):
        expand(take, {"width": PLATE_WIDTH, "left": [0, 16]}, SIZE, 2)
    assert not any((take / "frames").iterdir())


@pytest.mark.parametrize(
    "left, bad_frame",
    [
        ([-1, 0], 1),
        ([0, 17], 2),
        ([0, 1, 1], 3),
        ([0, 5, 4], 3),
        ([False, 1], 1),
        ([0, True], 2),
        ([0, 1.0], 2),
        ([0, 1.5], 2),
        ([0, "2"], 2),
    ],
)
def test_expand_rejects_invalid_positions_before_writing_the_bad_frame(take, left, bad_frame):
    with pytest.raises(ValueError, match="scan bounds"):
        expand(take, {"width": PLATE_WIDTH, "left": left}, SIZE, len(left))
    assert not (take / "frames" / f"frame_{bad_frame:04d}.png").exists()


def test_expand_never_overwrites_an_existing_frame(take):
    existing = take / "frames" / "frame_0002.png"
    existing.write_bytes(b"previous take")
    with pytest.raises(FileExistsError):
        expand(take, {"width": PLATE_WIDTH, "left": [0, 8, 16]}, SIZE, 3)
    assert existing.read_bytes() == b"previous take"
    assert not (take / "frames" / "frame_0003.png").exists()
