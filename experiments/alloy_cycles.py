"""Standalone Blender worker for the audited Nocturne Cycles control."""

import hashlib
import json
import math
import os
import sys
from pathlib import Path
from time import perf_counter

BOUNCES = {"max_bounces": 3, "diffuse_bounces": 1, "glossy_bounces": 2}
LOOK = "AgX - Medium High Contrast"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, allow_nan=False, indent=2)
        stream.write("\n")


def configure(bpy, job):
    scene = bpy.context.scene
    c, r = scene.cycles, scene.render
    camera = scene.camera
    bounces = {key: getattr(c, key) for key in BOUNCES}
    if (
        digest(Path(bpy.data.filepath)) != job["project"]
        or scene.get("leo_source_hash") != job["scene_sha256"]
        or (scene.frame_start, scene.frame_end, scene.frame_step) != (1, 96, 1)
        or camera is None
        or camera.name != "Track"
        or camera.data.type != "PERSP"
        or camera.data.lens != 59
        or camera.data.sensor_width != 36
        or scene.view_settings.view_transform != "AgX"
        or scene.view_settings.look != LOOK
        or bounces != BOUNCES
        or r.engine != "CYCLES"
        or r.film_transparent
        or r.use_border
        or r.resolution_percentage != 100
    ):
        raise ValueError("Expected the audited Nocturne project")

    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == "METAL"
    devices = [device.name for device in prefs.devices if device.use]
    if not devices:
        raise RuntimeError("Metal unavailable")

    c.device = "GPU"
    c.samples, c.seed = job["samples"], job["seed"]
    c.use_animated_seed = False
    c.use_adaptive_sampling = job["adaptive"] > 0
    if c.use_adaptive_sampling:
        c.adaptive_threshold = job["adaptive"]
        if not math.isclose(c.adaptive_threshold, job["adaptive"], rel_tol=1e-6):
            raise ValueError("Cycles clamped adaptive threshold")
    c.pixel_filter_type = "BOX"
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_use_gpu = True
    r.use_persistent_data = True
    r.dither_intensity = 0
    r.resolution_x, r.resolution_y = job["size"]
    image = r.image_settings
    image.file_format, image.color_mode, image.color_depth = "PNG", "RGB", "8"
    image.compression = 10
    return {
        "blender": bpy.app.version_string,
        "devices": devices,
        "device": c.device,
        "compute_device_type": prefs.compute_device_type,
        "samples": c.samples,
        "seed": c.seed,
        "use_animated_seed": c.use_animated_seed,
        "use_adaptive_sampling": c.use_adaptive_sampling,
        "denoise": c.use_denoising,
        "denoiser": c.denoiser,
        "denoising_use_gpu": c.denoising_use_gpu,
        "pixel_filter_type": c.pixel_filter_type,
        "dither_intensity": r.dither_intensity,
        "use_persistent_data": r.use_persistent_data,
        "bounces": bounces,
        "view": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "camera": camera.name,
    }


def worker(bpy, job):
    dest = Path(job["dest"])
    scene = bpy.context.scene
    settings = configure(bpy, job)
    writes = []
    for frame in job["frames"]:
        start = perf_counter()
        scene.frame_set(frame)
        path = dest / f"frame_{frame:04d}.png"
        if os.path.lexists(path):
            raise FileExistsError(path)
        scene.render.filepath = str(path)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError(f"Render failed at frame {frame}")
        writes.append({"frame": frame, "seconds": perf_counter() - start})
    result = {**job, **settings, "writes": writes}
    del result["dest"]
    write(dest / "worker.json", result)


if __name__ == "__main__":
    import bpy

    worker(bpy, json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_bytes()))
