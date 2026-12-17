"""Blender 4.5 worker. Run only through a clean background Blender process."""

import hashlib
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from language import validate

SKIES = {
    "daylight": ((0.50, 0.64, 0.86), (1.0, 0.83, 0.62), 4.4, 0.41),
    "sunset": ((0.42, 0.33, 0.51), (1, 0.46, 0.18), 4.1, 0.32),
    "overcast": ((0.72, 0.79, 0.84), (0.87, 0.91, 1), 1.5, 0.68),
    "moonlight": ((0.07, 0.13, 0.30), (0.38, 0.59, 1), 0.90, 0.35),
}


def world(scene, plan, sky):
    color, tint, energy, ambient = SKIES[plan["light"]]
    art = plan.get("art", {})
    if "sky" in art:
        from pigment import rgb

        color = rgb(art["sky"])
        # Retain horizon luminance in the lake mirror. This is an emissive
        # environment, so it can exceed a diffuse surface's radiance.
        ambient = 0.88 if not sky else 0.52
    scene.world.use_nodes = True
    nt = scene.world.node_tree
    background = nt.nodes["Background"]
    background.inputs["Strength"].default_value = ambient
    if sky:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = sky
        env.location = (-700, 0)
        mix = nt.nodes.new("ShaderNodeMixRGB")
        mix.location = (-420, 0)
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = 1 if "sky" in art or plan["light"] == "moonlight" else 0.68
        mix.inputs[2].default_value = (*color, 1)
        nt.links.new(env.outputs[0], mix.inputs[1])
        nt.links.new(mix.outputs[0], background.inputs[0])
    else:
        coord = nt.nodes.new("ShaderNodeTexCoord")
        coord.location = (-900, 0)
        xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
        xyz.location = (-660, 0)
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.location = (-450, 0)
        nt.links.new(coord.outputs["Generated"], xyz.inputs[0])
        nt.links.new(xyz.outputs[2], ramp.inputs[0])
        ramp.color_ramp.elements[0].color = (*(c * 1.6 for c in color), 1)
        ramp.color_ramp.elements[1].color = (*(c * 0.48 for c in color), 1)
        nt.links.new(ramp.outputs[0], background.inputs[0])
    bpy.ops.object.light_add(type="SUN", location=(-2, 1, 4))
    sun = bpy.context.object
    sun.name = "Daylight"
    sun.data.energy = energy
    sun.data.color = tint
    sun.data.angle = math.radians(16 if plan["light"] == "overcast" else 3.75)
    if art.get("light_quality") == "hard":
        sun.data.angle = math.radians(1.35)
    elif art.get("light_quality") == "soft":
        sun.data.angle = math.radians(18)
    for f in [1, scene.frame_end]:
        dx = (f - 1) / (scene.frame_end - 1) if plan["moving_light"] else 0.35
        z = 0.36 if plan["light"] == "sunset" else 1.1
        x, y = 1.3 - 0.6 * dx, -0.89 + 1.4 * dx
        side = art.get("sun")
        if side == "right":
            x = -x
        elif side == "overhead":
            z = 5.0
        elif side in {"side", "low"}:
            z = 0.52 if side == "side" else 0.23
        sun.rotation_euler = Vector((x, y, -z)).to_track_quat("-Z", "Y").to_euler()
        if plan["moving_light"]:
            sun.keyframe_insert("rotation_euler", frame=f)


def camera(scene, plan, spec, settings):
    focus, eye, lens = spec
    target = Vector(focus)
    offset = Vector(eye) - target
    landscape = plan["family"] == "landscape"
    distance = offset.length
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    scene.camera = cam
    cam.name = "Taking lens"
    cam.data.sensor_width = 36
    cam.data.lens = lens / settings["framing"]
    cam.data.clip_start = 0.005 if not landscape else 0.05
    cam.data.clip_end = max(5000, distance * 150)
    if plan["family"] == "tabletop":
        cam.data.dof.use_dof = True
        cam.data.dof.aperture_fstop = 5.6
        cam.data.dof.aperture_blades = 9
    if plan["camera"] == "scan":
        from sensor import offsets

        shifts = offsets(settings["width"], scene.frame_end, plan["speed"])
        cam.data.sensor_fit = "HORIZONTAL"
    # Bake smoothstep paths to editable keys. Camera.speed controls path extent.
    for f in range(1, scene.frame_end + 1):
        t = (f - 1) / (scene.frame_end - 1)
        phase = (t * t * (3 - 2 * t) - 0.5) * min(2, plan["speed"])
        direction = plan["camera"]
        v = offset.copy()
        aim = target.copy()
        if direction in ("push", "pull"):
            v *= 1 + (0.12 if direction == "pull" else -0.12) * phase
        if direction == "orbit":
            angle = phase * 0.38
            v.x = math.cos(angle) * offset.x - math.sin(angle) * offset.y
            v.y = math.sin(angle) * offset.x + math.cos(angle) * offset.y
        if direction == "pan":
            right = Vector((0, 0, 1)).cross(offset).normalized()
            aim += right * phase * distance * 0.052 * plan.get("direction", 1)
        cam.location = target + v
        cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.dof.focus_distance = v.length
        if direction == "scan":
            cam.data.shift_x = shifts[f - 1] / settings["width"]
            cam.data.keyframe_insert("shift_x", frame=f)
        elif direction != "locked":
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_euler", frame=f)
            if cam.data.dof.use_dof:
                cam.data.dof.keyframe_insert("focus_distance", frame=f)
    if landscape:
        return
    power = 0.15 if plan["light"] == "moonlight" else 1
    for pos, size, w, color in (
        ((-0.6, -0.47, 1.15), 0.81, 14, (1, 0.94, 0.80)),
        ((0.4, 0.52, 0.64), 0.48, 11, (0.78, 0.89, 1)),
    ):
        bpy.ops.object.light_add(type="AREA", location=target + Vector(pos) * distance)
        box = bpy.context.object
        box.name = "Silk"
        box.data.shape = "RECTANGLE"
        box.data.size = size * distance
        box.data.size_y = 0.6 * size * distance
        box.data.energy = w * distance**2 * power
        box.data.color = color
        box.rotation_euler = (-Vector(pos)).to_track_quat("-Z", "Y").to_euler()


def configure(scene, settings):
    scene.frame_start, scene.frame_end = 1, settings["frames"]
    scene.render.fps = 24
    scene.unit_settings.system = "METRIC"
    scene.render.engine = "CYCLES"
    device = "CPU"
    if settings["device"] == "METAL":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        for entry in prefs.devices:
            entry.use = entry.type == "METAL"
        device = ", ".join(x.name for x in prefs.devices if x.use)
        if not device:
            raise RuntimeError("Requested Metal device unavailable")
        scene.cycles.device = "GPU"
    scene.cycles.samples = settings["samples"]
    scene.cycles.max_bounces = 7
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    scene.cycles.seed = 41
    scene.render.use_persistent_data = True
    scene.render.resolution_x = settings["width"]
    scene.render.resolution_y = settings["width"] * 9 // 16
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = settings["ev"]
    return device


def main(root):
    start = time.perf_counter()
    plan = validate(json.loads((root / "plan.json").read_text()))
    settings = json.loads((root / "settings.json").read_text())
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene = bpy.context.scene
    device = configure(scene, settings)
    assets = {}

    def load(name):
        if settings["assets"] == "procedural":
            return None
        path = HERE / "resources" / name
        assets[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        image = bpy.data.images.load(str(path))
        image.pack()
        return image

    if plan["family"] == "tabletop":
        import tabletop

        spec = tabletop.build(scene, plan, load("wood.jpg"))
    elif plan["family"] == "landscape":
        import landscape

        spec = landscape.build(scene, plan)
    else:
        import kinetic

        spec = kinetic.build(scene, plan)
    world(scene, plan, load("sky.hdr"))
    camera(scene, plan, spec, settings)
    scene["brief"] = plan["brief"]
    scene["assets"] = settings["assets"]
    scene["plan_sha256"] = hashlib.sha256((root / "plan.json").read_bytes()).hexdigest()
    scene.frame_set(1)
    folder = root / "frames"
    folder.mkdir()
    scene.render.filepath = "//frames/frame_"
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "shot.blend"), relative_remap=False)
    scene.render.filepath = str(folder / "frame_")
    ready = time.perf_counter()
    sensor = None
    if settings.get("reuse"):
        from sensor import render_plate

        sensor = render_plate(bpy, root, plan, settings)
    else:
        bpy.ops.render.render(animation=True)
    finish = time.perf_counter()
    info = {
        "version": bpy.app.version_string,
        "sensor": sensor,
        "engine": scene.render.engine,
        "device": device,
        "samples": scene.cycles.samples,
        "build_s": ready - start,
        "render_s": finish - ready,
        "assets": assets,
        "objects": len(scene.objects),
        "plan_sha256": scene["plan_sha256"],
    }
    with (root / "render.json").open("x") as handle:
        json.dump(info, handle, indent=2, allow_nan=False)


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
