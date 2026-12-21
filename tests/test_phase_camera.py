"""Synthetic calibration tests that need neither Blender nor a project."""

import hashlib
import io
import json
import math
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, mock_open

import pytest

from experiments import phase_camera
from experiments.phase_camera import project

IDENTITY = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]


@pytest.mark.parametrize(
    "point, expected",
    [
        ((-1, 1, 0), (0, 0)),
        ((1, -1, 0), (16, 8)),
        ((-15 / 16, 7 / 8, 0), (0.5, 0.5)),
        ((0, 0, 0), (8, 4)),
        ((-2, 2, 0), (-8, -4)),
    ],
)
def test_pixel_coordinates(point, expected):
    pixels = project(IDENTITY, point, 16, 8)
    assert pixels == expected
    assert all(isinstance(value, float) for value in pixels)


def test_row_major_perspective_divide():
    matrix = [[2, 0, 0, -1], [0, 3, 0, 1], [0, 0, -1, -2], [0, 0, -1, 0]]
    assert project(matrix, (1, -1, -4), 160, 90) == (100, 67.5)
    assert project(matrix, (1, -1, 4), 160, 90) == (60, 22.5)
    with pytest.raises(ValueError, match="w = 0"):
        project(matrix, (1, 1, 0), 160, 90)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_nonfinite_inputs(bad):
    matrix = [row.copy() for row in IDENTITY]
    matrix[2][3] = bad
    with pytest.raises(ValueError):
        project(matrix, (1, 1, 1), 16, 9)
    with pytest.raises(ValueError):
        project(IDENTITY, (1, 1, bad), 16, 9)
    with pytest.raises(ValueError):
        project(IDENTITY, (1, 1, 1), bad, 9)


def test_invalid_geometry_and_overflow():
    with pytest.raises(ValueError):
        project(IDENTITY[:3], (0, 0, 0), 16, 9)
    with pytest.raises(ValueError):
        project(IDENTITY, (0, 0, 0), 16, 0)
    with pytest.raises(ValueError):
        project(IDENTITY, (1e308, 0, 0), 16, 9)


@pytest.fixture
def blender(monkeypatch):
    bpy = MagicMock()
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    bpy.data.filepath = "synthetic.blend"
    monkeypatch.setattr(Path, "open", lambda path, mode: io.BytesIO(b"synthetic"))
    scene = bpy.context.scene
    scene.frame_current, scene.frame_subframe = 12, 0.25
    camera = scene.camera.evaluated_get.return_value
    camera.data.type = "PERSP"
    return bpy.context, camera


def test_camera_only_export(blender):
    context, camera = blender
    projection = camera.calc_matrix_camera.return_value
    projection.__matmul__.side_effect = [
        [[1, 0, 0, frame], *IDENTITY[1:]] for frame in range(1, 97)
    ]
    output = MagicMock()
    output.open = mock_open()
    phase_camera.export(output)

    frames = list(range(1, 97))
    assert context.scene.frame_set.call_args_list == [call(f) for f in frames] + [
        call(12, subframe=0.25)
    ]
    graph = context.evaluated_depsgraph_get.return_value
    assert camera.calc_matrix_camera.call_args_list == [call(graph, x=16, y=9)] * 96
    view = camera.matrix_world.normalized.return_value.inverted.return_value
    assert projection.__matmul__.call_args_list == [call(view)] * 96
    output.open.assert_called_once_with("x", encoding="utf-8")
    payload = json.loads("".join(c.args[0] for c in output.open().write.call_args_list))
    assert payload == {
        "frames": frames,
        "matrices": [[[1, 0, 0, f], *IDENTITY[1:]] for f in frames],
        "blend_sha256": hashlib.sha256(b"synthetic").hexdigest(),
    }


def test_bad_camera_restores_time_before_writing(blender):
    context, camera = blender
    camera.data.type = "ORTHO"
    output = MagicMock()
    with pytest.raises(ValueError, match="perspective"):
        phase_camera.export(output)
    context.scene.frame_set.assert_called_with(12, subframe=0.25)
    output.open.assert_not_called()
