"""Portable generated title. No host font or native editor required."""

import pytest
from PIL import Image

from experiments.after_rain import titles


def test_drawn_title_clock_and_alpha(tmp_path):
    output = tmp_path / "overlay"
    art = titles.Art(start=210, fade=8)
    titles.produce(output, art, 320)
    frames = sorted(output.glob("*.png"))
    assert [int(path.stem) for path in frames] == list(range(209, 241))
    ink = []
    for path in frames:
        with Image.open(path) as layer:
            assert layer.mode == "RGBA" and layer.size == (320, 180)
            # Constant unassociated colour, including where the image is transparent.
            for i, c in enumerate(titles.INK["pearl"]):
                assert layer.getchannel(i).getextrema() == (c, c)
            ink.append(layer.getchannel("A").getextrema()[1])
    assert ink[0] == 0 and ink[8] == ink[-1] > 210
    assert len(set(ink)) == 9 and sorted(ink) == ink
    assert titles.Art(design="off").opacity(240) == 0
    with pytest.raises(ValueError, match="fresh"):
        titles.produce(output, art, 320)


@pytest.mark.parametrize(
    "values", [{"design": "stack", "height": 90}, {"color": "sun"}, {"x": 840}]
)
def test_typographic_geometry(values):
    art = titles.Art(**values)
    m = titles.matte(art)
    left, top, right, bottom = m.getbbox()
    assert 96 <= left < right <= 1824
    assert 54 <= top < bottom <= 1026
    assert (left + right) / 2 == pytest.approx(art.x, abs=2)
    assert abs((top + bottom) / 2 - art.y) < 2
    assert bottom - top >= art.height
    if art.design == "stack":
        assert not m.crop((0, art.y - 12, m.width, art.y - 2)).getbbox()
    else:
        count = 0
        inside = False
        # Ignore low-opacity ringing from the Lanczos downsample.
        for column in m.point(lambda v: 255 if v >= 128 else 0).getprojection()[0]:
            count += bool(column) and not inside
            inside = bool(column)
        assert count == 9


@pytest.mark.parametrize(
    "params",
    [
        {"x": False},
        {"height": 80.0},
        {"fade": 0},
        {"fade": 17},
        {"start": 208},
        {"start": 228},
        {"x": -1},
        {"y": 1050},
        {"height": 144},
        {"tracking": 100},
        {"color": "unknown"},
        {"color": []},
        {"design": "other"},
    ],
)
def test_bad_types_or_unsafe_title(params):
    with pytest.raises(ValueError):
        titles.Art(**params)
