"""Minimal procedural articulated robot scene builder, executed inside Blender."""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


def args():
    arguments = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--blend", required=True)
    return parser.parse_args(arguments)


def mat(name, color, metallic=0.7, roughness=0.28, emission=0.0):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    material.use_nodes = True
    principled = material.node_tree.nodes.get("Principled BSDF")
    principled.inputs["Base Color"].default_value = (*color, 1)
    principled.inputs["Metallic"].default_value = metallic
    principled.inputs["Roughness"].default_value = roughness
    if emission:
        principled.inputs["Emission Color"].default_value = (*color, 1)
        principled.inputs["Emission Strength"].default_value = emission
    return material


def cyclorama(z):
    """Continuous curved floor and backdrop around the full camera move."""
    # Roll a radius-six quarter-circle around the platform. The camera path
    # stays inside this radius. Faces point toward the stage.
    profile = [
        (17 + 6 * math.sin(t), z + 6 * (1 - math.cos(t)))
        for t in (j * math.pi / 48 for j in range(25))
    ]
    profile.append((23, z + 38))
    n = 128
    points = [
        (r * math.cos(math.tau * i / n), r * math.sin(math.tau * i / n), height)
        for r, height in profile
        for i in range(n)
    ]
    faces = [tuple(range(n))]
    for j in range(len(profile) - 1):
        for i in range(n):
            a, b = j * n + i, j * n + (i + 1) % n
            faces.append((a, a + n, b + n, b))
    mesh = bpy.data.meshes.new("Studio cove")
    mesh.from_pydata(points, [], faces)
    mesh.update()
    for p in mesh.polygons:
        p.use_smooth = True
    floor = bpy.data.objects.new("Stage", mesh)
    bpy.context.collection.objects.link(floor)
    return floor


def main():
    arguments = args()
    spec = json.loads(Path(arguments.spec).read_text())
    output = Path(arguments.out)
    (output / "frames").mkdir(parents=True, exist_ok=True)

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    materials = {
        "titanium": mat("Titanium", (0.32, 0.39, 0.46)),
        "gunmetal": mat("Gunmetal", (0.055, 0.075, 0.095)),
        "brass": mat("Brass", (0.55, 0.31, 0.09)),
        "chrome": mat("Chrome", (0.72, 0.78, 0.83), 0.95, 0.13),
        "energy": mat("Reactor", (0.02, 0.55, 1), 0.35, 0.2, 4),
    }
    objects = {}

    for component in spec["components"]:
        kind = component["kind"]
        location = component["location"]
        dimensions = component["dimensions"]
        if kind == "empty":
            obj = bpy.data.objects.new(component["name"], None)
            bpy.context.collection.objects.link(obj)
            obj.location = location
        elif kind == "cube":
            bpy.ops.mesh.primitive_cube_add(size=1, location=location)
            obj = bpy.context.object
            obj.dimensions = dimensions
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        elif kind == "sphere":
            bpy.ops.mesh.primitive_uv_sphere_add(
                segments=24,
                ring_count=12,
                location=location,
            )
            obj = bpy.context.object
            obj.dimensions = dimensions
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        elif kind == "cylinder":
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=24,
                radius=0.5,
                depth=1,
                location=location,
            )
            obj = bpy.context.object
            obj.dimensions = dimensions
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        else:
            bpy.ops.mesh.primitive_torus_add(location=location)
            obj = bpy.context.object

        obj.name = component["name"]
        if kind in {"sphere", "torus"}:
            for face in obj.data.polygons:
                face.use_smooth = True
        if obj.type == "MESH":
            obj.data.materials.append(materials.get(component["material"], materials["titanium"]))
        if component.get("bevel", 0) and obj.type == "MESH":
            modifier = obj.modifiers.new("Machined edge radii", "BEVEL")
            modifier.width = min(component["bevel"], 0.08)
            modifier.segments = 3
            obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
        obj.rotation_euler = component.get("rotation", (0, 0, 0))
        objects[component["name"]] = obj

    # Version 1 describes WORLD rest poses. Snapshot them before any parenting
    # so an arbitrary ordering of the components produces the same local poses.
    bpy.context.view_layer.update()
    rest = {name: obj.matrix_world.copy() for name, obj in objects.items()}
    for component in spec["components"]:
        parent, name = component.get("parent"), component["name"]
        if parent:
            obj = objects[name]
            obj.parent = objects[parent]
            obj.matrix_parent_inverse = Matrix.Identity(4)
            obj.matrix_basis = rest[parent].inverted() @ rest[name]

    scene = bpy.context.scene
    end = max(2, round(spec["render"]["duration_seconds"] * spec["render"]["fps"]))
    scene.frame_end = end

    # The last frame is the authored rest pose. Arms wake in sequence,
    # the visor looks toward the lens, then the shoulders settle.
    def pose(name, axis, keys):
        if name not in objects:
            return
        obj = objects[name]
        base = obj.rotation_euler[axis]
        for t, offset in keys:
            obj.rotation_euler[axis] = base + offset
            obj.keyframe_insert("rotation_euler", index=axis, frame=1 + (end - 1) * t)

    for side, sign, delay in (("L", 1, 0.05), ("R", -1, 0)):
        pose(
            f"shoulder_{side}",
            1,
            [
                (0, sign * 0.03),
                (0.21 + delay, sign * 0.03),
                (0.49 + delay, sign * 0.83),
                (0.65 + delay, sign * 0.67),
                (0.91, sign * 0.04),
                (1, 0),
            ],
        )
        pose(
            f"elbow_{side}",
            0,
            [(0, 0), (0.26 + delay, 0), (0.59 + delay, -1.37), (0.73 + delay, -1.29), (1, 0)],
        )
    pose("head", 2, [(0, -0.46), (0.18, -0.46), (0.44, 0.49), (0.78, 0.44), (1, 0)])
    pose("head", 0, [(0, 0.26), (0.17, 0.26), (0.37, -0.08), (0.54, 0), (1, 0)])

    hero = "visor" in objects and "torso" in objects
    if hero:
        power = materials["energy"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
        for t, strength in (
            (0, 0.04),
            (0.12, 0.04),
            (0.18, 7),
            (0.24, 1.8),
            (0.41, 4.8),
            (0.85, 3),
            (1, 3),
        ):
            power.default_value = strength
            power.keyframe_insert(data_path="default_value", frame=1 + (end - 1) * t)
        # A fixed pedestal catches the feet. Metallic index rings give the
        # camera move a visible foreground reference.
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=144, radius=2.76, depth=0.15, location=(0, 0, -0.065)
        )
        base = bpy.context.object
        base.name = "Dais"
        base.data.materials.append(mat("Slate", (0.038, 0.063, 0.082), 0.56, 0.32))
        bevel = base.modifiers.new("Turned lip", "BEVEL")
        bevel.width = 0.041
        bevel.segments = 4
        for i, radius in enumerate((1.29, 2.31, 2.36, 2.65)):
            bpy.ops.mesh.primitive_torus_add(
                major_radius=radius,
                minor_radius=0.012,
                major_segments=144,
                minor_segments=8,
                location=(0, 0, 0.006),
            )
            ring = bpy.context.object
            ring.name = f"Inlay_{i}"
            ring.data.materials.append(materials["brass" if i != 1 else "chrome"])
    floor_z = -0.14 if hero else 0.01
    if spec.get("studio_sweep", False):
        floor = cyclorama(floor_z)
    else:
        bpy.ops.mesh.primitive_plane_add(size=600, location=(0, 0, floor_z))
        floor = bpy.context.object
        floor.name = "Stage"
    floor.data.materials.append(mat("Stage", (0.012, 0.018, 0.027), 0.25, 0.48))

    bpy.ops.object.camera_add(location=tuple(spec["camera_location"]))
    camera = bpy.context.object
    camera.name = "Leonardo_Camera"
    target = Vector(spec["camera_target"])
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = spec.get("lens_mm", 55.0)
    scene.view_settings.exposure = spec.get("exposure_ev", 0.0)
    scene.camera = camera
    if spec.get("shift_x"):
        for frame, shift in enumerate(spec["shift_x"], 1):
            camera.data.shift_x = shift
            camera.data.keyframe_insert("shift_x", frame=frame)
        for curve in camera.data.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
    if hero:
        for t, offset in [(0, (0, 0, 0)), (0.57, (-4.55, 0.36, -0.11)), (1, (-8.55, 0.24, 0.23))]:
            camera.location = Vector(spec["camera_location"]) + Vector(offset)
            camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
            camera.keyframe_insert("location", frame=1 + (end - 1) * t)
            camera.keyframe_insert("rotation_euler", frame=1 + (end - 1) * t)

    lights = [
        ("Key", (4, -7, 8), 1800, 7, (0.68, 0.82, 1)),
        ("Rim", (-5, 2, 5), 2200, 5, (0.18, 0.48, 1)),
        ("Fill", (4, 4, 3), 900, 4, (1, 0.48, 0.2)),
    ]
    for name, location, power, size, color in lights:
        bpy.ops.object.light_add(type="AREA", location=location)
        light = bpy.context.object
        light.name = name
        light.data.energy = power
        light.data.shape = "DISK"
        light.data.size = size
        light.data.color = color
        light.rotation_euler = (
            (Vector((0, 0, 2.3)) - light.location).to_track_quat("-Z", "Y").to_euler()
        )

    scene.render.engine = spec["render"].get("engine", "BLENDER_EEVEE_NEXT")
    samples = spec["render"]["samples"]
    if scene.render.engine == "CYCLES":
        scene.cycles.samples = samples
        scene.cycles.seed = spec["seed"]
    else:
        scene.eevee.taa_render_samples = samples
    scene.render.resolution_x = spec["render"]["width"]
    scene.render.resolution_y = spec["render"]["height"]
    scene.render.resolution_percentage = 100
    scene.render.fps = spec["render"]["fps"]
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(output / "frames" / "frame_")
    scene.render.threads_mode = "AUTO"
    scene.world.color = (0.025, 0.025, 0.025)
    if hero:
        scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.012, 0.021, 0.037, 1)
        scene.view_settings.look = "AgX - Medium High Contrast"

    scene["plan_sha256"] = hashlib.sha256(Path(arguments.spec).read_bytes()).hexdigest()
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(arguments.blend).resolve()))
    bpy.ops.render.render(animation=True)

    marker = {
        "blender_version": bpy.app.version_string,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "render_engine": scene.render.engine,
        "component_count": len(spec["components"]),
        "plan_sha256": scene["plan_sha256"],
    }
    (output / "blender-completion.json").write_text(
        json.dumps(marker, indent=2),
    )


if __name__ == "__main__":
    main()
