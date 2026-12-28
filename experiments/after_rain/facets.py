r"""Read-only AFTER RAIN wing strain in Blender 4.5.18.
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -t 2 \
    -P experiments/after_rain/facets.py -- /absolute/Scene.blend SHA256 /fresh/report.json

Local mm, strain = deformed / base - 1. Principal extrema include directions between edges.
Normals over 90 degrees apart flag adjacent folds or reversals from base. Collapse means
at most 1e-6 of base area. Inset opaque rays omit shading and blur. Area sums can overlap.
"""

import hashlib
import json
import sys
from functools import partial
from pathlib import Path
from time import monotonic

import numpy as np

REST = (1, 72, 144, 168)
FLIGHT = tuple(i / 4 for i in range(169 * 4, 208 * 4 + 1))
WINGS = ("Fore · R", "Fore · L", "Hind · R", "Hind · L")
GATE = (1920, 1080)
_dot = partial(np.einsum, "ij,ij->i")


def _length(p, edges):
    return np.linalg.norm(p[edges[:, 1]] - p[edges[:, 0]], axis=1)


def _metric(p, triangles):
    a, b, c = p[triangles].transpose(1, 0, 2)
    u, v = b - a, c - a
    n = np.cross(u, v)
    return _dot(u, u), _dot(v, v), _dot(u, v), n, np.sqrt(_dot(n, n))


class Sheet:
    def __init__(self, base, triangles):
        # Check Blender's paired loop order before deriving the unused quad diagonal.
        a, b = triangles[::2], triangles[1::2]
        if not len(a) or not np.array_equal(a[:, [0, 2]], b[:, :2]):
            raise ValueError("Expected consecutive quad triangles sharing their split")
        self.base, self.triangles = base, triangles
        self.omitted = np.stack((a[:, 1], b[:, 2]), axis=1)
        pairs = np.stack((triangles, triangles[:, [1, 2, 0]]), axis=2).reshape(-1, 2)
        pairs.sort(axis=1)
        order = np.lexsort(pairs.T[::-1])
        shared = (pairs[order[1:]] == pairs[order[:-1]]).all(axis=1)
        self.neighbours = order[:-1][shared] // 3, order[1:][shared] // 3
        first = order[np.r_[True, ~shared]]
        self.edges, self.incident = pairs[first], first // 3
        self.length, self.metric = _length(base, self.edges), _metric(base, triangles)
        if not np.isfinite(base).all() or self.metric[-1].min() <= 0:
            raise ValueError("Invalid base triangle")

    def measure(self, pose):
        if pose.shape != self.base.shape or not np.isfinite(pose).all():
            raise ValueError("Invalid evaluated vertices")
        strain = _length(pose, self.edges) / self.length - 1
        a, b, c, n, area = self.metric
        x, y, z, normal, size = _metric(pose, self.triangles)
        ratio = size / area
        # Eigenvalues of inverse(base Gram) @ pose Gram. Product = area ratio squared.
        trace = (a * y + b * x - 2 * c * z) / area**2
        high = np.sqrt((trace + np.sqrt(np.maximum(0, trace**2 - 4 * ratio**2))) / 2)
        low = np.divide(ratio, high, out=np.zeros_like(high), where=high > 0)
        principal = np.where(high - 1 > 1 - low, high - 1, low - 1)
        k, t = abs(strain).argmax(), abs(principal).argmax()
        i, j = self.neighbours
        stats = {
            "edge": self.edges[k].tolist(),
            "edge_triangle": int(self.incident[k]),
            "strain": strain[k],
            "rest_mm": self.length[k],
            "edge_rms": np.sqrt(np.mean(strain**2)),
            "n_edges": len(strain),
            "edge_abs_p95_p99": np.percentile(abs(strain), [95, 99]).tolist(),
            "area_rms": np.sqrt(np.mean((ratio - 1) ** 2)),
            "n_triangles": len(ratio),
            "area_abs_p99": np.percentile(abs(ratio - 1), 99),
            "area_min": ratio.min(),
            "area_max": ratio.max(),
            "principal": principal[t],
            "principal_triangle": int(t),
            "collapsed": int((ratio <= 1e-6).sum()),
            "reversed": int((_dot(n, normal) < 0).sum()),
            "folds": int((_dot(normal[i], normal[j]) < 0).sum()),
        }
        return stats, strain, principal

    def control(self, pose):
        return np.column_stack((self.base[:, 0], pose[:, 1:]))

    def missing(self, pose):
        rest = _length(self.base, self.omitted)
        strain = _length(pose, self.omitted) / rest - 1
        k = abs(strain).argmax()
        return {
            "edge": self.omitted[k].tolist(),
            "strain": strain[k],
            "rest_mm": rest[k],
            "vertical": _length(self.control(pose), self.omitted[k : k + 1])[0] / rest[k] - 1,
            "split": self.triangles[2 * k, [0, 2]].tolist(),
            "polygon": int(k),
        }


def summarize(rows):
    """Equal counts for each pose. Percentiles in the peak record describe that pose."""
    worst = max(rows, key=lambda r: abs(r["principal"]))
    fields = ("frame", "principal", "principal_triangle", "vertical_at_triangle")
    return {
        "peak": max(rows, key=lambda r: abs(r["strain"])),
        "principal_peak": {k: worst[k] for k in fields if k in worst},
        "area_min": min(r["area_min"] for r in rows),
        "area_max": max(r["area_max"] for r in rows),
        "rest_peaks": [r["strain"] for r in rows if r["frame"] in REST],
        **{k: sum(r[k] for r in rows) for k in ("collapsed", "reversed", "folds")},
        **{k: np.sqrt(np.mean([r[k] ** 2 for r in rows])) for k in ("edge_rms", "area_rms")},
    }


def project(points, matrix):
    clip = points / 1000 @ matrix[:, :3].T + matrix[:, 3]
    w = clip[:, 3]
    if not np.isfinite(clip).all() or (w <= 0).any() or (abs(clip[:, 2]) > w).any():
        raise ValueError("Wing outside camera depth")
    return clip[:, :2] / w[:, None] * (960, -540) + (960, 540)


def candidates(sheet, pose, strain, principal, matrix):
    """Require entire edge or triangle in gate. Probe just inside one incident triangle."""
    xy = project(pose, matrix)
    inside = ((xy >= 0) & (xy < GATE)).all(axis=1)
    edges, tris = sheet.edges, sheet.triangles
    valid = inside[edges].all(axis=1)
    if not valid.any():
        return
    px = _length(xy, edges)
    # Scale the local length error along the evaluated direction at the same depth.
    delta = np.divide(px * abs(strain), 1 + strain, out=np.zeros_like(px), where=strain > -1)
    for label, score in (("strain", abs(strain)), ("delta_px", delta)):
        k = np.where(valid, score, -1).argmax()
        t = int(sheet.incident[k])
        mid = pose[edges[k]].mean(axis=0)
        probe = mid * 0.85 + pose[tris[t]].mean(axis=0) * 0.15
        yield (
            label,
            probe,
            {
                "loop_triangle": t,
                "edge": edges[k].tolist(),
                "strain": strain[k],
                "rest_mm": sheet.length[k],
                "edge_px": px[k],
                "delta_px": delta[k],
                "xy_px": project(mid[None], matrix)[0].tolist(),
            },
        )
    if (valid := inside[tris].all(axis=1)).any():
        t = int(np.where(valid, abs(principal), -1).argmax())
        centre = pose[tris[t]].mean(axis=0)
        indices = np.r_[t, np.flatnonzero(valid & (abs(principal) > 0.10))]
        a, b, c = xy[tris[indices]].transpose(1, 0, 2)
        u, v = b - a, c - a
        area = abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) / 2
        yield (
            "principal",
            centre,
            {
                "loop_triangle": t,
                "principal": principal[t],
                "area_px2": area[0],
                "over_10pct_count": len(indices) - 1,
                "over_10pct_sum_px2": area[1:].sum(),
                "xy_px": project(centre[None], matrix)[0].tolist(),
            },
        )


def _read(data, prop="co"):
    array = np.empty((len(data), 3), np.float32 if prop == "co" else np.int32)
    data.foreach_get(prop, array.ravel())
    return array.astype(float) * 1000 if prop == "co" else array


def _probe(scene, graph, eye, obj, point, triangle):
    from mathutils import Vector

    target = obj.matrix_world @ Vector(point / 1000)
    hit, loc, _, face, other, _ = scene.ray_cast(graph, eye, (target - eye).normalized())
    distance = 1000 * (loc - target).length if hit else None
    near = hit and other.name == obj.name and face == triangle // 2 and distance < 0.005
    return {"near_hit": near, "first_hit": other.name if hit else None, "miss_mm": distance}


def inspect_scene():
    import bpy

    scene = bpy.context.scene
    r = scene.render
    if (
        scene.unit_settings.scale_length != 1
        or r.fps / r.fps_base != 24
        or r.use_border
        or r.frame_map_old != r.frame_map_new
        or r.pixel_aspect_x != r.pixel_aspect_y
        or r.resolution_x * 9 != r.resolution_y * 16
    ):
        raise ValueError("Expected metres, 24 fps and full 16 by 9 gate")
    sheets, rows, screen, case = {}, {}, {"centres": {}, "quarters": {}}, {}
    for f in REST + FLIGHT:
        scene.frame_set(int(f), subframe=f % 1)
        graph = bpy.context.evaluated_depsgraph_get()
        cam = graph.objects[scene.camera.name]
        if cam.data.type != "PERSP" or (f >= 169 and cam.name != "04   /   Departure"):
            raise ValueError(f"Unexpected camera at {f}")
        view = cam.calc_matrix_camera(graph, x=1920, y=1080) @ cam.matrix_world.inverted()
        for name in WINGS:
            obj = graph.objects[name]
            tri = _read(obj.data.loop_triangles, "vertices")
            if name not in sheets:
                raw = scene.objects[name]
                base, keys = _read(raw.data.vertices), _read(raw.data.shape_keys.reference_key.data)
                polygons = np.empty(len(tri), np.int32)
                obj.data.loop_triangles.foreach_get("polygon_index", polygons)
                paired = np.array_equal(polygons, np.arange(len(tri)) // 2)
                if raw.modifiers or not paired or not np.array_equal(base, keys):
                    raise ValueError("Expected unmodified quad basis")
                sheets[name] = Sheet(base, tri)
                rows[name] = {"evaluated": [], "vertical": []}
            sheet = sheets[name]
            if obj.hide_render or not (obj.visible_camera and np.array_equal(tri, sheet.triangles)):
                raise ValueError(f"Visibility or triangulation changed at {name} {f}")
            pose = _read(obj.data.vertices)
            actual, strain, principal = sheet.measure(pose)
            naive, naive_edges, naive_principal = sheet.measure(sheet.control(pose))
            actual["vertical_at_edge"] = naive_edges[abs(strain).argmax()]
            actual["vertical_at_triangle"] = naive_principal[actual["principal_triangle"]]
            pair = {"evaluated": actual, "vertical": naive}
            for key, stat in pair.items():
                rows[name][key].append(dict(frame=f, **stat))
            if f < 169:
                continue
            tables = [screen["quarters" if f % 1 else "centres"]]
            if f == 195.25:
                case[name] = {**pair, "omitted": sheet.missing(pose), "screen": {}}
                tables.append(case[name]["screen"])
            matrix = np.asarray(view @ obj.matrix_world)
            for key, point, item in candidates(sheet, pose, strain, principal, matrix):
                leaders = [d for d in tables if key not in d or abs(item[key]) > abs(d[key][key])]
                if leaders:
                    t = item["loop_triangle"]
                    ray = _probe(scene, graph, cam.matrix_world.translation, obj, point, t)
                    pick = dict(frame=f, wing=name, triangle=tri[t].tolist(), **item, **ray)
                    for table in leaders:
                        table[key] = pick
    return {
        "rest": REST,
        "flight": [169, 208, 0.25],
        "gate_px": GATE,
        "scope": "Unique sides, area ratios and signed peak strains. Vertical resets x only.",
        "screen_note": "Top-left. Fully in gate. Inset ray within 0.005 mm on same polygon.",
        "screen": screen,
        "case_195_25": case,
        "wings": {
            name: {mode: summarize(data) for mode, data in table.items()}
            for name, table in rows.items()
        },
    }


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main(args):
    source, digest, target = args
    path, out = Path(source), Path(target)
    if path.suffix != ".blend" or not path.is_file() or path.resolve() != path:
        raise ValueError("Expected absolute scene path")
    if out.suffix != ".json" or not out.is_absolute() or out.is_symlink() or out.exists():
        raise ValueError("Expected fresh absolute JSON output")
    if _digest(path) != digest:
        raise ValueError("Scene digest mismatch")

    import bpy

    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("Use background Blender with --disable-autoexec")
    started, script = monotonic(), _digest(Path(__file__))
    status = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    opened = "FINISHED" in status and Path(bpy.data.filepath).samefile(path)
    if not opened or bpy.data.libraries or bpy.data.texts:
        raise ValueError("Expected self-contained scene without scripts")
    report = inspect_scene()
    if _digest(path) != digest:
        raise ValueError("Scene changed during inspection")
    report.update(
        scene_sha256=digest,
        witness_sha256=script,
        blender=bpy.app.version_string,
        seconds=monotonic() - started,
    )
    payload = json.dumps(report, allow_nan=False, separators=(",", ":"))
    with out.open("x", encoding="utf-8") as stream:
        stream.write(payload + "\n")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
