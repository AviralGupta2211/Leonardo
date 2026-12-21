"""Blender 4.5 entry point. Build the product once, then reopen it in each timed arm."""

import hashlib
import json
import sys
from math import cos, radians, sin
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def aim(obj, xyz, target=(0, 0, 0), roll=0):
    from mathutils import Quaternion, Vector

    obj.location = xyz
    view = (Vector(target) - Vector(xyz)).to_track_quat("-Z", "Y")
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = view @ Quaternion((0, 0, 1), radians(roll))


def key(obj, frame):
    for prop in ("location", "rotation_quaternion"):
        obj.keyframe_insert(data_path=prop, frame=frame)


def build(path, variant):
    import bpy
    from lumen_optic import build as optic

    if path.exists():
        raise FileExistsError(path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Lumen"
    scene.frame_start, scene.frame_end = 1, 96
    r = scene.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100
    r.fps = 24
    r.dither_intensity = 0
    r.film_transparent = True
    r.use_motion_blur = False
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.color_depth = "8"
    r.image_settings.compression = 10
    view = scene.view_settings
    view.view_transform = "AgX"
    view.look = "AgX - Medium High Contrast"
    c = scene.cycles
    c.samples = 32
    c.seed = 37
    c.use_animated_seed = False
    c.use_adaptive_sampling = False
    c.max_bounces = 8
    c.transmission_bounces = 6
    c.glossy_bounces = 4
    c.diffuse_bounces = 2
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    world = bpy.data.worlds.new("Cove")
    world.color = (0.10, 0.13, 0.19)
    scene.world = world
    optic(scene, variant)

    def add(data):
        obj = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(obj)
        return obj

    def strip(name, location, width, height, watts, color, roll=0):
        light = bpy.data.lights.new(name, "AREA")
        light.shape = "RECTANGLE"
        light.size = width
        light.size_y = height
        light.energy = watts
        light.color = color
        obj = add(light)
        obj.visible_camera = False
        aim(obj, location, roll=roll)
        return obj

    cam = add(bpy.data.cameras.new("Dolly"))
    cam.data.lens = 50
    scene.camera = cam
    sweep = strip("Travelling silk", (-3, -3, 4), 1.3, 5.5, 460, (1, 0.87, 0.7))
    strip("Glacier", (2.1, 3.4, -0.4), 0.76, 4.8, 600, (0.48, 0.74, 1), 28)
    strip("Bounce", (5.2, -3.8, 2.7), 3.8, 4, 185, (0.74, 0.85, 1))
    strip("Copper", (-4.5, 1, -2.5), 0.6, 3.9, 375, (1, 0.51, 0.21), -42)
    strip("Skylight", (-0.6, 1.3, 5.3), 3.4, 0.42, 175, (0.68, 0.89, 1), -25)
    for frame in range(1, 97):
        t = (frame - 1) / 95
        u = t * t * (3 - 2 * t)
        az, el = radians(-79 + 40 * u), radians(31 + 22 * u)
        d = 9.25 - 0.88 * u
        aim(
            cam,
            (d * cos(az) * cos(el), d * sin(az) * cos(el), d * sin(el)),
            (0, 0, 0.03),
            33 - 12 * u,
        )
        key(cam, frame)
        aim(sweep, (-4.6 + 4.8 * u, -2.4 - 1.7 * u, 2.8 + 1.3 * u), roll=18 - 25 * u)
        key(sweep, frame)
        sweep.data.energy = 400 + 135 * sin(t * 3.14159)
        sweep.data.keyframe_insert(data_path="energy", frame=frame)
    scene.frame_set(1)
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(path)):
        raise RuntimeError("Build failed")


def align(rect, w, h, tile=32):
    """Expand the window so all removed margins are multiples of a network stride."""
    x, y, u, v = rect
    return (
        x // tile * tile,
        y // tile * tile,
        w - (w - u) // tile * tile,
        h - (h - v) // tile * tile,
    )


def draw(job):
    import bpy

    s = bpy.context.scene
    r, c = s.render, s.cycles
    path = Path(bpy.data.filepath)
    dest = Path(job["dest"])
    if sha(path) != job["project"] or r.engine != "CYCLES" or not r.film_transparent:
        raise ValueError("Unexpected input")
    # These guards reject unrelated inputs. They do not authenticate a project.
    if (
        s.name != "Lumen"
        or s.camera is None
        or s.camera.name != "Dolly"
        or (s.frame_start, s.frame_end) != (1, 96)
        or not {"Prime | 50 mm", "Prime | focus ring", "Prime | floating cell", "Travelling silk"}
        <= set(s.objects.keys())
    ):
        raise ValueError("Expected a generated Lumen project")
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == "METAL"
    devices = [d.name for d in prefs.devices if d.use]
    if not devices:
        raise RuntimeError("Metal unavailable")
    c.device = "GPU"
    c.samples, c.seed = job["samples"], job["seed"]
    c.denoising_use_gpu = True
    c.use_adaptive_sampling = bool(job["adaptive"])
    if c.use_adaptive_sampling:
        c.adaptive_threshold = job["adaptive"]
    r.use_persistent_data = True
    w, h = job["size"]
    r.resolution_x, r.resolution_y = w, h
    full = (0, 0, w, h)
    boxes = {}
    start = perf_counter()
    mode = job["mode"]
    if mode != "full":
        from lumen_bounds import project

        for f in job["frames"]:
            s.frame_set(f)
            boxes[f] = tuple(project(s, bpy.context.evaluated_depsgraph_get(), w, h))
            if mode in ("aligned", "locked"):
                boxes[f] = align(boxes[f], w, h)
        if mode in ("fixed", "locked"):
            a, b, x, y = zip(*boxes.values())
            boxes = dict.fromkeys(boxes, (min(a), min(b), max(x), max(y)))
    plan = perf_counter() - start
    writes = []
    for frame in job["frames"]:
        tick = perf_counter()
        s.frame_set(frame)
        rect = boxes.get(frame, full)
        lft, bot, right, top = rect
        if not (0 <= lft < right <= w and 0 <= bot < top <= h):
            raise ValueError("Invalid render window")
        r.use_border = r.use_crop_to_border = rect != full
        if r.use_border:
            # Blender truncates the normalized limits after conversion to float32.
            r.border_min_x, r.border_min_y = (lft + 0.125) / w, (bot + 0.125) / h
            r.border_max_x, r.border_max_y = min(1, (right + 0.125) / w), min(1, (top + 0.125) / h)
        r.filepath = str(dest / f"layer_{frame:04d}.png")
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Render stopped")
        writes.append({"frame": frame, "rect": rect, "seconds": perf_counter() - tick})
    result = dict(job)
    del result["dest"]
    result.update(
        writes=writes,
        plan_s=plan,
        devices=devices,
        blender=bpy.app.version_string,
        meshes=sum(o.type == "MESH" for o in s.objects),
        denoiser=c.denoiser,
        bounces=c.max_bounces,
        view=s.view_settings.view_transform,
    )
    with (dest / "worker.json").open("x") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1 :]
    if args[0] == "build":
        build(Path(args[1]), args[2])
    else:
        draw(json.loads(Path(args[0]).read_text()))
