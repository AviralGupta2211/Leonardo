"""Read-only Blender 4.5 wheel audit. Pass -- PLAN.json FRESH_REPORT.json.

Only compare the shot to its supplied plan, including intentional faults. A passing
report binds a sibling .measured.json in the plan schema for separate analysis.
"""

import hashlib
import json
import math
import os
import sys
from pathlib import Path

XYZ_TOL = 1e-6
ANGLE_TOL = 1e-5  # Unwrapped radians and matrix coefficients use Blender float32.
MARGIN_TOL = 1e-5
LAST = 96


class Mismatch(ValueError):
    """Only fixed labels and validated wheel IDs may enter the report."""


def require(ok, label):
    if not ok:
        raise Mismatch(label)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def pair(value):
    return isinstance(value, list) and len(value) == 2 and all(map(number, value))


def read_plan(payload):
    """Keep only schema fields. Never copy arbitrary metadata into either output."""
    plan = json.loads(payload)
    require(isinstance(plan, dict) and plan.get("module") == 0.04, "module")
    require(number(plan.get("turns")), "turns")
    goal = plan.get("goal")
    fields = ("ratio", "direction", "max_width", "max_height", "min_driver", "max_driver")
    require(
        isinstance(goal, dict)
        and pair(goal.get("ratio"))
        and goal.get("direction") in ("same", "opposite")
        and all(number(goal.get(k)) for k in fields[2:]),
        "goal",
    )
    wheels = plan.get("wheels")
    require(isinstance(wheels, list) and all(isinstance(w, dict) for w in wheels), "wheels")
    ids = [w.get("id") for w in wheels]
    require(ids in (["driver", "output"], ["driver", "idler", "output"]), "wheel ids")
    for w in wheels:
        require(
            type(w.get("teeth")) is int
            and 18 <= w["teeth"] <= 84
            and pair(w.get("center"))
            and number(w.get("phase"))
            and number(w.get("omega"))
            and isinstance(w.get("profile"), list)
            and len(w["profile"]) >= 3
            and all(map(pair, w["profile"])),
            w["id"] + " plan",
        )
    return {
        "module": plan["module"],
        "turns": plan["turns"],
        "goal": {k: goal[k] for k in fields},
        "wheels": wheels,
    }


def expected_vertices(profile):
    return [(x, y, z) for z in (0.0, 0.15) for x, y in profile]


def check_pose(wheel, frame, angle, world):
    name = wheel["id"]
    expected = wheel["phase"] + wheel["omega"] * (frame - 1) / (LAST - 1)
    error = abs(angle - expected)
    require(error <= ANGLE_TOL, name + " angle")
    x, y = wheel["center"]
    c, s = math.cos(expected), math.sin(expected)
    target = ((c, -s, 0, x), (s, c, 0, y), (0, 0, 1, 0), (0, 0, 0, 1))
    for i in range(4):
        for j in range(4):
            tol = XYZ_TOL if j == 3 else ANGLE_TOL
            require(abs(world[i][j] - target[i][j]) <= tol, name + " matrix_world")
    return error


def measured_wheel(wheel, bottom, world, first, last):
    return {
        "id": wheel["id"],
        "teeth": wheel["teeth"],
        "profile": [[float(x), float(y)] for x, y, _ in bottom],
        "center": [float(world[0][3]), float(world[1][3])],
        "phase": first,
        "omega": last - first,
    }


def render_collections(layer):
    if layer.exclude or layer.holdout or layer.indirect_only or layer.collection.hide_render:
        return
    yield layer.collection
    for child in layer.children:
        yield from render_collections(child)


def visible(obj, graph, collections):
    ob = obj.evaluated_get(graph)
    wheel = obj.type == "MESH"
    require(
        obj.visible_get()
        and (not wheel or ob.visible_camera)
        and not ob.hide_render
        and not ob.is_holdout
        and any(c in collections for c in obj.users_collection),
        "hidden " + ("Key" if obj.type == "LIGHT" else "wheel"),
    )
    return ob


def connectivity(n, counts, indices):
    """Check ordered rings and all side faces for the exact authored prism."""
    if counts != [n, n] + [4] * n:
        return False
    if indices[:n] != list(reversed(range(n))) or indices[n : 2 * n] != list(range(n, 2 * n)):
        return False
    if len(indices) != 6 * n:
        return False
    for i in range(n):
        j = (i + 1) % n
        k = 2 * n + 4 * i
        if indices[k : k + 4] != [i, j, j + n, i + n]:
            return False
    return True


def coordinates(np, mesh, expected, name, stats):
    require(len(mesh.vertices) == len(expected) and len(mesh.polygons), name + " mesh")
    n = len(expected) // 2
    require(len(mesh.polygons) == n + 2 and len(mesh.loops) == 6 * n, name + " face counts")
    counts = np.empty(n + 2, dtype=np.int32)
    indices = np.empty(6 * n, dtype=np.int32)
    mesh.polygons.foreach_get("loop_total", counts)
    mesh.loops.foreach_get("vertex_index", indices)
    require(connectivity(n, counts.tolist(), indices.tolist()), name + " faces")
    xyz = np.empty(expected.shape, dtype=np.float32)
    mesh.vertices.foreach_get("co", xyz.ravel())
    error = float(np.abs(xyz - expected).max())
    require(error <= XYZ_TOL, name + " vertices")
    stats["max_vertex_error"] = max(stats["max_vertex_error"], error)
    return xyz


def camera_projection(np, scene, cam, graph):
    data = cam.data
    require(
        data.type == "PERSP"
        and 0 < data.clip_start < data.clip_end
        and cam.matrix_world.translation.z > 0,
        "perspective camera",
    )
    r = scene.render
    projection = cam.calc_matrix_camera(
        graph,
        x=r.resolution_x,
        y=r.resolution_y,
        scale_x=r.pixel_aspect_x,
        scale_y=r.pixel_aspect_y,
    )
    view = np.linalg.inv(np.array(cam.matrix_world.normalized()))
    return np.array(projection) @ view


def framing(np, xyz, matrix, camera, name):
    """Project both rings. In perspective clip w is positive camera-space depth."""
    clip = xyz @ matrix[:, :3].T + matrix[:, 3]
    depth = clip[:, 3]
    require(
        np.isfinite(clip).all()
        and depth.min() >= camera.clip_start
        and depth.max() <= camera.clip_end,
        name + " depth",
    )
    return image_margin(float(np.abs(clip[:, :2] / depth[:, None]).max()), name)


def image_margin(max_abs_ndc, name):
    """Smallest signed distance to any edge after mapping NDC [-1, 1] to [0, 1]."""
    margin = (1 - max_abs_ndc) / 2
    require(margin >= -MARGIN_TOL, name + " framing")
    return margin


def tagged_wheels(scene, wheels):
    ids = {w["id"] for w in wheels}
    objects = {}
    for obj in scene.objects:
        if "leo_wheel" not in obj:
            continue
        name = obj["leo_wheel"]
        require(isinstance(name, str) and name in ids and name not in objects, "wheel tags")
        require(obj.type == "MESH" and not obj.data.shape_keys, name + " mesh")
        require(
            all(m.type in ("NORMAL_EDIT", "WEIGHTED_NORMAL") for m in obj.modifiers),
            name + " modifier",
        )
        objects[name] = obj
    require(objects.keys() == ids, "missing wheel")
    return objects


def check_motion(positions, energies, report):
    for label, points in positions.items():
        motion = max(math.dist(points[0], p) for p in points)
        report[label + "_motion"] = motion
        require(motion > XYZ_TOL, label + " stationary")
    report["key_energy_change"] = max(energies) - min(energies)
    require(report["key_energy_change"] > 0, "constant Key energy")


def audit(bpy, plan, report):
    import numpy as np

    report["blender"] = list(bpy.app.version)
    require(bpy.app.version[:2] == (4, 5), "expected Blender 4.5")
    flags = sys.argv[: sys.argv.index("--")]
    require(
        bpy.app.background
        and "--factory-startup" in flags
        and "--disable-autoexec" in flags
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute
        and not bpy.app.autoexec_fail,
        "startup flags or script dependency",
    )
    scene = bpy.context.scene
    layer = bpy.context.view_layer
    require(layer.use and not scene.render.use_border, "view layer or render border")
    require((scene.frame_start, scene.frame_end, scene.frame_step) == (1, LAST, 1), "frame range")
    camera = scene.camera
    require(camera and camera.type == "CAMERA" and camera.name in scene.objects, "active camera")
    key = scene.objects.get("Key")
    require(key and key.type == "LIGHT" and key.data.type == "AREA", "Key area light")
    wheels = plan["wheels"]
    objects = tagged_wheels(scene, wheels)
    targets = {w["id"]: np.array(expected_vertices(w["profile"]), dtype=float) for w in wheels}
    stats = report["wheels"] = {
        name: {"max_vertex_error": 0.0, "max_angle_error": 0.0, "min_margin": 0.5}
        for name in objects
    }
    initial = {}
    measured = []
    positions = {"camera": [], "key": []}
    energies = []
    for frame in range(1, LAST + 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        require(scene.frame_current_final == frame, "frame time")
        require(scene.camera == camera, "camera switch")
        collections = set(render_collections(layer.layer_collection))
        cam = camera.evaluated_get(graph)
        light = visible(key, graph, collections)
        require(light.data.type == "AREA" and number(light.data.energy), "Key energy or type")
        energies.append(light.data.energy)
        for label, obj in (("camera", cam), ("key", light)):
            pos = tuple(obj.matrix_world.translation)
            require(all(map(number, pos)), label + " position")
            positions[label].append(pos)
        projection = camera_projection(np, scene, cam, graph)
        for w in wheels:
            name = w["id"]
            obj = objects[name]
            ob = visible(obj, graph, collections)
            require(ob.get("leo_wheel") == name, name + " id")
            world = np.array(ob.matrix_world)
            angle = obj.rotation_euler.z
            require(
                ob.rotation_mode not in ("QUATERNION", "AXIS_ANGLE")
                and abs(ob.rotation_euler.z - angle) <= ANGLE_TOL,
                name + " Euler rotation",
            )
            row = stats[name]
            error = check_pose(w, frame, angle, world)
            row["max_angle_error"] = max(row["max_angle_error"], error)
            if frame == 1:
                raw = coordinates(np, obj.data, targets[name], name, row)
                initial[name] = (raw[: len(w["profile"])], world, angle)
            xyz = coordinates(np, ob.data, targets[name], name, row)
            margin = framing(np, xyz, projection @ world, cam.data, name)
            row["min_margin"] = min(row["min_margin"], margin)
            if frame == LAST:
                measured.append(measured_wheel(w, *initial[name], angle))
        report["frames_checked"] = frame

    check_motion(positions, energies, report)
    return dict(plan, wheels=measured)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def encode(data):
    return (json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n").encode()


def run(bpy, source, output):
    sibling = output.with_suffix(".measured.json")
    if output.suffix.lower() == ".blend" or any(os.path.lexists(p) for p in (output, sibling)):
        raise FileExistsError("expected fresh report and measured destinations")
    report = {"passed": False, "failures": [], "frames_checked": 0}
    try:
        blend = Path(bpy.data.filepath)
        require(bpy.data.is_saved and blend.is_file(), "missing saved project")
        report["blend_sha256"] = digest(blend)
        payload = source.read_bytes()
        report["plan_sha256"] = hashlib.sha256(payload).hexdigest()
        measured = encode(audit(bpy, read_plan(payload), report))
        require(digest(blend) == report["blend_sha256"], "blend changed")
        require(digest(source) == report["plan_sha256"], "plan changed")
    except Mismatch as exc:
        report["failures"].append(str(exc))
    except Exception as exc:  # noqa: BLE001 - Blender errors can contain private paths.
        report["failures"].append("audit " + type(exc).__name__)
    else:
        with sibling.open("xb") as stream:
            stream.write(measured)
        report["measured_sha256"] = hashlib.sha256(measured).hexdigest()
        report["passed"] = True
    with output.open("xb") as stream:
        stream.write(encode(report))


if __name__ == "__main__":
    import bpy

    plan_path, report_path = sys.argv[sys.argv.index("--") + 1 :]
    run(bpy, Path(plan_path), Path(report_path))
