from dataclasses import replace

import pytest
from PIL import Image, ImageDraw

from leonardo.benchmarks import challenge
from leonardo.continuity import inspect_motion
from leonardo.repair import Reading, propose
from leonardo.schemas import ScenePlan


def make_sequence(folder, offsets):
    folder.mkdir(exist_ok=True)
    rows = []
    for index, dx in enumerate(offsets, 1):
        im = Image.new("RGB", (192, 108))
        draw = ImageDraw.Draw(im)
        draw.rectangle((77 + dx, 15, 121 + dx, 85), fill="white")
        draw.rectangle((87 + dx, 24, 91 + dx, 60), fill="black")
        im.save(folder / f"frame_{index:04d}.png")
        rows.append({"frame": index, "bbox": [(77 + dx) / 192, 0.2, (121 + dx) / 192, 0.9]})
    return rows


def test_isolated_shift_requires_corroborating_pixels(tmp_path):
    rows = make_sequence(tmp_path, [0, 22, 0])
    (jump,) = inspect_motion(tmp_path, rows)
    assert jump["frame"] == 2 and jump["pixel_shift"] == 22 / 192
    assert jump["confirmed"]
    make_sequence(tmp_path, [0, 0, 0])
    assert not inspect_motion(tmp_path, rows)[0]["confirmed"]


def test_steady_pan_does_not_trigger(tmp_path):
    rows = make_sequence(tmp_path, [-16, 0, 16])
    assert not inspect_motion(tmp_path, rows)


def test_camera_correction_requires_an_explanatory_key(tmp_path):
    plan = challenge("jolt", 640, 96, 8)
    plan = ScenePlan.load(plan.save(tmp_path / "jolt.json"))
    observed = Reading(
        0, 0, 0, True, 0.1, 0.72, 0.68, 0.001, 1, 1, jump=-0.125, jump_frame=47, jump_confirmed=True
    )
    act = propose(plan, observed, "continuity")
    revised = act.apply(plan)
    assert revised.shift_x[:46] == plan.shift_x[:46] and revised.shift_x[47:] == plan.shift_x[47:]
    assert revised.shift_x[46] == pytest.approx(plan.shift_x[46] - 0.125, abs=1e-5)
    assert plan.components == revised.components
    assert propose(revised, observed, "continuity") is None
    assert propose(plan, replace(observed, jump_confirmed=False), "continuity") is None
    assert propose(plan, replace(observed, jump=0.12), "continuity") is None


def test_wrong_track_length_cannot_render():
    with pytest.raises(ValueError, match="horizontal shift"):
        replace(challenge("jolt", 640, 96, 8), shift_x=(0.15,)).validate()
