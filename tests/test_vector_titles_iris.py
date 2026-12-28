"""Independent checks against the unmodified IRIS art and its Pillow rasterizer."""

import json
import math
import re

import pytest
from PIL import Image, ImageChops, ImageDraw

from experiments.iris import titles
from experiments.vector_titles import iris


def test_pristine_editable_json():
    design = iris.layout()
    original = json.loads(json.dumps(design, allow_nan=False))
    assert design == original
    layers = design.pop("layers")
    assert design == {
        "version": 1,
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "count": 360,
        "first": 277,
        "last": 360,
    }
    assert [p["section"] for p in layers] == ["shutter"] * 10 + ["word"] * 5 + ["caption"] * 12
    assert [p["letter"] for p in layers] == [-1] * 10 + [0, 1, 1, 2, 3] + [-1] * 12
    assert [p["width"] for p in layers[:15]] == [3.4] + [3.2] * 9 + [10] * 5
    assert [p["width"] for p in layers[15:]] == [3.6] * 4 + [0] + [3.6] * 4 + [0, 3.6, 3.6]
    assert len({p["name"] for p in layers}) == 27
    for i, layer in enumerate(layers):
        assert set(layer) == {
            "name",
            "section",
            "letter",
            "palette",
            "color",
            "width",
            "closed",
            "points",
            "keys",
        }
        assert re.fullmatch(r"[a-zA-Z0-9 -]+", layer["name"])
        accent = i < 10 or i == 19
        assert layer["palette"] == ("accent" if accent else "primary")
        assert layer["color"] == list(titles.COPPER if accent else titles.CREAM)
        assert layer["closed"] is (i in (0, 16, 19, 24, 25, 26))
        assert layer["points"][0] != layer["points"][-1]
        assert len(layer["keys"]) == 84
        for frame, key in enumerate(layer["keys"], 277):
            fields = {"frame", "position", "opacity"}
            if 1 <= i <= 9:
                fields.add("points")
            assert set(key) == fields and key["frame"] == frame

    # Editor mutations must stay local even on repeated paths and held samples.
    layers[1]["keys"][0]["points"][0][0] += 1
    layers[11]["keys"][-1]["position"][0] += 1
    layers[17]["points"][0][0] += 1
    layers[17]["color"][0] -= 1
    assert layers[1]["points"] == original["layers"][1]["points"]
    for i in (12, 18):
        assert layers[i] == original["layers"][i]
    assert iris.layout() == original


def test_all_samples_follow_original_clocks_and_anchors():
    layers = iris.layout()["layers"]
    caption = [
        (-151, 0),
        (-110, 1),
        (-83, 0),
        (-42, 0),
        (11, 3),
        (32, 0),
        (32, 0),
        (54, 0),
        (79, 0),
        (106, 14),
        (132, -7.5),
        (132, 8),
    ]
    for t in range(84):
        for layer in layers[:10]:
            key = layer["keys"][t]
            assert key["position"] == [1428, 382]
            assert key["opacity"] == titles.ease(t / 21)
        for layer in layers[10:15]:
            i = layer["letter"]
            key = layer["keys"][t]
            reveal = titles.ease((t - 3 - 2 * i) / 18)
            dx = (-211, -123, 48, 176)[i] + (i - 1.5) * (13 - 13 * reveal)
            assert key["opacity"] == reveal
            assert key["position"] == pytest.approx([1428 + dx, 528 + 10 * (1 - reveal)], abs=1e-10)
        reveal = titles.ease((t - 15) / 19)
        for layer, (x, y) in zip(layers[15:], caption, strict=True):
            key = layer["keys"][t]
            assert key["opacity"] == reveal
            assert key["position"] == pytest.approx(
                [1428 + x, 647 + y + 5 * (1 - reveal)], abs=1e-10
            )


def test_each_blade_passes_through_next_vertex_to_perimeter():
    ring, *blades = iris.layout()["layers"][:10]
    assert len(ring["points"]) == 160
    for i, blade in enumerate(blades):
        assert blade["points"] == blade["keys"][0]["points"]
        for t, key in enumerate(blade["keys"]):
            remaining = 1 - titles.ease(t / 21)
            a = i * math.tau / 9 + 0.54 * remaining
            r = 15.5 + 14 * remaining
            p, end = key["points"]
            q = blades[(i + 1) % 9]["keys"][t]["points"][0]
            assert p == pytest.approx([r * math.cos(a), r * math.sin(a)], abs=1e-10)
            assert math.hypot(*end) == pytest.approx(38, abs=1e-10)
            ratio = math.dist(p, end) / math.dist(p, q)
            assert ratio > 1
            assert end == pytest.approx([p[k] + ratio * (q[k] - p[k]) for k in (0, 1)], abs=1e-10)


def test_unrounded_cubics_match_source_vertices():
    layers = iris.layout()["layers"]
    # The 4x raster alone cannot distinguish finer changes to these control curves.
    for layer, start, a, b, c, d in (
        (11, 2, (43, -55), (99, -55), (99, 14), (43, 14)),
        (14, 0, (40, -43), (23, -59), (-2, -65), (-25, -52)),
        (14, 40, (-25, -52), (-48, -38), (-41, -12), (-11, -5)),
        (14, 80, (-11, -5), (12, 1), (42, 4), (42, 28)),
        (14, 120, (42, 28), (42, 67), (-20, 69), (-45, 41)),
        (15, 2, (2, 0), (14, -6), (24, 0), (19, 10)),
        (15, 42, (19, 10), (16, 18), (4, 18), (0, 12)),
        (17, 2, (0, 3), (0, -9), (15, -9), (15, 3)),
        (17, 44, (15, 3), (15, -9), (30, -9), (30, 3)),
        (20, 1, (4, -7), (4, -17), (10, -17), (14, -15)),
    ):
        expected = [a, *titles.arc(a, b, c, d)]
        assert layers[layer]["points"][start : start + 41] == [list(p) for p in expected]
    assert layers[17]["points"] == layers[18]["points"]


def test_closed_paths_and_filled_dots():
    layers = iris.layout()["layers"]
    assert [i for i, p in enumerate(layers) if p["width"] == 0] == [19, 24]
    for index, count, rx, ry in (
        (0, 160, 38, 38),
        (16, 64, 10, 15.8),
        (19, 48, 3.8, 3.8),
        (24, 48, 2.65, 2.65),
        (25, 64, 8.3, 7.4),
        (26, 64, 10.1, 8.6),
    ):
        points = layers[index]["points"]
        assert len(points) == count
        for i, point in enumerate(points):
            angle = math.radians(i * 360 / count)
            expected = [rx * math.cos(angle), ry * math.sin(angle)]
            assert point == pytest.approx(expected, abs=1e-12)


def _render_crop(layers, frame):
    """Replay paths on the original 4x grid with the source's straight-alpha ink."""
    image = Image.new("RGBA", (640 * 4, 468 * 4))
    draw = ImageDraw.Draw(image)
    for layer in layers:
        key = layer["keys"][frame - 277]
        if not key["opacity"]:
            continue
        color = (*layer["color"], round(key["opacity"] * 255))
        x, y = key["position"]
        points = [
            (round((x - 1108 + u) * 4), round((y - 296 + v) * 4))
            for u, v in key.get("points", layer["points"])
        ]
        if layer["width"] == 0:
            draw.polygon(points, fill=color)
        else:
            if layer["closed"]:
                points.append(points[0])
            draw.line(points, fill=color, width=round(4 * layer["width"]), joint="curve")
    return image.resize((640, 468), Image.Resampling.LANCZOS)


# Every distinct frame, plus the end of the hold.
@pytest.mark.parametrize("frame", [*range(277, 312), 360])
def test_pillow_matches_source_except_small_cutouts_around_polygon_dots(frame):
    source = titles.title(frame).crop((1108, 296, 1748, 764))
    actual = _render_crop(iris.layout()["layers"], frame)
    diff = ImageChops.difference(actual, source)
    # Include the Lanczos support. Keep a bound on the total coverage error
    # inside each cutout as well, so dropping a filled dot fails the test.
    for x, y in ((331, 354), (426, 365)):
        box = (x - 8, y - 8, x + 9, y + 14)
        assert sum(diff.crop(box).getchannel("A").tobytes()) <= 12 * 255
        diff.paste((0, 0, 0, 0), box)
    assert diff.getbbox(alpha_only=False) is None
