"""AFTER RAIN geometric acceptance, independent of the animation and scene builders.

Run Blender with -b --factory-startup --disable-autoexec --python-exit-code 1
-P witness.py -- /absolute/Scene.blend SHA256 /fresh/output.json

Measure the 240 shutter centres. Positions and hit locations are in bough mm,
camera locations in world mm, pixel boxes [left, top, right, bottom] at 1080p.
A negative check margin fails. Every pair of evaluated sheets is tested, including
the blade. Clearance is a sampled distance. Rays measure opaque geometry, before
defocus, transparency or lighting. Decoded picture and sound still need review.
"""

import hashlib
import json
import math
import sys
from functools import partial
from itertools import combinations
from pathlib import Path
from time import monotonic

CUTS = (1, 49, 105, 169)
CAMERAS = ("Shelter", "Camouflage", "Blue", "Departure")
GATE = (1920, 1080)
ROOT = "Thorax   /   departure"
BRANCH = "Bough   /   after rain"
BLADE = "Perch | Lanceolate blade"
GRASS = "Passing grass   /   wind"
FEET = {"Mid.L": (-6.2, 6), "Mid.R": (6.2, 6), "Hind.L": (-7.6, -9.2), "Hind.R": (7.6, -9.2)}
WINGS = {
    kind + " · " + side: (sign * x, y, z)
    for kind, x, y, z in (("Fore", 3.15, 1.9, 1.65), ("Hind", 3.0, -1.8, 1.35))
    for side, sign in (("L", -1), ("R", 1))
}


def _camera_name(f):
    i = sum(f >= cut for cut in CUTS)
    return f"{i:02}   /   {CAMERAS[i - 1]}"


def judge(rows):
    """Apply the frozen beats to measurements, without Blender or the production clock."""
    if [r["frame"] for r in rows] != list(range(1, 241)):
        raise ValueError("Need each of frames 1 through 240 exactly once in order")
    checks = {}

    def check(name, margin, unit, frame, part=""):
        if not math.isfinite(margin):
            raise ValueError(f"Nonfinite {name} on frame {frame}")
        c = checks.setdefault(name, {"failed_frames": []})
        if margin < c.get("margin", math.inf):
            c.update(margin=float(margin), unit=unit, frame=frame, part=part)
            c["pass"] = bool(margin >= 0)
        if margin < 0 and frame not in c["failed_frames"]:
            c["failed_frames"].append(frame)

    loss = {}
    last = 0
    for row in rows:
        f, cam = row["frame"], row["camera"]
        check("camera", int(cam["healthy"] and cam["name"] == _camera_name(f)) - 1, "flag", f)
        if f not in CUTS:
            step = math.dist(cam["world_mm"], rows[f - 2]["camera"]["world_mm"])
            check("camera_step", 10 - step, "mm", f)
        if f in (*CUTS[1:], 240):
            start = max(cut for cut in CUTS if cut < f)
            end = f if f == 240 else f - 1
            travel = math.dist(*(rows[i - 1]["camera"]["world_mm"] for i in (start, end)))
            check("camera_travel", travel - 1, "mm", end)
        for name, anchor in FEET.items():
            p = row["feet"][name]
            check("sole_vertex", 0.01 - p["vertex_mm"], "mm", f, name)
            if f <= 181:
                check("plant", 0.03 - abs(p["gap_mm"]), "mm", f, name)
                check("slide", 0.05 - math.dist(p["xyz_mm"][:2], anchor), "mm", f, name)
            else:
                check("release", p["gap_mm"] - (0.1 if f < 186 else 5), "mm", f, name)
        for name in WINGS:
            w = row["wings"][name]
            a = w["angle_deg"]
            check("handedness", w["side_mm"] - 0.1, "mm", f, name)
            check("dorsal", w["dorsal_cos"] - 0.8, "cosine", f, name)
            check("attachment", 1.0 - w["root_mm"], "mm", f, name)
            span = 60 if name.startswith("Fore") else 48
            check("span", 10 - abs(w["span_mm"] - span), "mm", f, name)
            check("clearance", w["sample_mm"] - 0.1, "mm", f, name)
            if f > 1:
                step = abs(a - rows[f - 2]["wings"][name]["angle_deg"])
                check("stroke_step", 35 - step, "deg", f, name)
            if 49 <= f <= 111 or f in (181, 200, 219, 238):
                check("fold", a - 55, "deg", f, name)
            if 140 <= f <= 168:
                check("open", 32 - abs(a), "deg", f, name)
            if f in (190, 209, 228):
                check("downstroke", -8 - a, "deg", f, name)
            if 49 <= f <= 191:
                check("depth", w["clip_mm"], "mm", f, name)
                check("framing", w["exposed_px"], "px", f, name)
            if not w["outside"]:
                last = f
            if f > 225:
                check("departure", int(w["outside"]) - 1, "flag", f, name)
        hits = row["hits"]
        check("intersections", -sum(h["pairs"] for h in hits.values()), "pairs", f, ", ".join(hits))
        if 49 <= f <= 104:
            rays = row["grass"]
            base = rays["without"]
            check("visible_landmarks", base - 16, "rays", f)
            loss[f] = (base - rays["with"]) / max(1, base)
            if f in (49, 104):
                check("grass_clear", 0.05 - loss[f], "fraction", f)
    peak = max(loss, key=loss.get)
    check("grass_crossing", loss[peak] - 0.12, "fraction", peak)
    return {
        "pass": all(c["pass"] for c in checks.values()),
        "checks": checks,
        "last_possible_wing_frame": last,
        "peak_occlusion": {"frame": peak, "fraction": loss[peak]},
    }


def _transform(points, matrix):
    import numpy as np

    m = np.asarray(matrix)
    return points @ m[:, :3].T + m[:, 3]


def _project(points, projection, near, far, blocked=None):
    """Bound the full silhouette. Cull only if every point misses the same frustum plane."""
    import numpy as np

    clip = _transform(points, projection)
    x, y, _, w = clip.T
    z = w * 1000
    outside = any(v.max() < 0 for v in (w + x, w - x, w + y, w - y, z - near, far - z))
    front = w > 0
    result = {"outside": outside, "clip_mm": float(min(z.min() - near, far - z.max()))}
    if not front.any():
        return dict(result, box_px=None, margin_px=None, exposed_px=-max(GATE))
    xy = clip[front, :2] / w[front, None] * (960, -540) + (960, 540)
    edge = np.minimum(xy, GATE - xy).min(axis=1)
    result.update(box_px=[*xy.min(axis=0), *xy.max(axis=0)], margin_px=float(edge.min()))
    if blocked and edge.min() < 0:
        candidates = points[front]
        for i in np.flatnonzero(edge < 0):
            if blocked(candidates[i]):
                edge[i] = max(GATE)
    result["exposed_px"] = float(edge.min())
    return result


def _mesh(obj, space, *, triangles=True):
    import numpy as np

    if obj.type != "MESH" or obj.hide_render or not obj.visible_camera:
        raise ValueError(f"Missing renderable mesh {obj.name}")
    data = obj.data
    vertices = np.empty((len(data.vertices), 3), dtype=np.float32)
    data.vertices.foreach_get("co", vertices.ravel())
    points = _transform(vertices, space @ obj.matrix_world)[:, :3]
    if not len(points) or not np.isfinite(points).all() or not len(data.polygons):
        raise ValueError(f"Invalid geometry {obj.name}")
    if not triangles:
        return points
    faces = np.empty((len(data.loop_triangles), 3), dtype=np.int32)
    data.loop_triangles.foreach_get("vertices", faces.ravel())
    return points, faces


def _tree(points, faces):
    from mathutils.bvhtree import BVHTree

    return BVHTree.FromPolygons(points.tolist(), faces.tolist(), all_triangles=True)


def _feet(objects, space, blade):
    import numpy as np

    result = {}
    for name in FEET:
        sole = objects["Sole   /   " + name]
        points = _mesh(objects[name + " • Tarsus"], space, triangles=False)
        p = (space @ sole.matrix_world).translation
        nearest, _, _, distance = blade.find_nearest(p)
        result[name] = {
            "xyz_mm": list(p),
            "gap_mm": math.copysign(distance, p.z - nearest.z),
            "vertex_mm": float(np.linalg.norm(points - p, axis=1).min()),
        }
    return result


def _shape(points, faces, hinge):
    """Measure the span and integrated face winding in the moving thorax frame."""
    import numpy as np

    side = math.copysign(1, hinge[0])
    delta = points - hinge
    radial = np.hypot(delta[:, 0], delta[:, 2])
    x, _, z = delta[radial.argmax()]
    angle = math.atan2(z, side * x)
    a, b, c = points[faces].transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    dorsal = (-side * math.sin(angle), 0, math.cos(angle))
    area = np.linalg.norm(normals, axis=1)
    winding = normals.sum(axis=0) @ dorsal / max(1e-12, area.sum())
    radii = np.linalg.norm(delta, axis=1)
    return (
        {
            "side_mm": float((side * points[:, 0]).min()),
            "root_mm": float(radii.min()),
            "span_mm": float(radial.max()),
            "angle_deg": math.degrees(angle),
            "dorsal_cos": float(winding),
        },
        radii,
        area,
    )


def _overlaps(surfaces):
    """Exempt a wing pair only when both entire triangles are inside their own 3 mm sockets."""
    hits, ignored = {}, 0
    for left, right in combinations(surfaces, 2):
        tree, points, faces, root = surfaces[left]
        other, _, _, root2 = surfaces[right]
        pairs = tree.overlap(other)
        if pairs and left != BLADE and right != BLADE:
            kept = [(i, j) for i, j in pairs if not (root[i] and root2[j])]
            ignored += len(pairs) - len(kept)
            pairs = kept
        if pairs:
            i, j = pairs[0]
            hits[left + " / " + right] = {
                "pairs": len(pairs),
                "triangles": [i, j],
                "first_triangle_mm": points[faces[i]].mean(axis=0).tolist(),
            }
    return hits, ignored


def _visibility(cast, eye, target):
    """Compare the same ray twice. Step past grass only, keeping every intervening blocker."""
    direction = (target - eye).normalized()
    for crossing in range(9):
        distance = (target - eye).length - 0.000002
        hit, point, _, _, obj, _ = cast(eye, direction, distance=distance)
        if not hit:
            return int(not crossing), 1
        if obj.name != GRASS:
            return 0, 0
        eye = point + direction * 0.000001
    raise ValueError("Unresolved foreground ray")


def _camera(scene, graph, world, origin, timing):
    import numpy as np

    cam = graph.objects[scene.camera.name]
    d = cam.data
    p = cam.calc_matrix_camera(graph, x=GATE[0], y=GATE[1])
    projection = p @ cam.matrix_world.inverted() @ world
    near, far = 1000 * d.clip_start, 1000 * d.clip_end
    f = scene.frame_current
    anchor = np.array([origin] if f <= 191 else [(0, 0, 0)])
    visible = not _project(anchor, projection, near, far)["outside"]
    healthy = (
        timing
        and d.type == "PERSP"
        and 0 < near < d.dof.focus_distance * 1000 < far
        and d.lens > 0
        and abs(cam.matrix_world.determinant() - 1) < 1e-4
        and (visible or 191 < f <= 225)
    )
    info = {
        "name": cam.name,
        "healthy": bool(healthy),
        "world_mm": list(cam.matrix_world.translation * 1000),
        "lens_mm": d.lens,
        "focus_mm": d.dof.focus_distance * 1000,
    }
    return info, cam.matrix_world.translation, (projection, near, far)


def _measure(scene, graph, timing, samples):
    import numpy as np
    from mathutils import Matrix, Vector

    objects = graph.objects
    frame = scene.frame_current
    space = Matrix.Diagonal((1000, 1000, 1000, 1)) @ objects[BRANCH].matrix_world.inverted()
    world = space.inverted()
    body = space @ objects[ROOT].matrix_world
    axes = body.to_3x3().normalized().transposed()
    camera, eye, lens = _camera(scene, graph, world, body.translation, timing)
    points, faces = _mesh(objects[BLADE], space)
    blade = _tree(points, faces)
    surfaces = {BLADE: (blade, points, faces, None)}
    row = {"frame": frame, "camera": camera, "feet": _feet(objects, space, blade), "wings": {}}
    blocked = None
    if 49 <= frame <= 104:
        grass = _tree(*_mesh(objects[GRASS], space))
        camera_mm = space @ eye
        cast = partial(scene.ray_cast, graph)
        row["grass"] = counts = {"with": 0, "without": 0, "rays": 0}

        def blocked(p):
            ray = Vector(p) - camera_mm
            return grass.ray_cast(camera_mm, ray, ray.length)[0] is not None

    for name, hinge in WINGS.items():
        points, faces = _mesh(objects[name], space)
        local = (points - body.translation) @ np.asarray(axes).T
        wing, radii, area = _shape(local, faces, hinge)
        surfaces[name] = (_tree(points, faces), points, faces, (radii[faces] < 3).all(axis=1))
        wing.update(_project(points, *lens, blocked))
        indices = np.linspace(0, len(points) - 1, 257, dtype=int)
        wing["sample_mm"] = min(blade.find_nearest(p)[3] for p in points[indices])
        row["wings"][name] = wing
        if blocked is not None:
            if name not in samples:
                # Freeze 64 area-stratified triangle centroids from the first side view.
                cumulative = area.cumsum()
                samples[name] = cumulative.searchsorted((np.arange(64) + 0.5) * cumulative[-1] / 64)
            for centre in points[faces[samples[name]]].mean(axis=1):
                if _project(centre[None, :], *lens)["outside"]:
                    continue
                seen, bare = _visibility(cast, eye, world @ Vector(centre))
                counts["rays"] += 1
                counts["with"] += seen
                counts["without"] += bare
    row["hits"], row["root_pairs_ignored"] = _overlaps(surfaces)
    return row


def inspect_scene():
    import bpy

    scene = bpy.context.scene
    render = scene.render
    markers = sorted((m.frame, m.camera.name) for m in scene.timeline_markers if m.camera)
    timing = (
        markers == [(f, _camera_name(f)) for f in CUTS]
        and render.fps / render.fps_base == 24
        and render.frame_map_old == render.frame_map_new
        and render.resolution_x * 9 == render.resolution_y * 16
        and render.pixel_aspect_x == render.pixel_aspect_y
        and not render.use_border
    )
    rows, samples = [], {}
    for f in range(1, 241):
        scene.frame_set(f)
        rows.append(_measure(scene, bpy.context.evaluated_depsgraph_get(), timing, samples))
    return {
        "headline": judge(rows),
        "gate_px": GATE,
        "fps": render.fps / render.fps_base,
        "markers": markers,
        "frames": rows,
    }


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main(args):
    source, digest, target = args
    scene, out = Path(source), Path(target)
    if (
        not scene.is_absolute()
        or scene.suffix != ".blend"
        or scene.is_symlink()
        or not scene.is_file()
    ):
        raise ValueError("Expected an absolute authored .blend path")
    if not out.is_absolute() or out.suffix != ".json" or out.is_symlink() or out.exists():
        raise ValueError("Expected a fresh absolute JSON output")
    if _digest(scene) != digest:
        raise ValueError("Scene digest mismatch")

    import bpy

    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("Use background Blender with --disable-autoexec")
    witness = _digest(Path(__file__))
    started = monotonic()
    result = bpy.ops.wm.open_mainfile(filepath=str(scene), load_ui=False, use_scripts=False)
    if (
        "FINISHED" not in result
        or not Path(bpy.data.filepath).samefile(scene)
        or bpy.data.libraries
        or bpy.data.texts
    ):
        raise ValueError("Expected a self-contained scene without scripts")
    report = inspect_scene()
    if _digest(scene) != digest:
        raise ValueError("Scene changed during inspection")
    report.update(
        scene_sha256=digest,
        witness_sha256=witness,
        blender=bpy.app.version_string,
        seconds=monotonic() - started,
    )
    payload = json.dumps(report, separators=(",", ":"), allow_nan=False)
    with out.open("x", encoding="utf-8") as file:
        file.write(payload + "\n")
    summary = report["headline"]
    print(
        json.dumps(
            {
                "pass": summary["pass"],
                "failures": {k: v["frame"] for k, v in summary["checks"].items() if not v["pass"]},
            }
        )
    )


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
