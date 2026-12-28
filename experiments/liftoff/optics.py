"""Read-only departure optics on a trusted, self-contained Blender owner.

Blender --background --factory-startup --disable-autoexec --python-exit-code 1 \
    -P experiments/liftoff/optics.py -- /abs/Scene.blend SHA256 /abs/New.json

Only frame evaluation and geometry queries follow the verified open. Re-run on a
second owner with its own external digest and compare rows by source frame.
All screen coordinates use the camera plate before editorial or encoding.
"""

import hashlib
import json
import math
import os
import sys
from itertools import combinations, pairwise
from pathlib import Path
from statistics import median
from time import monotonic

FRAMES = range(172, 205)
LAUNCH = range(181, 191)
CAMERA = "04   /   Departure"
PARTS = {
    "thorax": ("Thorax • Velvet and tegulae",),
    "head": ("Head • Frons", "Ommatidia.L", "Ommatidia.R"),
    "tip_L": ("Fore · L",),
    "tip_R": ("Fore · R",),
    "leaf": ("Perch | Lanceolate blade",),
}
GRID = 9


def shutter_offsets(enabled, duration, position):
    """Include the open and close limits and exactly one frame centre."""
    if not enabled or duration == 0:
        return (0.0,)
    if not math.isfinite(duration) or duration < 0 or position != "CENTER":
        raise ValueError("Expected a finite centred shutter")
    return tuple(i * duration / 4 for i in range(-2, 3))


def defocus_px(depth_mm, focus_mm, lens_mm, f_stop, focal_px):
    """Geometric diameter on a fixed-FOV perspective plate.

    Across a pupil of diameter f/N, rays to the same focus-plane point
    span (f/N) * abs(1 - z/F) at axial depth z. The pinhole plate scale
    there is focal_px/z. No focus breathing or sensor extension.
    """
    values = (depth_mm, focus_mm, lens_mm, f_stop, focal_px)
    if not all(math.isfinite(v) and v > 0 for v in values):
        raise ValueError("Invalid optics or depth")
    return focal_px * (lens_mm / f_stop) * abs(1 / depth_mm - 1 / focus_mm)


def project(point_mm, gate, focal_px, principal, clip_mm):
    """Blender camera space looks along -Z. Keep offscreen coordinates for motion."""
    x, y, z = point_mm
    if not all(map(math.isfinite, point_mm)):
        raise ValueError("Nonfinite landmark")
    depth = -z
    if depth <= 0:
        return None, None, ["behind"]
    u = principal[0] + focal_px * x / depth
    v = principal[1] - focal_px * y / depth
    width, height = gate
    outside = []
    for value, limit, low, high in ((u, width, "left", "right"), (v, height, "top", "bottom")):
        if value < 0:
            outside.append(low)
        elif value >= limit:
            outside.append(high)
    if depth < clip_mm[0]:
        outside.append("near")
    if depth > clip_mm[1]:
        outside.append("far")
    return [u, v], min(u, width - u, v, height - v), outside


def _delta(a, b):
    if a is None or b is None:
        return None
    return [y - x for x, y in zip(a, b, strict=True)]


def motion(points):
    """Path samples can reverse within one exposure. Never bridge a missing sample."""
    if not points or any(p is None for p in points):
        return None, None
    path = sum(math.dist(a, b) for a, b in pairwise(points))
    span = max((math.dist(a, b) for a, b in combinations(points, 2)), default=0.0)
    return path, span


def camera_step(a, b):
    """Quaternion sign changes leave the optical orientation unchanged."""
    p, q = a["wxyz"], b["wxyz"]
    dot = sum(x * y for x, y in zip(p, q, strict=True)) / (math.hypot(*p) * math.hypot(*q))
    return {
        "travel_mm": math.dist(a["world_mm"], b["world_mm"]),
        "rotation_deg": math.degrees(2 * math.acos(min(1.0, abs(dot)))),
        "principal_shift_px": math.dist(a["principal_px"], b["principal_px"]),
        **{key: b[key] - a[key] for key in ("lens_mm", "focal_px", "focus_mm", "f_stop")},
    }


def _camera(scene, graph, gate):
    cam = graph.objects[scene.camera.name]
    data = cam.data
    dof = data.dof
    if data.type != "PERSP" or dof.focus_object or dof.aperture_ratio != 1:
        raise ValueError("Expected a perspective lens with numeric focus and circular pupil scale")
    matrix = cam.matrix_world.normalized()
    proj = cam.calc_matrix_camera(graph, x=gate[0], y=gate[1])
    # Include the actual sensor fit and off-axis shift in the pixel calibration.
    focal = gate[0] * proj[0][0] / 2
    if not math.isclose(focal, gate[1] * proj[1][1] / 2, rel_tol=1e-5):
        raise ValueError("Expected square display pixels")
    spec = {
        "name": cam.name,
        "world_mm": list(matrix.translation * 1000),
        "wxyz": list(matrix.to_quaternion()),
        "lens_mm": data.lens,
        "focal_px": focal,
        "principal_px": [gate[0] * (1 - proj[0][2]) / 2, gate[1] * (1 + proj[1][2]) / 2],
        "clip_mm": [1000 * data.clip_start, 1000 * data.clip_end],
        "focus_mm": dof.focus_distance * 1000,
        "f_stop": dof.aperture_fstop,
        "dof": dof.use_dof,
    }
    return spec, matrix, proj @ matrix.inverted()


def _blur(spec, depth):
    if depth <= 0:
        return None
    if not spec["dof"]:
        return 0.0
    return defocus_px(depth, spec["focus_mm"], spec["lens_mm"], spec["f_stop"], spec["focal_px"])


def _anchor(obj, name, anchors):
    """Freeze indices in the authored basis, query positions on the evaluated mesh."""
    if name in ("thorax", "head"):
        return obj.matrix_world.translation
    if name not in anchors:
        base = obj.original.data
        verts = base.vertices
        if name == "leaf":
            # The blade's own XY origin lies under the original load.
            indices = [min(verts, key=lambda v: math.hypot(v.co.x, v.co.y)).index]
        else:
            sign = -1 if name == "tip_L" else 1
            tip = max(
                base.loop_triangles,
                key=lambda tri: sign * sum(verts[i].co.x for i in tri.vertices),
            )
            # Aim inside the sheet. A ray at an exact rim vertex can graze it.
            indices = list(tip.vertices)
        anchors[name] = {"indices": indices, "vertices": len(verts)}
    anchor = anchors[name]
    if len(obj.data.vertices) != anchor["vertices"]:
        raise ValueError("Changed landmark topology")
    indices = anchor["indices"]
    points = [obj.data.vertices[i].co for i in indices]
    return obj.matrix_world @ (sum(points[1:], points[0]) / len(points))


def _box(objects, projection, gate):
    """Unclipped pixel bounds of the actual posed vertices, including the eyes."""
    import numpy as np

    boxes = []
    for obj in objects:
        vertices = obj.data.vertices
        xyz = np.empty((len(vertices), 3), dtype=np.float32)
        vertices.foreach_get("co", xyz.ravel())
        matrix = np.asarray(projection @ obj.matrix_world)
        clip = xyz @ matrix[:, :3].T + matrix[:, 3]
        if not np.isfinite(clip).all() or (clip[:, 3] <= 0).any():
            raise ValueError("Body bounds cross camera plane or are nonfinite")
        xy = (clip[:, :2] / clip[:, 3:] * (1, -1) + 1) * gate / 2
        boxes.append([*xy.min(axis=0), *xy.max(axis=0)])
    return [
        float(fn(col))
        for fn, col in zip((min, min, max, max), zip(*boxes, strict=True), strict=True)
    ]


def _ray(scene, graph, spec, matrix, xy):
    """First evaluated surface inside the camera clip interval along a pinhole ray."""
    from mathutils import Vector

    u, v = _delta(spec["principal_px"], xy)
    rate = matrix.to_3x3() @ Vector((u / spec["focal_px"], -v / spec["focal_px"], -1))
    near, far = spec["clip_mm"]
    start = matrix.translation + rate * (near / 1000)
    hit, point, _, _, obj, _ = scene.ray_cast(
        graph, start, rate.normalized(), distance=rate.length * (far - near) / 1000
    )
    if not hit:
        return None, None
    depth = (point - matrix.translation).dot(-matrix.col[2].xyz) * 1000
    return obj.name, depth


def _area(box, gate, names, ray, spec):
    """Midpoint quadrature over the in-frame part of a projected body box."""
    x, y, right, bottom = box
    left, top = max(0, x), max(0, y)
    dx = (min(right, gate[0]) - left) / GRID
    dy = (min(bottom, gate[1]) - top) / GRID
    visible = []
    if dx > 0 and dy > 0:
        for i in range(GRID):
            for j in range(GRID):
                obj, depth = ray((left + (i + 0.5) * dx, top + (j + 0.5) * dy))
                if obj in names:
                    visible.append(_blur(spec, depth))
    return {
        "box_px": box,
        "box_margin_px": min(x, y, gate[0] - right, gate[1] - bottom),
        "visible_px2": len(visible) * dx * dy if visible else 0,
        "surface_defocus_px": median(visible) if visible else None,
    }


def _sample(scene, graph, gate, anchors, t, gaps):
    if scene.camera is None or scene.camera.name not in graph.objects:
        gaps.append([t, "camera", "no active evaluated camera"])
        return None, {}
    spec, matrix, projection = _camera(scene, graph, gate)
    view = matrix.inverted()

    def ray(xy):
        return _ray(scene, graph, spec, matrix, xy)

    points = {}
    for name, names in PARTS.items():
        try:
            objects = [graph.objects[key] for key in names]
            if any(
                o.type != "MESH" or o.hide_render or not o.visible_camera or not o.data.polygons
                for o in objects
            ):
                raise ValueError("Missing camera-visible geometry")
            pos = _anchor(objects[0], name, anchors)
            local = (view @ pos) * 1000
            xy, margin, outside = project(
                local, gate, spec["focal_px"], spec["principal_px"], spec["clip_mm"]
            )
            hit = None if outside else ray(xy)[0]
            if xy is None or (not outside and hit is None):
                gaps.append([t, name, "no forward projection" if xy is None else "no ray hit"])
            points[name] = {
                "world_mm": list(pos * 1000),
                "xy_px": xy,
                "margin_px": margin,
                "depth_mm": -local.z,
                "defocus_px": _blur(spec, -local.z),
                "outside": outside,
                "hit": hit,
            }
            if xy is not None and name in ("head", "thorax"):
                points[name].update(_area(_box(objects, projection, gate), gate, names, ray, spec))
        except (KeyError, ValueError, IndexError) as error:
            gaps.append([t, name, str(error)])
    return spec, points


def _track(samples, name, previous):
    points = [s.get(name, {}) for s in samples]
    centre = points[len(points) // 2]
    xy = [p.get("xy_px") for p in points]
    path, span = motion(xy)
    margins = [p.get("margin_px") for p in points]
    blurs = [p.get("defocus_px") for p in points]
    track = {key: v for key, v in centre.items() if key not in ("hit", "outside")}
    track.update(
        step_px=_delta(previous.get("xy_px"), centre.get("xy_px")),
        step_mm=_delta(previous.get("world_mm"), centre.get("world_mm")),
        smear_path_px=path,
        smear_span_px=span,
        central_half_path_px=motion(xy[1:-1] if len(xy) == 5 else xy)[0],
        shutter_world_path_mm=motion([p.get("world_mm") for p in points])[0],
        min_margin_px=None if None in margins else min(margins),
        max_defocus_px=None if None in blurs else max(blurs),
        first_hits=[name if p.get("hit") in PARTS[name] else p.get("hit") for p in points],
        outside=[[i, p["outside"]] for i, p in enumerate(points) if p.get("outside")],
    )
    if name in ("thorax", "head"):
        track["crop_samples"] = [i for i, p in enumerate(points) if p.get("box_margin_px", 0) < 0]
        for key in ("visible_px2", "box_margin_px"):
            values = [p.get(key) for p in points]
            track["min_" + key] = None if None in values else min(values)
        box = centre.get("box_px")
        height = box[3] - box[1] if box else 0
        track["smear_over_height"] = path / height if path is not None and height > 0 else None
    return track


def _relative(samples, previous):
    result = {}
    for key, unit in (("xy_px", "px"), ("world_mm", "mm")):
        offsets = [
            _delta(s.get("leaf", {}).get(key), s.get("thorax", {}).get(key)) for s in samples
        ]
        result[key] = offsets[len(offsets) // 2]
        result["step_" + unit] = _delta(previous.get(key), result[key])
        result["shutter_delta_" + unit] = _delta(offsets[0], offsets[-1])
        result["shutter_path_" + unit] = motion(offsets)[0]
    return result


def _continuity(cameras):
    """Keep peak rates across every pair, including between successive shutters."""
    switches, rates = [], {}
    for (t0, a), (t1, b) in pairwise(sorted(cameras.items())):
        if not a or not b:
            continue
        if a["name"] != b["name"]:
            switches.append([t1, a["name"], b["name"]])
        for key, delta in camera_step(a, b).items():
            speed = abs(delta) / (t1 - t0)
            if key not in rates or speed > rates[key][0]:
                rates[key] = [speed, t0, t1]
    return {
        "names": sorted({c["name"] for c in cameras.values() if c}),
        "unexpected_times": [t for t, c in cameras.items() if c and c["name"] != CAMERA],
        "switches": switches,
        "peak_abs_per_frame": rates,
    }


def _summary(rows):
    launch, outside = {}, {}
    for name in PARTS:
        outside[name] = [r["frame"] for r in rows if r["tracks"][name]["outside"]]
        launch[name] = {}
        for field, fn in (
            ("smear_path_px", max),
            ("max_defocus_px", max),
            ("min_margin_px", min),
            ("visible_px2", min),
            ("min_visible_px2", min),
            ("surface_defocus_px", max),
            ("smear_over_height", max),
            ("central_half_path_px", max),
        ):
            pairs = [
                [track[field], row["frame"]]
                for row in rows
                if row["frame"] in LAUNCH and (track := row["tracks"][name]).get(field) is not None
            ]
            if pairs:
                launch[name][field] = fn(pairs, key=lambda pair: pair[0])
    cropped = {
        name: [r["frame"] for r in rows if r["tracks"][name].get("crop_samples")]
        for name in ("head", "thorax")
    }
    return {"outside_frames": outside, "body_crop_frames": cropped, "launch": launch}


def inspect_scene():
    import bpy

    scene = bpy.context.scene
    render = scene.render
    if (
        render.use_border
        or render.pixel_aspect_x != render.pixel_aspect_y
        or render.frame_map_old != render.frame_map_new
        or getattr(scene.cycles, "rolling_shutter_type", "NONE") != "NONE"
    ):
        raise ValueError("Expected full gate, square pixels, unremapped frames and global shutter")
    gate = [
        n * render.resolution_percentage // 100 for n in (render.resolution_x, render.resolution_y)
    ]
    rows, gaps, anchors, cameras = [], [], {}, {}
    for frame in FRAMES:
        scene.frame_set(frame)
        position = getattr(render, "motion_blur_position", None)
        if position is None:
            position = scene.cycles.motion_blur_position
        offsets = shutter_offsets(render.use_motion_blur, render.motion_blur_shutter, position)
        samples = []
        for offset in offsets:
            t = frame + offset
            scene.frame_set(math.floor(t), subframe=t - math.floor(t))
            cam, points = _sample(
                scene,
                bpy.context.evaluated_depsgraph_get(),
                gate,
                anchors,
                t,
                gaps,
            )
            cameras[t] = cam
            samples.append(points)
        previous = rows[-1] if rows else {}
        tracks = {
            name: _track(samples, name, previous.get("tracks", {}).get(name, {})) for name in PARTS
        }
        axis = _delta(tracks["thorax"].get("xy_px"), tracks["head"].get("xy_px"))
        rows.append(
            {
                "frame": frame,
                "shutter_frames": offsets[-1] - offsets[0],
                "offsets": offsets,
                "camera": cameras[frame],
                "camera_step": camera_step(previous["camera"], cameras[frame])
                if previous.get("camera") and cameras[frame]
                else None,
                "tracks": tracks,
                "head_thorax_px": math.hypot(*axis) if axis else None,
                "thorax_minus_leaf": _relative(samples, previous.get("thorax_minus_leaf", {})),
            }
        )

    summary = _summary(rows)
    summary.update(
        gate_px=gate,
        samples=sum(len(r["offsets"]) for r in rows),
        launch_frames=[LAUNCH.start, LAUNCH.stop - 1],
        fps=render.fps / render.fps_base,
        camera=_continuity(cameras),
        gaps=gaps,
        anchors=anchors,
        parts=PARTS,
        guide=[
            "Top-left origin, right and down positive. Depth along the camera axis.",
            "One world unit = 1000 mm. Screen units are camera-plate pixels.",
            "Body mesh origins, outermost forewing basis triangle centres, fixed blade vertex.",
            "Steps are centre minus previous centre. Relative vectors subtract the leaf.",
            "Offsets in frames. Outside lists [offset index, edges] for landmark points.",
            "Body crops include any clipped box at any sample. Margins exclude depth clips.",
            "First hits name the part or blocker. Null means outside or missing.",
            f"Visible px² uses {GRID}x{GRID} opaque rays per clipped body box. No shading.",
            "Surface defocus is the centre median on own hits, null when no rays see the part.",
            "Smear path sums unweighted shutter segments, span is the largest chord.",
            "Both include offscreen motion. Smear over height uses full centre box height.",
            "Central half path uses just the inner samples, with the same animation.",
            "Defocus estimates a blur diameter in pixels at fixed FOV from axial distance.",
            "Assumes a circular pupil of diameter lens/f-stop. No filtering or diffraction.",
            "Launch extrema [value, frame] over available launch frames.",
            "Minimum area and margin, maximum smear and defocus. Min/max fields span shutter.",
            "Camera rates [magnitude per frame, start, end]. Gaps [time, part, reason].",
        ],
    )
    return {"summary": summary, "frames": rows}


def _digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _rounded(data):
    if isinstance(data, dict):
        return {k: _rounded(v) for k, v in data.items()}
    if isinstance(data, (tuple, list)):
        return [_rounded(v) for v in data]
    return round(data, 6) if isinstance(data, float) else data


def main(args):
    source, expected, target = args
    scene, out = Path(source), Path(target)
    if (
        not scene.is_absolute()
        or scene.suffix != ".blend"
        or scene.is_symlink()
        or not scene.is_file()
    ):
        raise ValueError("Expected an absolute regular .blend file")
    if not out.is_absolute() or out.suffix != ".json" or os.path.lexists(out):
        raise ValueError("Expected a fresh absolute .json path")
    start = monotonic()
    if _digest(scene) != expected:
        raise ValueError("Scene SHA256 mismatch")

    import bpy

    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("Run in background with auto-execution disabled")
    witness = _digest(Path(__file__))
    opened = bpy.ops.wm.open_mainfile(filepath=str(scene), load_ui=False, use_scripts=False)
    if (
        opened != {"FINISHED"}
        or not Path(bpy.data.filepath).samefile(scene)
        or bpy.data.libraries
        or bpy.data.texts
    ):
        raise ValueError("Expected a standalone owner without scripts")
    report = inspect_scene()
    if _digest(scene) != expected or _digest(Path(__file__)) != witness:
        raise ValueError("Owner or witness changed during inspection")
    report.update(
        scene_sha256=expected,
        witness_sha256=witness,
        blender=bpy.app.version_string,
        seconds=monotonic() - start,
    )
    payload = json.dumps(_rounded(report), allow_nan=False, separators=(",", ":"))
    with open(out, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
        file.write(payload + "\n")
    print("OPTICS", len(report["frames"]), "frames,", len(report["summary"]["gaps"]), "gaps")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
