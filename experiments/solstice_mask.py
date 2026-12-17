"""Measure direct occlusion by the twelve Solstice rays in a saved Blender scene."""

import json
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

FRAMES = range(1, 97)
NEEDLE = (-2.6, 0.8, 4.5)
CONTROL_FRAME = 49
SHIFT_X = 0.4
MIN_IOU = 0.999
SIDE = 144
X = (-1.4, 2.8)
Y = (-2.3, 1.9)
OFFSET = (0.37, 0.61)  # Fractions of a cell, away from grid lines and symmetry axes.


def ray_meshes(scene):
    meshes = []
    for i in range(12):
        ray = scene.objects[f"Ray.{i:02}"]
        parts = [obj for obj in scene.objects if obj.parent == ray and obj.type == "MESH"]
        if not parts:
            raise ValueError(f"{ray.name} has no direct mesh children")
        meshes.extend(parts)
    return meshes


def world_bvh(meshes, deps):
    vertices = []
    triangles = []
    for child in meshes:
        obj = child.evaluated_get(deps)
        if not obj.is_evaluated:
            raise ValueError(f"{child.name} is missing from the evaluated scene")
        mesh = obj.data
        mesh.calc_loop_triangles()
        if not mesh.loop_triangles:
            raise ValueError(f"{child.name} has no evaluated triangles")
        base = len(vertices)
        world = obj.matrix_world
        vertices.extend(world @ v.co for v in mesh.vertices)
        for tri in mesh.loop_triangles:
            a, b, c = tri.vertices
            triangles.append((base + a, base + b, base + c))
    return BVHTree.FromPolygons(vertices, triangles, all_triangles=True)


def segments(source):
    dx, dy = (X[1] - X[0]) / SIDE, (Y[1] - Y[0]) / SIDE
    rays = []
    for j in range(SIDE):
        y = Y[0] + (j + OFFSET[1]) * dy
        for i in range(SIDE):
            x = X[0] + (i + OFFSET[0]) * dx
            origin = Vector((x, y, 0.0))
            delta = source - origin
            rays.append((origin, delta.normalized(), delta.length))
    return rays


def mask(tree, rays):
    cast = tree.ray_cast
    return {i for i, ray in enumerate(rays) if cast(*ray)[0] is not None}


def compare(first, current):
    union = first | current
    return {
        "hits": len(current),
        "changed": len(first ^ current),
        "iou": len(first & current) / len(union) if union else 0.0,
    }


def measure(scene):
    meshes = ray_meshes(scene)
    needle = scene.objects["Needle"]
    source = Vector(NEEDLE)
    rays = segments(source)
    shifted = segments(source + Vector((SHIFT_X, 0, 0)))
    rows = {}
    for frame in FRAMES:
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        lamp = needle.evaluated_get(deps)
        if (
            not lamp.is_evaluated
            or lamp.type != "LIGHT"
            or lamp.data.type != "POINT"
            or lamp.matrix_world.translation != source
        ):
            raise ValueError(f"Expected Needle point light at {NEEDLE} on frame {frame}")
        tree = world_bvh(meshes, deps)
        current = mask(tree, rays)
        if frame == 1:
            first = current
            # Use the same displaced source at both poses so a static rig fails the control.
            shifted_first = mask(tree, shifted)
        rows[frame] = compare(first, current)
        if frame == CONTROL_FRAME:
            control = compare(shifted_first, mask(tree, shifted))
            control.update(frame=frame, offset_x=SHIFT_X, first_hits=len(shifted_first))

    minimum = min(row["iou"] for row in rows.values())
    return {
        "passed": (
            minimum >= MIN_IOU
            and control["first_hits"] > 0
            and control["hits"] > 0
            and control["iou"] < MIN_IOU
        ),
        "grid": {"side": SIDE, "x": X, "y": Y, "z": 0, "cell_offset": OFFSET},
        "needle": NEEDLE,
        "mesh_children": len(meshes),
        "frames_checked": len(rows),
        "samples_per_frame": len(rays),
        "first_hits": len(first),
        "required_iou": MIN_IOU,
        "minimum_iou": minimum,
        "changed_frames": {f: row for f, row in rows.items() if row["changed"]},
        "wrong_lamp": control,
    }


def main():
    (path,) = sys.argv[sys.argv.index("--") + 1 :]
    with open(path, "x", encoding="utf-8") as report:
        try:
            result = measure(bpy.context.scene)
        except Exception as exc:
            json.dump({"passed": False, "error": str(exc)}, report)
            raise
        json.dump(result, report, indent=2, allow_nan=False)
        report.write("\n")
    if not result["passed"]:
        raise ValueError("Solstice mask or wrong-lamp control failed")


if __name__ == "__main__":
    main()
