"""Reopen a pilot shot in Blender with --python assembly_audit.py -- plan.json report.json.

Only tagged meshes are assembly parts. Floor means world Z=0. Framing tests the
camera frustum, without inferring occlusion, illumination or pairwise contacts.
"""

import hashlib
import json
import math
import sys
from pathlib import Path

FRAMES = 96
TOLERANCE = 0.0001  # metres


class AuditError(ValueError):
    """Only controlled messages from the audit may enter the report."""


def require(condition, message):
    if not condition:
        raise AuditError(message)


def finite(x):
    return type(x) in (int, float) and -sys.float_info.max <= x <= sys.float_info.max


def xyz(values):
    require(
        isinstance(values, (tuple, list)) and len(values) == 3 and all(map(finite, values)),
        "invalid xyz measurement",
    )
    return values


def label(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value.isprintable()
        and not any(c in value for c in "/\\@:")
    )


def index_plan(plan):
    parts = plan["parts"]
    require(isinstance(parts, list) and parts, "empty or invalid assembly")
    expected = {}
    counts = {"box": (1, 2, 3), "sphere": (1,), "cylinder": (2,)}
    for part in parts:
        key = part["id"]
        require(label(key) and key not in expected, "invalid or duplicate plan ID")
        require(label(part["finish"]), "invalid finish")
        size = xyz(part["size"])
        require(
            min(size) > 0 and len(set(size)) in counts.get(part["shape"], ()),
            "invalid shape or size",
        )
        for pose in ("start", "end"):
            require(xyz(part[pose])[2] >= size[2] / 2 - 1e-9, "plan below floor")
        expected[key] = part
    return expected


def bounds_error(part, lo, hi, frame):
    t = (frame - 1) / (FRAMES - 1)
    s = t * t * (3 - 2 * t)
    error = 0.0
    for i, (a, b, size) in enumerate(zip(part["start"], part["end"], part["size"])):
        require(lo[i] < hi[i], "degenerate bounds")
        center = a + (b - a) * s
        require(finite(center), "invalid interpolated center")
        error = max(error, abs(lo[i] - (center - size / 2)), abs(hi[i] - (center + size / 2)))
    return error


def validate(plan, rows):
    """Consume measurements in order. Keep only extrema and material names."""
    checked = 0
    try:
        expected = index_plan(plan)
        materials = {key: set() for key in expected}
        max_error = max_floor = camera_move = light_move = 0.0
        min_margin = 0.5
        for frame, row in enumerate(rows, 1):
            require(
                frame <= FRAMES and type(row["frame"]) is int and row["frame"] == frame,
                "unexpected frame",
            )
            camera, light = xyz(row["camera"]), xyz(row["light"])
            require(finite(row["energy"]) and row["energy"] > 0, "inactive softbox")
            if frame == 1:
                camera_start, light_start = camera, light
            camera_move = max(camera_move, math.dist(camera_start, camera))
            light_move = max(light_move, math.dist(light_start, light))
            require(finite(camera_move) and finite(light_move), "invalid displacement")

            seen = set()
            floor = math.inf
            for mesh in row["parts"]:
                key = mesh["id"]
                require(key in expected and key not in seen, "unexpected or duplicate mesh ID")
                seen.add(key)
                names = mesh["materials"]
                require(
                    isinstance(names, list) and names and all(map(label, names)), "invalid material"
                )
                materials[key].update(names)
                lo, hi = xyz(mesh["lo"]), xyz(mesh["hi"])
                error = bounds_error(expected[key], lo, hi, frame)
                require(error <= TOLERANCE, f"bounds mismatch for {key}")
                max_error = max(max_error, error)
                floor = min(floor, lo[2])
                margin = mesh["margin"]
                require(finite(margin) and 0 <= margin <= 0.5, "outside image")
                min_margin = min(min_margin, margin)
            require(seen == expected.keys(), "missing mesh ID")
            require(abs(floor) <= TOLERANCE, "floor contact")
            max_floor = max(max_floor, abs(floor))
            checked = frame
        require(checked == FRAMES, "expected 96 frames")
        require(light_move > TOLERANCE, "stationary softbox")
    except AuditError as exc:
        return {"passed": False, "failures": [str(exc)], "frames_checked": checked}
    except (KeyError, TypeError, ArithmeticError):
        return {
            "passed": False,
            "failures": ["malformed measurements or plan"],
            "frames_checked": checked,
        }

    return {
        "passed": True,
        "failures": [],
        "frames_checked": checked,
        "part_count": len(expected),
        "materials": {key: sorted(names) for key, names in materials.items()},
        "tolerance_m": TOLERANCE,
        "max_bounds_error_m": max_error,
        "max_floor_error_m": max_floor,
        "min_image_margin_fraction": min_margin,
        "max_camera_displacement_m": camera_move,
        "max_light_displacement_m": light_move,
    }


def measure_mesh(obj, projection, camera):
    import numpy as np

    mesh = obj.data
    require(len(mesh.vertices) and len(mesh.polygons), "empty mesh")
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    world = np.asarray(obj.matrix_world, dtype=float)
    points = coords.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
    # Perspective clip W is forward camera depth. Project actual vertices, so
    # empty corners of a cylinder's bounding box cannot cause a framing failure.
    clip = points @ projection[:, :3].T + projection[:, 3]
    depth = clip[:, 3]
    require(
        np.isfinite(clip).all()
        and depth.min() >= camera.clip_start
        and depth.max() <= camera.clip_end,
        "invalid or clipped geometry",
    )
    return {
        "id": obj["leo_part"],
        "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
        "lo": points.min(axis=0).tolist(),
        "hi": points.max(axis=0).tolist(),
        "margin": float((1 - np.abs(clip[:, :2] / depth[:, None]).max()) / 2),
    }


def measurements():
    import bpy
    import numpy as np

    scene = bpy.context.scene
    require((scene.frame_start, scene.frame_end, scene.frame_step) == (1, FRAMES, 1), "frame range")
    require(scene.unit_settings.scale_length == 1, "expected metres")
    r = scene.render
    require(not r.use_border, "render border unsupported")
    for frame in range(1, FRAMES + 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        require(scene.camera and scene.camera.type == "CAMERA", "missing camera")
        cam = scene.camera.evaluated_get(graph)
        require(cam.data.type == "PERSP", "expected perspective camera")
        light = scene.objects.get("Travelling softbox")
        require(light and light.type == "LIGHT", "missing softbox")
        light = light.evaluated_get(graph)
        require(not light.hide_render, "hidden softbox")
        projection = cam.calc_matrix_camera(
            graph,
            x=r.resolution_x,
            y=r.resolution_y,
            scale_x=r.pixel_aspect_x,
            scale_y=r.pixel_aspect_y,
        )
        projection = np.asarray(projection @ cam.matrix_world.normalized().inverted(), dtype=float)
        parts = []
        for obj in scene.objects:
            if "leo_part" in obj:
                evaluated = obj.evaluated_get(graph)
                require(
                    evaluated.type == "MESH"
                    and not evaluated.hide_render
                    and evaluated.visible_camera,
                    "invalid or hidden part object",
                )
                parts.append(measure_mesh(evaluated, projection, cam.data))
        yield {
            "frame": scene.frame_current,
            "camera": tuple(cam.matrix_world.translation),
            "light": tuple(light.matrix_world.translation),
            "energy": light.data.energy,
            "parts": parts,
        }


def unique_fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON field")
    return result


def main():
    source, output = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    try:
        import bpy

        raw = source.read_bytes()
        plan = json.loads(raw.decode("utf8"), object_pairs_hook=unique_fields)
        project = Path(bpy.data.filepath)
        before = hashlib.sha256(project.read_bytes()).hexdigest()
        report = validate(plan, measurements())
        require(hashlib.sha256(project.read_bytes()).hexdigest() == before, "project changed")
        report.update(project_sha256=before, plan_sha256=hashlib.sha256(raw).hexdigest())
    except (OSError, ValueError, RuntimeError, AttributeError, ReferenceError, ImportError):
        # Never copy Blender diagnostics, input text or filesystem paths to JSON.
        report = {"passed": False, "failures": ["could not read plan or measure scene"]}
    with output.open("x", encoding="utf8") as dest:
        json.dump(report, dest, indent=2, allow_nan=False)
        dest.write("\n")
    if not report["passed"]:
        raise RuntimeError("Assembly audit failed")


if __name__ == "__main__":
    main()
