"""Offline size contracts, with no Blender or external media required."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from PIL import Image

from experiments import take_blind as blind
from experiments import take_build as bridge
from experiments import take_reopen as reopen
from experiments.take_format import job_size

HD = [(1280, 720), (1920, 1080)]
FACTS = {"hero": ["Hero"], "animated": ["Camera"], "external": []}
JOB = {"asset": "procedural", "samples": 3, "facts": FACTS}


@pytest.mark.parametrize("size", [None, 720, "1280x720", [1280], [1280.0, 720], [1920, 720]])
def test_invalid_size_fails_before_io(tmp_path, size):
    with pytest.raises(blind.InvalidInput):
        blind.prepare(tmp_path / "missing", tmp_path / "out", size=size)
    assert reopen.validate(dict(JOB, size=size))


@pytest.mark.parametrize("size", HD)
def test_optical_requires_default_size(size, monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    with pytest.raises(ValueError, match="Optical"):
        bridge.build({"sensor": "left", "size": size})
    for job in [dict(JOB, sensor="left"), dict(JOB, facts=dict(FACTS, optical_direction="left"))]:
        assert job_size(job) == (640, 360)
        assert reopen.validate(dict(job, size=size))


@pytest.mark.parametrize("size", [(640, 360), *HD])
def test_build_and_reopen(tmp_path, monkeypatch, size):
    bpy = MagicMock()
    scene = bpy.context.scene
    scene.camera.type = "CAMERA"
    render = scene.render
    render.use_border = False
    render.frame_map_old = render.frame_map_new = 100
    scene.frame_step = 1

    def build(*args):
        assert (render.resolution_x, render.resolution_y) == size
        render.resolution_x, render.resolution_y = 640, 360
        scene.camera.data.shift_x = 0.125
        return FACTS.copy()

    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    monkeypatch.setitem(sys.modules, "take_product", SimpleNamespace(build=build))
    job = dict(JOB, size=list(size)) if size in HD else JOB
    assert not reopen.validate(job)
    bridge.build(
        dict(
            job, dest=str(tmp_path / "project"), family="product", spec={}, resources="", sensor=""
        )
    )
    bpy.ops.wm.save_as_mainfile.assert_called_once()
    assert scene.camera.data.shift_x == 0.125
    actual = reopen.settings(scene)
    assert not reopen.mismatches(actual, 3, job_size(job))
    assert reopen.mismatches(dict(actual, end=95), 3, size) == ["end"]
    if size in HD:
        assert reopen.mismatches(actual, 3) == ["width", "height"]


@pytest.mark.parametrize("size", HD)
def test_projection_uses_actual_scene_size(size):
    scene = MagicMock()
    scene.camera.name = "Camera"
    scene.camera.type = "CAMERA"
    scene.objects = {"Camera": scene.camera}
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
    cam = scene.camera.evaluated_get.return_value
    cam.data.type = "PERSP"
    cam.data.clip_start, cam.data.clip_end = 0.1, 100
    graph = object()
    reopen.camera_state(scene, graph, MagicMock())
    cam.calc_matrix_camera.assert_called_once_with(
        graph, x=size[0], y=size[1], scale_x=1, scale_y=1
    )


@pytest.mark.parametrize("size", HD)
def test_blind_opt_in(tmp_path, monkeypatch, size):
    folder = tmp_path / "source"
    folder.mkdir()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"one": str(folder)}))
    out = tmp_path / "set"
    movie = folder / "preview.mp4"
    movie.write_bytes(b"movie")
    video = {"codec_type": "video", "width": size[0], "height": size[1], "nb_read_frames": "96"}
    probe = SimpleNamespace(returncode=0, stderr=b"")
    monkeypatch.setattr(blind.subprocess, "run", Mock(return_value=probe))
    first = folder / blind.FRAMES[0]
    Image.new("RGB", size).save(first)
    for name in blind.FRAMES[1:-1]:
        (folder / name).hardlink_to(first)

    with pytest.raises(blind.InvalidInput, match="0096"):
        blind.prepare(manifest, out, size=size)
    (folder / blind.FRAMES[-1]).hardlink_to(first)
    probe.stdout = json.dumps({"format": {}, "streams": [dict(video, nb_read_frames="95")]})
    with pytest.raises(blind.InvalidInput, match="96-frame"):
        blind.prepare(manifest, out, size=size)
    probe.stdout = json.dumps({"format": {}, "streams": [video]})
    with pytest.raises(blind.InvalidInput, match="640x360"):
        blind.prepare(manifest, out)
    second = folder / blind.FRAMES[1]
    second.unlink()
    Image.new("RGB", (640, 360)).save(second)
    with pytest.raises(blind.InvalidInput, match="opaque"):
        blind.prepare(manifest, out, size=size)
    second.unlink()
    second.hardlink_to(first)
    assert not out.exists()

    args = ["--input", str(manifest), "--out", str(out), "--size", f"{size[0]}x{size[1]}"]
    assert blind.main(args) == 0
    kit = out / "blind" / "001"
    assert {p.name for p in kit.iterdir()} == set(blind.REVIEW_FILES)
    with Image.open(kit / blind.FRAMES[-1]) as still, Image.open(kit / blind.SHEETS[-1]) as sheet:
        assert still.size == size
        assert sheet.size == (1280, 720)
