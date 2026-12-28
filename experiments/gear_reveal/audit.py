"""Reopen a saved take and measure it. Geometry and motion come from the evaluated
meshes and transforms. The plan inside the project says only what they should be.

python -m experiments.gear_reveal.audit TAKE.blend REPORT.json
"""

import argparse
import hashlib
import itertools
import json
from math import atan2, cos, hypot, sin, tau
from pathlib import Path

from experiments.gear_reveal.keys import digest

SECTION = 0.0751
OFFSETS = (-0.25, 0.0, 0.25)


def section(mesh, z):
    """Cut a closed mesh at one height. Returns closed outlines in local XY."""
    points, links = {}, {}
    co = [tuple(v.co) for v in mesh.vertices]
    for poly in mesh.polygons:
        ring = list(poly.vertices)
        crossing = []
        for a, b in zip(ring, ring[1:] + ring[:1]):
            za, zb = co[a][2] - z, co[b][2] - z
            if (za > 0) != (zb > 0):
                key = (min(a, b), max(a, b))
                (ax, ay, _), (bx, by, _) = co[a], co[b]
                k = za / (za - zb)
                points[key] = (ax + k * (bx - ax), ay + k * (by - ay))
                crossing.append(key)
        if len(crossing) not in (0, 2):
            raise ValueError("Unclear cut")
        if crossing:
            for p, q in (crossing, crossing[::-1]):
                links.setdefault(p, []).append(q)
    if any(len(v) != 2 for v in links.values()):
        raise ValueError("Open surface at the cut")
    loops, left = [], set(links)
    while left:
        start = here = min(left)
        loop, before = [], None
        while True:
            loop.append(points[here])
            left.discard(here)
            a, b = links[here]
            before, here = here, (b if a == before else a)
            if here == start:
                break
        area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(loop, loop[1:] + loop[:1])) / 2
        loops.append(loop if area > 0 else loop[::-1])
    return loops


def _middle(loop):
    return sum(p[0] for p in loop) / len(loop), sum(p[1] for p in loop) / len(loop)


def measure_wheel(mesh):
    """Tooth outline, number of web openings and bore from one cut."""
    loops = section(mesh, SECTION)
    outer = max(loops, key=lambda q: max(hypot(*p) for p in q))
    rest = [q for q in loops if q is not outer]
    bores = [q for q in rest if hypot(*_middle(q)) < 1e-4]
    if len(bores) != 1:
        raise ValueError("Expected one bore")
    ports = [q for q in rest if q is not bores[0]]
    area = sum(
        abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(o, o[1:] + o[:1]))) / 2 for o in ports
    )
    return outer, ports, area, min(hypot(*p) for p in bores[0])


def stray(ports, planned):
    """Largest distance from a measured opening to the planned outlines, or None."""
    if len(ports) != len(planned):
        return None
    goal = [p for loop in planned for p in loop]
    return max(min(hypot(x - a, y - b) for a, b in goal) for loop in ports for x, y in loop)


def _set(scene, t):
    whole = int(t // 1)
    scene.frame_set(whole, subframe=t - whole)


def _shown(scene, deps, objects):
    """Visit frames until every part has been on screen. A hidden part has no mesh."""
    left = list(objects)
    for frame in (scene.frame_start, scene.frame_end):
        _set(scene, frame)
        yield from (o for o in left if not o.evaluated_get(deps).hide_render)
        left = [o for o in left if o.evaluated_get(deps).hide_render]
    if left:
        raise ValueError(left[0].name + " is never on screen")


def lens(scene, deps):
    """The open lens as Cycles models it: axes, focus distance, slope and radius."""
    eye = scene.camera.evaluated_get(deps)
    data = eye.data
    m = eye.matrix_world
    right, up, back = (m.col[i].to_3d().normalized() for i in range(3))
    start = m.translation.copy()
    target = data.dof.focus_object.evaluated_get(deps).matrix_world.translation
    focus = abs((target - start).dot(back))
    slope = data.sensor_width / 2 / data.lens
    return start, right, up, -back, focus, slope, data.lens / 1000 / (2 * data.dof.aperture_fstop)


def blur(scene, deps, point):
    """Diameter in pixels to which the lens spreads one point."""
    start, _, _, ahead, focus, slope, radius = lens(scene, deps)
    depth = (point - start).dot(ahead)
    return radius * abs(depth - focus) / depth / (slope * focus) * scene.render.resolution_x


def hidden(scene, deps, frame, arm, trees, wheel, wheel_trees, grid=(41, 23)):
    """Share of the picture where the arm blocks every tested ray to the changed wheel."""
    half = scene.render.motion_blur_shutter / 2
    aspect = scene.render.resolution_y / scene.render.resolution_x
    disc = [(0, 0)] + [(cos(tau * i / 8), sin(tau * i / 8)) for i in range(8)]
    clear = [[True] * grid[1] for _ in range(grid[0])]
    seen = 0
    for s in (-half, -half / 2, 0, half / 2, half):
        _set(scene, frame + s)
        start, right, up, ahead, focus, slope, radius = lens(scene, deps)
        inverse = [(trees[o.name], o.evaluated_get(deps).matrix_world.inverted()) for o in arm]
        body = wheel.evaluated_get(deps).matrix_world.inverted()
        for i in range(grid[0]):
            for j in range(grid[1]):
                u = 2 * i / (grid[0] - 1) - 1
                v = (2 * j / (grid[1] - 1) - 1) * aspect
                goal = start + focus * (ahead + slope * (u * right + v * up))
                for a, b in disc:
                    origin = start + radius * (a * right + b * up)
                    way = (goal - origin).normalized()
                    near = min(
                        (tree.ray_cast(m @ origin, m.to_3x3() @ way)[3] or 1e9)
                        for tree, m in inverse
                    )
                    if near < 1e9:
                        continue
                    clear[i][j] = False
                    hits = (t.ray_cast(body @ origin, body.to_3x3() @ way)[3] for t in wheel_trees)
                    seen += any(h is not None for h in hits)
    share = sum(map(sum, clear)) / (grid[0] * grid[1])
    return {"frame": frame, "picture_hidden": share, "rays_to_changed_wheel": seen}


def audit(path):
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    from experiments.gear_clearance import certify
    from experiments.gear_reveal.parts import openings
    from leonardo.gear_check import inspect

    bpy.ops.wm.open_mainfile(filepath=str(Path(path).resolve()), use_scripts=False)
    scene = bpy.context.scene
    deps = bpy.context.evaluated_depsgraph_get()
    plan = json.loads(scene["leo_plan"])
    shot = json.loads(scene["leo_shot"])
    first, last = scene.frame_start, scene.frame_end
    half = scene.render.motion_blur_shutter / 2
    times = [f + s for f in range(first, last + 1) for s in OFFSETS]
    failures = []

    bodies = {}
    for obj in scene.objects:
        if "leo_wheel" in obj:
            bodies.setdefault(obj["leo_wheel"], []).append(obj)
    measured, webs, cuts, found = [], {}, {}, {}
    for obj in _shown(scene, deps, [o for row in bodies.values() for o in row]):
        mesh = obj.evaluated_get(deps).to_mesh()
        cuts[obj.name], found[obj.name], area, bore = measure_wheel(mesh)
        webs[obj.name] = {"openings": len(found[obj.name]), "open_area": area, "bore": bore}
    for spec in plan["wheels"]:
        rows = [cuts[o.name] for o in bodies[spec["id"]]]
        gap = max(
            (
                max(hypot(p[0] - q[0], p[1] - q[1]) for p, q in zip(rows[0], r, strict=True))
                for r in rows[1:]
            ),
            default=0.0,
        )
        if gap > 1e-6:
            failures.append(spec["id"] + " tooth outlines differ between webs")
        measured.append({"id": spec["id"], "teeth": spec["teeth"], "profile": rows[0]})

    # Unwrap each wheel's rotation over every shutter sample and fit a constant rate.
    angles = {w["id"]: [] for w in measured}
    centers = {w["id"]: [] for w in measured}
    ball, pin = bpy.data.objects["Arm | Ruby ball"], bpy.data.objects["Contact stop"]
    ball_r = max(hypot(v.co.x, v.co.y) for v in ball.data.vertices)
    ball_z = [v.co.z for v in ball.data.vertices]
    level = bpy.data.objects["Arm | Swing"].location.z + (min(ball_z) + max(ball_z)) / 2
    pin_r = max(hypot(*p) for loop in section(pin.data, level) for p in loop)
    gaps, visible, track = [], {}, []
    solid = [o for o in scene.objects if o.type == "MESH" and o.name != "Studio tabletop"]
    trees = {o.name: BVHTree.FromObject(o, deps, epsilon=0.0) for o in _shown(scene, deps, solid)}
    nearest = (1e9, None, None)
    # The column never passes the lens, and the glass hides nothing.
    clear = ("Arm | Column", "Arm | Glass")
    arm = [o for o in solid if o.name.startswith("Arm |") and o.name not in clear]
    for t in times:
        _set(scene, t)
        shown = []
        for w in measured:
            # Measure the web that is on screen, so a jump at the change breaks the fit below.
            now = [o for o in bodies[w["id"]] if not o.evaluated_get(deps).hide_render]
            if len(now) != 1:
                raise ValueError(f"{len(now)} {w['id']} wheels on screen at {t}")
            shown.append(now[0].name)
            m = now[0].evaluated_get(deps).matrix_world
            a = atan2(m[1][0], m[0][0])
            row = angles[w["id"]]
            if row:
                a += tau * round((row[-1] - a) / tau)
            row.append(a)
            centers[w["id"]].append((m[0][3], m[1][3], m[2][3]))
        b = ball.evaluated_get(deps).matrix_world.translation
        p = pin.evaluated_get(deps).matrix_world.translation
        gaps.append(hypot(b.x - p.x, b.y - p.y) - ball_r - pin_r)
        eye = scene.camera.evaluated_get(deps).matrix_world.translation.copy()
        track.append(tuple(eye))
        if visible.setdefault(round(t), shown) != shown:
            failures.append(f"two webs share the exposure of frame {round(t)}")
        if t == int(t):
            for o in solid:
                if o.evaluated_get(deps).hide_render:
                    continue
                local = o.evaluated_get(deps).matrix_world.inverted() @ eye
                hit = trees[o.name].find_nearest(local)
                if hit[3] is not None and hit[3] < nearest[0]:
                    nearest = (hit[3], o.name, int(t))

    span = last - first + 2 * half
    residual = 0.0
    for w in measured:
        row = angles[w["id"]]
        rate = (row[-1] - row[0]) / (times[-1] - times[0])
        residual = max(
            residual, *(abs(row[0] + rate * (t - times[0]) - a) for t, a in zip(times, row))
        )
        xyz = centers[w["id"]]
        if max(abs(c[i] - xyz[0][i]) for c in xyz for i in range(3)) > 1e-7:
            failures.append(w["id"] + " axis moves")
        w.update(
            center=list(xyz[0][:2]),
            phase=row[0] + rate * (first - half - times[0]),
            omega=rate * span,
        )
    if residual > 2e-5:
        failures.append("rotation is not steady")
    turns = measured[0]["omega"] / tau
    record = {"goal": plan["goal"], "module": plan["module"], "turns": turns, "wheels": measured}
    geometry, clearance = inspect(record), certify(record)
    if not geometry["passed"]:
        failures.append("gear check: " + ", ".join(geometry["failures"]))
    if not clearance["passed"]:
        failures.append("teeth are not proven apart")

    left = next((i for i, g in enumerate(gaps) if g > 1e-3), None)
    touch = next((times[i] for i in range(left or 0, len(gaps)) if gaps[i] < 1e-5), None)
    soft = None
    if left is None or touch is None:
        failures.append("the ball never leaves or never returns")
    else:
        _set(scene, touch)
        at = ball.evaluated_get(deps).matrix_world.translation
        soft = blur(scene, deps, Vector((at.x, at.y, level)))
    if min(gaps) < -2e-6:
        failures.append("the ball enters the stop")
    low = min(ball_z) + bpy.data.objects["Arm | Swing"].location.z
    if low < 0.16:
        failures.append("the ball can touch the wheels")

    steps = [track[i] for i in range(1, len(track), 3)]
    speed = [[b - a for a, b in zip(p, q)] for p, q in itertools.pairwise(steps)]
    jolt = max(hypot(*(b - a for a, b in zip(p, q))) for p, q in itertools.pairwise(speed))
    if nearest[0] < 0.03:
        failures.append("the lens touches " + nearest[1])

    swaps = [f for f in range(first + 1, last + 1) if visible[f] != visible[f - 1]]
    swap = shot["swap_frame"]
    changed = bodies["output"]

    def covered(f):
        return hidden(scene, deps, f, arm, trees, changed[0], [trees[o.name] for o in changed])

    cover = {f: covered(f) for f in (swap - 1, swap)}
    # Follow the cover both ways until the picture shows something else again.
    for step, f in ((-1, swap - 2), (1, swap + 1)):
        while first <= f <= last and cover[f - step]["picture_hidden"] == 1:
            cover[f] = covered(f)
            f += step
    cover = [cover[f] for f in sorted(cover)]
    # The last old frame and the first new frame must both show no trace of the wheel.
    if any(
        c["rays_to_changed_wheel"] or c["picture_hidden"] < 1
        for c in cover
        if c["frame"] in (swap - 1, swap)
    ):
        failures.append("the swap is not covered")
    after = shot.get("web_after", {})
    if swaps != ([swap] if after else []):
        failures.append("the web does not change on the planned frame")
    for i, spec in enumerate(plan["wheels"]):
        for frame, designs in ((first, shot["web"]), (last, shot["web"] | after)):
            name = visible[frame][i]
            off = stray(found[name], openings(spec, designs[spec["id"]]))
            webs[name]["off_plan"] = off
            if off is None or off > 1e-5:
                failures.append(f"frame {frame} does not show the planned web of {spec['id']}")
    return {
        "passed": not failures,
        "failures": failures,
        "blender": bpy.app.version_string,
        "blend_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        "plan": digest(shot),
        "shutter_samples": len(times),
        "gear_check": geometry,
        "clearance": clearance,
        "steady_rotation_error_rad": residual,
        "webs": webs,
        "visible_wheels": {"first": visible[first], "last": visible[last]},
        "web_change_frames": swaps,
        "cover": cover,
        "contact": {
            "frame": touch,
            "second": None if touch is None else (touch - first) / scene.render.fps,
            "smallest_gap": min(gaps),
            "ball_radius": ball_r,
            "stop_radius": pin_r,
            "ball_above_wheel_faces": low - 0.15,
            "ball_blur_pixels": soft,
        },
        "camera": {
            "closest": nearest[0],
            "to": nearest[1],
            "frame": nearest[2],
            "largest_change_of_speed_per_frame": jolt,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("take", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    result = audit(args.take)
    args.report.write_text(json.dumps(result, indent=1) + "\n")
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "passed",
                    "failures",
                    "contact",
                    "cover",
                    "camera",
                    "webs",
                    "web_change_frames",
                )
            },
            indent=1,
        )
    )
    raise SystemExit(0 if result["passed"] else 1)
