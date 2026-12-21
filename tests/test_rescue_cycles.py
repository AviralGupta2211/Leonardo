"""Synthetic tests only. No Blender installation, project or image inputs needed."""

import hashlib
import json
import runpy
import sys
from ctypes import c_float
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from experiments import rescue_cycles as rescue


def pixels(edges, w, h):
    # Blender stores normalized edges in floats and truncates pixel coordinates.
    return tuple(int(c_float(c_float(v).value * n).value) for v, n in zip(edges, (w, h, w, h)))


def test_every_film_edge_round_trips():
    w, h = 1920, 1080
    for x in range(w):
        edges = rescue.border([x, 0, x + 1, h], w, h)
        assert pixels(edges, w, h) == (x, 0, x + 1, h)
    for y in range(h):
        edges = rescue.border([0, y, w, y + 1], w, h)
        assert pixels(edges, w, h) == (0, h - y - 1, w, h - y)


@pytest.fixture
def job(tmp_path):
    dest = tmp_path / "new crops"
    dest.mkdir()
    return {
        "project": hashlib.sha256(b"synthetic").hexdigest(),
        "dest": str(dest),
        "size": [1920, 1080],
        "samples": 8,
        "adaptive": 0.05,
        "seed": 37,
        "plan": [
            {"frame": 1, "rects": [[0, 0, 64, 32], [1888, 1056, 1920, 1080]]},
            {"frame": 96, "rects": [[32, 96, 128, 160]]},
        ],
    }


@pytest.fixture
def fake(tmp_path, monkeypatch, job):
    project = tmp_path / "synthetic.blend"
    project.write_bytes(b"synthetic")
    prefs = NS(
        devices=[NS(type="CPU", use=True), NS(type="METAL", name="Synthetic", use=False)],
        refresh_devices=lambda: None,
    )
    r = NS(engine="CYCLES", film_transparent=False, image_settings=NS())
    scene = NS(
        frame_start=1,
        frame_end=96,
        frame_set=lambda frame: setattr(scene, "frame", frame),
        view_settings=NS(view_transform="AgX", look="AgX - Medium High Contrast"),
        cycles=NS(pixel_filter_type="BOX"),
        render=r,
    )
    calls = []

    def render(*, write_still):
        assert write_still and r.use_border and r.use_crop_to_border
        assert not r.use_sequencer and not r.use_compositing
        assert (r.resolution_x, r.resolution_y, r.resolution_percentage) == (*job["size"], 100)
        edges = r.border_min_x, r.border_min_y, r.border_max_x, r.border_max_y
        left, bottom, right, top = pixels(edges, *job["size"])
        calls.append((scene.frame, left, bottom, right, top))
        Image.new("RGB", (right - left, top - bottom)).save(r.filepath)
        return {"FINISHED"}

    bpy = NS(
        data=NS(filepath=str(project)),
        context=NS(scene=scene, preferences=NS(addons={"cycles": NS(preferences=prefs)})),
        ops=NS(render=NS(render=render)),
    )
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    return NS(scene=scene, prefs=prefs, calls=calls, ops=bpy.ops.render)


def test_script_entry_point(job, fake, tmp_path, monkeypatch):
    job["size"] = [64, 40]
    job["adaptive"] = 0
    job["plan"] = [{"frame": 48, "rects": [[0, 0, 64, 40], [32, 32, 64, 40]]}]
    path = tmp_path / "job.json"
    path.write_text(json.dumps(job))
    monkeypatch.setattr(sys, "argv", ["blender", "-P", rescue.__file__, "--", str(path)])
    runpy.run_path(rescue.__file__, run_name="__main__")
    assert fake.calls == [(48, 0, 0, 64, 40), (48, 32, 0, 64, 8)]
    assert not fake.scene.cycles.use_adaptive_sampling


def test_worker(job, fake):
    rescue.worker(job)
    assert fake.calls == [(1, 0, 1048, 64, 1080), (1, 1888, 0, 1920, 24), (96, 32, 920, 128, 984)]
    assert fake.prefs.compute_device_type == "METAL"
    assert [d.use for d in fake.prefs.devices] == [False, True]
    c, r = fake.scene.cycles, fake.scene.render
    assert (c.device, c.samples, c.seed, c.use_animated_seed) == ("GPU", 8, 37, False)
    assert c.use_adaptive_sampling and c.adaptive_threshold == 0.05
    assert c.use_denoising and c.denoiser == "OPENIMAGEDENOISE" and c.denoising_use_gpu
    assert r.use_persistent_data and r.dither_intensity == 0
    assert vars(r.image_settings) == {
        "file_format": "PNG",
        "color_depth": "8",
        "color_mode": "RGB",
        "compression": 10,
    }
    dest = Path(job["dest"])
    assert sorted(p.name for p in dest.iterdir()) == [
        "0001_00.png",
        "0001_01.png",
        "0096_00.png",
        "worker.json",
    ]
    result = json.loads((dest / "worker.json").read_text())
    for entry in result["writes"]:
        seconds = entry.pop("seconds")
        assert isinstance(seconds, float) and seconds >= 0
    assert result == {
        "project": job["project"],
        "device": "METAL: Synthetic",
        "writes": [
            {"frame": row["frame"], "index": i, "rect": rect}
            for row in job["plan"]
            for i, rect in enumerate(row["rects"])
        ],
    }
    with pytest.raises(ValueError, match="empty destination"):
        rescue.worker(job)
    assert len(fake.calls) == 3


@pytest.mark.parametrize(
    "rect",
    [
        [-1, 0, 32, 32],
        [0, -1, 32, 32],
        [0, 0, 1921, 32],
        [0, 0, 32, 1081],
        [0, 0, 0, 32],
        [0, 64, 32, 32],
        [True, 0, 32, 32],
        [0, 0, 32.5, 32],
        [0, 0, 32],
    ],
)
def test_bad_last_rect_stops_entire_job(job, fake, rect):
    job["plan"][-1]["rects"].append(rect)
    with pytest.raises(ValueError, match="Invalid rect"):
        rescue.worker(job)
    assert not fake.calls


@pytest.mark.parametrize(
    "change",
    [
        {"samples": 0},
        {"seed": -1},
        {"adaptive": float("nan")},
        {"size": [1920, False]},
        {"extra": "unexpected"},
        {"project": "0" * 64},
        {"dest": "relative"},
        {"plan": []},
    ],
)
def test_bad_job(job, fake, change):
    with pytest.raises(ValueError):
        rescue.worker({**job, **change})
    assert not fake.calls


@pytest.mark.parametrize("frame", [0, 97, 1, True, 2.0])
def test_bad_or_duplicate_frame(job, frame):
    job["plan"][1]["frame"] = frame
    with pytest.raises(ValueError, match="frame"):
        rescue.validate(job)


def test_no_cpu_fallback(job, fake):
    fake.prefs.devices.pop()
    with pytest.raises(RuntimeError, match="Metal unavailable"):
        rescue.worker(job)
    assert not fake.calls


@pytest.mark.parametrize("failure", ["size", "truncated", "rgba", "cancelled"])
def test_no_publication_on_failure(job, fake, failure):
    def broken(*, write_still):
        if failure == "cancelled":
            return {"CANCELLED"}
        path = Path(fake.scene.render.filepath)
        size = (63, 32) if failure == "size" else (64, 32)
        Image.new("RGBA" if failure == "rgba" else "RGB", size).save(path)
        if failure == "truncated":
            path.write_bytes(path.read_bytes()[:-12])
        return {"FINISHED"}

    fake.ops.render = broken
    with pytest.raises((ValueError, RuntimeError)):
        rescue.worker(job)
    assert not list(Path(job["dest"]).iterdir())


def test_late_collision_does_not_overwrite(job, fake):
    path = Path(job["dest"]) / "0001_00.png"
    original = fake.ops.render

    def collision(*, write_still):
        path.write_bytes(b"occupied")
        return original(write_still=write_still)

    fake.ops.render = collision
    with pytest.raises(FileExistsError):
        rescue.worker(job)
    assert path.read_bytes() == b"occupied"
    assert not (path.parent / "worker.json").exists()
