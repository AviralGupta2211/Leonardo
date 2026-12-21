"""Guard conditions and RGB transport, with synthetic pictures only."""

import pytest
from PIL import Image

from experiments import window_film as film

SIZE = (156, 127)
RECT = (17, 27, 143, 115)
BOUND = (32, 42, 128, 100)


def _crop():
    image = Image.new("RGB", film.dimensions(RECT), film.SKY)
    image.putpixel((33, 28), (240, 1, 47))
    return image


def test_assembly_keeps_pixel_identity_and_removes_artificial_rim():
    crop = _crop()
    w, h = crop.size
    for x, y in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
        crop.putpixel((x, y), (46, 60, 94))
    crop.putpixel((7, 21), (46, 61, 77))
    crop.putpixel((8, 21), (45, 60, 77))
    recovered, guards = film.assemble(crop, RECT, SIZE, BOUND)
    assert set(guards) == {"top", "bottom", "left", "right"}
    assert all(item["max"] == 17 for item in guards.values())
    expected = Image.new("RGB", SIZE, film.SKY)
    expected.putpixel((50, 55), (240, 1, 47))
    expected.putpixel((25, 48), (45, 60, 77))
    assert recovered.tobytes() == expected.tobytes()
    assert film.assemble(recovered, (0, 0, *SIZE), SIZE, None) == (recovered, {})


def test_natural_edges_are_untouched():
    crop = _crop()
    rect = (0, 0, *crop.size)
    crop.putpixel((0, 0), (255, 0, 0))
    crop.putpixel((0, 19), (0, 255, 0))
    assembled, guards = film.assemble(crop, rect, SIZE, (0, 0, 93, 66))
    assert set(guards) == {"right", "bottom"}
    assert assembled.getpixel((0, 0)) == (255, 0, 0)
    assert assembled.getpixel((0, 19)) == (0, 255, 0)


@pytest.mark.parametrize("edge", ["top", "left", "bottom", "right"])
@pytest.mark.parametrize("depth", [0, 7, 8, 11])
def test_rejects_cut_contamination(edge, depth):
    crop = _crop()
    pos = {
        "top": (27, depth),
        "bottom": (27, crop.height - 1 - depth),
        "left": (depth, 32),
        "right": (crop.width - 1 - depth, 32),
    }[edge]
    # At the threshold separating outer and retained pixels the same four
    # code change must trip the stricter retained guard.
    crop.putpixel(pos, (46, 60, 81 if depth >= 8 else 82))
    with pytest.raises(ValueError, match=edge):
        film.assemble(crop, RECT, SIZE, BOUND)


def test_corner_and_geometric_guard_are_mandatory():
    crop = _crop()
    crop.putpixel((0, 0), (240, 240, 240))
    with pytest.raises(ValueError, match="guard"):
        film.assemble(crop, RECT, SIZE, BOUND)
    with pytest.raises(ValueError, match="clearance"):
        film.assemble(_crop(), RECT, SIZE, (27, 42, 128, 100))
    with pytest.raises(ValueError, match="contrast"):
        film.assemble(Image.new("RGB", crop.size, film.SKY), RECT, SIZE, BOUND)


@pytest.mark.parametrize("suffix", ["png", "tga"])
def test_strict_rgb_readback(tmp_path, suffix):
    image = _crop()
    path = tmp_path / f"tile.{suffix}"
    image.save(path)
    assert film.read_crop(path, RECT).tobytes() == image.tobytes()
    with pytest.raises(ValueError):
        film.read_crop(path, (0, 0, 1, 1))
    image.convert("RGBA").save(path)
    with pytest.raises(ValueError):
        film.read_crop(path, RECT)
    image.save(path)
    path.write_bytes(path.read_bytes()[:32])
    with pytest.raises((ValueError, OSError)):
        film.read_crop(path, RECT)
