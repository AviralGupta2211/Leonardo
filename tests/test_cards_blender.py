"""Pure checks for the Cycles card builder. No bpy or render process required."""

import json
from pathlib import Path

import pytest

from experiments import cards_blender, paper_scene


@pytest.fixture
def scene():
    return {
        "name": "Two cards",
        "ground": "#818283",
        "camera": [[-1, 0.5, 10], [1, -0.5, 12]],
        "light": [[-2, -1, 6, 2, 1, 0], [3, 1, 8, 3, 2, 30]],
        "layers": [
            {
                "id": "青",
                "pattern": 0,
                "color": "#112233",
                "motion": [[-1, 0, 1, 2, 1], [0, -1, 2, 3, 2]],
            },
            {
                "id": "front",
                "pattern": 0,
                "color": "#FF7800",
                "motion": [[0, 1, 3, 1, 1], [1, 0, 4, 2, 2]],
            },
        ],
    }


def test_every_pose_matches_renderer_request(scene):
    data, poses = cards_blender.prepare(json.dumps(scene))
    assert data == scene
    assert len(poses) == 96
    for frame, pose in enumerate(poses, 1):
        values = list(map(float, paper_scene.sample(scene, frame).split()))
        assert pose.camera == (values[0], -values[1], values[2])
        assert pose.radiance == values[8]
        for rect, index in zip((pose.emitter, *pose.plates), (3, 13, 22), strict=True):
            x, y, z, width, height = values[index : index + 5]
            assert rect.location == (x, -y, z)
            assert rect.scale == (width, height, 1)
    assert poses[0].emitter == ((-2, 1, 6), (2, 1, 1))
    assert poses[-1].plates[0] == ((0, 1, 2), (3, 2, 1))
    t = 25 / 95
    assert poses[25].radiance == pytest.approx(30 * (3 * t**2 - 2 * t**3))


def test_inverse_srgb_at_byte_transition():
    assert cards_blender.linear_rgb("#00Ff80") == pytest.approx((0, 1, 0.21586050011389926))
    assert cards_blender.linear_rgb("#0a0b01") == pytest.approx(
        (10 / (255 * 12.92), 0.003346535763899161, 1 / (255 * 12.92))
    )


@pytest.mark.parametrize("pattern", [1, 2, 3, 4, 5, False, 0.0])
def test_reject_ink_or_invalid_pattern_even_on_last_layer(scene, pattern):
    scene["layers"][-1]["pattern"] = pattern
    with pytest.raises(ValueError, match="pattern"):
        cards_blender.prepare(json.dumps(scene))


@pytest.mark.parametrize("name", ["a\0b", "青" * 20])
def test_reject_truncated_blender_names(scene, name):
    scene["layers"][0]["id"] = name
    with pytest.raises(ValueError, match="object name"):
        cards_blender.prepare(json.dumps(scene))


def test_strict_reader_and_last_endpoint(scene):
    with pytest.raises(ValueError, match="duplicate"):
        cards_blender.prepare('{"name": "extra", ' + json.dumps(scene)[1:])
    scene["layers"][1]["motion"][1][2] = 2
    with pytest.raises(ValueError, match="frame 96"):
        cards_blender.prepare(json.dumps(scene))
    scene["layers"][1]["motion"][1][2] = 2 + 1e-9
    with pytest.raises(ValueError, match="plane separation"):
        cards_blender.prepare(json.dumps(scene))


def test_empty_scene_ground_coverage(scene):
    scene["layers"] = []
    scene["camera"] = [[46, 0, 10]] * 2
    scene["light"] = [[46, 0, 6, 2, 2, 1]] * 2
    _, poses = cards_blender.prepare(json.dumps(scene))
    assert poses[-1].plates == []
    scene["camera"][1] = [46.1, 0, 10]
    with pytest.raises(ValueError, match="ground"):
        cards_blender.prepare(json.dumps(scene))


def test_refuse_existing_path_before_read_or_blender(monkeypatch):
    monkeypatch.setattr(Path, "exists", lambda path: True)
    with pytest.raises(FileExistsError):
        cards_blender.build(Path("absent.json"), Path("old.blend"))
    monkeypatch.setattr(Path, "exists", lambda path: False)
    monkeypatch.setattr(Path, "is_symlink", lambda path: True)
    with pytest.raises(FileExistsError):
        cards_blender.build(Path("absent.json"), Path("dangling.blend"))
