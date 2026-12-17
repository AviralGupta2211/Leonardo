"""Host checks for the exposure worker. No Blender imports or file writes."""

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, call

import pytest

from experiments import radiance_worker as worker

SIZE = (320, 180)
JOB = {
    "mode": "full",
    "device": "CPU",
    "root": "/stage",
    "cache": "/capture",
    "exposures": [-0.3, 1],
}


@pytest.mark.parametrize(
    "change",
    [
        {"mode": "preview"},
        {"device": "GPU"},
        {"root": "relative"},
        {"cache": None},
        {"exposures": [0]},
        {"exposures": "12"},
        {"exposures": [False, 0]},
        {"exposures": [0, float("nan")]},
        {"exposures": [float("inf"), 1]},
        {"exposures": [-33, 0]},
    ],
)
def test_bad_job(change):
    with pytest.raises(ValueError):
        worker.parse_job(JOB | change, 2)


@pytest.fixture
def scene():
    fmt = NS(
        file_format="PNG",
        color_mode="RGB",
        color_depth="8",
        color_management="FOLLOW_SCENE",
        exr_codec="PIZ",
    )
    render = NS(
        engine="CYCLES",
        resolution_x=320,
        resolution_y=180,
        resolution_percentage=100,
        use_border=False,
        use_multiview=False,
        film_transparent=False,
        image_settings=fmt,
    )
    return NS(
        render=render,
        frame_start=1,
        frame_end=2,
        frame_step=1,
        camera=object(),
        use_nodes=False,
        sequence_editor=None,
        view_settings=NS(view_transform="AgX", exposure=2.0),
    )


def test_bad_shot(scene):
    assert worker.check_scene(scene) == SIZE
    for obj, field, invalid in [
        (scene, "frame_start", 2),
        (scene, "frame_step", 2),
        (scene, "camera", None),
        (scene.render, "engine", "BLENDER_EEVEE_NEXT"),
        (scene.render, "resolution_percentage", 50),
        (scene.render, "resolution_y", 0),
        (scene.render, "use_border", True),
        (scene.render.image_settings, "color_depth", "16"),
        (scene.render.image_settings, "color_management", "OVERRIDE"),
        (scene.view_settings, "view_transform", "Standard"),
    ]:
        original = getattr(obj, field)
        setattr(obj, field, invalid)
        with pytest.raises(ValueError):
            worker.check_scene(scene)
        setattr(obj, field, original)


@pytest.mark.parametrize("mode", ["capture", "full", "replay"])
def test_sequence(scene, monkeypatch, mode):
    job = JOB | {"mode": mode, "root": f"/{mode}"}
    _, _, root, cache, curve = worker.parse_job(job, 2)
    assert curve == ([0, 0] if mode == "capture" else [-0.3, 1])
    # Simulate the small rounding differences when Blender evaluates the curve.
    evaluated = [ev + 1e-8 if ev else ev for ev in curve]
    scene.frame_set = lambda n: setattr(scene.view_settings, "exposure", evaluated[n - 1])
    render = Mock(return_value={"FINISHED"})
    result = object()
    bpy = NS(
        context=NS(scene=scene),
        ops=NS(render=NS(render=render)),
        data=NS(images={"Render Result": result}),
    )
    save = Mock(side_effect=["a", "b"])
    replay = Mock()
    check = Mock()
    monkeypatch.setattr(worker, "save_linear", save)
    monkeypatch.setattr(worker, "replay_frame", replay)
    monkeypatch.setattr(worker, "check_png", check)
    digests = ["a", "b"] if mode == "replay" else []
    observed, traced, linear = worker.render_sequence(bpy, mode, root, cache, curve, SIZE, digests)
    assert observed == evaluated
    assert traced == (0 if mode == "replay" else 2)
    assert render.call_args_list == [call(write_still=True)] * traced
    assert linear == (["a", "b"] if mode == "capture" else [])
    assert save.call_count == (2 if mode == "capture" else 0)
    assert replay.call_count == len(digests)
    for n in (1, 2):
        png = root / "frames" / f"frame_{n:04d}.png"
        exr = cache / "linear" / f"frame_{n:04d}.exr"
        assert check.call_args_list[n - 1] == call(png, SIZE)
        if mode == "capture":
            assert save.call_args_list[n - 1] == call(scene, result, exr)
        elif mode == "replay":
            assert replay.call_args_list[n - 1] == call(
                bpy.data.images, scene, exr, digests[n - 1], SIZE, png
            )


def test_unapplied_curve_fails(scene):
    scene.frame_set = lambda n: None
    with pytest.raises(ValueError, match="Frame 2"):
        worker.set_frame(scene, 2, 1)


def test_save_keys_on_new_shot(scene, monkeypatch):
    keys = {}

    def insert(data_path, frame):
        assert data_path == "view_settings.exposure"
        keys[frame] = scene.view_settings.exposure
        return True

    scene.keyframe_insert = insert
    scene.frame_set = lambda n: setattr(scene.view_settings, "exposure", keys[n])
    save = Mock(return_value={"FINISHED"})
    bpy = NS(ops=NS(wm=NS(save_as_mainfile=save)))
    monkeypatch.setattr(Path, "stat", lambda path: NS(st_size=1))
    worker.save_shot(bpy, scene, Path("/stage"), [-0.5, 1.25])
    assert keys == {1: -0.5, 2: 1.25}
    assert scene.view_settings.exposure == -0.5
    assert scene.render.filepath == "//frames/frame_"
    save.assert_called_once_with(filepath="/stage/shot.blend", relative_remap=False)


def test_metal_selection_and_no_silent_fallback(scene):
    scene.cycles = NS(device="CPU")
    cpu = NS(type="CPU", name="Host", use=True)
    gpu = NS(type="METAL", name="Apple GPU", use=False)
    prefs = NS(devices=[cpu, gpu], refresh_devices=Mock())
    bpy = NS(context=NS(preferences=NS(addons={"cycles": NS(preferences=prefs)})))
    assert worker.configure_device(bpy, scene, "METAL") == "Apple GPU"
    prefs.refresh_devices.assert_called_once()
    assert prefs.compute_device_type == "METAL" and gpu.use and not cpu.use
    assert scene.cycles.device == "GPU"
    assert worker.configure_device(bpy, scene, "CPU") == scene.cycles.device == "CPU"
    prefs.devices = [cpu]
    with pytest.raises(RuntimeError, match="unavailable"):
        worker.configure_device(bpy, scene, "METAL")


def test_failed_exr_write_restores_png(scene):
    fmt = scene.render.image_settings
    before = vars(fmt).copy()

    def fail(filepath, scene):
        assert (fmt.file_format, fmt.color_depth, fmt.exr_codec) == ("OPEN_EXR", "32", "ZIP")
        raise RuntimeError("Write failed")

    with pytest.raises(RuntimeError, match="Write failed"):
        worker.save_linear(scene, NS(save_render=fail), Path("/capture/test.exr"))
    assert vars(fmt) == before


def test_cache_identity():
    capture = {
        "mode": "capture",
        "version": "4.5",
        "source_sha256": "original",
        "width": 320,
        "height": 180,
        "frames": 2,
        "traced_frames": 2,
        "exposures": [0, 0],
        "linear_sha256": ["a", "b"],
    }
    args = ("original", SIZE, 2, "4.5")
    assert worker.cache_digests(capture, *args) == ["a", "b"]
    for change in [
        {"source_sha256": "changed"},
        {"width": 640},
        {"traced_frames": 1},
        {"exposures": [0, 0.5]},
        {"linear_sha256": ["a"]},
        {"mode": "full"},
    ]:
        with pytest.raises(ValueError):
            worker.cache_digests(capture | change, *args)


def test_replay_checks_exr_and_releases_image(scene, monkeypatch):
    monkeypatch.setattr(worker, "sha256", lambda path: "a")
    image = NS(
        size=SIZE,
        is_float=True,
        file_format="OPEN_EXR",
        colorspace_settings=NS(name="Linear Rec.709"),
        save_render=Mock(),
    )
    images = NS(load=Mock(return_value=image), remove=Mock())
    args = (images, scene, Path("/a.exr"))
    with pytest.raises(ValueError, match="differs"):
        worker.replay_frame(*args, "b", SIZE, Path("/frame.png"))
    images.load.assert_not_called()
    with pytest.raises(ValueError, match="size"):
        worker.replay_frame(*args, "a", (640, 360), Path("/frame.png"))
    image.save_render.assert_not_called()
    images.remove.assert_called_once_with(image)
    worker.replay_frame(*args, "a", SIZE, Path("/frame.png"))
    images.load.assert_called_with("/a.exr", check_existing=False)
    image.save_render.assert_called_once_with(filepath="/frame.png", scene=scene)
    assert images.remove.call_count == 2


def test_png_header():
    header = bytes.fromhex("89504e470d0a1a0a 0000000d 49484452 00000140 000000b4 08 02")
    png = NS(open=lambda mode: BytesIO(header))
    worker.check_png(png, SIZE)
    with pytest.raises(ValueError, match="dimensions"):
        worker.check_png(png, (180, 320))
