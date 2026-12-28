"""Read-only AFTER RAIN drop inspection. No scene builder or animation imports.

Blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 3
-P droptest.py -- /absolute/Scene.blend SHA256 /fresh/output.json

Sample keys and midpoints. World mm, leaf-local pin mm, top-left 1080p pixels.
The open blade has no solid interior. Gap sign uses world height at the nearest
triangle point. Crossings are tested separately. Projection ignores shading,
occlusion and shutter blur. No fluid simulation is implied.
"""

import hashlib
import json
import math
import sys
from pathlib import Path
from time import monotonic

DROP = "Runoff   /   last water"
BLADE = "Perch | Lanceolate blade"
CAMERA = "04   /   Departure"
FRAMES = tuple(i / 8 for i in range(181 * 8, 240 * 8 + 1))
HZ, RELEASE = 114, 224
GRAVITY = (0, 0, -9810)


def _flight(take, key, check):
    """One-sided quarter-frame derivatives. Measure acceleration after neck relaxation."""

    def position(dt):
        return take[RELEASE + dt][key + "_mm"]

    def velocity(h):
        triples = zip(position(0), position(h), position(2 * h), strict=True)
        return [(4 * b - 3 * a - c) * HZ / (2 * h) for a, b, c in triples]

    incoming, outgoing = velocity(-0.25), velocity(0.25)
    # Symmetric 7-frame differences at 226, 233, 240, extrapolated to release.
    triples = list(zip(position(2), position(9), position(16), strict=True))
    accel = [(a - 2 * b + c) * (HZ / 7) ** 2 for a, b, c in triples]
    launch = [(c - a) * HZ / 14 - g * 9 / HZ for (a, _, c), g in zip(triples, accel)]
    check(key + "_gravity_error_mm_s2", 233, math.dist(accel, GRAVITY), 0.02 * 9810)
    check(key + "_jump_mm_s", RELEASE, math.dist(incoming, outgoing), 0.05 * HZ)
    check(key + "_launch_error_mm_s", RELEASE, math.dist(incoming, launch), 0.05 * HZ)
    for f in take:
        if f > RELEASE:
            t = (f - RELEASE) / HZ
            predicted = [x + t * (v + g * t / 2) for x, v, g in zip(position(0), launch, GRAVITY)]
            check(key + "_path_mm", f, math.dist(predicted, position(f - RELEASE)), 0.05)
    return {"in_mm_s": incoming, "out_mm_s": outgoing, "launch_mm_s": launch, "accel_mm_s2": accel}


def judge(rows):
    """Frozen tolerances. A 50 micron error is roughly half a pixel at the final framing."""
    if tuple(r["frame"] for r in rows) != FRAMES:
        raise ValueError("Incomplete or unordered eighth-frame series")
    checks, take = {}, {r["frame"]: r for r in rows}

    def check(name, f, value, limit, minimum=False):
        if not math.isfinite(value):
            raise ValueError(f"Invalid {name} at {f}")
        margin = value - limit if minimum else limit - value
        c = checks.setdefault(name, {"failed_frames": []})
        if margin < c.get("margin", math.inf):
            c.update(frame=f, value=value, limit=limit, margin=margin, minimum=minimum)
            c["pass"] = margin >= 0
        if margin < 0:
            c["failed_frames"].append(f)

    first, heights, exit_at, partial = rows[0], {}, None, None
    if first["volume_mm3"] <= 0:
        raise ValueError("Nonpositive initial volume")
    nominal = 4 * math.pi * 1.86**3 / 3
    check("size_error_fraction", 181, abs(first["volume_mm3"] / nominal - 1), 0.05)
    for f, r in take.items():
        check("volume_drift_fraction", f, abs(r["volume_mm3"] / first["volume_mm3"] - 1), 0.005)
        check("triangle_crossings", f, r["crossings"], 0)
        if f <= RELEASE:
            heights[f] = r["nearest_mm"][2]
            check("pin_gap_mm", f, abs(r["gap_mm"]), 0.05)
            check("pin_slip_mm", f, math.dist(r["pin_mm"], first["pin_mm"]), 0.05)
            check("tip_inset_mm", f, abs(r["tip_inset_mm"]), 1)
        elif f >= RELEASE + 1:
            check("separation_mm", f, r["gap_mm"], 0.25, True)
        left, top, right, bottom = r["box_px"]
        if 219 <= f <= 225:
            check("framing_px", f, min(left, top, 1920 - right, 1080 - bottom), 0, True)
            check("extent_px", f, min(right - left, bottom - top), 20, True)
        if f >= RELEASE:
            if bottom > 1080 and partial is None:
                partial = f
            if top > 1080 and exit_at is None:
                exit_at = f
            if exit_at is None:
                check("side_margin_px", f, min(left, 1920 - right, top), 0, True)
            if exit_at is not None or f >= 235:
                check("below_frame", f, int(top > 1080), 1, True)
    peak = max(heights, key=heights.get)
    check("leaf_travel_mm", peak, heights[peak] - min(heights.values()), 1, True)
    motion = {k: _flight(take, k, check) for k in ("origin", "centre")}
    return {
        "pass": all(c["pass"] for c in checks.values()),
        "checks": checks,
        "motion": motion,
        "first_bottom_crop": partial,
        "first_fully_below": exit_at,
    }


def _solid(points, faces):
    """Signed tetrahedra about a nearby reference, with uniform density."""
    import numpy as np

    a, b = faces.ravel().astype(np.int64), np.roll(faces, -1, axis=1).ravel().astype(np.int64)
    edges = np.unique(a * len(points) + b)
    if len(edges) != len(a) or not np.array_equal(edges, np.sort(b * len(points) + a)):
        raise ValueError("Expected a consistently wound closed water mesh")
    ref = points.mean(axis=0)
    u, v, w = (points - ref)[faces].transpose(1, 0, 2)
    six = np.einsum("ij,ij->i", u, np.cross(v, w))
    total = six.sum()
    if not total > 0:
        raise ValueError("Nonpositive signed volume")
    return float(total / 6), (ref + six @ (u + v + w) / (4 * total)).tolist()


def _box(points, matrix):
    clip = (points / 1000) @ matrix[:, :3].T + matrix[:, 3]
    w = clip[:, 3]
    if (w <= 0).any() or (abs(clip[:, 2]) > w).any():
        raise ValueError("Drop outside camera depth range")
    xy = clip[:, :2] / w[:, None] * (960, -540) + (960, 540)
    return xy.min(axis=0).tolist() + xy.max(axis=0).tolist()


def _mesh(obj):
    import numpy as np
    from mathutils.bvhtree import BVHTree

    if obj.type != "MESH" or obj.hide_render or not obj.visible_camera:
        raise ValueError(f"Expected camera-visible mesh {obj.name}")
    data, m = obj.data, np.asarray(obj.matrix_world)
    xyz = np.empty((len(data.vertices), 3), np.float32)
    faces = np.empty((len(data.loop_triangles), 3), np.int32)
    data.vertices.foreach_get("co", xyz.ravel())
    data.loop_triangles.foreach_get("vertices", faces.ravel())
    points = (xyz @ m[:3, :3].T + m[:3, 3]) * 1000
    if not len(faces) or not np.isfinite(points).all():
        raise ValueError(f"Invalid geometry {obj.name}")
    return points, faces, BVHTree.FromPolygons(points.tolist(), faces.tolist(), all_triangles=True)


def _sample(f, graph):
    import numpy as np

    drop, blade, cam = (graph.objects[k] for k in (DROP, BLADE, CAMERA))
    points, faces, water = _mesh(drop)
    volume, centre = _solid(points, faces)
    index = int(points[:, 2].argmax())
    pole = points[index]
    leaf = _mesh(blade)[2]
    nearest, _, triangle, distance = leaf.find_nearest(pole)
    crossings = leaf.overlap(water)
    pin = (blade.matrix_world.inverted() @ (nearest / 1000)) * 1000
    lens = cam.calc_matrix_camera(graph, x=1920, y=1080)
    projection = np.asarray(lens @ cam.matrix_world.inverted())
    return {
        "frame": f,
        "volume_mm3": volume,
        "origin_mm": list(drop.matrix_world.translation * 1000),
        "centre_mm": centre,
        "pole_vertex": index,
        "pole_mm": pole.tolist(),
        "leaf_triangle": triangle,
        "nearest_mm": list(nearest),
        "pin_mm": list(pin),
        "tip_inset_mm": max(p[1] for p in blade.bound_box) * 1000 - pin.y,
        "gap_mm": math.copysign(distance, nearest.z - pole[2]),
        "crossings": len(crossings),
        "first_leaf_water_pair": min(crossings, default=None),
        "centre_px": _box(np.array([centre]), projection)[:2],
        "box_px": _box(points, projection),
    }


def inspect_scene():
    import bpy

    scene = bpy.context.scene
    r = scene.render
    if (
        scene.unit_settings.scale_length != 1
        or r.fps / r.fps_base != 24
        or r.frame_map_old != r.frame_map_new
        or r.pixel_aspect_x != r.pixel_aspect_y
        or r.resolution_x * 9 != r.resolution_y * 16
        or r.use_border
    ):
        raise ValueError("Expected metre units and full 16 by 9 gate at 24 fps")
    rows = []
    for f in FRAMES:
        scene.frame_set(int(f), subframe=f % 1)
        if scene.camera.name != CAMERA or scene.camera.data.type != "PERSP":
            raise ValueError(f"Expected fourth camera at {f}")
        rows.append(_sample(f, bpy.context.evaluated_depsgraph_get()))
    return {"headline": judge(rows), "frames": rows, "capture_hz": HZ, "camera": CAMERA}


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main(args):
    source, digest, target = args
    scene, out = Path(source), Path(target)
    if scene.suffix != ".blend" or not scene.is_file() or scene.resolve() != scene:
        raise ValueError("Expected absolute authored scene path")
    if not out.is_absolute() or out.suffix != ".json" or out.is_symlink() or out.exists():
        raise ValueError("Expected fresh absolute JSON output")
    if _digest(scene) != digest:
        raise ValueError("Scene digest mismatch")

    import bpy

    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("Use background Blender with --disable-autoexec")
    started, script = monotonic(), _digest(Path(__file__))
    result = bpy.ops.wm.open_mainfile(filepath=str(scene), load_ui=False, use_scripts=False)
    if "FINISHED" not in result or not Path(bpy.data.filepath).samefile(scene):
        raise ValueError("Wrong scene opened")
    if bpy.data.libraries or bpy.data.texts:
        raise ValueError("Expected self-contained scene without scripts")
    report = inspect_scene()
    if _digest(scene) != digest:
        raise ValueError("Scene changed during inspection")
    report.update(scene_sha256=digest, witness_sha256=script, blender=bpy.app.version_string)
    report.update(seconds=monotonic() - started, release=RELEASE, gate_px=[1920, 1080], fps=24)
    payload = json.dumps(report, separators=(",", ":"), allow_nan=False)
    with out.open("x", encoding="utf-8") as file:
        file.write(payload + "\n")
    checks = report["headline"]["checks"]
    print(json.dumps({"failures": {k: v["frame"] for k, v in checks.items() if not v["pass"]}}))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
