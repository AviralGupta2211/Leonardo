"""Inspect the saved IRIS rig without rendering. Blender --python inspect_rig.py -- ROOT NEW.json"""

import hashlib
import json
import math
import statistics
import sys
from itertools import pairwise
from pathlib import Path

# Inclusive cut, camera and one constant-speed dolly coordinate (axis, start/end mm).
SHOTS = (
    (1, 60, "Signature", 0, -36, 16),
    (61, 132, "Focus", 0, -38, 19),
    (133, 204, "Pupil", 1, -9, -2),
    (205, 276, "Lock", 2, -17, 28),
    (277, 360, "Portrait", 0, 95, 16),
)
STOPS = (
    (1, 12.24),
    (126, 16),
    (142, 16),
    (168, 4.25),
    (177, 4.25),
    (192, 16),
    (235, 11.3),
    (360, 11.3),
)
MM = 0.002  # Includes the <0.0007 mm sagitta of a 0.75 degree cutting chord.
DEG = 0.001
PX = 0.01
RAYS = 720
BANDS = 32


def require(ok, message):
    if not ok:
        raise ValueError(message)


def reopen(bpy, root, report):
    path, manifest = root / "Scene.blend", root / "scene.json"
    require(root.is_dir() and not root.is_symlink(), "expected local scene directory")
    for file in (manifest, path):
        require(file.is_file() and not file.is_symlink(), f"invalid {file.name}")
    info = json.loads(manifest.read_text(encoding="utf-8"))
    with path.open("rb") as f:
        report["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    require(report["sha256"] == info["sha256"], "scene hash mismatch")
    require(
        bpy.app.version == (4, 5, 18) and info["blender"] == bpy.app.version_string,
        "unexpected Blender version",
    )
    require(info["width"] == 1920 and 0 <= info["gain"] <= 0.05, "unexpected width or gain")
    result = bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    require(result == {"FINISHED"} and Path(bpy.data.filepath).samefile(path), "reopen failed")
    scene = bpy.context.scene
    r = scene.render
    require(
        len(bpy.data.scenes) == 1 and not bpy.data.texts and len(scene.objects) == info["objects"],
        "unexpected scene contents",
    )
    require(
        (scene.frame_start, scene.frame_end, scene.frame_step, r.fps, r.fps_base)
        == (1, 360, 1, 24, 1)
        and not scene.use_preview_range
        and r.frame_map_old == r.frame_map_new,
        "wrong clock",
    )
    require(
        (r.resolution_x, r.resolution_y, r.resolution_percentage) == (1920, 1080, 100)
        and r.pixel_aspect_x == r.pixel_aspect_y == 1
        and not r.use_border,
        "wrong raster",
    )
    return scene, info["gain"]


def edge_radius(points, edges):
    """Minimum XY distance to a finite polygon edge, including end-on edges."""
    best = math.inf
    for a, b in edges:
        x, y, _ = points[a]
        u, v, _ = points[b]
        dx, dy = u - x, v - y
        d = dx * dx + dy * dy
        t = min(1, max(0, -(x * dx + y * dy) / d)) if d else 0
        best = min(best, math.hypot(x + t * dx, y + t * dy))
    return best


def geometry(mesh):
    vertices = tuple(tuple(v.co) for v in mesh.vertices)
    faces = tuple(tuple(p.vertices) for p in mesh.polygons)
    return vertices, faces


def aperture(leaves, reference, radius):
    from mathutils.bvhtree import BVHTree

    vertices, polygons, radii = [], [], []
    faces = reference[1]
    require(faces and reference[0], "empty leaf geometry")
    edges = {tuple(sorted(edge)) for face in faces for edge in pairwise((*face, face[0]))}
    for leaf in leaves:
        mesh, world = leaf.data, leaf.matrix_world
        require(geometry(mesh) == reference, f"deformed leaf {leaf.name}")
        points = [(world @ v.co) * 1000 for v in mesh.vertices]
        require(all(p.length < 33 and abs(p.z) < 0.71 for p in points), "leaf outside housing")
        radii.append(edge_radius(points, edges))
        offset = len(vertices)
        polygons.extend(tuple(offset + i for i in face) for face in faces)
        vertices.extend(points)

    # Independently shoot through the evaluated solids along the optical axis.
    tree = BVHTree.FromPolygons(vertices, polygons)
    inner = 1.06 * radius
    annulus = [inner + (20.2 - inner) * i / BANDS for i in range(BANDS + 1)]
    intrusions = int(tree.ray_cast((0, 0, 2), (0, 0, -1), 4)[0] is not None)
    misses = 0
    for i in range(RAYS):
        angle = math.tau * (i + 0.5) / RAYS
        c, s = math.cos(angle), math.sin(angle)
        for r in (radius - MM, *annulus):
            hit = tree.ray_cast((r * c, r * s, 2), (0, 0, -1), 4)[0] is not None
            if r < radius:
                intrusions += hit
            else:
                misses += not hit
    return {
        "expected_mm": radius,
        "leaf_radii_mm": radii,
        "max_error_mm": max(abs(r - radius) for r in radii),
        "annulus_misses": misses,
        "inner_hits": intrusions,
    }


def contact(angles, start, end, initial):
    hold = max(
        abs(a - (initial if f <= start else 0)) for f, a in angles.items() if f <= start or f >= end
    )
    steps = [
        (angles[f] - angles[f - 1]) * (-1 if initial > 0 else 1) for f in range(start + 1, end + 1)
    ]
    return {
        "start": start,
        "contact": end,
        "sample": (end - 1) * 2000,
        "start_deg": angles[start],
        "contact_deg": angles[end],
        "travel_deg": angles[end] - angles[start],
        "max_hold_error_deg": hold,
        "min_forward_step_deg": min(steps),
        "last_step_deg": steps[-1],
        "peak_step_deg": max(steps),
        "peak_step_frame": start + 1 + steps.index(max(steps)),
    }


def hinges(leaves, frame):
    """Between mesh samples, follow the centre of each 32 mm cutting circle."""
    from mathutils import Matrix, Vector

    (a, low), (b, high) = next(p for p in pairwise(STOPS) if p[0][0] <= frame <= p[1][0])
    t = (frame - a) / (b - a)
    radius = low + (high - low) * (3 * t * t - 2 * t**3)
    worst = 0
    for j, leaf in enumerate(leaves):
        world = leaf.matrix_world
        phase = math.tau * j / 9
        pivot = Vector((25.5 * math.cos(phase), 25.5 * math.sin(phase), -0.5742))
        yaw = math.atan2(world[1][0], world[0][0])
        diff = world.to_3x3() * 1000 - Matrix.Rotation(yaw, 3, "Z")
        centre = (world @ Vector((-35, 0, 0))) * 1000
        error = abs(32 - math.hypot(centre.x, centre.y) - radius)
        require(
            error <= MM
            and (world.translation * 1000 - pivot).length <= MM
            and all(row.length < 1e-5 for row in diff)
            and math.sin(yaw - phase) > 0
            and not leaf.hide_render,
            f"hinge or travel error at {frame} on {leaf.name}: {error} mm",
        )
        worst = max(worst, error)
    return radius, worst


def timeline(bpy, scene, report):
    marks = sorted(scene.timeline_markers, key=lambda m: m.frame)
    require(len(marks) == 5, "expected five camera markers")
    blades = sorted(
        (o for o in scene.objects if o.name.startswith("Iris.Blade.")), key=lambda o: o.name
    )
    require(
        [o.name for o in blades] == [f"Iris.Blade.{i:02}" for i in range(1, 10)]
        and all(
            o.type == "MESH" and not o.hide_render and not o.modifiers and not o.data.shape_keys
            for o in blades
        ),
        "expected nine rigid leaves",
    )
    reference = geometry(blades[0].data)
    shots, pupil, rings = [], {}, {"Focus scale": {}, "Sliding collar": {}}
    report.update(shots=shots, aperture=pupil, max_hinge_radius_error_mm=0)
    samples = {f for (a, _), (b, _) in pairwise(STOPS) for f in (a, a + 1, (a + b) // 2, b - 1, b)}
    for i, (mark, (first, last, name, axis, start, end)) in enumerate(zip(marks, SHOTS), 1):
        title = f"{i:02}   /   {name}"
        cam = scene.objects[title]
        require(
            (mark.frame, mark.name, mark.camera) == (first, title, cam) and cam.type == "CAMERA",
            f"bad marker {title}",
        )
        dolly = scene.objects["Operator   /   CC0 closeup"] if i == 2 else cam
        require(cam.parent == (dolly if i == 2 else None), f"bad parent {title}")
        shot = {"camera": title, "first": first, "last": last, "max_clock_error_mm": 0}
        shots.append(shot)
        for frame in range(first, last + 1):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            require(
                scene.camera == cam and scene.frame_current_final == frame, f"wrong shot at {frame}"
            )
            measured = dolly.evaluated_get(graph).matrix_world.translation[axis] * 1000
            error = abs(measured - (start + (end - start) * (frame - first) / (last - first)))
            require(error <= MM, f"bad dolly clock at {frame}: {error} mm")
            shot["max_clock_error_mm"] = max(shot["max_clock_error_mm"], error)
            for ring, angles in rings.items():
                obj = scene.objects[ring].evaluated_get(graph)
                m = obj.matrix_world
                angles[frame] = math.degrees(math.atan2(m[1][0], m[0][0]))
                require(not obj.hide_render and math.isfinite(angles[frame]), f"invalid {ring}")

            leaves = [o.evaluated_get(graph) for o in blades]
            radius, error = hinges(leaves, frame)
            report["max_hinge_radius_error_mm"] = max(report["max_hinge_radius_error_mm"], error)
            if frame in samples:
                row = pupil[frame] = aperture(leaves, reference, radius)
                require(
                    row["max_error_mm"] <= MM
                    and not row["annulus_misses"]
                    and not row["inner_hits"],
                    f"aperture mismatch at {frame}",
                )
    for ring, start, end, angle in (
        ("Focus scale", 71, 108, -39),
        ("Sliding collar", 218, 249, 34),
    ):
        row = report[ring] = contact(rings[ring], start, end, angle)
        require(
            row["max_hold_error_deg"] <= DEG and row["min_forward_step_deg"] > DEG,
            f"incorrect travel of {ring}",
        )
    return marks[1].camera


def motion(bpy, scene, cam, gain, report):
    from mathutils import Vector

    # Fixed points on the depth index and copper band, independent of rotor motion.
    points = [
        (r * math.sin(a), -r * math.cos(a), z)
        for r, z in ((38.85, -17.65), (38.03, 12.6))
        for a in map(math.radians, range(-30, 31, 10))
    ]

    probes = [Vector((x / 1000, y / 1000, z / 1000, 1)) for x, y, z in points]

    def capture():
        camera_px, dolly_px = {}, {}
        for f in range(61, 133):
            scene.frame_set(f)
            graph = bpy.context.evaluated_depsgraph_get()
            camera = cam.evaluated_get(graph)
            projection = camera.calc_matrix_camera(graph, x=1920, y=1080)
            for obj, records in ((camera, camera_px), (camera.parent, dolly_px)):
                transform = projection @ obj.matrix_world.inverted()
                for i, point in enumerate(probes):
                    x, y, z, w = transform @ point
                    require(
                        0 < w < math.inf and -w < z < w and math.isfinite(x + y),
                        f"invalid projection at {f}",
                    )
                    records[f, i] = (960 * (1 + x / w), 540 * (1 - y / w))
        return camera_px, dolly_px

    curves = list(cam.animation_data.action.fcurves)
    require(
        cam.rotation_mode == "QUATERNION"
        and len(curves) == 7
        and all(not c.mute for c in curves)
        and {(c.data_path, c.array_index) for c in curves}
        == {(key, i) for key, n in (("location", 3), ("rotation_quaternion", 4)) for i in range(n)},
        "unexpected camera layer",
    )
    original, baseline = capture()
    try:
        for c in curves:
            c.mute = True
        cam.location = (0, 0, 0)
        cam.rotation_quaternion = (1, 0, 0, 0)
        muted, muted_base = capture()
    finally:
        for c in curves:
            c.mute = False
        cam.update_tag()
    restored, restored_base = capture()
    restore = max(math.dist(original[k], restored[k]) for k in original)
    frozen = max(
        math.dist(baseline[k], view[k])
        for view in (muted, muted_base, restored_base)
        for k in baseline
    )
    visible = [
        (math.dist(p, muted[k]), k)
        for k, p in original.items()
        if all(0 <= x < 1920 and 0 <= y < 1080 for x, y in (p, muted[k]))
    ]
    require(len({k[0] for _, k in visible}) == 72, "missing in-frame probes")
    peak, key = max(visible)
    # Compare implied motion with independently tracked images in operator_check.
    # A component-wise median across visible fixed points represents one frame.
    track = []
    for frame in range(61, 133):
        keys = [k for _, k in visible if k[0] == frame]
        track.append(
            [statistics.median(original[k][i] - muted[k][i] for k in keys) for i in (0, 1)]
        )
    # Independent pinhole estimate for these probes is about 217 pixels per unit gain.
    bounds = [max(0, 200 * gain - PX), 230 * gain + PX]
    report["motion"] = {
        "median_delta_px_from_frame_61": track,
        "gain": gain,
        "static_probes": len(probes),
        "in_frame_pairs": len(visible),
        "peak_px": peak,
        "frame": key[0],
        "point_mm": points[key[1]],
        "original_px": original[key],
        "muted_px": muted[key],
        "restored_px": restored[key],
        "peak_bounds_px": bounds,
        "max_restore_px": restore,
        "max_frozen_error_px": frozen,
    }
    require(restore <= PX and frozen <= PX and bounds[0] <= peak <= bounds[1], "camera layer drift")


def main():
    import bpy

    folder, output = sys.argv[sys.argv.index("--") + 1 :]
    root, out = Path(folder).absolute(), Path(output).absolute()
    require(
        out.suffix == ".json" and out.resolve() != (root / "scene.json").resolve(),
        "expected new report path",
    )
    report = {
        "passed": False,
        "blender": bpy.app.version_string,
        "fps": 24,
        "raster": [1920, 1080],
        "tolerance_mm": MM,
        "tolerance_deg": DEG,
        "tolerance_px": PX,
        "angles_per_mesh_sample": RAYS,
        "coverage": "1.06 times expected radius to 20.2 mm",
        "radial_samples": BANDS + 1,
    }
    with out.open("x", encoding="utf-8") as file:
        try:
            scene, gain = reopen(bpy, root, report)
            camera = timeline(bpy, scene, report)
            motion(bpy, scene, camera, gain, report)
            report["passed"] = True
        except Exception as exc:
            report["error"] = str(exc)
            raise
        finally:
            file.write(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
