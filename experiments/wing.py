"""Blender 4.5 experiment. One editable rig, two takes and a direct-light check."""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docs"))
from leonardo_probe import directional, discover, fraction, smooth

# One unit represents 100 mm. Motion uses the same probe as the analytic trial.
MM = 0.01
KEY = Vector((0.75, -1.05, -1)).normalized()
RAIL = Vector(discover(directional(0.75, -1.05)))
Z = Vector((0, 0, 1))
COUNT = 96


def metal(name, color, metallic, rough):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = rough
    return mat


def finish(obj, name, mat, bevel=0, parent=None):
    obj.name = name
    obj.data.materials.append(mat)
    if parent:
        obj.parent = parent
    if bevel:
        mod = obj.modifiers.new("Edge roll", "BEVEL")
        mod.width = bevel * MM
        mod.segments = 3
        mod.harden_normals = True
        obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


def pin(name, radius, depth, pos, mat, parent=None, axis=Z):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=64, radius=radius * MM, depth=depth * MM, location=Vector(pos) * MM
    )
    obj = finish(bpy.context.object, name, mat, min(0.3, depth * 0.18), parent)
    obj.rotation_euler = axis.to_track_quat("Z", "Y").to_euler()
    return obj


def engraving(obj, label, points, radius, mat):
    line = bpy.data.curves.new(label, "CURVE")
    line.dimensions = "3D"
    line.bevel_depth = MM * radius
    line.bevel_resolution = 1
    line.materials.append(mat)
    for path in points:
        spline = line.splines.new("POLY")
        spline.points.add(len(path) - 1)
        for p, (x, y, z) in zip(spline.points, path):
            p.co = (x * MM, y * MM, z * MM, 1)
    item = bpy.data.objects.new(label, line)
    bpy.context.collection.objects.link(item)
    item.parent = obj


def half_width(t):
    return 4.4 * (1 - t) ** 1.5 + 7.5 * math.sin(math.pi * t) ** 0.82


def feather(i, metal, edge, enamel):
    length = 132 - 7 * i
    side = []
    for j in range(33):
        t = j / 32
        side.append((length * t, half_width(t)))
    rim = [(x, -w) for x, w in side] + list(reversed(side[:-1]))
    rim.extend(
        [
            (-4.4 * math.sin(j * math.pi / 12), 4.4 * math.cos(j * math.pi / 12))
            for j in range(1, 12)
        ]
    )
    v = [(x * MM, y * MM, z * MM) for z in (-0.30, 0.30) for x, y in rim]
    n = len(rim)
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    faces.extend((j, (j + 1) % n, (j + 1) % n + n, j + n) for j in range(n))
    mesh = bpy.data.meshes.new(f"Forged vane {i + 1}")
    mesh.from_pydata(v, [], faces)
    mesh.update()
    item = bpy.data.objects.new(f"Vane {i + 1:02}", mesh)
    bpy.context.collection.objects.link(item)
    finish(item, item.name, metal, 0.145)
    item.data.materials.append(edge)
    item.modifiers["Edge roll"].material = 1
    # Each detail follows the same rigid body, including the fine inlay lines.
    ribs = []
    for sign in (-1, 1):
        ribs.append(
            [
                (length * t, sign * 0.83 * half_width(t), 0.32)
                for t in (j / 48 for j in range(5, 47))
            ]
        )
        for k in range(16):
            t = 0.14 + 0.043 * k
            ribs.append(
                [
                    (t * length, 0.55 * sign, 0.319),
                    ((t + 0.078) * length, sign * 0.79 * half_width(t + 0.078), 0.319),
                ]
            )
    engraving(item, "Etched barbs", ribs, 0.092, enamel)
    engraving(item, "Spine", [[(length * 0.065, 0, 0.32), (length * 0.93, 0, 0.32)]], 0.26, edge)
    for x, r in [(0, 4.25), (length * 0.10, 1.28)]:
        pin("Bushing", r, 0.32, (x, 0, 0.45), enamel, item)
        pin("Brass stud", r * 0.68, 0.22, (x, 0, 0.71), edge, item)
    return item


def animate(items, stroke):
    for i, item in enumerate(items):
        z = 50 + 1.4 * i
        rest = Vector((-0.75 * z, 1.05 * z, z))
        for frame in range(1, COUNT + 1):
            t = (frame - 1) / (COUNT - 1)
            angle = math.radians(6 + i * (3.4 + 9.3 * smooth((t - 0.045) / 0.86)))
            item.location = (rest + RAIL * (stroke * fraction(t, i))) * MM
            item.rotation_euler[2] = angle
            item.keyframe_insert("location", frame=frame)
            item.keyframe_insert("rotation_euler", index=2, frame=frame)
        for curve in item.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"


def build(scene):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.1
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.frame_start, scene.frame_end = 1, COUNT
    scene.render.fps = 24
    alloys = [
        metal("Champagne", (0.72, 0.42, 0.14), 0.86, 0.28),
        metal("Old gold", (0.51, 0.23, 0.058), 0.82, 0.3),
        metal("Satin brass", (0.81, 0.55, 0.23), 0.9, 0.24),
    ]
    edge = metal("Polished gold", (0.94, 0.60, 0.21), 0.92, 0.17)
    enamel = metal("Petrol enamel", (0.014, 0.060, 0.078), 0.5, 0.27)
    paper = metal("Vellum", (0.79, 0.70, 0.56), 0, 0.84)
    bpy.ops.mesh.primitive_plane_add(size=100)
    finish(bpy.context.object, "Ivory paper", paper)
    pin("Base", 13, 2, (0, 0, 1), enamel)
    pin("Bezel", 11, 0.72, (0, 0, 2.34), edge)
    pin("Cap", 9, 1.4, (0, 0, 3.30), enamel)
    pin("Guide", 1.64, 140, RAIL * 70, edge, axis=RAIL)
    pin("End stop", 3.8, 2, RAIL * 140, enamel, axis=RAIL)
    pin("End cap", 2.63, 1.1, RAIL * 141.5, edge, axis=RAIL)
    items = [feather(i, alloys[i % 3], edge, enamel) for i in range(7)]
    bpy.ops.object.light_add(type="SUN", location=(-2, 4, 5))
    key = bpy.context.object
    key.name = "Parallel key"
    key.rotation_euler = KEY.to_track_quat("-Z", "Y").to_euler()
    key.data.angle = 0
    key.data.energy = 6.7
    key.data.shadow_filter_radius = 0.18
    key.data.color = (1.0, 0.91, 0.74)
    for pos, size, power, color in [
        ((-0.8, -1, 2.5), 1.9, 65, (1.0, 0.88, 0.71)),
        ((1, 2.8, 2.3), 1.4, 115, (0.64, 0.83, 1.0)),
    ]:
        bpy.ops.object.light_add(type="AREA", location=pos)
        obj = bpy.context.object
        obj.data.energy = power * 0.62
        obj.data.diffuse_factor = 0.03
        obj.data.shape = "DISK"
        obj.data.size = size
        obj.data.color = color
        obj.rotation_euler = (
            (Vector((0, 0.7, 0.48)) - obj.location).to_track_quat("-Z", "Y").to_euler()
        )
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.106, 0.16, 0.24, 1)
    bpy.ops.object.camera_add()
    camera = bpy.context.object
    scene.camera = camera
    camera.name = "Wing and shadow"
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 2.90
    camera.location = Vector((0.22, 0.60, 0.43)) + Vector((0, -0.8, 0.6)) * 5
    camera.rotation_euler = (Vector((0, 0.8, -0.6)).to_track_quat("-Z", "Y")).to_euler()
    camera.rotation_euler.rotate_axis("Z", -0.43)
    scene.view_settings.exposure = -0.35
    scene.view_settings.look = "AgX - Medium High Contrast"
    return items


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stroke", type=float, default=32.0, choices=(0.0, 32.0))
    parser.add_argument("--frames", type=int, nargs="+")
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--path-trace", action="store_true")
    parser.add_argument("--metal", action="store_true")
    opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    root = opts.out.resolve()
    root.mkdir(parents=True)
    (root / "frames").mkdir()
    start = time.perf_counter()
    scene = bpy.context.scene
    items = build(scene)
    animate(items, opts.stroke)
    scene["rail_stroke_mm"] = opts.stroke
    scene.render.resolution_x = opts.width
    scene.render.resolution_y = opts.width * 5 // 8
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(root / "frames" / "frame_")
    scene.frame_set(47)
    device = "EEVEE"
    if opts.metal or opts.path_trace:
        scene.render.engine = "CYCLES"
        device = "CPU"
        if opts.metal:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = "METAL"
            prefs.refresh_devices()
            for entry in prefs.devices:
                entry.use = entry.type == "METAL"
            device = ", ".join(entry.name for entry in prefs.devices if entry.use)
            if not device:
                raise RuntimeError("No Metal device found")
            scene.cycles.device = "GPU"
            print("Requested Metal:", device)
        scene.cycles.samples = opts.samples
        scene.render.use_persistent_data = True
        scene.cycles.max_bounces = 3
        scene.cycles.use_denoising = True
        scene.cycles.seed = 41
    else:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
        scene.eevee.taa_render_samples = opts.samples
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "wing.blend"))
    if opts.frames:
        for f in opts.frames:
            scene.frame_set(f)
            scene.render.filepath = str(root / "frames" / f"frame_{f:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.render.render(animation=True)
    record = {
        "requested_device": device,
        "version": bpy.app.version_string,
        "engine": scene.render.engine,
        "samples": opts.samples,
        "stroke_mm": opts.stroke,
        "frame_ids": opts.frames or list(range(1, COUNT + 1)),
        "elapsed_sec": round(time.perf_counter() - start, 3),
    }
    (root / "wing.json").write_text(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
