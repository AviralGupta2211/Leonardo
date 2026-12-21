"""Protocol and analytic geometry checks for the paper scene reader."""

import json
import math
from copy import deepcopy

import pytest

from experiments.paper_scene import audit, load_scene, sample


def plate(name, motion, pattern=0):
    return {
        "id": name,
        "color": "#B0200a",
        "motion": [motion, motion.copy()],
        "pattern": pattern,
    }


@pytest.fixture
def scene():
    return {
        "name": "paper 京都",
        "camera": [[0, 0, 12], [0, 0, 12]],
        "light": [[0, 0, 10, 1, 1, 2], [0, 0, 10, 1, 1, 2]],
        "ground": "#00feFF",
        "layers": [plate("back", [0, 0, 2, 4, 2]), plate("near", [0, 0, 7, 2, 1], 5)],
    }


def read(tmp_path, data):
    path = tmp_path / "scene.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return load_scene(path)


def test_protocol_independent_frames(tmp_path, scene):
    scene["camera"][1] = [1, -1, 15]
    scene["light"][1] = [-1, 1, 12, 3, 2, 0]
    scene["layers"][0]["motion"][1] = [1, -1, 3, 5, 4]
    scene["layers"][1]["motion"][1] = [2, -2, 8, 3, 1.1]
    scene["layers"][1]["color"] = "#123456"
    loaded = read(tmp_path, scene)
    expected_first = [
        0, 0, 12, 0, 0, 10, 1, 1, 2, 0, 254, 255, 2,
        0, 0, 2, 4, 2, 176, 32, 10, 0,
        0, 0, 7, 2, 1, 18, 52, 86, 5,
    ]  # fmt: skip
    expected_last = [
        1, -1, 15, -1, 1, 12, 3, 2, 0, 0, 254, 255, 2,
        1, -1, 3, 5, 4, 176, 32, 10, 0,
        2, -2, 8, 3, 1.1, 18, 52, 86, 5,
    ]  # fmt: skip
    request = sample(loaded, 29)
    for frame in range(96, 0, -1):
        line = sample(loaded, frame)
        assert line.isascii() and line.split(" ") == line.split()
        fields = line.split(" ")
        assert len(fields) == 31
        for i in (9, 10, 11, 12, 18, 19, 20, 21, 27, 28, 29, 30):
            assert fields[i] == str(expected_first[i])
        t = (frame - 1) / 95
        s = 3 * t**2 - 2 * t**3
        expected = [(1 - s) * a + s * b for a, b in zip(expected_first, expected_last)]
        assert list(map(float, fields)) == pytest.approx(expected, abs=1e-14, rel=1e-14)
    assert sample(loaded, 29) == request
    assert loaded == scene


@pytest.mark.parametrize("frame", [True, False, 0, -1, 97, 2.0, "2", None])
def test_invalid_frame(scene, frame):
    with pytest.raises(ValueError, match="frame"):
        sample(scene, frame)


@pytest.mark.parametrize(
    "path, invalid",
    [
        (("name",), [None, 123, " "]),
        (("ground",), ["000000", "#abc", "#abcdef00", "#fffffg", "#123456\n", 0]),
        (("camera",), [[], [[1, 2, 3]], "xx", None]),
        (("camera", 0), [[], [1, 2], [1, 2, 3, 4], "abc"]),
        (("camera", 1, 0), [True, "0", None, math.inf, -math.inf, math.nan, 10**400]),
        (("light", 1), [[0, 0, 10, 1, 1], [0, 0, 10, 1, 1, 1, 1]]),
        (("light", 0, 3), [0, -1]),
        (("light", 1, 4), [0, -1]),
        (("light", 1, 5), [False, -1, math.inf]),
        (("layers",), [None, {}, "list", [1]]),
        (("layers", 1, "id"), ["back", "", 5, None]),
        (("layers", 0, "pattern"), [-1, 6, 2.0, "1", True]),
        (("layers", 1, "color"), ["#GGFFFF", "#ffffff ", None]),
        (("layers", 0, "motion", 0), [[0, 0, 2, 4], [0, 0, 2, 4, 2, 1]]),
        (("layers", 0, "motion", 0, 3), [-1, 0, math.nan]),
        (("layers", 1, "motion", 1, 4), [0, -0.1, True]),
    ],
)
def test_strict_fields(tmp_path, scene, path, invalid):
    obj = scene
    for key in path[:-1]:
        obj = obj[key]
    for value in invalid:
        obj[path[-1]] = value
        with pytest.raises(ValueError):
            read(tmp_path, scene)


def test_keys(tmp_path, scene):
    for obj in (scene, scene["layers"][0]):
        for key in list(obj):
            value = obj.pop(key)
            with pytest.raises(ValueError):
                read(tmp_path, scene)
            obj[key] = value
        obj["extra"] = 1
        with pytest.raises(ValueError):
            read(tmp_path, scene)
        del obj["extra"]
    path = tmp_path / "duplicate.json"
    path.write_text(json.dumps(scene).replace('"id":', '"id": "extra", "id":'))
    with pytest.raises(ValueError, match="duplicate"):
        load_scene(path)


def test_layer_count(tmp_path, scene):
    scene["layers"] = []
    assert sample(read(tmp_path, scene), 1).split()[12:] == ["0"]
    assert audit(scene)["layers"] == []
    scene["layers"] = [plate(str(i), [0, 0, i + 1, 1, 1], i) for i in range(6)]
    assert len(sample(read(tmp_path, scene), 1).split()) == 13 + 6 * 9
    scene["layers"].append(plate("extra", [0, 0, 7, 1, 1]))
    with pytest.raises(ValueError, match="six"):
        read(tmp_path, scene)


@pytest.mark.parametrize("end", [0, 1])
def test_order_and_elevation(tmp_path, scene, end):
    scene["layers"][0] = plate("back", [0, 0, 2, 1, 1])
    for z in (0, -1, 7, 8):
        scene["layers"][0]["motion"][end][2] = z
        with pytest.raises(ValueError, match="increasing"):
            read(tmp_path, scene)
    scene["layers"][0]["motion"][end][2] = 2
    for track in ("light", "camera"):
        invalid = deepcopy(scene)
        invalid[track][end][2] = 7
        with pytest.raises(ValueError):
            read(tmp_path, invalid)


@pytest.mark.parametrize("axis,edge", [(0, 1), (1, 0.625)])
@pytest.mark.parametrize("sign", [-1, 1])
def test_screen_edges(tmp_path, scene, axis, edge, sign):
    motion = scene["layers"][1]["motion"]
    motion[0][axis] = sign * edge
    motion[1][axis] = -sign * edge
    assert audit(read(tmp_path, scene))["layers"][1]["min_screen_margin_xy"][axis] == 0
    for endpoint in motion:
        endpoint[axis] *= 1.000001
        with pytest.raises(ValueError, match="screen"):
            read(tmp_path, scene)
        endpoint[axis] = 0


@pytest.mark.parametrize("axis,edge", [(0, 3.5), (1, 4.375)])
def test_light_extents_from_full_view(tmp_path, scene, axis, edge):
    scene["light"][0][axis] = -edge
    scene["light"][1][axis] = edge
    report = audit(read(tmp_path, scene))
    assert report["min_projection_margin"] == report["min_projection_margin_xy"][axis] == 0
    scene["light"][1][axis + 3] += 0.01
    with pytest.raises(ValueError, match="projection"):
        read(tmp_path, scene)
    scene["layers"] = []
    scene["light"][0][axis] = 20
    with pytest.raises(ValueError, match="projection"):
        read(tmp_path, scene)


def test_invisible_is_valid_and_reported(tmp_path, scene):
    loaded = read(tmp_path, scene)
    report = audit(loaded)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert report["frames"] == 96
    assert report["min_projection_margin_xy"] == [3.5, 4.375]
    assert report["invisible_layers"] == ["back"]
    back, near = report["layers"]
    assert back["visible_fraction"] == [0] * 96
    assert back["invisible_frames"] == list(range(1, 97))
    assert near["visible_fraction"] == [1] * 96
    assert near["invisible_frames"] == []
    assert near["min_screen_margin_xy"] == pytest.approx([0.25, 5 / 18])
    assert loaded == scene


def test_moving_coverage(scene):
    scene["layers"][1]["motion"][1][0] = 1
    back, near = audit(scene)["layers"]
    assert back["invisible_frames"] == [1]
    assert back["min_visible_fraction"] == 0
    assert back["max_visible_fraction"] == 0.5
    for i, fraction in enumerate(back["visible_fraction"]):
        t = i / 95
        assert fraction == pytest.approx(0.5 * t**2 * (3 - 2 * t))
    assert near["min_visible_fraction"] == 1
    assert near["min_screen_margin_xy"][0] == 0


def test_clipped_union_at_distinct_depths(scene):
    # Coordinates in sixteenths of camera depth. Back area 8*4, first clip
    # 5*3, second clip 5*3, overlap 2*2. The last two add no coverage.
    def projected(name, depth, x, y, width, height):
        scale = depth / 16
        return plate(name, [x * scale, y * scale, 12 - depth, width * scale, height * scale])

    scene["layers"] = [
        projected("base", 10, 0, 0, 8, 4),
        projected("upper left", 8, -2, -1, 6, 4),
        projected("lower right", 7, 2, 1, 6, 4),
        projected("nested", 6, 2, 1, 1, 1),
        projected("touching", 5, 5, 0, 2, 2),
    ]
    base, _, _, nested, touching = audit(scene)["layers"]
    assert base["visible_fraction"] == pytest.approx([6 / 32] * 96)
    assert nested["visible_fraction"] == touching["visible_fraction"] == [1] * 96


def test_camera_parallax(scene):
    scene["camera"][1][0] = 0.5
    back, _ = audit(scene)["layers"]
    # The two equal projections shift by .05 and .10 at unit camera depth.
    assert back["visible_fraction"][-1] == pytest.approx(0.05 / 0.4)


def test_adjacent_occluders_and_small_gap(scene):
    scene["layers"][1:] = [
        plate("left", [-0.8, 0, 4, 1.6, 1.6]),
        plate("right", [0.5, 0, 7, 1, 1]),
    ]
    assert audit(scene)["invisible_layers"] == ["back"]
    scene["layers"][2]["motion"][1][0] += 0.000001
    back = audit(scene)["layers"][0]
    assert back["visible_fraction"][-1] == pytest.approx(0.0000005, abs=1e-15)
