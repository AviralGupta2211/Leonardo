"""Read-only Blender press inspection. Only the measurement adapter needs Blender."""

import hashlib
import json
import math
import sys
from pathlib import Path

N = 96
TOP, STROKE, CLEARANCE = 3.2, 1.6, 2.4
EPS = 0.001  # centimetres
FIELDS = (
    "bottom",
    "surface",
    "min_gap",
    "land_max_gap",
    "overlap",
    "support_error",
    "bounds_error",
    "flat_error",
    "shoulder",
    "coverage",
    "land_contact_fraction",
)


def valid_depths(d):
    return (
        isinstance(d, list)
        and len(d) == N
        and all(type(v) in (int, float) and 0 <= v <= 1 for v in d)
    )


def validate(depths, rows):
    """Validate measurements in acquisition order. No Blender or generator imports."""
    failures = []
    if not valid_depths(depths):
        failures.append("expected 96 finite normalized depths")
    if not isinstance(rows, list) or len(rows) != N:
        failures.append("expected 96 measured frames")
    elif any(
        not isinstance(r, dict)
        or type(r.get("frame")) is not int
        or r["frame"] != i
        or any(type(r.get(k)) not in (float, int) or not math.isfinite(r[k]) for k in FIELDS)
        for i, r in enumerate(rows, 1)
    ):
        failures.append("invalid or unordered measurements")
    if failures:
        return {"passed": False, "failures": failures}

    separated, intruding, contact, moving = set(), set(), [], []
    errors, gaps, measured = [], [], []
    for f, r in enumerate(rows, 1):

        def require(ok, label, f=f):
            if not ok:
                failures.append(f"frame {f} {label}")

        z = r["surface"]
        gap = r["bottom"] - z
        dent = TOP - z
        errors.append(abs(dent - STROKE * depths[f - 1]))
        measured.append(dent / STROKE)
        gaps.append(gap)
        require(errors[-1] <= EPS, "depth mismatch")
        require(0 <= r["bounds_error"] <= EPS, "dimensions or alignment")
        require(0 <= r["support_error"] <= EPS, "surrounding support")
        require(0 <= r["flat_error"] <= EPS, "platen underside")
        require(r["coverage"] == 1, "missing footprint")
        require(0 <= r["land_contact_fraction"] <= 1, "invalid contact fraction")
        require(0 <= r["overlap"] <= EPS and r["min_gap"] >= -EPS and gap >= -EPS, "intrusion")
        require(r.get("visible") is True, "camera visibility")
        require(r.get("editable") is True, "editability or material")
        require(r.get("settings") is True, "image or timing settings")
        require(-0.09 <= r["shoulder"] - z <= max(0.01, dent + 0.09), "invalid shoulder")
        if abs(gap) <= EPS:
            contact.append(f)
        if 12 <= f <= 36:
            loose = max(gap, r["land_max_gap"]) > EPS
            buried = min(gap, r["min_gap"]) < -EPS or r["overlap"] > EPS
            require(not loose and r["land_contact_fraction"] == 1, "contact gap or incomplete land")
            if 13 <= f <= 28:
                moving.append(f)
                if loose:
                    separated.add(f)
                if buried:
                    intruding.add(f)
        else:
            require(min(gap, r["min_gap"]) > EPS, "expected clearance")
        if f <= 12:
            require(abs(dent) <= EPS, "early depression")
            if f > 1:
                require(r["bottom"] < rows[f - 2]["bottom"], "approach stalled")
        elif f <= 28:
            t = (f - 12) / 16
            require(abs(dent - STROKE * t * t * (3 - 2 * t)) <= EPS, "descent profile")
            require(
                measured[-1] > measured[-2] and r["bottom"] < rows[f - 2]["bottom"],
                "descent stalled",
            )
        if 28 <= f <= 36:
            require(abs(dent - STROKE) <= EPS, "full compression")
        if f > 36:
            require(0 < measured[-1] < measured[-2], "residual recovery")
            if f <= 52:
                require(gap > gaps[-2] and r["bottom"] > rows[f - 2]["bottom"], "lift stalled")
        if f == 1 or f >= 52:
            require(abs(gap - CLEARANCE) <= EPS, "clearance")
        if dent > 0.1:
            require(r["shoulder"] > z + 0.04 * dent, "no localized dent")

    union = sorted(separated | intruding)
    active = [f for f in moving if rows[f - 1]["bottom"] < rows[f - 2]["bottom"]]
    return {
        "passed": not failures,
        "failures": failures,
        "tolerance_cm": EPS,
        "frames": rows,
        "center_gap_cm": gaps,
        "measured_depths": measured,
        "max_depth_error_cm": max(errors),
        "max_overlap_cm": max(r["overlap"] for r in rows),
        "contact_frames": contact,
        "moving_contact_frames": moving,
        "observed_descent_frames": active,
        "max_contact_gap_cm": max(0.0, max(gaps[11:36])),
        "max_contact_intrusion_cm": max(0.0, -min(gaps[11:36])),
        "max_support_error_cm": max(r["support_error"] for r in rows),
        "max_bounds_error_cm": max(r["bounds_error"] for r in rows),
        "gap_frames": sorted(separated),
        "intrusion_frames": sorted(intruding),
        "union_frames": union,
        "union_fraction": len(union) / len(moving),
    }


def settings(scene):
    r = scene.render
    return (
        r.engine == "CYCLES"
        and (r.resolution_x, r.resolution_y) == (640, 360)
        and r.resolution_percentage == 100
        and not r.use_border
        and r.pixel_aspect_x == r.pixel_aspect_y
        and r.fps / r.fps_base == 24
        and (scene.frame_start, scene.frame_end, scene.frame_step) == (1, N, 1)
        and r.frame_map_old == r.frame_map_new
        and r.image_settings.file_format == "PNG"
        and r.image_settings.color_mode == "RGB"
        and scene.unit_settings.system == "METRIC"
        and abs(scene.unit_settings.scale_length - 0.01) < 1e-7
    )


def editable(press, foam, camera):
    keys = foam.data.shape_keys
    if not keys or len(keys.key_blocks) < 3 or not camera or camera.type != "CAMERA":
        return False
    if any(
        not item.is_editable
        for item in (press, foam, press.data, foam.data, camera, camera.data, keys)
    ):
        return False
    if any(
        not obj.animation_data
        or not obj.animation_data.action
        or not obj.animation_data.action.is_editable
        for obj in (press, keys)
    ):
        return False
    if sum(not k.mute and not k.lock_shape for k in keys.key_blocks[1:]) < 2:
        return False
    for obj in (press, foam):
        if any(m.show_viewport != m.show_render for m in obj.modifiers):
            return False
        if not obj.material_slots:
            return False
        for slot in obj.material_slots:
            mat = slot.material
            if not mat or not mat.is_editable or not mat.use_nodes:
                return False
            if not any(
                n.type == "OUTPUT_MATERIAL" and n.is_active_output and n.inputs["Surface"].is_linked
                for n in mat.node_tree.nodes
            ):
                return False
    return press.material_slots[0].material != foam.material_slots[0].material


class Surface:
    """The evaluated mesh, its world bounds and vertical first-hit queries."""

    def __init__(self, obj, graph):
        import numpy as np

        self.obj = obj.evaluated_get(graph)
        self.matrix = self.obj.matrix_world.copy()
        self.inverse = self.matrix.inverted()
        mesh = self.obj.data
        xyz = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", xyz)
        matrix = np.asarray(self.matrix)
        self.points = xyz.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        if not np.isfinite(self.points).all() or not len(mesh.polygons):
            raise ValueError("invalid mesh")
        self.lo = self.points.min(axis=0)
        self.hi = self.points.max(axis=0)

    def hit(self, x, y, up=False):
        from mathutils import Vector

        origin = self.inverse @ Vector((x, y, -20 if up else 20))
        direction = self.inverse.to_3x3() @ Vector((0, 0, 1 if up else -1))
        hit, point, normal, _ = self.obj.ray_cast(origin, direction)
        if not hit or normal.dot(direction) >= 0:
            raise ValueError("missing or reversed surface")
        return (self.matrix @ point).z


def circle(radius, count=32):
    for i in range(count):
        a = math.tau * (i + 0.31) / count
        yield radius * math.cos(a), radius * math.sin(a)


def visibility(scene, graph, camera, press, foam, bottom, pad):
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    if not camera or any(
        o.hide_render or not o.visible_camera or not o.visible_get() for o in (press, foam)
    ):
        return False, False, False
    cam = camera.evaluated_get(graph)
    eye = cam.matrix_world.translation
    front = Vector((eye.x, eye.y, 0)).normalized()

    def sees(target, obj):
        x, y, depth = world_to_camera_view(scene, cam, target)
        if not (0 < x < 1 and 0 < y < 1 and cam.data.clip_start < depth < cam.data.clip_end):
            return False
        ok, point, _, _, first, _ = scene.ray_cast(graph, eye, target - eye)
        return ok and first == obj and (point - target).length < 0.005

    def side_at(height):
        point = front * 1.8
        point.z = bottom + height
        return sees(point, press)

    def shoulder_at(angle):
        side = Vector((-front.y, front.x, 0))
        point = (math.cos(angle) * front + math.sin(angle) * side) * 2.65
        point.z = pad.hit(point.x, point.y)
        return sees(point, foam)

    # Offset from the shared central vertex to avoid triangle-edge ambiguity.
    center = Vector((0.037, 0.023, pad.hit(0.037, 0.023)))
    return (
        any(side_at(h) for h in (1.5, 2.05, 0.85, 2.8)),
        any(shoulder_at(a) for a in (1.57, -1.57, 2.0, -2.0, 0.0)),
        sees(center, foam),
    )


def measure(scene, graph, press, foam, frame):
    import numpy as np

    tool, pad = Surface(press, graph), Surface(foam, graph)
    bottom, z = tool.hit(0, 0, True), pad.hit(0, 0)
    bounds = max(
        abs(float(a) - b)
        for a, b in zip(
            [*tool.lo, *tool.hi, *pad.lo, *pad.hi[:2]],
            [-1.8, -1.8, bottom, 1.8, 1.8, bottom + 5.6, -8, -5.5, 0, 8, 5.5],
        )
    )
    # The deformed rim can rise above the undeformed support plane.
    if frame <= 12:
        bounds = max(bounds, abs(float(pad.hi[2]) - TOP))
    support = max(abs(pad.hit(x, y) - TOP) for x, y in circle(5.0))
    for sx in (-1, 1):
        for sy in (-1, 1):
            support = max(support, abs(pad.hit(7 * sx, 4 * sy) - TOP))
    support = max(support, abs(pad.hit(0, 0, True)))
    shoulder = min(pad.hit(x, y) for x, y in circle(2.5))
    gaps, land, flat, overlaps = [], [], [], []
    occupied = 0
    samples = [(0, 0)] + [
        point for r in (0.5, 1, 1.45, 1.67, 1.70, 1.74, 1.78, 1.797) for point in circle(r)
    ]
    for x, y in samples:
        low, high = tool.hit(x, y, True), pad.hit(x, y)
        gaps.append(low - high)
        roof, base = tool.hit(x, y), pad.hit(x, y, True)
        occupied += int(roof > low and high > base)
        overlaps.append(min(high, roof) - max(low, base))
        if math.hypot(x, y) < 1.69:
            land.append(low - high)
            flat.append(abs(low - bottom))

    # Include all foam vertices on the flat land, even between radial probes.
    x, y, h = pad.points.T
    inner = h[(x * x + y * y < 1.68**2) & (h > EPS)]
    peak = float(inner.max())
    # On the contact land, detect a localized void between the radial samples.
    if 12 <= frame <= 36:
        land.append(bottom - float(inner.min()))
    outside = h[(x * x + y * y >= 4.81**2) & (np.abs(x) < 7.4) & (np.abs(y) < 5.0) & (h > EPS)]
    if outside.size:
        support = max(support, float(np.abs(outside - TOP).max()))
    side, rim, center = visibility(scene, graph, scene.camera, press, foam, bottom, pad)
    return {
        "frame": frame,
        "bottom": bottom,
        "surface": z,
        "bounds_error": bounds,
        "support_error": support,
        "shoulder": shoulder,
        "flat_error": max(flat),
        "min_gap": min(min(gaps), bottom - peak),
        "land_max_gap": max(land),
        "overlap": max(0.0, max(overlaps)),
        "coverage": occupied / len(samples),
        "press_size_cm": (tool.hi - tool.lo).tolist(),
        "foam_size_cm": (pad.hi - pad.lo).tolist(),
        "center_overlap_cm": max(0.0, overlaps[0]),
        "land_contact_fraction": sum(abs(g) <= EPS for g in land) / len(land),
        "visible": side and rim and (frame < 52 or center),
        "side_visible": side,
        "rim_visible": rim,
        "center_visible": center,
        "editable": editable(press, foam, scene.camera),
        "settings": settings(scene),
    }


def audit(depths):
    import bpy

    scene = bpy.context.scene
    press, foam = scene.objects["Press"], scene.objects["Foam"]
    rows = []
    failures = []
    for frame in range(1, N + 1):
        try:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            rows.append(measure(scene, graph, press, foam, frame))
        except (
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            ArithmeticError,
            OSError,
            AttributeError,
            ReferenceError,
        ) as exc:
            failures.append(f"frame {frame} measurement failed ({type(exc).__name__})")
    if failures:
        return {"passed": False, "failures": failures, "frames": rows}
    report = validate(depths, rows)
    r = scene.render
    report["image"] = {
        "engine": r.engine,
        "width": r.resolution_x,
        "height": r.resolution_y,
        "percent": r.resolution_percentage,
        "fps": r.fps / r.fps_base,
        "first": scene.frame_start,
        "last": scene.frame_end,
        "step": scene.frame_step,
    }
    return report


def main():
    import bpy

    args = sys.argv[sys.argv.index("--") + 1 :]
    if len(args) != 1 or not Path(args[0]).is_absolute():
        raise ValueError("expected an absolute check file")
    job = json.loads(Path(args[0]).read_text(encoding="utf8"))
    out = Path(job["output"])
    if not out.is_absolute() or out.suffix.lower() != ".json":
        raise ValueError("expected an absolute JSON report path")
    digest = None
    try:
        with Path(bpy.data.filepath).open("rb") as src:
            digest = hashlib.file_digest(src, "sha256").hexdigest()
        if not valid_depths(job.get("depths")):
            report = {"passed": False, "failures": ["invalid depths"]}
        else:
            report = audit(job["depths"])
    except (
        RuntimeError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        ArithmeticError,
        OSError,
        AttributeError,
        ReferenceError,
    ) as exc:
        report = {"passed": False, "failures": [f"inspection failed ({type(exc).__name__})"]}
    report["blend_sha256"] = digest
    with out.open("x", encoding="utf8") as dest:
        json.dump(report, dest, allow_nan=False, indent=2)
        dest.write("\n")


if __name__ == "__main__":
    main()
