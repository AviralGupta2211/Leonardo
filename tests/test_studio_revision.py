from copy import deepcopy

import pytest

from leonardo.studio.language import interpret
from leonardo.studio.pigment import PALETTE, rgb
from leonardo.studio.revision import revise


def test_sky_edit():
    original = interpret("A slow pull back over a lake at dusk")
    original["art"] = {"sky": "peach", "still_water": True, "palette": {"lake": "blue"}}
    backup = deepcopy(original)
    new = revise(original, "Change the sky from peach to lavender and its reflection")
    assert new == dict(original, art=dict(original["art"], sky="lavender"))
    assert original == backup
    new["art"]["palette"]["lake"] = "teal"
    assert original == backup
    for prompt in (
        "Change the sky from red to green",
        "Turn the sky red and blue",
        "Sky peach",
        "Make the sky ivory and move the camera",
        "",
    ):
        with pytest.raises(ValueError):
            revise(original, prompt)


def test_camera_edit():
    shot = interpret("Orbit a green teapot")
    assert revise(shot, "Halve camera speed.") == dict(shot, speed=0.5)
    with pytest.raises(ValueError):
        revise(interpret("A locked shot of a green teapot"), "Slower")


def test_palette():
    for name in PALETTE:
        assert len(rgb(name)) == 3 and all(0 <= v <= 1 for v in rgb(name))
    with pytest.raises(ValueError):
        rgb("unknown")
