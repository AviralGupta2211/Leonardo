"""Verify the saved Solstice scene in a fresh Blender 4.5 process.

blender -b /path/solstice.blend --python-exit-code 1 -P experiments/check_solstice.py -- /new/report.json

Each Ray empty supplies its intended signed displacements in stroke_m[0:96].
Only the JSON report is written.
"""

import json
import math
import sys
from array import array
from pathlib import Path

import bpy
from mathutils import Vector

FRAMES = range(1, 97)
SAMPLES = 16
TRANSFORMS = {
    "location",
    "rotation_euler",
    "rotation_quaternion",
    "rotation_axis_angle",
    "scale",
    "delta_location",
    "delta_rotation_euler",
    "delta_rotation_quaternion",
    "delta_scale",
}


def transform_keys(obj):
    anim = obj.animation_data
    if not anim or not anim.action or not anim.action_slot:
        return 0
    # An action can contain slots for several objects. Count only this empty's keys.
    count = 0
    for layer in anim.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(anim.action_slot)
            if not bag:
                continue
            for curve in bag.fcurves:
                if curve.data_path not in TRANSFORMS:
                    continue
                keys = curve.keyframe_points
                if not all(math.isfinite(v) for key in keys for v in key.co):
                    raise ValueError(f"Nonfinite {curve.data_path} key on {obj.name}")
                count += len(keys)
    return count


def stroke(obj):
    values = tuple(obj.get("stroke_m", ()))
    if len(values) != len(FRAMES) or not all(
        isinstance(x, float) and math.isfinite(x) for x in values
    ):
        raise ValueError(f"{obj.name} needs 96 finite floats in stroke_m")
    if values[0] != 0 or values[-1] != 0:
        raise ValueError(f"{obj.name} stroke_m must start and end at zero")
    return values


def evaluated(obj, deps):
    item = obj.evaluated_get(deps)
    if not item.is_evaluated:
        raise ValueError(f"{obj.name} is missing from the evaluated scene")
    return item


def source(obj, deps):
    lamp = evaluated(obj, deps)
    if lamp.type != "LIGHT" or lamp.data.type != "POINT" or lamp.data.shadow_soft_size != 0:
        raise ValueError("Needle must be a zero-radius point light")
    p = Vector(lamp.matrix_world.translation)
    if p.z != 4.5 or not all(map(math.isfinite, p)):
        raise ValueError("Needle must have a finite world position at z=4.5 m")
    return p


def topology(mesh):
    # Equal counts alone can hide rewired faces. Keep a copy of the connectivity.
    edges = array("i", [0]) * (2 * len(mesh.edges))
    corners = array("i", [0]) * len(mesh.loops)
    starts = array("i", [0]) * len(mesh.polygons)
    mesh.edges.foreach_get("vertices", edges)
    mesh.loops.foreach_get("vertex_index", corners)
    mesh.polygons.foreach_get("loop_start", starts)
    return len(mesh.vertices), edges, corners, starts


def projections(child, deps, light):
    # Evaluated mesh data includes the bevels. Use the same indices on every frame.
    obj = evaluated(child, deps)
    mesh = obj.data
    n = len(mesh.vertices)
    if not n:
        raise ValueError(f"Empty mesh on {child.name}")
    # Check even the coordinates between projection samples for NaNs and infinities.
    coords = array("f", [0]) * (3 * n)
    mesh.vertices.foreach_get("co", coords)
    if not all(map(math.isfinite, coords)):
        raise ValueError(f"Nonfinite vertex on {child.name}")
    indices = range(n) if n <= SAMPLES else [i * (n - 1) // (SAMPLES - 1) for i in range(SAMPLES)]
    points = []
    for i in indices:
        p = obj.matrix_world @ mesh.vertices[i].co
        if not all(map(math.isfinite, p)) or not 0 <= p.z < light.z:
            raise ValueError(f"Invalid world point on {child.name} vertex {i}")
        # Continue the line from Needle through p until z=0. Moving the source
        # +0.4 m along X changes only the X component of this intersection.
        t = p.z / (light.z - p.z)
        x = p.x + t * (p.x - light.x)
        y = p.y + t * (p.y - light.y)
        points.append(((x, y), (x - 0.4 * t, y)))
    return topology(mesh), points


def record(row, metric, value):
    if not math.isfinite(value):
        raise ValueError(f"Nonfinite {metric}")
    row[metric] = max(row.get(metric, 0.0), value)


def measure(scene, result):
    if not bpy.data.filepath or (scene.frame_start, scene.frame_end) != (1, 96):
        raise ValueError("Open a saved scene with frames 1 through 96")
    if scene.unit_settings.scale_length != 1:
        raise ValueError("Expected one metre per world unit")
    needle = scene.objects["Needle"]
    rays = {}
    rows = result["rays"]
    for i in range(12):
        name = f"Ray.{i:02}"
        obj = scene.objects[name]
        if obj.type != "EMPTY" or obj.parent is not None:
            raise ValueError(f"{name} must be an unparented empty")
        children = [c for c in scene.objects if c.parent == obj and c.type == "MESH"]
        if not children:
            raise ValueError(f"{name} has no direct mesh children")
        rays[name] = obj, children, stroke(obj)
        rows[name] = {
            "transform_keyframes": transform_keys(obj),
            "mesh_children": len(children),
            "vertices_per_frame": 0,
        }

    origins = {}
    baseline = {}
    for frame in FRAMES:
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        light = source(needle, deps)
        if frame == 1:
            first_light = tuple(light)
        elif tuple(light) != first_light:
            raise ValueError(f"Needle moved at frame {frame}")

        for name, (obj, children, target) in rays.items():
            row = rows[name]
            center = Vector(evaluated(obj, deps).matrix_world.translation)
            if not all(map(math.isfinite, center)):
                raise ValueError(f"Nonfinite {name} center at frame {frame}")
            if frame == 1:
                outward = center - light
                if not math.isfinite(outward.length) or outward.length == 0:
                    raise ValueError(f"Undefined outward direction for {name}")
                origins[name] = center, outward.normalized()
            start, direction = origins[name]
            delta = center - start
            record(row, "max_center_travel_m", delta.length)
            record(row, "max_stroke_error_m", abs(delta.dot(direction) - target[frame - 1]))

            for child in children:
                structure, points = projections(child, deps, light)
                if frame == 1:
                    baseline[child.name] = structure, points
                    row["vertices_per_frame"] += len(points)
                original, rest = baseline[child.name]
                if structure != original:
                    raise ValueError(f"{child.name} topology changed at frame {frame}")
                for (p, shifted), (p0, shifted0) in zip(points, rest, strict=True):
                    record(row, "max_projection_drift_mm", math.dist(p, p0) * 1000)
                    drift = math.dist(shifted, shifted0) * 1000
                    record(row, "max_shifted_projection_drift_mm", drift)
        result["frames_checked"] += 1


def summarize(result):
    rows = result["rays"]
    result["rays_checked"] = len(rows)
    for key in ("mesh_children", "vertices_per_frame", "transform_keyframes"):
        result[key] = sum(row[key] for row in rows.values())
    result["vertices_checked"] = result["frames_checked"] * result["vertices_per_frame"]
    for key in (
        "max_center_travel_m",
        "max_stroke_error_m",
        "max_projection_drift_mm",
        "max_shifted_projection_drift_mm",
    ):
        result[key] = max(row[key] for row in rows.values())
    result["passed"] = (
        all(
            row["transform_keyframes"] > 0 and row["max_center_travel_m"] > 0
            for row in rows.values()
        )
        and result["max_stroke_error_m"] <= 0.00151
        and result["max_projection_drift_mm"] <= 0.03
        and result["max_shifted_projection_drift_mm"] > 1
    )


def main():
    (report,) = (Path(s).resolve() for s in sys.argv[sys.argv.index("--") + 1 :])
    result = {"passed": False, "frames_checked": 0, "rays": {}}
    try:
        measure(bpy.context.scene, result)
        summarize(result)
    except Exception as exc:
        result["error"] = str(exc)
        raise
    finally:
        with report.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print({k: v for k, v in result.items() if k != "rays"})
    if not result["passed"]:
        raise ValueError("Solstice verification failed")


if __name__ == "__main__":
    main()
