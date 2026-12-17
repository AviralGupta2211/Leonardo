"""Build and render an editable kinetic sundial from Leonardo's baked controls."""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

TAU = math.tau


def material(name, color, metallic=0.0, rough=0.3):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = (*color, 1)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = rough
    return m


def finish(name, mat, parent=None, bevel=0):
    obj = bpy.context.object
    obj.name = name
    obj.parent = parent
    obj.data.materials.append(mat)
    if bevel:
        edge = obj.modifiers.new("Burnished edge", "BEVEL")
        edge.width, edge.segments, edge.harden_normals = bevel, 3, True
        obj.modifiers.new("Normals", "WEIGHTED_NORMAL")
    return obj


def disk(name, mat, p, r, h, parent=None):
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=r, depth=h, location=p)
    return finish(name, mat, parent, min(h * 0.23, r * 0.13, 0.012))


def ring(name, mat, r, wire, z, tilt=(0, 0, 0), xy=(0, 0)):
    bpy.ops.mesh.primitive_torus_add(
        major_segments=144,
        minor_segments=12,
        major_radius=r,
        minor_radius=wire,
        location=(*xy, z),
        rotation=tilt,
    )
    bpy.ops.object.shade_smooth()
    return finish(name, mat)


def bead(name, mat, p, r, parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=24, radius=r, location=p)
    bpy.ops.object.shade_smooth()
    return finish(name, mat, parent)


def plate(parent, name, mat, outline, z, h, bevel):
    """Extrude a counterclockwise outline in the local frame of a moving ray."""
    n = len(outline)
    verts = [(x, y, level) for level in (z, z + h) for x, y in outline]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    faces.extend((i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    return finish(name, mat, parent, bevel)


def indices(mat, origin, radius, count, width, z):
    verts, faces = [], []
    for j in range(count):
        a = j * TAU / count
        c, s = math.cos(a), math.sin(a)
        length = (0.12 if j % 5 == 0 else 0.047) * radius
        k = len(verts)
        for r, w in [
            (radius - length, -width),
            (radius, -width),
            (radius, width),
            (radius - length, width),
        ]:
            verts.append((origin[0] + r * c - w * s, origin[1] + r * s + w * c, z))
        faces.append(tuple(range(k, k + 4)))
    mesh = bpy.data.meshes.new("Minute divisions")
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mat)
    bpy.context.collection.objects.link(bpy.data.objects.new("Minute divisions", mesh))


def sector(i, track, metals):
    gold, brass, blue, jade, ivory = metals
    root = bpy.data.objects.new(f"Ray.{i:02}", None)
    bpy.context.collection.objects.link(root)
    root.empty_display_size = 0.08
    root.rotation_euler.z = i * TAU / 12
    root["stroke_m"] = track["stroke_m"]
    root["program"] = track["mode"]
    for frame, center, scale in track["keys"]:
        root.location = center
        root.scale = (scale,) * 3
        for path in ("location", "scale"):
            root.keyframe_insert(path, frame=frame)
    for f in root.animation_data.action.fcurves:
        for k in f.keyframe_points:
            k.interpolation = "LINEAR"

    tip = 0.65 if i % 2 == 0 else 0.46
    edge = [
        (-0.43, 0),
        (-0.16, -0.155),
        (0.018, -0.177),
        (0.19, -0.105),
        (tip, 0),
        (0.19, 0.105),
        (0.018, 0.177),
        (-0.16, 0.155),
    ]
    plate(root, "Gold leaf", brass, edge, -0.035, 0.072, 0.016)
    plate(
        root,
        "Cloisonne",
        blue if i % 2 == 0 else jade,
        [(x * 0.916, y * 0.864) for x, y in edge],
        0.036,
        0.023,
        0.008,
    )
    plate(
        root, "Lance", gold, [(0.108, -0.022), (tip * 0.95, 0), (0.108, 0.022)], 0.059, 0.012, 0.004
    )
    plate(root, "Heel", gold, [(-0.39, 0), (-0.09, -0.017), (-0.09, 0.017)], 0.059, 0.011, 0.003)
    for side in (-1, 1):
        for j in range(5):
            x = 0.058 + j * 0.047
            y = 0.125 * (1 - j / 6)
            lines = [(x, y), (x + 0.10, 0.027), (x + 0.115, 0.027), (x + 0.011, y)]
            if side < 0:
                lines = [(a, -b) for a, b in reversed(lines)]
            plate(root, "Filament", gold, lines, 0.058, 0.007, 0.0015)
        disk("Rivet", gold, (-0.149, side * 0.091, 0.064), 0.018, 0.014, root)
    disk("Collet", gold, (0, 0, 0.071), 0.115, 0.046, root)
    disk("Seat", blue, (0, 0, 0.095), 0.093, 0.015, root)
    stone = bead("Cabochon", ivory if i % 2 else jade, (0, 0, 0.102), 0.078, root)
    stone.scale.z = 0.56
    # Linear interpolation makes the knots sufficient for each vertex's extrema.
    rot = root.rotation_euler.to_matrix()
    hull = [rot @ Vector((x, y, z)) for x, y in edge for z in (-0.035, 0.15)]
    return [Vector(p) + s * vertex for _, p, s in track["keys"] for vertex in hull]


def compose(points, lamp, xy):
    """Fit both the moving silhouette and the fixed dial into a 16:10 gate."""
    points += [lamp + (p - lamp) * (lamp.z / (lamp.z - p.z)) for p in points]
    points += [
        Vector((xy[0] + 2.15 * math.cos(a), xy[1] + 2.15 * math.sin(a), 0))
        for a in (TAU * i / 180 for i in range(180))
    ]
    best = None
    for degrees in range(-26, 17, 2):
        angle = math.radians(degrees)
        eye = Vector((math.sin(angle), -math.cos(angle), 1.02))
        basis = (-eye).to_track_quat("-Z", "Y").to_matrix()
        axes = [basis.col[i] for i in range(2)]
        intervals = []
        for axis in axes:
            proj = [p.dot(axis) for p in points]
            intervals.append((min(proj), max(proj)))
        (left, r), (b, t) = intervals
        width = max(r - left, 1.6 * (t - b)) / 0.90
        if best is None or width < best[0]:
            target = axes[0] * ((left + r) / 2) + axes[1] * ((b + t) / 2)
            best = width, target, eye * 7
    return best


def build(scene, animation):
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene.frame_start, scene.frame_end = 1, 96
    scene.render.fps = 24
    scene.unit_settings.system = "METRIC"
    gold = material("Gilt", (0.98, 0.62, 0.22), 0.84, 0.22)
    brass = material("Antique brass", (0.62, 0.31, 0.082), 0.79, 0.28)
    blue = material("Midnight enamel", (0.008, 0.035, 0.056), 0.38, 0.24)
    jade = material("Malachite", (0.015, 0.24, 0.225), 0.40, 0.22)
    ivory = material("Pearl", (0.92, 0.84, 0.65), 0.24, 0.18)
    ground = material("Biscuit porcelain", (0.71, 0.62, 0.47), 0, 0.73)
    ink = material("Engraved ochre", (0.39, 0.26, 0.135), 0.15, 0.48)
    bpy.ops.mesh.primitive_plane_add(size=40)
    finish("Shadow receiver", ground)
    # Engrave the dial around the projected spindle.
    lamp = Vector(animation["lamp"])
    xy = tuple(-v * 0.94 / (lamp.z - 0.94) for v in lamp.xy)
    for r in (0.97, 1.21, 1.81, 2.11, 2.14):
        ring("Azimuth", ink, r, 0.0025, 0, xy=xy)
    indices(ink, xy, 2.08, 180, 0.003, 0.0003)
    disk("Foot", brass, (0, 0, 0.06), 0.38, 0.12)
    disk("Foot inlay", blue, (0, 0, 0.14), 0.32, 0.058)
    disk("Pivot", brass, (0, 0, 0.53), 0.12, 0.82)
    for z in (0.25, 0.3, 0.62, 0.67):
        disk("Ferrule", gold, (0, 0, z), 0.16, 0.025)
    disk("Chapter ring", brass, (0, 0, 0.9), 0.48, 0.13)
    disk("Dial", blue, (0, 0, 0.968), 0.45, 0.045)
    indices(gold, (0, 0), 0.434, 60, 0.005, 0.992)
    for r in (0.355, 0.452):
        ring("Bezel", gold, r, 0.01, 0.989)
    bead("Meridian globe", jade, (0, 0, 1.072), 0.247)
    for a in (-0.88, 0, 0.88):
        ring("Ecliptic", gold, 0.257 + abs(a) * 0.045, 0.012, 1.088, (a, 0.16, 0.78))
    for j in range(12):
        a = TAU * j / 12
        bead("Hour pearl", ivory, (0.373 * math.cos(a), 0.373 * math.sin(a), 0.994), 0.014)
    points = []
    for i, track in enumerate(animation["tracks"]):
        points.extend(sector(i, track, (gold, brass, blue, jade, ivory)))
    bpy.ops.object.light_add(type="POINT", location=lamp)
    key = bpy.context.object
    key.name = "Needle"
    key.data.shadow_soft_size = 0
    key.data.energy = 2050
    key.data.color = (1, 0.87, 0.69)
    for p, power, size, tint in [
        ((1, -4, 5), 240, 4, (0.83, 0.92, 1)),
        ((2, 3, 4), 340, 3, (1, 0.95, 0.87)),
    ]:
        bpy.ops.object.light_add(type="AREA", location=p)
        fill = bpy.context.object
        fill.data.energy, fill.data.size, fill.data.color = power, size, tint
        fill.rotation_euler = (-Vector(p)).to_track_quat("-Z", "Y").to_euler()
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.43, 0.52, 0.63, 1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.5
    width, target, eye = compose(points, lamp, xy)
    bpy.ops.object.camera_add(location=target + eye)
    cam = bpy.context.object
    scene.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = width
    cam.rotation_euler = (-eye).to_track_quat("-Z", "Y").to_euler()
    scene.view_settings.look = "AgX - Medium High Contrast"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("animation", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--frames", type=int, nargs="+")
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--width", type=int, default=1152)
    parser.add_argument("--metal", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    frames = root / "frames"
    frames.mkdir()
    start = time.perf_counter()
    scene = bpy.context.scene
    build(scene, json.loads(args.animation.read_text()))
    scene.render.engine = "CYCLES"
    device = "CPU"
    if args.metal:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        for item in prefs.devices:
            item.use = item.type == "METAL"
        device = ", ".join(item.name for item in prefs.devices if item.use)
        if not device:
            raise RuntimeError("Metal device unavailable")
        scene.cycles.device = "GPU"
    scene.cycles.samples = args.samples
    scene.cycles.max_bounces = 4
    scene.cycles.use_denoising = True
    scene.cycles.seed = 41
    scene.render.use_persistent_data = True
    scene.render.resolution_x, scene.render.resolution_y = args.width, args.width * 5 // 8
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(frames / "frame_")
    scene.frame_set(49)
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "solstice.blend"))
    ready = time.perf_counter()
    if args.frames:
        for f in args.frames:
            scene.frame_set(f)
            scene.render.filepath = str(frames / f"frame_{f:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.render.render(animation=True)
    record = {
        "device": device,
        "engine": scene.render.engine,
        "samples": args.samples,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "fps": scene.render.fps,
        "frames": args.frames or list(range(1, 97)),
        "blender": bpy.app.version_string,
        "objects": len(scene.objects),
        "build_s": ready - start,
        "render_s": time.perf_counter() - ready,
    }
    (root / "render.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main()
