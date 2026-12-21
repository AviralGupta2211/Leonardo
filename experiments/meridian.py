"""Editable brass regulator for the Leonardo III development set. Runs inside Blender."""

import argparse
import json
import math
import sys
import time
from pathlib import Path

N = 96
SIZES = {360: (640, 360), 720: (1280, 720), 1080: (1920, 1080)}


def pose(frame, moving):
    """One smooth sweep and independently phased key light. Units are radians and metres."""
    u = (frame - 1) / (N - 1)
    turn = math.pi * (0.89 - 0.78 * u + 0.034 * math.sin(math.tau * u))
    key = (-4.2 + 8.4 * u, -2.0 + 1.55 * math.sin(math.tau * u), 4.6)
    azimuth = (u - 0.5) * 0.55 if moving else 0.0
    camera = (7.5 * math.sin(azimuth), -7.5 * math.cos(azimuth), 7.9)
    return turn, key, camera


def paint(name, rgb, metallic=0.0, rough=0.31):
    import bpy

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*rgb, 1)
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = rough
    return mat


def finish(name, mat, bevel=0, parent=None):
    import bpy

    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    if bevel:
        mod = obj.modifiers.new("Machined edges", "BEVEL")
        mod.width = bevel
        mod.segments = 4
        mod.harden_normals = True
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    obj.parent = parent
    return obj


def disk(name, radius, height, z, mat, x=0, parent=None):
    import bpy

    bpy.ops.mesh.primitive_cylinder_add(
        vertices=128, radius=radius, depth=height, location=(x, 0, z)
    )
    return finish(name, mat, min(height * 0.31, radius * 0.16, 0.04), parent)


def bar(name, xyz, size, mat, bevel, angle=0, parent=None):
    import bpy

    bpy.ops.mesh.primitive_cube_add(size=1, location=xyz)
    ob = bpy.context.object
    ob.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    ob.rotation_euler.z = angle
    return finish(name, mat, bevel, parent)


def dial():
    from math import cos, sin, tau

    import bpy

    brass = paint("Champagne brass", (0.76, 0.39, 0.117), 0.91, 0.235)
    bronze = paint("Dark bronze", (0.21, 0.099, 0.039), 0.88)
    slate = paint("Midnight enamel", (0.014, 0.052, 0.076), 0.41, 0.29)
    ink = paint("Graphite", (0.011, 0.017, 0.024), 0.53)
    coral = paint("Vermilion", (0.68, 0.038, 0.014), 0.15, 0.22)
    opal = paint("Porcelain", (0.82, 0.84, 0.71), 0.16)
    disk("Bezel", 2.02, 0.27, 0.135, bronze)
    disk("Outer lip", 2.0, 0.085, 0.30, brass)
    disk("Gasket", 1.943, 0.062, 0.334, ink)
    disk("Graduated face", 1.88, 0.048, 0.36, slate)
    disk("Inner gold reveal", 1.415, 0.03, 0.388, brass)
    disk("Inset", 1.394, 0.063, 0.383, ink)
    disk("Inner enamel", 1.317, 0.025, 0.415, slate)
    for i in range(60):
        a = tau * i / 60
        major = i % 5 == 0
        length = 0.225 if major else 0.104
        r = 1.789 - length / 2
        bar(
            f"Index {i:02}",
            (r * cos(a), r * sin(a), 0.401),
            (length, 0.064 if major else 0.023, 0.032),
            brass if major else opal,
            0.007,
            a,
        )
    for i in range(12):
        a = tau * i / 12
        x, y = 1.49 * cos(a), 1.49 * sin(a)
        pin = disk("Stud", 0.027, 0.024, 0.393, coral if i == 3 else brass, x)
        pin.location.y = y
    for i, (size, text, y) in enumerate(
        [(0.145, "M E R I D I A N", -0.66), (0.092, "L   /   I I I", -0.87)]
    ):
        bpy.ops.object.text_add(location=(0, y, 0.43))
        label = finish(f"Engraving {i}", opal if i == 0 else brass)
        label.data.body = text
        label.data.align_x = "CENTER"
        label.data.size = size
        label.data.extrude = 0.002
    disk("Arbor", 0.257, 0.119, 0.48, bronze)
    bpy.ops.object.empty_add(type="PLAIN_AXES")
    hand = bpy.context.object
    hand.name = "Sweep"
    bar("Beam", (0.49, 0, 0.57), (2.355, 0.152, 0.078), brass, 0.032, parent=hand)
    bar("Lacquer", (0.957, 0, 0.611), (1.404, 0.06, 0.018), coral, 0.007, parent=hand)
    disk("Counterweight", 0.227, 0.118, 0.568, brass, -0.62, hand)
    disk("Onyx", 0.161, 0.038, 0.627, ink, -0.62, hand)
    disk("Counterweight inlay", 0.053, 0.023, 0.646, opal, -0.62, hand)
    disk("Knurled cap", 0.209, 0.125, 0.64, brass)
    disk("Cap recess", 0.142, 0.034, 0.704, ink)
    disk("Pivot", 0.075, 0.037, 0.725, brass)
    bar("Slot", (0, 0, 0.744), (0.102, 0.021, 0.004), bronze, 0.001, -0.45)
    return hand


def aim(obj, target):
    from mathutils import Vector

    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def light(name, xyz, watt, scale, color, target):
    import bpy

    bpy.ops.object.light_add(type="AREA", location=xyz)
    obj = bpy.context.object
    obj.name = name
    obj.data.shape = "DISK"
    obj.data.energy, obj.data.size, obj.data.color = watt, scale, color
    aim(obj, target)
    return obj


def build(path, moving, assembly=None):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, N
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (0.18, 0.2, 0.25)
    r = scene.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = 640, 360, 100
    r.fps, r.fps_base, r.filepath = 24, 1, "//frame_"
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.image_settings.compression = 12
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.cycles.samples = 16
    scene.cycles.max_bounces = 5
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.use_animated_seed = False
    scene.cycles.sample_clamp_indirect = 5
    scene.cycles.seed = 37
    bpy.ops.mesh.primitive_plane_add(size=100)
    finish("Stage", paint("Petrol velvet", (0.014, 0.025, 0.034), 0, 0.61))
    if assembly:
        from assembly_blend import assemble

        target, scale = assemble(assembly)
        hand = None
    else:
        target, hand = (0, 0, 0.115), dial()
    key = light("Travelling softbox", (-4, -2, 4.6), 790, 2.15, (1, 0.80, 0.57), target)
    light("Strip", (1.9, 4.1, 4.2), 360, 3.25, (0.61, 0.80, 1), target)
    light("Fill", (-3.5, -3.2, 5.8), 260, 4.7, (1, 0.94, 0.84), target)
    bpy.ops.object.camera_add()
    camera = scene.camera = bpy.context.object
    camera.name, camera.data.lens = "Observer", 55
    camera.data.sensor_fit = "HORIZONTAL"
    for i in range(1, N + 1):
        angle, position, view = pose(i, moving)
        if hand:
            hand.rotation_euler.z = angle
            hand.keyframe_insert("rotation_euler", index=2, frame=i)
        key.location = position
        if assembly:
            offsets = (view[0] + 3.2, view[1] * 1.34, 2.45)
            view = [v + scale * d for v, d in zip(target, offsets, strict=True)]
        camera.location = view
        for obj in (key, camera):
            aim(obj, target)
            if moving or obj == key:
                for field in ("location", "rotation_euler"):
                    obj.keyframe_insert(field, frame=i)
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
                area.spaces.active.overlay.show_overlays = False
    bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=False)


def execute(args):
    import bpy

    start = time.perf_counter()
    dest = args.dest.resolve()
    dest.mkdir(exist_ok=False)
    if args.build:
        build(dest / "shot.blend", args.moving, args.assembly)
        return
    scene = bpy.context.scene
    if not bpy.data.filepath:
        raise ValueError("Load the development project first")
    r, cycles = scene.render, scene.cycles
    r.resolution_x, r.resolution_y = SIZES[args.height]
    r.use_persistent_data = True
    r.filepath = str(dest / "frame_")
    cycles.samples, cycles.seed = args.samples, args.seed
    cycles.denoising_use_gpu = args.gpu_denoise
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == "METAL"
    names = [d.name for d in prefs.devices if d.use]
    if not names:
        raise RuntimeError("No Metal device")
    cycles.device = "GPU"
    times = []

    def written(scene, *_):
        times.append([scene.frame_current, time.perf_counter() - start])

    bpy.app.handlers.render_write.append(written)
    if args.probe:
        for f in (1, 48, 96):
            scene.frame_set(f)
            r.filepath = str(dest / f"frame_{f:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.render.render(animation=True)
    meta = {
        "times": times,
        "device": names,
        "blender": bpy.app.version_string,
        "samples": cycles.samples,
        "seed": cycles.seed,
        "gpu_denoise_requested": cycles.denoising_use_gpu,
        "height": args.height,
        "moving": bool(scene.camera.animation_data),
        "probe": args.probe,
    }
    (dest / "render.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    parser = argparse.ArgumentParser()
    parser.add_argument("dest", type=Path)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--assembly", type=Path)
    parser.add_argument("--moving", action="store_true")
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--seed", type=int, default=37)
    parser.add_argument("--height", type=int, choices=SIZES, default=360)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--gpu-denoise", action="store_true")
    execute(parser.parse_args(sys.argv[sys.argv.index("--") + 1 :]))
