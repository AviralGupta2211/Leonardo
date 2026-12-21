"""Build a small instrument plate around a generated spur train. Blender 4.5."""

import hashlib
import json
import math
import os
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))


def wheel_mesh(spec):
    import bpy

    outline = spec["profile"]
    n = len(outline)
    vertices = [(x, y, z) for z in (0.0, 0.15) for x, y in outline]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    mesh = bpy.data.meshes.new(spec["id"] + " • cut profile")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(spec["id"], mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (*spec["center"], 0.0)
    obj["leo_wheel"] = spec["id"]
    obj["teeth"] = spec["teeth"]
    return obj


def metal(label, color, metallic, rough):
    import bpy

    m = bpy.data.materials.new(label)
    m.use_nodes = True
    m.diffuse_color = (*color, 1)
    nodes = m.node_tree.nodes
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = rough
    return m


def slab(name, center, size, bevel, m):
    import bpy

    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(m)
    if bevel:
        mod = obj.modifiers.new("Edge", "BEVEL")
        mod.width = bevel
        mod.segments = 4
        mod.harden_normals = True
        obj.modifiers.new("Normals", "WEIGHTED_NORMAL")
    return obj


def mount(plan, w, h):
    import bpy

    black = metal("Midnight enamel", (0.012, 0.021, 0.037), 0.34, 0.33)
    navy = metal("Machined chassis", (0.039, 0.076, 0.098), 0.72, 0.29)
    brass = metal("Inlaid brass", (0.67, 0.325, 0.076), 0.88, 0.24)
    edge = metal("Burnished edge", (0.15, 0.24, 0.27), 0.9, 0.32)
    dark = metal("Recess", (0.004, 0.007, 0.011), 0.41, 0.29)
    slab("Bench", (0, 0, -0.6), (80, 80, 0.38), 0, black)
    slab("Plinth", (0, 0, -0.26), (w + 0.7, h + 0.49, 0.3), 0.075, black)
    slab("Band", (0, 0, -0.158), (w + 0.714, h + 0.504, 0.021), 0.009, brass)
    slab("Frame", (0, 0, -0.105), (w + 0.63, h + 0.42, 0.16), 0.064, navy)
    for k, p in enumerate(plan["wheels"]):
        r = (p["teeth"] * 0.5 + 1) * plan["module"]
        x, y = p["center"]
        for j, (rad, z, d, m) in enumerate(
            (
                (r * 0.93, -0.02, 0.012, black),
                (r * 0.91, -0.016, 0.012, edge),
                (r * 0.89, -0.013, 0.012, dark),
                (0.087, -0.002, 0.016, brass),
            )
        ):
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=128, radius=rad, depth=d, location=(x, y, z)
            )
            obj = bpy.context.object
            obj.name = f"Seat {k + 1}.{j}"
            obj.data.materials.append(m)
    for i, sx in enumerate((-1, 1)):
        for j, sy in enumerate((-1, 1)):
            x, y = sx * (w / 2 + 0.14), sy * (h / 2 + 0.061)
            for rad, z, d, m in (
                (0.074, -0.021, 0.011, dark),
                (0.057, -0.015, 0.016, brass),
                (0.047, -0.008, 0.011, edge),
            ):
                bpy.ops.mesh.primitive_cylinder_add(
                    vertices=48, radius=rad, depth=d, location=(x, y, z)
                )
                bpy.context.object.name = "Case screw"
                bpy.context.object.data.materials.append(m)
            screw = slab("Screw slot", (x, y, -0.001), (0.081, 0.009, 0.004), 0.0018, dark)
            screw.rotation_euler.z = 0.38 + i * 1.94 + j * 0.71

    # Engrave the requested reduction on a bolted index plate.
    bounds = []
    for p in plan["wheels"]:
        rad = (p["teeth"] / 2 + 1) * plan["module"]
        bounds.append((p["center"][0], rad))
    x, r = min(bounds, key=lambda k: k[0])
    y = -(h / 2 + r) / 2
    if h / 2 - r > 0.24:
        slab("Index surround", (x, y, -0.012), (0.745, 0.16, 0.026), 0.012, brass)
        slab("Index ground", (x, y, 0.001), (0.719, 0.136, 0.01), 0.005, black)
        bpy.ops.object.text_add(location=(x, y, 0.007))
        ob = bpy.context.object
        ob.name = "Reduction"
        ob.data.body = "  /  ".join(str(n) for n in plan["goal"]["ratio"])
        ob.data.align_x = "CENTER"
        ob.data.align_y = "CENTER"
        ob.data.size = 0.10
        ob.data.space_character = 1.55
        ob.data.extrude = 0.0008
        ob.data.materials.append(brass)


def look_at(obj, point):
    from mathutils import Vector

    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


def lighting(scene, w, pilot):
    import bpy

    def box(name, coords, energy, size, color, target):
        bpy.ops.object.light_add(type="AREA", location=coords)
        obj = bpy.context.object
        obj.name = name
        obj.data.shape = "RECTANGLE"
        obj.data.size, obj.data.size_y = size
        obj.data.energy = energy
        obj.data.color = color
        look_at(obj, target)
        return obj

    k = w / 3.76
    key = box("Key", (-2, -2, 4), 600, (2.6, 0.72), (1, 0.82, 0.63), (0, 0, 0.1))
    silk, rim, fill = (410, 290, 160) if pilot else (97, 86, 76)
    box("Silk", (-2 * k, 1.8, 3.1), silk, (2.2, 1.05), (0.66, 0.83, 1), (-0.5, 0, 0.1))
    box("Contour", (2.1 * k, 1.4, 1.05), rim, (1.4, 0.29), (1, 0.74, 0.43), (0.6, 0, 0.15))
    box("Window", (2.8 * k, -2, 3.7), fill, (1.7, 2.8), (0.8, 0.88, 1), (0.6, 0, 0))
    bpy.ops.object.camera_add()
    camera = bpy.context.object
    scene.camera = camera
    camera.name = "Track"
    camera.data.lens = 62 if pilot else 59
    camera.data.sensor_width = 36
    for frame in range(1, 97):
        t = (frame - 1) / 95
        u = t * t * (3 - 2 * t)
        camera.location = (
            (-1.15 + 1.97 * u) * k,
            -3.17 + 1.2 * u,
            max(6.55, (8.87 - 0.81 * u) * k),
        )
        look_at(camera, (0.025, -0.018, 0.075))
        key.location = (-2.96 + 4.63 * u, -1.6 + 0.8 * u, 3.2 + 0.37 * math.sin(math.pi * t))
        key.data.energy = (390 + 130 * math.sin(math.pi * t) + 92 * u) * (1 if pilot else 0.54)
        key.data.keyframe_insert("energy", frame=frame)
        look_at(key, (0, 0, 0.14))
        for obj in (camera, key):
            for channel in ("location", "rotation_euler"):
                obj.keyframe_insert(channel, frame=frame)


def studio(plan, pilot):
    import bpy
    import gear_finish

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 96
    scene.render.fps = 24
    scene.render.engine = "CYCLES"
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    c = scene.cycles
    c.samples = 32
    c.use_adaptive_sampling = False
    c.use_animated_seed = False
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.max_bounces = 3
    c.diffuse_bounces = 1
    c.glossy_bounces = 2
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.world = bpy.data.worlds.new("Indigo studio")
    scene.world.color = (0.072, 0.095, 0.135)
    wheels = plan["wheels"]
    w = (2 + sum(p["teeth"] for p in wheels)) * plan["module"]
    h = (2 + max(p["teeth"] for p in wheels)) * plan["module"]
    mount(plan, w, h)
    objs = {p["id"]: wheel_mesh(p) for p in wheels}
    gear_finish.decorate(plan, objs)
    for spec in wheels:
        ob = objs[spec["id"]]
        for f in range(1, 97):
            ob.rotation_euler.z = spec["phase"] + spec["omega"] * (f - 1) / 95
            ob.keyframe_insert("rotation_euler", index=2, frame=f)
        for curve in ob.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
    lighting(scene, w, pilot)
    scene.frame_set(1)
    scene["leo_source"] = json.dumps(plan, sort_keys=True)
    return scene


def retime(scene, plan):
    """On a loaded copy, permit only an output phase change."""
    old = json.loads(scene["leo_source"])
    proposed = plan["wheels"][-1]
    old["wheels"][-1]["phase"] = proposed["phase"]
    if old != plan or proposed["id"] != "output":
        raise ValueError("unexpected edit")
    matches = [obj for obj in scene.objects if obj.get("leo_wheel") == "output"]
    if len(matches) != 1:
        raise ValueError("ambiguous output wheel")
    obj = matches[0]
    for f in range(1, 97):
        obj.rotation_euler.z = proposed["phase"] + proposed["omega"] * (f - 1) / 95
        obj.keyframe_insert("rotation_euler", index=2, frame=f)
    for curve in obj.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
    scene.frame_set(1)
    scene["leo_source"] = json.dumps(plan, sort_keys=True)
    return scene


def build(source, dest, pilot=False):
    import bpy

    if os.path.lexists(dest) or dest.suffix != ".blend":
        raise ValueError("Expected a new .blend path")
    data = source.read_bytes()
    plan = json.loads(data)
    scene = retime(bpy.context.scene, plan) if bpy.data.filepath else studio(plan, pilot)
    scene["leo_source_hash"] = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory(dir=dest.parent) as directory:
        temp = Path(directory) / "train.blend"
        if "FINISHED" not in bpy.ops.wm.save_as_mainfile(
            filepath=str(temp), copy=True, relative_remap=False
        ):
            raise RuntimeError("save failed")
        os.link(temp, dest)


if __name__ == "__main__":
    source, dest, *rest = sys.argv[sys.argv.index("--") + 1 :]
    if rest not in ([], ["--pilot"]):
        raise ValueError("expected PLAN DEST [--pilot]")
    build(Path(source).absolute(), Path(dest).absolute(), bool(rest))
