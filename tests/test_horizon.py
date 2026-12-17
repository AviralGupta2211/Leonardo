import pytest
from PIL import Image

from leonardo.horizon import seam


def _measure(tmp_path, image):
    path = tmp_path / "frame.png"
    image.save(path)
    return seam(path)


@pytest.mark.parametrize("row, delta", [(1, 4), (4, -5), (8, 15)])
def test_jump_in_either_direction_at_different_heights(tmp_path, row, delta):
    image = Image.new("RGBA", (120, 100), (80, 80, 80, 255))
    image.paste((80 + delta,) * 3 + (255,), (0, row, 120, 100))
    assert _measure(tmp_path, image) == abs(delta)


def test_strongest_visible_line_ignores_below_band(tmp_path):
    image = Image.new("L", (100, 100), 40)
    image.paste(48, (0, 2, 100, 3))
    image.paste(25, (0, 6, 100, 9))
    image.paste(255, (0, 9, 100, 100))
    assert _measure(tmp_path, image) == 15.0


@pytest.mark.parametrize("direction", [-1, 1])
def test_slight_tilt_and_partial_occlusion(tmp_path, direction):
    image = Image.new("L", (640, 360), 40)
    for x in range(image.width):
        y = 16 + direction * round(4 * x / 639)
        image.paste(20, (x, y, x + 1, image.height))
    image.paste(255, (270, 0, 370, image.height))
    assert _measure(tmp_path, image) == 20.0


@pytest.mark.parametrize("slope", [0, 7.5, -7.5])
def test_smooth_vertical_gradient(tmp_path, slope):
    image = Image.new("L", (100, 100))
    for y in range(9):
        image.paste(round(100 + slope * y), (0, y, 100, y + 1))
    assert _measure(tmp_path, image) == 0.0


@pytest.mark.parametrize(
    "segments",
    [
        [(40, 60, 255)],  # short edge
        [(0, 86, 255)],  # misses the right side
        [(0, 20, 0), (80, 100, 0)],  # only the sides
        [(0, 50, 255), (50, 100, 0)],  # opposite polarity
    ],
)
def test_incoherent_edges(tmp_path, segments):
    image = Image.new("L", (100, 100), 128)
    for x0, x1, value in segments:
        image.paste(value, (x0, 4, x1, 100))
    assert _measure(tmp_path, image) == 0.0


def test_unaligned_steps(tmp_path):
    image = Image.new("L", (100, 100), 20)
    image.paste(100, (0, 1, 50, 100))
    image.paste(100, (50, 8, 100, 100))
    assert _measure(tmp_path, image) == 0.0


def test_opposite_polarities_on_a_single_row(tmp_path):
    image = Image.new("L", (100, 100), 100)
    image.paste(120, (0, 4, 50, 5))
    image.paste(80, (50, 4, 100, 5))
    assert _measure(tmp_path, image) == 0.0


def test_sixteen_bit_gray(tmp_path):
    image = Image.new("I;16", (100, 100), 257 * 10)
    image.paste(257 * 17, (0, 4, 100, 100))
    assert _measure(tmp_path, image) == 7.0


def test_tiny_image(tmp_path):
    assert _measure(tmp_path, Image.new("RGB", (1, 1))) == 0.0
