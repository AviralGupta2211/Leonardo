"""Export the rigid Nocturne shot from a saved Blender 4.5 project.

blender -b --factory-startup --disable-autoexec source.blend --python-exit-code 1 \
    -P experiments/alloy_extract.py -- /absolute/new_folder
"""

import hashlib
import json
import math
import os
import struct
import sys
from pathlib import Path

LAST = 96
# Padded xyz for three vertices and three corner normals, then RGB, metal,
# perceptual roughness, concentric finish, and two unused floats.
TRIANGLE = struct.Struct("<" + "3f4x" * 6 + "6f8x")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def rigid(matrix):
    """Return columns of the affine transform after checking proper rotation."""
    x, y, z, t = zip(*matrix)
    require(
        all(math.isfinite(v) for column in (x, y, z, t) for v in column)
        and (x[3], y[3], z[3], t[3]) == (0, 0, 0, 1),
        "invalid affine matrix",
    )
    x, y, z, t = x[:3], y[:3], z[:3], t[:3]
    cross = (x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0])
    require(
        abs(math.hypot(*x) - 1) < 1e-5
        and abs(math.hypot(*y) - 1) < 1e-5
        and abs(sum(a * b for a, b in zip(x, y))) < 1e-5
        and math.dist(cross, z) < 1e-5,
        "nonrigid or reflected transform",
    )
    return [*x, *y, *z, *t]


def camera(obj):
    data = obj.data
    require(
        data.type == "PERSP"
        and data.sensor_fit in {"AUTO", "HORIZONTAL"}
        and data.shift_x == data.shift_y == 0
        and not data.dof.use_dof
        and 0 < data.lens < math.inf
        and 0 < data.sensor_width < math.inf,
        "expected centered horizontal perspective camera",
    )
    m = rigid(obj.matrix_world)
    return [
        *m[9:],
        data.sensor_width / (2 * data.lens),
        *(-v for v in m[6:9]),
        0,
        *m[:3],
        0,
        *m[3:6],
        0,
    ]


def light(obj):
    data = obj.data
    require(
        data.type == "AREA"
        and data.shape == "RECTANGLE"
        and not data.use_nodes
        and getattr(data, "normalize", True)
        and getattr(data, "exposure", 0) == 0
        and not getattr(data, "use_temperature", False)
        and math.isclose(data.spread, math.pi, abs_tol=1e-6)
        and 0 < data.size < math.inf
        and 0 < data.size_y < math.inf
        and 0 <= data.energy < math.inf
        and all(0 <= v < math.inf for v in data.color),
        "expected rectangular area light",
    )
    m = rigid(obj.matrix_world)
    return [*m[9:], data.energy, *m[:3], data.size, *m[3:6], data.size_y, *data.color, 0]


def source(socket, kind, output=0):
    require(len(socket.links) == 1, f"expected link from {kind}")
    link = socket.links[0]
    node = link.from_node
    require(
        not link.is_muted
        and not node.mute
        and node.bl_idname == kind
        and link.from_socket == node.outputs[output],
        f"expected active link from {kind}",
    )
    return node


def polish(socket, roughness):
    """Recognize gear_finish._metal by its local XY radius and 1D noise chain."""
    adjust = source(socket, "ShaderNodeMath")
    noise = source(adjust.inputs[0], "ShaderNodeTexNoise", "Fac")
    radius = source(noise.inputs["W"], "ShaderNodeVectorMath", "Value")
    plane = source(radius.inputs[0], "ShaderNodeVectorMath")
    coords = source(plane.inputs[0], "ShaderNodeTexCoord", "Object")
    require(
        adjust.operation == "MULTIPLY_ADD"
        and math.isclose(adjust.inputs[1].default_value, 0.12, abs_tol=1e-6)
        and math.isclose(adjust.inputs[2].default_value, roughness - 0.06, abs_tol=1e-6)
        and noise.noise_dimensions == "1D"
        and noise.inputs["Scale"].default_value == 420
        and noise.inputs["Detail"].default_value == 1
        and radius.operation == "LENGTH"
        and plane.operation == "MULTIPLY"
        and tuple(plane.inputs[1].default_value) == (1, 1, 0)
        and coords.object is None,
        "unsupported procedural roughness",
    )


def material(mat):
    require(mat and mat.use_nodes and not mat.animation_data, "expected static node material")
    tree = mat.node_tree
    outputs = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output]
    require(
        not tree.animation_data and len(outputs) == 1 and not outputs[0].mute, "material output"
    )
    inputs = source(outputs[0].inputs["Surface"], "ShaderNodeBsdfPrincipled").inputs
    rough = inputs["Roughness"]
    relief = rough.is_linked
    if relief:
        polish(rough, mat.roughness)
    # Counting all links rules out textures, normals, displacement and other overrides.
    require(len(tree.links) == (6 if relief else 1), "unexpected material links")
    require(
        inputs["Alpha"].default_value == 1
        and inputs["IOR"].default_value == 1.5
        and all(
            inputs[key + " Weight"].default_value == 0
            for key in ("Transmission", "Coat", "Sheen", "Subsurface")
        )
        and (
            inputs["Emission Strength"].default_value == 0
            or not any(inputs["Emission Color"].default_value[:3])
        ),
        "unsupported Principled settings",
    )
    rgb = inputs["Base Color"].default_value[:3]
    values = (
        *rgb,
        inputs["Metallic"].default_value,
        mat.roughness if relief else rough.default_value,
    )
    require(all(0 <= v <= 1 for v in values), "invalid material parameters")
    return (*values, float(relief))


def unit(vector):
    length = math.hypot(*vector)
    require(0 < length < math.inf, "invalid corner normal")
    return tuple(v / length for v in vector)


def pack_mesh(mesh, surfaces):
    mesh.calc_loop_triangles()
    require(len(mesh.loop_triangles), "empty mesh")
    positions = [tuple(v.co) for v in mesh.vertices]
    require(all(math.isfinite(x) for p in positions for x in p), "nonfinite vertex")
    normals = [unit(n.vector) for n in mesh.corner_normals]
    require(len(normals) == len(mesh.loops), "missing corner normals")
    data = bytearray(len(mesh.loop_triangles) * TRIANGLE.size)
    for index, tri in enumerate(mesh.loop_triangles):
        a, b, c = tri.vertices
        i, j, k = tri.loops
        slot = tri.material_index
        require(0 <= slot < len(surfaces), "missing material slot")
        TRIANGLE.pack_into(
            data,
            index * TRIANGLE.size,
            *positions[a],
            *positions[b],
            *positions[c],
            *normals[i],
            *normals[j],
            *normals[k],
            *surfaces[slot],
        )
    return data


def geometry(obj):
    surfaces = [material(slot.material) for slot in obj.material_slots]
    if obj.type == "MESH":
        return pack_mesh(obj.data, surfaces)
    mesh = obj.to_mesh()
    try:
        require(mesh is not None, "text conversion failed")
        return pack_mesh(mesh, surfaces)
    finally:
        obj.to_mesh_clear()


def validate_mesh(obj):
    data = obj.data
    require(not data.animation_data and not data.shape_keys, f"animated geometry: {obj.name}")
    if obj.type == "FONT":
        require(
            data.render_resolution_u in (0, data.resolution_u)
            and not data.follow_curve
            and not data.bevel_object
            and not data.taper_object,
            "unsupported text geometry",
        )
    for mod in obj.modifiers:
        require(
            mod.type in {"BEVEL", "WEIGHTED_NORMAL"} and mod.show_render and mod.show_viewport,
            f"unsupported modifier: {obj.name}",
        )


def visible_collections(layer):
    if layer.exclude or layer.holdout or layer.indirect_only or layer.collection.hide_render:
        return
    yield layer.collection
    for child in layer.children:
        yield from visible_collections(child)


def evaluated(obj, graph, collections):
    ob = obj.evaluated_get(graph)
    require(
        ob.is_evaluated
        and obj.visible_get()
        and not ob.hide_render
        and not ob.is_instancer
        and not ob.is_holdout
        and any(c in collections for c in obj.users_collection),
        f"hidden or instanced object: {obj.name}",
    )
    return ob


def extract(context):
    scene = context.scene
    render = scene.render
    require((scene.frame_start, scene.frame_end, scene.frame_step) == (1, LAST, 1), "frame range")
    require(
        context.view_layer.use
        and not context.view_layer.material_override
        and not render.use_border
        and not render.use_motion_blur
        and render.pixel_aspect_x == render.pixel_aspect_y
        and render.resolution_x >= render.resolution_y,
        "unsupported render settings",
    )
    world = scene.world
    require(world and not world.use_nodes and not world.animation_data, "expected constant sky")
    sky = list(world.color)
    require(all(0 <= v < math.inf for v in sky), "invalid sky")
    cam = scene.camera
    meshes, lamps = [], []
    for obj in scene.objects:
        if obj.type in {"MESH", "FONT"}:
            validate_mesh(obj)
            meshes.append(obj)
        elif obj.type == "LIGHT":
            lamps.append(obj)
        else:
            require(obj == cam and obj.type == "CAMERA", f"unsupported object: {obj.name}")
    require(cam and cam.name in scene.objects and meshes and len(lamps) == 4, "scene inventory")

    objects, frames = [], []
    binary = bytearray()
    for frame in range(1, LAST + 1):
        scene.frame_set(frame)
        graph = context.evaluated_depsgraph_get()
        require(scene.frame_current_final == frame and scene.camera == cam, "time or camera change")
        collections = tuple(visible_collections(context.view_layer.layer_collection))
        transforms = []
        for index, obj in enumerate(meshes):
            ob = evaluated(obj, graph, collections)
            require(not ob.is_shadow_catcher, f"shadow catcher geometry: {obj.name}")
            require(
                ob.visible_camera
                and ob.visible_shadow
                and ob.visible_glossy
                and ob.visible_diffuse,
                f"ray visibility: {obj.name}",
            )
            transforms.append(rigid(ob.matrix_world))
            if frame == 1:
                data = geometry(ob)
                objects.append(
                    {
                        "name": obj.name,
                        "offset": len(binary) // TRIANGLE.size,
                        "count": len(data) // TRIANGLE.size,
                    }
                )
                binary.extend(data)
            elif frame == LAST or (obj.modifiers and obj.animation_data):
                start = objects[index]["offset"] * TRIANGLE.size
                stop = start + objects[index]["count"] * TRIANGLE.size
                require(
                    geometry(ob) == memoryview(binary)[start:stop], f"changing mesh: {obj.name}"
                )
        frames.append(
            {
                "frame": frame,
                "transforms": transforms,
                "camera": camera(evaluated(cam, graph, collections)),
                "lights": [light(evaluated(o, graph, collections)) for o in lamps],
            }
        )
    return {"objects": objects, "frames": frames, "sky": sky}, binary


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(bpy, dest):
    require(dest.is_absolute(), "expected absolute destination")
    if os.path.lexists(dest):
        raise FileExistsError(dest)
    path = Path(bpy.data.filepath)
    require(
        bpy.app.version[:2] == (4, 5)
        and bpy.app.background
        and not bpy.app.autoexec_fail
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
        "expected Blender 4.5 background with autoexec disabled",
    )
    require(
        bpy.data.is_saved and path.is_file() and path.suffix.lower() == ".blend",
        "expected saved .blend",
    )
    project = digest(path)
    scene, binary = extract(bpy.context)
    require(digest(path) == project, "project changed during extraction")
    scene.update(project=project, triangles=hashlib.sha256(binary).hexdigest())
    payload = json.dumps(scene, allow_nan=False, separators=(",", ":")) + "\n"
    dest.mkdir()
    with (dest / "tri.bin").open("xb") as stream:
        stream.write(binary)
    with (dest / "scene.json").open("x", encoding="utf-8") as stream:
        stream.write(payload)


if __name__ == "__main__":
    import bpy

    flags = sys.argv[: sys.argv.index("--")]
    require("--factory-startup" in flags and "--disable-autoexec" in flags, "startup flags")
    (destination,) = sys.argv[len(flags) + 1 :]
    run(bpy, Path(destination))
