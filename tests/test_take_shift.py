"""End-to-end motion constraints are expressed in image pixels, including corners."""

import pytest

from experiments.take_compose import DIRECTIONS, displacement, route, solve
from experiments.take_pair import measure_path


@pytest.mark.parametrize("a", list(DIRECTIONS))
@pytest.mark.parametrize("b", list(DIRECTIONS))
def test_sweep_and_corner(a, b):
    statement = f"Slide the view {a}, then {b}. No changes to the object."
    if bool(DIRECTIONS[a][0]) == bool(DIRECTIONS[b][0]):
        with pytest.raises(ValueError):
            route(a, statement)
        return
    legs = route(a, statement)
    assert legs == (a, b)
    dx, dy = displacement(legs)
    assert (abs(dx), abs(dy)) == (90, 58)
    assert displacement(legs, 0) == (0, 0)
    assert displacement(legs, 0.5) == DIRECTIONS[a]
    bounds = solve([125, 145, 315, 355], legs, {})
    frames, offsets = [], []
    for i in range(96):
        x, y = displacement(legs, i / 95)
        l, t, r, h = bounds["first"]
        assert 12 <= l - x < r - x <= 628
        assert 12 <= t + y < h + y <= 348
        ox, oy = x - dx / 2, y - dy / 2
        frames.append({"camera": [0, -1, 0, 50, round(ox / 640, 7), round(oy / 640, 7)]})
        offsets.append([ox, -oy])
    assert len(set(map(tuple, offsets))) == 96
    common = {"facts": {"optical_path": legs}, "sensor": a, "frames": frames}
    assert measure_path(common, offsets) < 0.0001
    offsets[55][1] += 0.1
    with pytest.raises(ValueError):
        measure_path(common, offsets)
    offsets[55][1] -= 0.1
    frames[61]["camera"][3] = 51
    with pytest.raises(ValueError):
        measure_path(common, offsets)


def test_parse_camera_instruction_only():
    assert route("right", "Hold the shape on the left. Slide right, then 58 pixels up.") == (
        "right",
        "up",
    )
    assert route("up", "Shift the field upward and then to the left.") == ("up", "left")
    assert route("right", "Key on the right, then light the edges. Shift the view right.") == (
        "right",
    )
    with pytest.raises(ValueError):
        route("down", "Move the framing down then 40 px left.")
    with pytest.raises(ValueError):
        displacement(("left",), float("nan"))
