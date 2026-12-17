"""Synthetic public inputs only."""

import json
from pathlib import Path
from random import Random
from runpy import run_path
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw

observe = run_path(str(Path(__file__).parents[1] / "experiments" / "motion_observe.py"))["observe"]


def _shot(folder, xs, *, keys=None, views=None, foreground=False):
    folder.mkdir()
    if foreground:
        # Most of the background is blank. A large moving object crosses the center.
        world = Image.new("RGBA", (640, 360), (80, 80, 80))
        draw, rng = ImageDraw.Draw(world), Random(170)
        for _ in range(140):
            x, y = rng.randrange(640), rng.randrange(360)
            box = (x, y, x + rng.randrange(2, 6), y + rng.randrange(1, 5))
            draw.rectangle(box, (rng.randrange(110, 255),) * 3)
    else:
        texture = Image.frombytes("L", (160, 90), Random(17).randbytes(160 * 90))
        world = texture.resize((640, 360), Image.Resampling.BILINEAR).convert("RGBA")
    rows = []
    for i, u in enumerate(xs):
        x, y = views[i] if views else (u, 0)
        image = world.crop((128 - x, 72 - y, 512 - x, 288 - y))
        if foreground:
            left = 96 + 8 * i
            ImageDraw.Draw(image).ellipse((left, 30, left + 145, 190), (250, 60, 0, 180))
        image.save(folder / f"frame_{i + 1:04d}.png", compress_level=0)
        rows.append(
            {
                "frame": i + 1,
                "camera": keys[i] if keys else [u, 0],
                "bbox": [0.375 + u / 384, 0.2, 0.625 + u / 384, 0.8],
            }
        )
    (folder / "track.json").write_text(json.dumps(rows))


def test_relative_background_and_lossless_numbered_sheet(tmp_path):
    folder, sheet = tmp_path / "public", tmp_path / "blind.png"
    views = [(5, -4), (0, 0), (-23, 9), (39, -27), (5, -4), (5, 22), (-78, -4)]
    keys = [[80 - i, 3 * i] for i in range(7)]
    _shot(folder, [0] * 7, keys=keys, views=views, foreground=True)
    assert observe(folder, sheet) == {
        "baseline": {"frames": [], "repair": {}},
        "suspected": [],
        "aligned": [[x - 5, y + 4] for x, y in views],
        "camera": keys,
    }
    with Image.open(sheet) as grid:
        assert grid.format == "PNG" and grid.size == (768, 960)
        labels = set()
        for i in range(7):
            x, y = i % 2 * 384, i // 2 * 240
            labels.add(grid.crop((x, y, x + 384, y + 24)).tobytes())
            with Image.open(folder / f"frame_{i + 1:04d}.png") as original:
                tile = grid.crop((x, y + 24, x + 384, y + 240))
                assert tile.mode == original.mode and tile.tobytes() == original.tobytes()
        blank = grid.crop((384, 720, 768, 960))
        assert len(blank.getcolors()) == 1
        assert len(labels) == 7 and blank.crop((0, 0, 384, 24)).tobytes() not in labels


def test_reinspection_preserves_intervening_key_and_all_y_values(tmp_path):
    folder = tmp_path / "public"
    xs = [0, 36, 0, 36, 0, -30, 0]
    keys = [[x + 7, 10 - i] for i, x in enumerate(xs)]
    _shot(folder, xs, keys=keys)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    result = observe(folder, tmp_path / "sheet.png")
    # Frame 3 is a confirmed trough only until its left neighbor is restored.
    assert result["baseline"] == {
        "frames": [2, 3, 4, 6],
        "repair": {"2": [7, 9], "4": [7, 7], "6": [7, 5]},
    }
    assert result["suspected"] == [2, 3, 4, 6]
    assert result["camera"] == keys
    assert result["aligned"] == [[x, 0] for x in xs]
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


@pytest.mark.parametrize(
    ("pixels", "key", "supported"),
    [(96, 96, True), (96, 97, False), (32, 39, True), (32, 40, False), (32, -32, False)],
)
def test_bounded_camera_agreement(tmp_path, pixels, key, supported):
    folder = tmp_path / "public"
    keys = [[-6, 0] for _ in range(7)]
    keys[3] = [key - 6, 13]
    _shot(folder, [0, 0, 0, pixels, 0, 0, 0], keys=keys)
    assert observe(folder, tmp_path / "sheet.png")["baseline"] == {
        "frames": [4],
        "repair": {"4": [-6, 13]} if supported else {},
    }


def test_camera_gate_precedes_integer_rounding(tmp_path):
    folder = tmp_path / "public"
    keys = [[x, 11] for x in (4, 46, 9, 12, 15, 18, 21)]
    _shot(folder, [0, 32, 0, 0, 0, 0, 0], keys=keys)
    # The 6.5 midpoint gives 7.5 px disagreement. Rounding first would give 8.
    result = observe(folder, tmp_path / "sheet.png")
    assert result["baseline"] == {"frames": [2], "repair": {"2": [6, 11]}}
    assert result["camera"] == keys


def test_no_pixel_confirmation_or_vertical_repairs(tmp_path):
    folder = tmp_path / "public"
    views = [(0, 0)] * 5 + [(0, -33), (0, 0)]
    keys = [[0, y] for _, y in views]
    keys[1] = [42, 0]
    _shot(folder, [0, 42, 0, 0, 0, 0, 0], keys=keys, views=views)
    result = observe(folder, tmp_path / "sheet.png")
    assert result["baseline"] == {"frames": [], "repair": {}}
    assert result["suspected"] == [2]
    assert result["aligned"][5] == [0, -33]


def test_suspicions_include_later_passes_once(tmp_path):
    folder = tmp_path / "public"
    _shot(folder, [0, 0, 0, 0, 0, 36, 0])
    confirmed = {"frame": 6, "projected_shift": 36 / 384, "confirmed": True}
    weak = {"frame": 4, "projected_shift": -0.06, "confirmed": False}
    later = {"frame": 2, "projected_shift": 0.07, "confirmed": False}
    passes = [[weak, confirmed], [later, weak]]
    with patch("leonardo.continuity.inspect_motion", side_effect=passes):
        result = observe(folder, tmp_path / "sheet.png")
    assert result["suspected"] == [2, 4, 6]
    assert result["baseline"] == {"frames": [6], "repair": {"6": [0, 0]}}


def test_bad_public_inputs(tmp_path):
    folder, sheet = tmp_path / "public", tmp_path / "sheet.png"
    _shot(folder, [0] * 7)
    Image.new("RGB", (384, 215)).save(folder / "frame_0007.png")
    with pytest.raises(ValueError, match="384x216"):
        observe(folder, sheet)
    track = folder / "track.json"
    rows = json.loads(track.read_text())
    rows[0]["camera"] = [False, 0]
    track.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="frame 1"):
        observe(folder, sheet)
    track.write_text(json.dumps(rows[1:]))
    with pytest.raises(ValueError, match="seven"):
        observe(folder, sheet)
    assert not sheet.exists()
