"""Build and photograph an original watch movement in Blender 4.5.

blender -b --factory-startup --python-exit-code 1 -P experiments/iv_calibre.py \
    -- output/film insert 45 74 --metal
"""

import argparse
import math
import sys
from math import atan2, cos, pi, sin, tau
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from experiments.iv_timeline import make_timeline  # noqa: E402
from leonardo.involute import profile  # noqa: E402

MODULE = 0.022
ELEVATION = 0.655  # sine of the elevation of the orthographic plate camera
DIAL_WIDTH = 2.1
DRIVER = 32


def polar(radius, angle):
    return radius * cos(angle), radius * sin(angle)


def surface(name, color, metal, roughness, grain=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = (*color, 1)
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = m.diffuse_color
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = roughness
    if grain:
        coord = nodes.new("ShaderNodeTexCoord")
        coord.location = (-850, 0)
        noise = nodes.new("ShaderNodeTexNoise")
        noise.location = (-620, 0)
        noise.inputs["Scale"].default_value = grain
        noise.inputs["Detail"].default_value = 2
        links.new(coord.outputs["Object"], noise.inputs["Vector"])
        bump = nodes.new("ShaderNodeBump")
        bump.location = (-345, 0)
        bump.inputs["Strength"].default_value = 0.23
        bump.inputs["Distance"].default_value = 0.0015
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return m


def place(obj, name, xyz, material, bevel, parent=None):
    obj.name = name
    obj.parent = parent
    obj.location = xyz
    obj.data.materials.append(material)
    if bevel:
        b = obj.modifiers.new("Burnished edge", "BEVEL")
        b.width = bevel
        b.segments = 3
        b.harden_normals = True
        b.limit_method = "ANGLE"
        b.angle_limit = 0.45
        n = obj.modifiers.new("Planar highlights", "WEIGHTED_NORMAL")
        n.keep_sharp = True
    return obj


def shell(name, outer, inner, xy, z, h, material, bevel, parent=None):
    """Extrude a CCW boundary and a corresponding inner contour around the bore."""
    n = len(outer)
    vertices = [(x, y, height) for height in (0, h) for loop in (outer, inner) for x, y in loop]
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces.extend(
            [
                (i, j, 2 * n + j, 2 * n + i),
                (n + j, n + i, 3 * n + i, 3 * n + j),
                (j, i, n + i, n + j),
                (2 * n + i, 2 * n + j, 3 * n + j, 3 * n + i),
            ]
        )
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return place(obj, name, (*xy, z), material, bevel, parent)


def ring(name, xy, z, inner, outer, h, mat, bevel=0.002, parent=None, n=128):
    def circle(r):
        return [polar(r, tau * i / n) for i in range(n)]

    return shell(name, circle(outer), circle(inner), xy, z, h, mat, bevel, parent)


def cap(name, xy, z, radius, height, mat, bevel=0.003, parent=None):
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=radius, depth=height)
    return place(bpy.context.object, name, (*xy, z + height / 2), mat, bevel, parent)


def bar(name, xy, z, length, width, height, angle, mat, bevel=0.002, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1)
    obj = bpy.context.object
    for v in obj.data.vertices:
        v.co.x *= length
        v.co.y *= width
        v.co.z *= height
    obj.rotation_euler.z = angle
    return place(obj, name, (*xy, z + height / 2), mat, bevel, parent)


def movement(revision):
    brass = surface("Pale champagne • fine gold", (0.81, 0.44, 0.143), 0.94, 0.22, 290)
    edge = surface("Diamond polish", (0.91, 0.67, 0.33), 0.96, 0.135)
    nickel = surface("Rhodium", (0.45, 0.535, 0.62), 0.96, 0.215, 235)
    steel = surface("Blued steel", (0.035, 0.078, 0.145), 0.87, 0.265, 310)
    ruby = surface("Garnet", (0.37, 0.008, 0.017), 0.47, 0.15)
    ink = surface("Recess", (0.004, 0.006, 0.012), 0.25, 0.36)
    base = surface("Anthracite", (0.025, 0.033, 0.048), 0.72, 0.34, 130)
    origin = (0.0, 0.0)
    cap("Main plate", origin, -0.24, 1.3, 0.095, base)
    for i in range(23):
        r = 0.116 + i * 0.036
        ring("Lathe line", origin, -0.145, r, r + 0.008, 0.003, steel, 0.001)
    ring("Deep rehaut", origin, -0.145, 0.901, 1.1, 0.132, ink, 0.012)
    ring("Minute track", origin, -0.02, 0.924, 1, 0.02, steel, 0.005)
    ring("Inner lip", origin, -0.03, 0.893, 0.919, 0.032, edge, 0.003)
    ring("Outer lip", origin, -0.018, 0.986, 0.999, 0.021, nickel, 0.002)
    for i in range(60):
        a = tau * i / 60
        bar(
            "Index",
            polar(0.955, a),
            0,
            0.044 if i % 5 == 0 else 0.018,
            0.009,
            0.004,
            a,
            edge if i % 5 == 0 else nickel,
            0.001,
        )
    # Each satellite meshes only with the common driver. The line of centres
    # defines its own pitch phase. Spokes and hubs rotate in the same local frame.
    frames = make_timeline()["frames"]
    layout = [
        (DRIVER, 0, 0, brass, 5),
        (22, 2.68, 1, nickel, 4),
        (23, 0.33, 1, brass, 6),
        (19, 1.55, 1, steel, 4),
        (22, -1.12, 1, nickel, 5),
        (18, -2.35, 1, brass, 4),
    ]
    for idx, (teeth, a, satellite, metal, spokes) in enumerate(layout):
        r = MODULE * teeth / 2
        center = polar(r + DRIVER * MODULE / 2, a) if satellite else origin
        gear = bpy.data.objects.new(f"Wheel {idx:02d} · {teeth}T", None)
        bpy.context.collection.objects.link(gear)
        gear.empty_display_size = 0.055
        gear.location = (*center, -0.104)
        gear["teeth"] = teeth
        gear["part_id"] = f"iv.wheel.{idx}"
        outer = profile(teeth, MODULE)
        inner = [polar(0.69 * r, atan2(y, x)) for x, y in outer]
        shell("Involute rim", outer, inner, origin, 0, 0.045, metal, 0.0025, gear)
        ring("Chamfer", origin, 0.044, r * 0.70, r * 0.74, 0.004, edge, 0.0015, gear)
        if idx == 0:
            for i in range(3):
                radius = r * 0.771 + i * 0.007
                ring(
                    "Turned fluting",
                    origin,
                    0.0449,
                    radius,
                    radius + 0.002,
                    0.0006,
                    metal if i != 1 else edge,
                    0.00025,
                    gear,
                    n=224,
                )
        if idx == 0 and revision:
            spokes = 7
        for i in range(spokes):
            b = i * tau / spokes
            bar(
                "Taper rail",
                polar(r * 0.45, b),
                0.005,
                r * 0.555,
                0.13 * r,
                0.036,
                b,
                metal,
                0.006,
                gear,
            )
            bar(
                "Channel",
                polar(r * 0.48, b),
                0.041,
                r * 0.34,
                0.021 * r,
                0.001,
                b,
                steel,
                0.0004,
                gear,
            )
        cap("Wheel boss", origin, -0.004, 0.262 * r, 0.057, metal, 0.004, gear)
        cap("Pivot", center, -0.145, 0.027, 0.12, steel)
        # Keep the bridges above the moving teeth, with seats below the pivot caps.
        if satellite:
            post = polar(0.894, a)
            cap("Bridge pillar", post, -0.144, 0.012, 0.118, base, 0.002)
            length = 0.894 - math.hypot(*center)
            bar(
                "Skeleton bridge",
                polar(0.894 - length / 2, a),
                -0.026,
                length,
                0.064,
                0.028,
                a,
                steel if idx % 2 else nickel,
                0.009,
            )
            cap("Bridge screw", post, 0.002, 0.027, 0.012, nickel, 0.003)
            bar("Slot", post, 0.014, 0.042, 0.006, 0.001, a + 0.6, ink, 0.0004)
        cap("Jewel setting", center, -0.029, 0.048 if idx else 0.073, 0.036, edge, 0.005)
        ring("Oil sink", center, 0.006, 0.017, 0.035, 0.006, steel, 0.0015, n=64)
        cap("Jewel", center, 0.007, 0.022, 0.012, ruby, 0.005)
        for f in frames:
            # Always move clockwise in the lead wheel, as the red hand does.
            phi = -(f["cg_frame"] - 48) * tau * (0.013 if revision else 0.010)
            gear.rotation_euler.z = (
                a + pi - pi / teeth + (a - phi) * DRIVER / teeth if satellite else phi
            )
            gear.keyframe_insert("rotation_euler", index=2, frame=1 + f["frame"])
    return len(layout)


def aim(obj, xyz, target):
    obj.location = xyz
    obj.rotation_euler = (Vector(target) - Vector(xyz)).to_track_quat("-Z", "Y").to_euler()


def studio(scene, shot):
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.18, 0.23, 0.32, 1)
    bg.inputs["Strength"].default_value = 0.25

    def lamp(name, pos, target, wh, color, energy):
        bpy.ops.object.light_add(type="AREA")
        o = bpy.context.object
        o.name = name
        aim(o, pos, target)
        o.data.shape = "RECTANGLE"
        o.data.size, o.data.size_y = wh
        o.data.color = color
        o.data.energy = energy
        return o

    lamp("Silk • key", (-1.8, 1.55, 2.2), (0, 0, 0), (2.4, 1.6), (0.84, 0.925, 1), 94)
    lamp("Honey • catch", (1.7, -0.57, 0.8), (0, 0, 0), (0.42, 1.85), (1, 0.57, 0.31), 32)
    lamp("Strip • edge", (-0.7, -1.55, 1.35), (0, 0, 0), (1.6, 0.25), (0.62, 0.79, 1), 17)
    sweep = lamp(
        "Travelling reflection", (0, 1.6, 1.5), (0, 0, 0), (0.55, 1.9), (1, 0.94, 0.81), 41
    )
    for f, x in [(1, -1.95), (46, -0.78), (70, 0.66), (96, 1.67)]:
        aim(sweep, (x, 1.7, 1.5), (0, 0, 0))
        sweep.keyframe_insert("location", frame=f)
        sweep.keyframe_insert("rotation_euler", frame=f)
    bpy.ops.object.camera_add()
    dial = bpy.context.object
    dial.name = "Wrist · 2.10 diameter frame"
    dial.data.type = "ORTHO"
    dial.data.ortho_scale = DIAL_WIDTH
    aim(dial, (0, -6 * math.sqrt(1 - ELEVATION**2), 6 * ELEVATION), (0, 0, 0))
    bpy.ops.object.camera_add()
    macro = bpy.context.object
    macro.name = "Inside · macro dolly"
    macro.data.lens = 67
    macro.data.dof.use_dof = True
    macro.data.dof.aperture_fstop = 1.08
    macro.data.dof.aperture_blades = 9
    for f, x in [(44, -0.2), (56, 0.0), (76, 0.3)]:
        look = (x, 0.074, -0.05)
        aim(macro, (x * 0.36 - 0.33, -1.74 + x * 0.66, 1.53 - x * 0.64), look)
        macro.data.dof.focus_distance = (macro.location - Vector(look)).length
        macro.keyframe_insert("location", frame=f)
        macro.keyframe_insert("rotation_euler", frame=f)
        macro.data.dof.keyframe_insert("focus_distance", frame=f)
    scene.camera = macro if shot == "insert" else dial


def run(args):
    root = args.output.resolve()
    dest = root / args.shot
    dest.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.world = bpy.data.worlds.new("Studio")
    s.render.engine = "CYCLES"
    if args.metal:
        p = bpy.context.preferences.addons["cycles"].preferences
        p.compute_device_type = "METAL"
        p.refresh_devices()
        for device in p.devices:
            device.use = device.type == "METAL"
        if not any(d.use for d in p.devices):
            raise RuntimeError("No Metal device found")
        s.cycles.device = "GPU"
    s.cycles.samples = args.samples
    s.cycles.use_denoising = True
    s.cycles.max_bounces = 5
    s.cycles.use_adaptive_sampling = False
    s.cycles.seed = 512
    s.render.fps = 24
    s.frame_start, s.frame_end = 1, 96
    s.render.use_persistent_data = True
    s.render.use_motion_blur = True
    s.render.motion_blur_shutter = 0.5
    s.render.resolution_x, s.render.resolution_y = (
        (1920, 1080) if args.shot == "insert" else (960, 720)
    )
    s.render.resolution_percentage = args.scale
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode = "RGB"
    s.render.image_settings.color_depth = "8" if args.shot == "insert" else "16"
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    s["wheel_count"] = movement(args.revision)
    s["revision"] = int(args.revision)
    studio(s, args.shot)
    s.frame_set(60)
    s.render.filepath = "//" + args.shot + "/"
    project = root / (args.shot + ".blend")
    if not args.resume:
        if project.exists():
            raise FileExistsError(project)
        bpy.ops.wm.save_as_mainfile(filepath=str(project))
    for f in range(args.start, args.end + 1):
        if (dest / f"{f:04d}.png").exists():
            raise FileExistsError("Refusing to overwrite frame")
        s.frame_set(1 + f)
        s.render.filepath = str(dest / f"{f:04d}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("output", type=Path)
    cli.add_argument("shot", choices=["insert", "dial"])
    cli.add_argument("start", type=int)
    cli.add_argument("end", type=int)
    cli.add_argument("--resume", action="store_true")
    cli.add_argument("--metal", action="store_true")
    cli.add_argument("--revision", action="store_true")
    cli.add_argument("--samples", type=int, default=24)
    cli.add_argument("--scale", type=int, default=100)
    run(cli.parse_args(sys.argv[sys.argv.index("--") + 1 :]))
