"""Materialize a compiled assembly without importing any subject-specific builders."""

import json
import math

PALETTE = {
    "teal": ((0.019, 0.183, 0.216), 0.34, 0.26),
    "navy": ((0.013, 0.029, 0.051), 0.31, 0.28),
    "rubber": ((0.009, 0.012, 0.018), 0, 0.51),
    "aluminum": ((0.68, 0.74, 0.77), 0.91, 0.21),
    "brass": ((0.84, 0.43, 0.12), 0.88, 0.23),
    "oak": ((0.39, 0.148, 0.045), 0.02, 0.36),
    "ivory": ((0.87, 0.80, 0.67), 0.13, 0.31),
}


def bounds(parts):
    """Return framing target and radius scale for the whole travel envelope."""
    target = []
    spans = []
    for i in range(3):
        low = min(min(p["start"][i], p["end"][i]) - p["size"][i] / 2 for p in parts)
        high = max(max(p["start"][i], p["end"][i]) + p["size"][i] / 2 for p in parts)
        target.append((low + high) / 2)
        spans.append(high - low)
    w, d, h = spans
    return target, max((h + 0.33 * d) / 3.12, (w + 0.55 * d) / 5.0)


def primitive(part, material):
    import bpy

    size = part["size"]
    kind = part["shape"]
    if kind == "box":
        bpy.ops.mesh.primitive_cube_add(size=1)
        obj = bpy.context.object
        obj.dimensions = size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    elif kind == "cylinder":
        axis = next(i for i, v in enumerate(size) if size.count(v) == 1)
        rotation = [(0, math.pi / 2, 0), (math.pi / 2, 0, 0), (0, 0, 0)][axis]
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=64, radius=size[(axis + 1) % 3] / 2, depth=size[axis], rotation=rotation
        )
        obj = bpy.context.object
    elif kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(radius=size[0] / 2)
        obj = bpy.context.object
    else:
        raise ValueError(f"Unknown primitive {kind}")
    obj.name = part["id"]
    obj["leo_part"] = part["id"]
    obj.data.materials.append(material)
    if kind != "sphere":
        mod = obj.modifiers.new("Edge radius", "BEVEL")
        mod.width = min(0.029, min(size) * 0.195)
        mod.segments = 5
        mod.harden_normals = True
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    a, b = part["start"], part["end"]
    obj.location = a
    if a != b:
        for i in range(96):
            t = i / 95
            u = t * t * (3 - 2 * t)
            obj.location = [x + (y - x) * u for x, y in zip(a, b, strict=True)]
            obj.keyframe_insert("location", frame=i + 1)
    return obj


def assemble(path):
    import bpy
    from meridian import paint

    plan = json.loads(path.read_text())
    parts = plan["parts"]
    paints = {key: paint(key, *spec) for key, spec in PALETTE.items()}
    for part in parts:
        primitive(part, paints[part["finish"]])
    bpy.context.scene["leo_source"] = json.dumps(plan, sort_keys=True)
    return bounds(parts)
