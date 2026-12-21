"""Read-only Forge audit in reopened Blender 4.5. Pass -- PLAN.json FRESH-REPORT.json.

The sibling .measured.json describes the full-size tooth section between chamfers.
XY meshing and continuous separation are checked separately by the caller.
"""

import hashlib
import itertools
import json
import math
import os
import struct
import sys
from array import array
from pathlib import Path

if __package__:
    from . import gear_reopen as gear
    from .lathe_schema import unique
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gear_reopen as gear
    from lathe_schema import unique

require = gear.require
TOL = gear.XYZ_TOL
CHAMFER = 0.0034
# ID, tooth count, x, initial phase in units of pi, direction of rotation.
TRAINS = {
    "same": [
        ("driver", 24, -1.36, 0, 1),
        ("idler", 26, -0.36, 25 / 26, -1),
        ("output", 42, 1.00, 16 / 42, 1),
    ],
    "opposite": [("driver", 24, -0.84, 0, 1), ("output", 42, 0.48, 41 / 42, -1)],
}


def read_plan(payload):
    data = json.loads(payload, object_pairs_hook=unique)
    plan = gear.read_plan(payload)
    goal = plan["goal"]
    require(
        data == plan
        and plan["turns"] == 1
        and goal["ratio"] == [7, 4]
        and all(type(i) is int for i in (*goal["ratio"], goal["min_driver"], goal["max_driver"]))
        and (goal["min_driver"], goal["max_driver"]) == (20, 26)
        and (goal["max_width"], goal["max_height"]) == (3.76, 1.85),
        "unsupported Forge request",
    )
    train = TRAINS[goal["direction"]]
    require(len(plan["wheels"]) == len(train), "wheel count")
    for w, (name, n, x, phase, sign) in zip(plan["wheels"], train, strict=True):
        require(
            w.keys() == {"id", "teeth", "center", "phase", "omega", "profile"}
            and w["id"] == name
            and w["teeth"] == n
            and len(w["profile"]) == (44 if n == 42 else 46) * n
            and math.dist(w["center"], (x, 0)) < 1e-12
            and abs(w["phase"] - math.pi * phase) < 1e-12
            and abs(w["omega"] - sign * math.tau * 24 / n) < 1e-12,
            name + " unsupported train",
        )
    return plan


def snapshot(mesh):
    """Freeze evaluated local geometry, including polygon boundaries and winding."""

    def read(items, attr, code, width=1):
        buf = array(code, [0]) * (len(items) * width)
        items.foreach_get(attr, buf)
        return buf.tobytes()

    return (
        read(mesh.vertices, "co", "f", 3),
        read(mesh.polygons, "loop_total", "i"),
        read(mesh.loops, "vertex_index", "i"),
    )


def unpack(sample):
    xyz, counts, loops = sample
    points = list(struct.iter_unpack("fff", xyz))
    require(points and all(math.isfinite(v) for p in points for v in p), "invalid vertices")
    indices = memoryview(loops).cast("i")
    faces = set()
    start = 0
    for count in memoryview(counts).cast("i"):
        faces.add(tuple(indices[start : start + count]))
        start += count
    return points, faces


def strip(faces, upper, lower, label):
    for i in range(len(upper)):
        require((upper[i - 1], lower[i - 1], lower[i], upper[i]) in faces, label + " side faces")


def bore_radius(points, faces, name):
    """Distance to the flats of the measured polygonal bore, including the seam."""
    rows = [
        [i for i, (_, _, h) in enumerate(points) if abs(h - z) <= TOL] for z in (-0.0074, 0.185)
    ]
    lower, upper = rows
    require(len(lower) == len(upper) >= 3, name + " bore rows")
    strip(faces, lower, upper, name + " bore")
    radius = math.inf
    for i, j in enumerate(lower):
        x, y, _ = points[j]
        u, v, _ = points[lower[i - 1]]
        require(
            (x, y) == points[upper[i]][:2] and abs(math.hypot(x, y) - 0.0654) <= TOL,
            name + " bore wall",
        )
        radius = min(radius, (u * y - v * x) / math.hypot(x - u, y - v))
    return radius


def tooth_section(spec, sample, stats):
    """Validate the four outer rows and recover the actual CCW lower working ring."""
    points, faces = unpack(sample)
    name = spec["id"]
    profile = spec["profile"]
    n = len(profile)
    # The interior web may vary. Only the four terminal rows form the cut teeth.
    start = len(points) - 4 * n
    root = min(math.hypot(*p) for p in profile)
    require(start > 0 and all(math.hypot(x, y) < root for x, y, _ in points[:start]), name + " rim")
    rows = [range(i, i + n) for i in range(start, len(points), n)]
    for a, b in itertools.pairwise(rows):
        strip(faces, a, b, name)
    top, high, low, bottom = ([points[i] for i in row] for row in rows)
    error = 0.0
    for ring, z in ((high, 0.15 - CHAMFER), (low, CHAMFER)):
        for actual, expected in zip(ring, profile, strict=True):
            error = max(error, math.dist(actual, (*expected, z)))
    require(error <= TOL, name + " involute vertices")
    # Both endpoints of each cap edge lie one chamfer width inside its
    # corresponding full-size edge, measured along the inward unit normal.
    for i, (x, y) in enumerate(profile):
        u, v = profile[i - 1]
        dx, dy = x - u, y - v
        length = math.hypot(dx, dy)
        require(length > 0, name + " empty edge")
        for cap, z in ((top, 0.15), (bottom, 0)):
            for j in (i - 1, i):
                a, b, h = cap[j]
                offset = (dx * (b - y) - dy * (a - x)) / length
                require(abs(h - z) <= TOL and abs(offset - CHAMFER) <= TOL, name + " chamfer")
    pitch = spec["teeth"] * 0.02
    outer = [math.hypot(x, y) > pitch for x, y, _ in low]
    teeth = sum(out and not outer[i - 1] for i, out in enumerate(outer))
    require(teeth == spec["teeth"], name + " tooth count")
    stats.update(
        teeth=teeth,
        profile_vertices=n,
        max_vertex_error=error,
        bore_radius=bore_radius(points, faces, name),
    )
    return low, points


def shaft_section(name, sample, *, bore=None):
    """Check the journal through the wheel and the axial limits of the shaft."""
    points, faces = unpack(sample)
    height = 0.258 if name == "idler" else 0.36
    zs = [p[2] for p in points]
    radius = max(math.hypot(x, y) for x, y, _ in points)
    require(abs(min(zs) + 0.16) <= TOL and abs(max(zs) - height) <= TOL, name + " shaft height")
    if bore is not None:
        # Blender can expand the OD slightly at the keyseat and turn quads into
        # n-gons. Bound the entire evaluated shaft by the narrowest bore flat.
        require(0.065 - TOL <= radius < bore - TOL, name + " shaft clearance")
        spans = [q for q in faces if min(zs[j] for j in q) < -0.15 and max(zs[j] for j in q) > 0.23]
        require(len(spans) >= 96, name + " evaluated journal")
        return {
            "radius": radius,
            "radial_clearance": bore - radius,
            "z_min": min(zs),
            "z_max": max(zs),
        }
    else:
        require(abs(radius - 0.065) <= TOL, name + " shaft envelope")
        rows = []
        for z in (0.253 if name == "idler" else 0.237, -0.155):
            row = [
                i
                for i, (x, y, h) in enumerate(points)
                if abs(h - z) <= TOL and abs(math.hypot(x, y) - 0.065) <= TOL
            ]
            require(len(row) == 96, name + " shaft ring")
            for i, j in enumerate(row):
                angle = math.tau * i / 96
                target = (0.065 * math.cos(angle), 0.065 * math.sin(angle), z)
                require(math.dist(points[j], target) <= TOL, name + " shaft vertex")
            rows.append(row)
        strip(faces, *rows, name + " shaft")


def screen_bounds(points, clip, camera):
    """Unclamped normalized image coordinates, origin at bottom left."""
    a, b, c, d = clip[0]
    e, f, g, h = clip[1]
    i, j, k, l = clip[3]
    near, far = camera.clip_start, camera.clip_end
    left = bottom = math.inf
    right = top = -math.inf
    for x, y, z in points:
        depth = i * x + j * y + k * z + l
        require(near <= depth <= far, "wheel depth")
        u = 0.5 + 0.5 * (a * x + b * y + c * z + d) / depth
        v = 0.5 + 0.5 * (e * x + f * y + g * z + h) / depth
        left = min(left, u)
        right = max(right, u)
        bottom = min(bottom, v)
        top = max(top, v)
    bounds = [left, bottom, right, top]
    require(all(map(math.isfinite, bounds)), "wheel projection")
    return bounds


def rig(scene, camera, lights, graph, collections):
    require(scene.camera == camera, "camera switch")
    cam = gear.visible(camera, graph, collections)
    data = cam.data
    require(
        data.type == "PERSP"
        and data.lens == 59
        and data.sensor_width == 36
        and 0 < data.clip_start < data.clip_end,
        "Track perspective",
    )
    lamps = {}
    for obj in lights:
        lamp = gear.visible(obj, graph, collections)
        d = lamp.data
        require(
            d.type == "AREA"
            and d.shape == "RECTANGLE"
            and all(0 < v < math.inf for v in (d.size, d.size_y, d.energy)),
            "rectangular area light",
        )
        lamps[obj.name] = lamp
    r = scene.render
    projection = cam.calc_matrix_camera(
        graph,
        x=r.resolution_x,
        y=r.resolution_y,
        scale_x=r.pixel_aspect_x,
        scale_y=r.pixel_aspect_y,
    )
    return cam, lamps["Key"], projection @ cam.matrix_world.normalized().inverted()


def find_shaft(scene, wheel, name):
    shaft = scene.objects.get(name + " | Shaft")
    require(
        shaft
        and shaft.parent == wheel
        and shaft.type == "MESH"
        and not shaft.data.shape_keys
        and not shaft.data.animation_data
        and [m.type for m in shaft.modifiers] == ["BEVEL", "WEIGHTED_NORMAL"]
        and all(m.show_render and m.show_viewport for m in shaft.modifiers)
        and abs(shaft.modifiers[0].width - 0.001) <= TOL,
        name + " shaft",
    )
    return shaft


def audit(bpy, plan, report):
    report["blender"] = list(bpy.app.version)
    flags = sys.argv[: sys.argv.index("--")]
    require(
        bpy.app.version[:2] == (4, 5)
        and bpy.app.background
        and "--factory-startup" in flags
        and "--disable-autoexec" in flags
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute
        and not bpy.app.autoexec_fail,
        "expected Blender 4.5 background with autoexec disabled",
    )
    scene = bpy.context.scene
    layer = bpy.context.view_layer
    require(scene.get("leo_source_hash") == report["plan_sha256"], "source hash")
    require(layer.use and not scene.render.use_border, "view layer or render border")
    require((scene.frame_start, scene.frame_end, scene.frame_step) == (1, gear.LAST, 1), "timeline")
    camera = scene.camera
    lights = [obj for obj in scene.objects if obj.type == "LIGHT"]
    require(
        camera
        and camera.name == "Track"
        and camera.type == "CAMERA"
        and camera.name in scene.objects,
        "active Track",
    )
    require(len(lights) == 4 and any(o.name == "Key" for o in lights), "light inventory")
    report.update(
        camera="Track",
        lens_mm=59,
        rectangular_area_lights=len(lights),
        screen_coordinates="normalized left,bottom,right,top from lower left; unclipped",
    )
    wheels = plan["wheels"]
    objects = gear.tagged_wheels(scene, wheels)
    shafts = {name: find_shaft(scene, obj, name) for name, obj in objects.items()}
    stats = report["wheels"] = {
        name: {"max_angle_error": 0.0, "screen_bounds": []} for name in objects
    }
    positions = {"camera": [], "key": []}
    energies = []
    samples, points, measured = {}, {}, {}
    for frame in range(1, gear.LAST + 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        require(scene.frame_current_final == frame, "frame time")
        collections = set(gear.render_collections(layer.layer_collection))
        cam, key, projection = rig(scene, camera, lights, graph, collections)
        for label, obj in (("camera", cam), ("key", key)):
            position = tuple(obj.matrix_world.translation)
            require(all(map(math.isfinite, position)), label + " location")
            positions[label].append(position)
        energies.append(key.data.energy)

        for w in wheels:
            name = w["id"]
            row = stats[name]
            wheel = gear.visible(objects[name], graph, collections)
            shaft = gear.visible(shafts[name], graph, collections)
            require(
                wheel.get("leo_wheel") == name
                and wheel.get("teeth") == w["teeth"]
                and wheel.rotation_mode == "XYZ",
                name + " wheel",
            )
            angle = wheel.rotation_euler.z
            world = wheel.matrix_world
            error = gear.check_pose(w, frame, angle, world)
            gear.check_pose(w, frame, angle, shaft.matrix_world)
            row["max_angle_error"] = max(row["max_angle_error"], error)

            sample = snapshot(wheel.data), snapshot(shaft.data)
            if frame == 1:
                require(sample[0] == snapshot(objects[name].data), name + " modified wheel")
                low, points[name] = tooth_section(w, sample[0], row)
                shaft_section(name, snapshot(shafts[name].data))
                row["shaft"] = shaft_section(name, sample[1], bore=row["bore_radius"])
                samples[name] = sample
                measured[name] = gear.measured_wheel(w, low, world, angle, angle)
            else:
                require(samples[name] == sample, name + " changing geometry")
            measured[name]["omega"] = angle - measured[name]["phase"]
            bounds = screen_bounds(points[name], projection @ world, cam.data)
            row["screen_bounds"].append({"frame": frame, "bounds": bounds})
        report["frames_checked"] = frame

    gear.check_motion(positions, energies, report)
    return dict(plan, wheels=list(measured.values()))


def run(bpy, source, output):
    sibling = output.with_suffix(".measured.json")
    if output.suffix != ".json" or any(os.path.lexists(p) for p in (output, sibling)):
        raise FileExistsError("expected fresh JSON report and measured destinations")
    report = {"passed": False, "failures": [], "frames_checked": 0}
    try:
        blend = Path(bpy.data.filepath)
        require(bpy.data.is_saved and blend.is_file() and blend.suffix == ".blend", "saved blend")
        report["blend_sha256"] = gear.digest(blend)
        payload = source.read_bytes()
        report["plan_sha256"] = hashlib.sha256(payload).hexdigest()
        measured = gear.encode(audit(bpy, read_plan(payload), report))
        require(gear.digest(blend) == report["blend_sha256"], "blend changed")
        require(gear.digest(source) == report["plan_sha256"], "plan changed")
    except gear.Mismatch as exc:
        report["failures"].append(str(exc))
    except Exception as exc:  # noqa: BLE001 - keep Blender paths out of the report
        report["failures"].append("audit " + type(exc).__name__)
    else:
        with sibling.open("xb") as stream:
            stream.write(measured)
        report["measured_sha256"] = hashlib.sha256(measured).hexdigest()
        report["passed"] = True
    with output.open("xb") as stream:
        stream.write(gear.encode(report))
    return report


if __name__ == "__main__":
    import bpy

    src, dest = sys.argv[sys.argv.index("--") + 1 :]
    result = run(bpy, Path(src), Path(dest))
    if not result["passed"]:
        raise gear.Mismatch(result["failures"][0])
