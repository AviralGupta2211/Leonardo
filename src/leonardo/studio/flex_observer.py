"""Audit a trusted, reopened shot with --python flex_observer.py -- output.json.

Only the Blender adapter below needs Blender. Distances are world metres. Positive
depth is below the rim. Contact and flight are inferred from geometry at 24 Hz.
"""

import json
import math
import sys
from array import array
from collections import Counter
from itertools import groupby, pairwise
from pathlib import Path

FPS, FRAMES = 24, 96
RADIUS, HALF_WIDTH, RAIL, GROUND = 0.12, 0.65, 0.045, -0.43
# Separate millimetre-scale mesh tolerances from resolvable centimetre-scale motion.
PIN_TOL = 0.001
RADIUS_TOL = 0.002
PENETRATION_TOL = 0.002
CONTACT_TOL = 0.004
GRAVITY = 9.81
GRAVITY_TOL = 1.0  # m/s², about 1.7 mm in the second difference at 24 fps
REST_FRAMES = 6

LIMITATIONS = [
    "Integer-frame vertex samples cannot exclude face interiors or subframe intersections.",
    "Flight curvature and contact timing do not establish simulation, forces or impulses.",
    "Requires an origin-centered ball and an open fabric mesh with stable boundary indices.",
    "Frustum coverage cannot establish occlusion, materials, lighting or photorealism.",
    "Uses viewport evaluation and nominal outer rail corners at rim height.",
]


def _finite(values):
    if not all(math.isfinite(x) for x in values):
        raise ValueError("Non-finite observation")


def measure_geometry(center, sphere, cloth, boundary, reference=None):
    """Measure world vertices. Track the same clamped boundary across evaluations."""
    if not sphere or not cloth or not boundary:
        raise ValueError("Missing ball, fabric or open mesh boundary")
    _finite(center)
    x, y, z = center
    radii = [math.dist(center, v) for v in sphere]
    _finite(radii)
    radius = sum(radii) / len(radii)
    spans = [max(axis) - min(axis) for axis in zip(*sphere, strict=True)]

    # Use the actual mesh perimeter, not a selection of points that still look pinned.
    pins = {i: tuple(cloth[i]) for i in boundary}
    if reference is None:
        reference = pins
    if pins.keys() != reference.keys():
        raise ValueError("Fabric boundary topology changed")
    error = max(math.dist(v, reference[i]) for i, v in pins.items())
    for u, v, w in pins.values():
        error = max(error, abs(max(abs(u), abs(v)) - HALF_WIDTH), abs(w))
    # All four corners must be represented, even if the whole perimeter is stationary.
    for u in (-HALF_WIDTH, HALF_WIDTH):
        for v in (-HALF_WIDTH, HALF_WIDTH):
            error = max(error, min(math.dist(p, (u, v, 0)) for p in pins.values()))

    center_index = min(range(len(cloth)), key=lambda i: math.hypot(*cloth[i][:2]))
    cx, cy, cz = cloth[center_index]
    if math.hypot(cx, cy) > PIN_TOL:
        raise ValueError("Missing fabric center vertex at world XY origin")
    penetration = 0.0
    samples = 0
    lowest = cz
    for u, v, w in cloth:
        _finite((u, v, w))
        lowest = min(lowest, w)
        error = max(error, abs(u) - HALF_WIDTH, abs(v) - HALF_WIDTH)
        d2 = (u - x) ** 2 + (v - y) ** 2
        if d2 <= radius**2:
            samples += 1
            penetration = max(penetration, radius - math.sqrt(d2 + (w - z) ** 2))
    if not samples:
        raise ValueError("No fabric samples under ball")
    return {
        "ball": tuple(center),
        "radius": radius,
        "radius_error": max(abs(r - RADIUS) for r in radii),
        "min_diameter": min(spans),
        "center_index": center_index,
        "center_z": cz,
        "depth": -cz,
        "gap": z - radius - cz,
        "penetration": penetration,
        "samples_under_ball": samples,
        "lowest_z": lowest,
        "boundary_vertices": len(pins),
        "clamp_error": error,
    }, reference


def _motion(rows, measurements, failures):
    """Split on measured separation, with no prescribed impact times or trajectory."""
    groups = [
        (free, list(group)) for free, group in groupby(rows, lambda r: r["gap"] > CONTACT_TOL)
    ]
    flights = measurements["flights"] = []
    contacts = measurements["contacts"] = []
    for free, group in groups:
        event = {"start": group[0]["frame"], "end": group[-1]["frame"]}
        heights = [r["ball"][2] for r in group]
        if free:
            peak = heights.index(max(heights))
            acc = [(c - 2 * b + a) * FPS**2 for a, b, c in zip(heights, heights[1:], heights[2:])]
            event.update(
                peak_frame=group[peak]["frame"],
                peak_z=heights[peak],
                max_gap=max(r["gap"] for r in group),
                gravity_samples=len(acc),
                max_gravity_error=max((abs(a + GRAVITY) for a in acc), default=None),
            )
            flights.append(event)
            if not acc or event["max_gravity_error"] > GRAVITY_TOL:
                failures.append(
                    f"Insufficient or non-gravitational flight from frame {event['start']}"
                )
            if len(flights) == 1:
                if peak or heights[0] - heights[-1] < RADIUS:
                    failures.append("No clear initial drop")
            elif peak in (0, len(group) - 1) or event["max_gap"] < 0.02:
                failures.append(f"No distinct rise and fall from frame {event['start']}")
        else:
            deepest = max(group, key=lambda r: r["depth"])
            event.update(
                dip_frame=deepest["frame"],
                max_depth=deepest["depth"],
                bottom_frame=group[heights.index(min(heights))]["frame"],
            )
            contacts.append(event)
            if abs(event["bottom_frame"] - event["dip_frame"]) > 1:
                failures.append("Ball low point and fabric dip out of sync")

    if [free for free, _ in groups] != [True, False, True, False, True, False]:
        failures.append("Expected a drop, two separate rebounds and supported rest")
        return
    release, first, second = flights
    if (
        release["peak_z"] <= first["peak_z"]
        or first["peak_z"] - second["peak_z"] <= CONTACT_TOL
        or second["peak_z"] <= RADIUS
    ):
        failures.append("Expected successively lower airborne peaks")
    # A passive drop cannot gain more speed than a fall through the full excursion.
    fall = release["peak_z"] - min(r["ball"][2] for r in rows)
    step_limit = math.sqrt(2 * (GRAVITY + GRAVITY_TOL) * fall) / FPS + CONTACT_TOL
    if measurements["max_ball_step"] > step_limit:
        failures.append("Implausible frame-to-frame ball motion")
    if any(abs(r["depth"]) > CONTACT_TOL for r in groups[0][1]):
        failures.append("Fabric moves before first impact")
    # The support can arrest a fall, but an airborne endpoint cannot be spliced
    # to a much lower contact sample in either direction of time.
    for free, group in groups:
        if not free or len(group) < 2:
            continue
        for a, b, step in ((group[0], group[1], -1), (group[-1], group[-2], 1)):
            adjacent = a["frame"] - 1 + step
            if 0 <= adjacent < len(rows):
                predicted = 2 * a["ball"][2] - b["ball"][2] - GRAVITY / FPS**2
                if rows[adjacent]["ball"][2] < predicted - CONTACT_TOL:
                    failures.append(f"Discontinuous flight at frame {a['frame']}")
    for i, impact in enumerate(contacts[:2]):
        start, end = impact["start"], impact["end"]
        depth = impact["max_depth"]
        airborne = rows[end : contacts[i + 1]["start"] - 1]
        if max(abs(r["depth"]) for r in airborne) > depth + CONTACT_TOL:
            failures.append(f"Unloaded fabric excursion exceeds dip at impact {i + 1}")
        if (
            depth < 0.01
            or depth - rows[start - 2]["depth"] < CONTACT_TOL
            or depth - rows[end]["depth"] < CONTACT_TOL
            or start == end
        ):
            failures.append(f"Missing fabric compression or spring back at impact {i + 1}")
    tail = rows[-REST_FRAMES:]
    depths = [r["depth"] for r in tail]
    if (
        any(abs(r["gap"]) > CONTACT_TOL for r in tail)
        or not 0.004 <= min(depths) <= max(depths) < min(RADIUS / 2, contacts[0]["max_depth"])
        or max(depths) - min(depths) > PENETRATION_TOL
        or max(math.dist(r["ball"], tail[-1]["ball"]) for r in tail) > PENETRATION_TOL
    ):
        failures.append("Ball does not settle in a shallow supported hollow")


def _report(settings, rows):
    return {
        "status": "inconclusive",
        "failures": [],
        "settings": settings,
        "tolerances": {
            "clamp_m": PIN_TOL,
            "radius_m": RADIUS_TOL,
            "penetration_m": PENETRATION_TOL,
            "contact_m": CONTACT_TOL,
            "gravity_m_s2": GRAVITY_TOL,
            "rest_frames": REST_FRAMES,
        },
        "measurements": {},
        "frames": rows,
        "limitations": LIMITATIONS,
    }


def audit(rows, settings):
    """Judge complete observations. Missing evidence must never yield a pass."""
    try:
        return _audit(rows, settings)
    except (ArithmeticError, LookupError, TypeError, ValueError) as exc:
        report = _report(settings, [])
        report["failures"].append(f"Invalid observations: {exc}")
        return report


def _audit(rows, settings):
    report = _report(settings, rows)
    failures, m = report["failures"], report["measurements"]
    if (
        (settings["frame_start"], settings["frame_end"], settings["frame_step"]) != (1, FRAMES, 1)
        or settings["fps_base"] <= 0
        or not math.isclose(settings["fps"] / settings["fps_base"], FPS)
        or settings["frame_map_old"] != settings["frame_map_new"]
    ):
        failures.append("Expected frames 1–96 at 24 fps without retiming")
        report["status"] = "fail"
    if [r["frame"] for r in rows] != list(range(1, FRAMES + 1)):
        failures.append("Incomplete or unordered frame observations")
        return report

    view = rows[0]["camera"]
    for r in rows:
        for value in r.values():
            _finite(value if isinstance(value, (list, tuple)) else [value])
        if not r["camera"] or r["samples_under_ball"] < 1 or r["boundary_vertices"] < 4:
            raise ValueError(f"Missing camera or mesh evidence at frame {r['frame']}")
    m.update(
        min_radius=min(r["radius"] for r in rows),
        max_radius=max(r["radius"] for r in rows),
        max_depth=max(r["depth"] for r in rows),
        final_depth=rows[-1]["depth"],
        max_penetration=max(r["penetration"] for r in rows),
        max_clamp_error=max(r["clamp_error"] for r in rows),
        min_camera_margin=min(r["camera_margin"] for r in rows),
        max_camera_change=max(math.dist(view, r["camera"]) for r in rows),
        max_offset=max(math.hypot(*r["ball"][:2]) for r in rows),
        max_ball_step=max(math.dist(a["ball"], b["ball"]) for a, b in pairwise(rows)),
        max_fabric_step=max(abs(a["depth"] - b["depth"]) for a, b in pairwise(rows)),
    )
    if any(not math.isclose(r["time"], (r["frame"] - 1) / FPS) for r in rows):
        failures.append("Frame time mismatch")
    if any(
        abs(r["radius"] - RADIUS) > RADIUS_TOL
        or r["radius_error"] > RADIUS_TOL
        or r["min_diameter"] < 1.96 * RADIUS
        for r in rows
    ):
        failures.append("Evaluated ball is not a 0.12 m sphere")
    if m["max_offset"] > CONTACT_TOL:
        failures.append("Ball strays from the center")
    if m["max_penetration"] > PENETRATION_TOL or min(r["gap"] for r in rows) < -PENETRATION_TOL:
        failures.append("Sphere penetration or fabric pass-through")
    if m["max_clamp_error"] > PIN_TOL:
        failures.append("Fabric perimeter is not clamped to the square")
    if min(r["lowest_z"] for r in rows) <= GROUND:
        failures.append("Fabric reaches the ground")
    if m["min_camera_margin"] < 0:
        failures.append("Camera clips the ball, fabric or support")
    if m["max_camera_change"] > 1e-5:
        failures.append("Camera pose or projection changed")
    _motion(rows, m, failures)
    report["status"] = "fail" if failures else "pass"
    return report


def _world_mesh(obj):
    mesh = obj.data
    if (
        obj.type != "MESH"
        or not mesh.polygons
        or obj.hide_render
        or obj.is_holdout
        or not obj.visible_camera
    ):
        raise ValueError(f"Missing renderable evaluated mesh for {obj.name}")
    indices = array("i", [0]) * len(mesh.loops)
    mesh.loops.foreach_get("vertex_index", indices)
    if len(set(indices)) != len(mesh.vertices):
        raise ValueError(f"Loose vertices in {obj.name}")
    matrix = obj.matrix_world
    return [matrix @ vertex.co for vertex in mesh.vertices]


def _boundary(mesh):
    indices = array("i", [0]) * len(mesh.loops)
    mesh.loops.foreach_get("edge_index", indices)
    return {i for e, n in Counter(indices).items() if n == 1 for i in mesh.edges[e].vertices}


def _margin(clip_points):
    """Minimum image margin in normalized coordinates, negative for any clipping."""
    margin = 0.5
    for x, y, z, w in clip_points:
        _finite((x, y, z, w))
        if w <= 0 or abs(z) > w:
            return -1.0
        margin = min(margin, 0.5 * (1 - max(abs(x), abs(y)) / w))
    return margin


def _camera(scene, graph, points):
    """Project all samples and the four outer rim corners into the active frustum."""
    from mathutils import Vector

    camera = scene.camera.evaluated_get(graph)
    pose = camera.matrix_world.normalized()
    render = scene.render
    if camera.data.type not in {"PERSP", "ORTHO"} or render.use_border:
        raise ValueError("Unsupported projection or render border")
    if pose[1][3] >= 0 or pose[2][3] <= 0 or pose[1][2] >= 0:
        raise ValueError("Expected a front camera above the rim looking toward +Y")
    projection = camera.calc_matrix_camera(
        graph,
        x=render.resolution_x,
        y=render.resolution_y,
        scale_x=render.pixel_aspect_x,
        scale_y=render.pixel_aspect_y,
    )
    clip = projection @ pose.inverted()
    extent = HALF_WIDTH + RAIL
    for u in (-extent, extent):
        for v in (-extent, extent):
            points.append(Vector((u, v, 0)))
    margin = _margin(clip @ p.to_4d() for p in points)
    return [v for matrix in (pose, projection) for row in matrix for v in row], margin


def inspect_scene(bpy):
    scene = bpy.context.scene
    render = scene.render
    settings = {
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "frame_step": scene.frame_step,
        "fps": render.fps,
        "fps_base": render.fps_base,
        "frame_map_old": render.frame_map_old,
        "frame_map_new": render.frame_map_new,
        "resolution": [render.resolution_x, render.resolution_y],
        "resolution_percentage": render.resolution_percentage,
    }
    rows = []
    reference = None
    try:
        for frame in range(1, FRAMES + 1):
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            ball = scene.objects["Hero.Ball"].evaluated_get(graph)
            fabric = scene.objects["Hero.Fabric"].evaluated_get(graph)
            sphere, cloth = _world_mesh(ball), _world_mesh(fabric)
            row, reference = measure_geometry(
                ball.matrix_world.translation, sphere, cloth, _boundary(fabric.data), reference
            )
            camera, margin = _camera(scene, graph, sphere + cloth)
            row.update(
                frame=scene.frame_current,
                time=(scene.frame_current_final - 1) * render.fps_base / render.fps,
                camera=camera,
                camera_margin=margin,
            )
            rows.append(row)
        return audit(rows, settings)
    except (
        ArithmeticError,
        AttributeError,
        ImportError,
        LookupError,
        RuntimeError,
        TypeError,
        ValueError,
    ) as exc:
        report = _report(settings, rows)
        report["failures"].append(f"Frame {frame}: {type(exc).__name__}: {exc}")
        return report


def main():
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(args) != 1:
        raise ValueError("Expected -- output.json")
    with Path(args[0]).open("x", encoding="utf-8") as output:
        try:
            import bpy

            report = inspect_scene(bpy)
            payload = json.dumps(report, allow_nan=False)
        except (AttributeError, ImportError, RuntimeError, TypeError, ValueError) as exc:
            report = _report({}, [])
            report["failures"].append(f"{type(exc).__name__}: {exc}")
            payload = json.dumps(report, allow_nan=False)
        output.write(payload + "\n")


if __name__ == "__main__":
    main()
