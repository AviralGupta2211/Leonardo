"""Geometric tests use continuous pixel edges in top-left coordinates."""

import random

import pytest

from experiments.take_compose import DIRECTIONS, constraints, solve


def test_dimensions():
    assert constraints("A 218 px high subject 22 pixels below the upper frame edge.") == {
        "height": 218,
        "top": 22,
    }
    assert constraints("Top edge at 18px. Image, 50% of frame width.") == {
        "top": 18,
        "width": 320,
    }
    assert constraints("Move right 90 pixels. At 640x360 and 24 FPS.") == {}
    assert constraints("A 252-pixel wide mug, 166 px from the left edge.") == {
        "width": 252,
        "left": 166,
    }


@pytest.mark.parametrize(("direction", "axis"), [("left", 0), ("right", 0), ("down", 1), ("up", 1)])
def test_all_points_move_together(direction, axis):
    dx, dy = DIRECTIONS[direction]
    rand = random.Random(949993)
    for _ in range(100):
        x, y = rand.uniform(-110, 450), rand.uniform(-160, 380)
        w, h = rand.uniform(100, 900), rand.uniform(90, 740)
        spec = solve([x, y, x + w, y + h], direction, {})
        cx, cy = spec["center"]
        for px, py in ((x, y), (x + w, y + h)):
            for name, m in (("first", -0.5), ("last", 0.5)):
                X = 320 + (px - 320) * spec["scale"] - 640 * cx - m * dx
                Y = 180 + (py - 180) * spec["scale"] + 640 * cy + m * dy
                assert 12 <= X <= 628 and 12 <= Y <= 348
                assert [X, Y] == pytest.approx(spec[name][:2] if px == x else spec[name][2:])
        assert abs(spec["first"][axis] - spec["last"][axis]) == pytest.approx(abs(dx) + abs(dy))


def test_impossible_boxes():
    with pytest.raises(ValueError):
        solve([0, 0, 200, 250], "right", {"left": 12})
    with pytest.raises(ValueError):
        solve([0, 0, 400, 100], "down", {"width": 314, "height": 256})
    with pytest.raises(ValueError):
        solve([0, 0, 0, 100], "up", {})
    fit = solve([120, 80, 240, 128], "right", {"width": 240, "left": 200})
    assert fit["first"] == pytest.approx([200, 132, 440, 228])
    assert fit["last"] == pytest.approx([110, 132, 350, 228])
