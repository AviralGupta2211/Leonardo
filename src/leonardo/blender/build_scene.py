"""Minimal procedural articulated robot scene builder, executed inside Blender."""
import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector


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
        if obj.type == "MESH":
            obj.data.materials.append(
                materials.get(component["material"], materials["titanium"])
            )
        if component.get("bevel", 0) and obj.type == "MESH":
            modifier = obj.modifiers.new("Machined edge radii", "BEVEL")
            modifier.width = min(component["bevel"], 0.08)
            modifier.segments = 3
            obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
        obj.rotation_euler = component.get("rotation", (0, 0, 0))
        objects[component["name"]] = obj

    for component in spec["components"]:
        if component.get("parent"):
            objects[component["name"]].parent = objects[component["parent"]]

    scene = bpy.context.scene
    end = max(2, round(spec["render"]["duration_seconds"] * spec["render"]["fps"]))
    scene.frame_end = end

    for name in ("shoulder_L", "shoulder_R", "chest_core"):
        if name in objects:
            obj = objects[name]
            obj.rotation_euler[1] = -0.08 if name.endswith("L") else 0.08
            obj.keyframe_insert("rotation_euler", frame=1)
            obj.rotation_euler[1] = 0
            obj.keyframe_insert("rotation_euler", frame=end)

    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -0.05))
    floor = bpy.context.object
    floor.name = "Stage"
    floor.data.materials.append(mat("Stage", (0.012, 0.018, 0.027), 0.25, 0.48))

    bpy.ops.object.camera_add(location=tuple(spec["camera_location"]))
    camera = bpy.context.object
    camera.name = "Leonardo_Camera"
    target = Vector(spec["camera_target"])
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = 55
    scene.camera = camera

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
            Vector((0, 0, 2.3)) - light.location
        ).to_track_quat("-Z", "Y").to_euler()

    scene.render.engine = spec["render"].get("engine", "BLENDER_EEVEE_NEXT")
    scene.render.resolution_x = spec["render"]["width"]
    scene.render.resolution_y = spec["render"]["height"]
    scene.render.resolution_percentage = 100
    scene.render.fps = spec["render"]["fps"]
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(output / "frames" / "frame_")
    scene.render.threads_mode = "AUTO"
    scene.world.color = (0.025, 0.025, 0.025)

    bpy.ops.wm.save_as_mainfile(filepath=str(Path(arguments.blend).resolve()))
    bpy.ops.render.render(animation=True)

    marker = {
        "blender_version": bpy.app.version_string,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "render_engine": scene.render.engine,
        "component_count": len(spec["components"]),
    }
    (output / "blender-completion.json").write_text(
        json.dumps(marker, indent=2),
    )


if __name__ == "__main__":
    main()
