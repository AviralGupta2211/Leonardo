"""Original motion and studio for the exposed gear assembly, Blender 4.5."""

import hashlib
import json
import math
import os
import sys
from pathlib import Path

PRESETS = ("hero", "detail", "fill")


def light_balance(preset):
    if preset not in PRESETS:
        raise ValueError("Unknown preset")
    # Same optics and key timing. Lift the sky while retaining a warm grazing return.
    if preset == "fill":
        return (0.119, 0.141, 0.173), 0.82, 0.88
    return (0.042, 0.055, 0.078), 1.0, 1.0


def motion(t, width, preset):
    u = t * t * (3 - 2 * t)
    # Dolly towards the output bearing while moving the key across the flanks.
    orientation = 0.67 - 0.41 * u
    elevation = math.radians(34 + 13 * u)
    radius = width * (1.43 - 0.11 * u) + 1.32
    target = (0.06 + 0.14 * u, -0.014, 0.035)
    if preset == "detail":
        orientation = 0.74 - 0.48 * u
        elevation = math.radians(27 + 15 * u)
        radius = width * (1.04 - 0.11 * u) + 1.08
        target = (0.12 + 0.41 * u, -0.045, 0.105)
    radial = radius * math.cos(elevation)
    eye = (
        target[0] + radial * math.sin(orientation),
        target[1] - radial * math.cos(orientation),
        target[2] + radius * math.sin(elevation),
    )
    key = (-3.65 + 5.25 * u, 1.56 + 0.9 * u, 3.72 + 0.41 * math.sin(math.pi * t))
    return eye, target, key, 137 + 49 * math.cos(math.pi * t) + 78 * math.sin(math.pi * t)


def studio(bpy, plan, preset):
    from forge_housing import create_housing
    from forge_wheels import create_wheels
    from gear_studio import look_at

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, 96
    scene.render.fps = 24
    scene.render.engine = "CYCLES"
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.dither_intensity = 0
    c = scene.cycles
    c.samples = 64
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.02
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.pixel_filter_type = "BOX"
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 3, 1, 2
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.world = bpy.data.worlds.new("Blue hour")
    sky, scale, silk = light_balance(preset)
    scene.world.color = sky
    create_housing(plan)
    wheels = create_wheels(plan)
    for k, obj in wheels.items():
        obj["leo_wheel"] = k
    width = (sum(v["teeth"] for v in plan["wheels"]) + 2) * plan["module"]

    def light(name, position, target, power, size, rgb):
        data = bpy.data.lights.new(name + " softbox", "AREA")
        data.shape = "RECTANGLE"
        data.size, data.size_y = size
        data.color = rgb
        data.energy = power * (silk if name == "Silk" else scale)
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.location = position
        look_at(obj, target)
        return obj

    key = light("Key", (0, 1, 4), (0, 0, 0), 130, (2.65, 0.84), (1, 0.95, 0.88))
    light("Kicker", (-1.7, 2.2, 0.85), (0.25, 0, 0.08), 62, (3.1, 0.17), (0.59, 0.76, 1))
    light("Gold return", (2.85, -0.28, 1.24), (0.17, 0, 0.08), 53, (0.38, 2.55), (1, 0.65, 0.34))
    light("Silk", (-2.4, -3.3, 3.15), (-0.31, 0, 0.06), 172, (3.6, 2.15), (0.78, 0.90, 1))

    data = bpy.data.cameras.new("59 mm")
    data.lens = 59
    data.sensor_width = 36
    cam = bpy.data.objects.new("Track", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    for frame in range(1, 97):
        eye, focus, position, power = motion((frame - 1) / 95, width, preset)
        cam.location = eye
        look_at(cam, focus)
        key.location = position
        look_at(key, (0, 0, 0.10))
        key.data.energy = power * scale
        key.data.keyframe_insert("energy", frame=frame)
        for obj in (key, cam):
            obj.keyframe_insert("location", frame=frame)
            obj.keyframe_insert("rotation_euler", frame=frame)
    scene.frame_set(1)
    return scene


def create(bpy, source, dest, preset):
    if os.path.lexists(dest) or dest.suffix != ".blend" or preset not in PRESETS:
        raise ValueError("Expected new file and a known shot")
    data = source.read_bytes()
    plan = json.loads(data)
    scene = studio(bpy, plan, preset)
    scene["leo_source_hash"] = hashlib.sha256(data).hexdigest()
    scene["leo_source"] = json.dumps(plan, sort_keys=True)
    scene["forge_preset"] = preset
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(dest), compress=True):
        raise RuntimeError("Saving the project failed")


if __name__ == "__main__":
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    src, target, preset = sys.argv[sys.argv.index("--") + 1 :]
    create(bpy, Path(src), Path(target), preset)
