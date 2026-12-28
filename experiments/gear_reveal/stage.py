"""Build one take of the gear reveal as an editable Blender 4.5 project.

python -m experiments.gear_reveal.stage SHOT.json TAKE.blend
"""

import argparse
import copy
import json
import os
from pathlib import Path

from experiments.gear_reveal import motion

HERE = Path(__file__).resolve().parent


def load(path, changes=None):
    """Read a shot. One that names a base holds only its changes, as dotted paths."""
    path = Path(path)
    shot = json.loads(path.read_text())
    if "base" in shot:
        shot = load(path.parent / shot["base"], shot["set"])
    for name, value in (changes or {}).items():
        *parents, last = name.split(".")
        spot = shot
        for part in parents:
            spot = spot[int(part)] if isinstance(spot, list) else spot[part]
        spot[int(last) if isinstance(spot, list) else last] = value
    return shot


def plan_for(shot):
    from experiments.gear_trial import REQUESTS
    from leonardo.transmission import design

    plan = design(json.loads(REQUESTS.read_text())[shot["request"]])
    return json.loads(json.dumps(plan))


def _key(obj, path, frame):
    obj.keyframe_insert(path, frame=frame)


def _curves(owner):
    """This block's own curves. An object and its data can share one action in Blender 4.5."""
    data = owner.animation_data
    return data.action.layers[0].strips[0].channelbag(data.action_slot).fcurves


def _between(owner, kind="LINEAR"):
    for curve in _curves(owner):
        for key in curve.keyframe_points:
            key.interpolation = kind


def build(bpy, shot):
    from mathutils import Matrix, Vector

    from experiments import forge_housing, forge_wheels
    from experiments.gear_reveal import look, parts

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    plan = plan_for(shot)
    last = shot["frames"]
    scene.frame_start, scene.frame_end = 1, last
    scene.render.fps = shot["fps"]

    case = copy.deepcopy(plan)
    for w in case["wheels"]:
        w["omega"] *= shot["turns"]
    forge_housing.create_housing(case)
    # Forge keys its bearings for 96 frames. Carry the same speed to the last frame.
    for obj in scene.objects:
        if obj.animation_data and obj.animation_data.action:
            for curve in _curves(obj):
                curve.extrapolation = "LINEAR"
    look.housing_materials(bpy, shot["table"])
    shared, sets = look.finishes(shot["metals"])

    wheels = {}
    for spec in plan["wheels"]:
        name = spec["id"]
        table = sets[name]
        designs = [("", shot["web"][name], None)]
        if name in shot.get("web_after", {}):
            designs = [
                (" | before", shot["web"][name], False),
                (" | after", shot["web_after"][name], True),
            ]
        carrier = bpy.data.objects.new(name + " | Axis", None)
        scene.collection.objects.link(carrier)
        carrier.location = (*spec["center"], 0)
        for suffix, web, late in designs:
            body = parts.finish_object(parts.wheel_mesh(spec, web), name + suffix, table, carrier)
            body["leo_wheel"], body["teeth"] = name, spec["teeth"]
            if late is not None:
                # The change falls between two exposures, so no frame blurs both webs.
                for frame, on in ((0, not late), (shot["swap_frame"] - 0.5, late)):
                    body.hide_render = body.hide_viewport = not on
                    _key(body, "hide_render", frame)
                    _key(body, "hide_viewport", frame)
                _between(body, "CONSTANT")
        keyed = name != "idler"
        forge_wheels._shaft(keyed).object(name + " | Shaft", table, carrier, 0.001)
        forge_wheels._retainer().object(name + " | Retainer", table, carrier, 0.0018)
        if keyed:
            forge_wheels._key().object(name + " | Parallel key", table, carrier, 0.0015)
        root = min((x * x + y * y) ** 0.5 for x, y in spec["profile"])
        rim = root * 0.82
        middle = (rim + 0.037 + root - 0.022) / 2
        text = f"LEONARDO  Z{spec['teeth']}  M4  20 DEG"
        parts.etched(
            name + " | Etching",
            table["etch"],
            text,
            middle,
            0.042 if root > 0.6 else 0.030,
            0.1504,
            1.2,
            carrier,
        )
        for frame in range(last + 2):
            carrier.rotation_euler.z = motion.wheel_angle(spec, shot["turns"], frame)
            _key(carrier, "rotation_euler", frame)
        _between(carrier)
        wheels[name] = carrier

    specs = {w["id"]: w for w in plan["wheels"]}
    parts.bench(shot.get("bench", []), specs, sets, shared)

    pivot = parts.arm(shot, shared)
    parts.stop(shot, shared)
    for frame in range(last + 2):
        pivot.rotation_euler.z = motion.arm_angle(shot, frame)
        _key(pivot, "rotation_euler", frame)
    _between(pivot)

    light = shot["light"]
    look.world(bpy, scene, light["world"])
    strip = look.softbox(
        bpy, "Strip", (0, 0, 3), (0, 0, 0), 100, light["strip_size"], light["strip_color"]
    )
    path = motion.Path(light["strip"])
    aim = light.get("strip_aim", [0.0, -0.1, 0.1])
    for frame in range(last + 2):
        now = path.at(max(1, min(last, frame)))
        strip.location = now["at"]
        z = (strip.location - Vector((now["at"][0] * 0.45, aim[1], aim[2]))).normalized()
        x = Vector((1, 0, 0)) - z * z.x
        x.normalize()
        strip.rotation_euler = (
            Matrix((x, z.cross(x), z)).transposed().to_euler("XYZ", strip.rotation_euler)
        )
        strip.data.energy = now["power"]
        _key(strip, "location", frame)
        _key(strip, "rotation_euler", frame)
        _key(strip.data, "energy", frame)
    for owner in (strip, strip.data):
        _between(owner)
    for box in light["boxes"]:
        shown, rise = box.get("frames"), box.get("rise")
        lamp = look.softbox(bpy, **{k: v for k, v in box.items() if k not in ("frames", "rise")})
        if shown:
            # Lit from the first of these frames to the last. It switches between two exposures.
            for frame, on in ((0, False), (shown[0] - 0.5, True), (shown[1] + 0.5, False)):
                lamp.hide_render = lamp.hide_viewport = not on
                _key(lamp, "hide_render", frame)
                _key(lamp, "hide_viewport", frame)
            _between(lamp, "CONSTANT")
        if rise:
            # Comes up from nothing over this many frames.
            for frame, power in ((shown[0] - 1, 0), (shown[0] - 1 + rise, box["power"])):
                lamp.data.energy = power
                _key(lamp.data, "energy", frame)
            _between(lamp.data)
    room = [look.softbox(bpy, **box) for box in light["room"]["boxes"]]
    for box, lamp in zip(light["room"]["boxes"], room):
        for frame in range(last + 2):
            lamp.data.energy = box["power"] * motion.room_level(shot, frame)
            _key(lamp.data, "energy", frame)
        _between(lamp.data)

    cam = shot["camera"]
    data = bpy.data.cameras.new("Lens")
    data.lens, data.sensor_width = cam["lens"], 36
    data.clip_start = 0.01
    data.dof.use_dof = True
    data.dof.aperture_blades = 9
    eye = bpy.data.objects.new("Camera", data)
    target = bpy.data.objects.new("Focus", None)
    for obj in (eye, target):
        scene.collection.objects.link(obj)
    data.dof.focus_object = target
    scene.camera = eye
    track = motion.camera(shot)
    for frame in range(last + 2):
        now = track.at(max(1, min(last, frame)))
        eye.location, target.location = now["eye"], now["focus"]
        turn = (Vector(now["aim"]) - eye.location).to_track_quat("-Z", "Y")
        eye.rotation_euler = turn.to_euler("XYZ", eye.rotation_euler)
        # The scene is drawn at one unit to 100 mm. This opens the lens to match.
        data.dof.aperture_fstop = now["fstop"] / 1.6
        _key(eye, "location", frame)
        _key(eye, "rotation_euler", frame)
        _key(target, "location", frame)
        data.dof.keyframe_insert("aperture_fstop", frame=frame)
    for owner in (eye, target, data):
        _between(owner)

    settings(scene, shot)
    look.show_marks(bpy, scene)
    scene["leo_plan"] = json.dumps(plan, sort_keys=True)
    scene["leo_shot"] = json.dumps(shot, sort_keys=True)
    scene.frame_set(1)
    return scene


def settings(scene, shot):
    render, c = scene.render, scene.cycles
    render.engine = "CYCLES"
    render.resolution_x, render.resolution_y = shot["size"]
    render.resolution_percentage = 100
    render.use_motion_blur = True
    render.motion_blur_shutter = shot["camera"]["shutter"]
    render.motion_blur_position = "CENTER"
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "16"
    render.dither_intensity = 0
    render.use_persistent_data = True
    c.device = "CPU"
    # One number, or steps of [first frame, samples] where a fast move needs more.
    steps = shot["render"]["samples"]
    for frame, count in [[1, steps]] if isinstance(steps, int) else steps:
        c.samples = count
        c.keyframe_insert("samples", frame=frame)
    _between(scene, "CONSTANT")
    c.use_adaptive_sampling = True
    c.adaptive_min_samples = 12
    c.adaptive_threshold = shot["render"]["threshold"]
    # With a dozen lamps the light tree costs a quarter more time and saves no noise.
    c.use_light_tree = False
    c.use_denoising = False  # The compositor does it, see look.show_marks.
    c.seed, c.use_animated_seed = shot["render"]["seed"], True
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 4, 1, 4
    c.sample_clamp_indirect = 6.0
    c.caustics_reflective = c.caustics_refractive = False
    c.filter_width = 1.5
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"


def create(source, dest):
    import bpy

    dest = Path(dest)
    if os.path.lexists(dest) or dest.suffix != ".blend":
        raise ValueError("Expected a new .blend path")
    build(bpy, load(source))
    bpy.ops.wm.save_as_mainfile(filepath=str(dest.resolve()), compress=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shot", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    create(args.shot, args.dest)
