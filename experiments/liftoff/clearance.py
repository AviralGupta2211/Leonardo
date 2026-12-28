"""Sample posed departure meshes, independently of the animation code.

Blender --background --factory-startup --disable-autoexec --python-exit-code 1
-P experiments/liftoff/clearance.py -- /abs/Scene.blend SHA256 /abs/New.json

Distances use thorax-local mm. Count surface contacts including tangencies.
Only the thorax can meet the basal patch, fixed at f171 and checked again
in each pose. Test wings against the entire cast and every leg against water.
Ground checks load-bearing legs against the blade separately.
For each object pair, retain counts and a closest triangle pair for hits and
warnings outside that patch. The outer root radius bounds the whole contacting
wing triangle. Perch and water box gaps are lower bounds and can be zero for
disjoint meshes. A pass concerns evaluated triangles at the
listed times only. It cannot exclude events between samples, containment
without a surface crossing, shader displacement or perceptual defects.
"""

import hashlib
import json
import sys
from functools import cached_property
from itertools import combinations, product
from pathlib import Path
from time import monotonic

import numpy as np

SUBSTEPS = 8
FRAMES = tuple(i / SUBSTEPS for i in range(171 * SUBSTEPS, 197 * SUBSTEPS + 1))
ROOT = "Thorax   /   departure"
THORAX = "Thorax • Velvet and tegulae"
WINGS = {
    f"{kind} · {side}": (sign * x, y, z)
    for kind, x, y, z in (("Fore", 3.15, 1.9, 1.65), ("Hind", 3, -1.8, 1.35))
    for side, sign in (("L", -1), ("R", 1))
}
TARGETS = {
    "perch": ("Perch | Lanceolate blade", "Perch | Channelled petiole"),
    "water": (
        *(f"Perch | Rain lens {i:02}" for i in range(1, 7)),
        "Perch | Scattered dew",
        "Runoff   /   last water",
    ),
    "legs": (
        *(
            f"{leg} • {part}"
            for leg in ("Mid.L", "Mid.R", "Hind.L", "Hind.R")
            for part in ("Coxa", "Femur", "Tibia", "Tarsus")
        ),
        "Fore • Brush.L",
        "Fore • Brush.R",
    ),
    "thorax": (THORAX,),
    "body": (
        *(f"Abdomen • A{i}" for i in range(1, 9)),
        "Head • Frons",
        "Ommatidia.L",
        "Ommatidia.R",
        "Palps • Coiled proboscis",
        "Antenna.L",
        "Antenna.R",
    ),
}
PAIRS = {"wings": tuple(combinations(WINGS, 2))}
PAIRS.update({key: tuple(product(WINGS, names)) for key, names in TARGETS.items()})
PAIRS["leg_water"] = tuple(product(TARGETS["legs"], TARGETS["water"]))
NAMES = (*WINGS, *(name for group in TARGETS.values() for name in group))

SOCKET = 3.0  # mm around the four tegulae, as in the original sheet test
TOUCH = 1e-5  # mm, treat numerical contact as a hit
NEAR = 0.1  # mm, original blade warning distance


def _dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def _normal(t):
    normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    length = np.linalg.norm(normal, axis=1)
    if (length <= 1e-14).any():
        raise ValueError("Degenerate triangle")
    return normal / length[:, None]


def _face_gap(a, b, normal, height):
    """Projected corners of A inside B, plus edges of A piercing B's interior."""
    inward = np.cross(normal[:, None], np.roll(b, -1, axis=1) - b)
    # Signed half-space tests against all three edges of B. These are
    # affine along each edge of A, including at the crossing with B's plane.
    side = _dot(a[:, :, None] - b[:, None], inward[:, None])
    corner = np.where((side >= 0).all(axis=2), abs(height), np.inf)
    end = np.roll(height, -1, axis=1)
    crossing = height * end < 0
    t = np.divide(height, height - end, out=np.zeros_like(height), where=crossing)
    at_plane = side + t[:, :, None] * (np.roll(side, -1, axis=1) - side)
    pierced = (crossing & (at_plane >= 0).all(axis=2)).any(axis=1)
    return np.where(pierced, 0, corner.min(axis=1))


def _edges(a, b):
    """Distance between each of nine segment pairs, including parallel edges."""
    p, q = a[:, :, None], b[:, None]
    u, v = np.roll(p, -1, axis=1) - p, np.roll(q, -1, axis=2) - q
    w = q - p

    def endpoint(vector, direction):
        t = np.clip(_dot(vector, direction) / _dot(direction, direction), 0, 1)
        delta = vector - t[..., None] * direction
        return _dot(delta, delta)

    # Every endpoint is a start vertex on one edge of its triangle.
    squared = np.minimum(endpoint(w, u), endpoint(-w, v))
    axis = np.cross(u, v)
    norm2 = _dot(axis, axis)
    s = _dot(np.cross(w, v), axis)
    t = _dot(np.cross(w, u), axis)
    inside = (norm2 > 0) & (s >= 0) & (s <= norm2) & (t >= 0) & (t <= norm2)
    skew = np.divide(_dot(w, axis) ** 2, norm2, out=squared.copy(), where=inside)
    return np.sqrt(np.minimum(squared, skew).min(axis=(1, 2)))


def _gaps(a, b, limit):
    """Triangle distances. May return +inf when a plane proves separation > limit."""
    na, nb = _normal(a), _normal(b)
    ha = _dot(a - b[:, :1], nb[:, None])
    hb = _dot(b - a[:, :1], na[:, None])
    keep = (ha.min(axis=1) <= limit) & (ha.max(axis=1) >= -limit)
    keep &= (hb.min(axis=1) <= limit) & (hb.max(axis=1) >= -limit)
    result = np.full(len(a), np.inf)
    if keep.any():
        a, b = a[keep], b[keep]
        gap = np.minimum(_face_gap(a, b, nb[keep], ha[keep]), _face_gap(b, a, na[keep], hb[keep]))
        disjoint = gap > 0
        if disjoint.any():
            gap[disjoint] = np.minimum(gap[disjoint], _edges(a[disjoint], b[disjoint]))
        result[keep] = gap
    return result


def _spatial_order(points, faces):
    """Sort triangle centres along a Morton curve. Only the permutation is reused."""
    centers = points[faces].mean(axis=1)
    extent = np.maximum(np.ptp(centers, axis=0), 1e-8)
    xyz = ((centers - centers.min(axis=0)) * (1023 / extent)).astype(np.int32)
    spread = np.zeros(1024, dtype=np.int32)
    for bit in range(10):
        spread |= (np.arange(1024, dtype=np.int32) & (1 << bit)) << (2 * bit)
    x, y, z = spread[xyz.clip(0, 1023)].T
    return np.argsort(x | (y << 1) | (z << 2))


class Surface:
    def __init__(self, name, points, faces, orders):
        self.name, self.points, self.faces, self.orders = name, points, faces, orders
        self.low = points.min(axis=0)
        self.high = points.max(axis=0)

    @cached_property
    def tree(self):
        """Refit the entire binary hierarchy from this sample's posed triangles."""
        if self.name not in self.orders:
            self.orders[self.name] = _spatial_order(self.points, self.faces)
        order = self.orders[self.name]
        if len(order) != len(self.faces):
            raise ValueError(f"Changed triangle count on {self.name}")
        indices = self.faces[order].T
        # Store each box as six lower bounds on x,y,z,-x,-y,-z.
        bounds = np.empty((6, len(order)))
        for k, coord in enumerate(self.points.T):
            values = coord[indices]
            bounds[k] = values.min(axis=0)
            bounds[k + 3] = -values.max(axis=0)
        levels = []
        while bounds.shape[1] > 1:
            if bounds.shape[1] % 2:
                bounds = np.pad(bounds, ((0, 0), (0, 1)), constant_values=np.inf)
            levels.append(bounds)
            bounds = np.minimum(bounds[:, ::2], bounds[:, 1::2])
        return levels


def _candidates(a, b, margins=None):
    """Only discard subtrees separated by more than the reporting radius."""
    limit = NEAR if margins is None else margins.max()
    if ((a.low - b.high > limit) | (b.low - a.high > limit)).any():
        return None
    left, right = a.tree, b.tree
    # A branch wholly inside the socket needs only contact precision.
    # Keep the full warning radius on every branch containing a remote face.
    limits = []
    if margins is not None:
        values = margins[a.orders[a.name]]
        for boxes in left:
            if len(values) < boxes.shape[1]:
                values = np.append(values, 0.0)
            limits.append(values)
            values = np.maximum(values[::2], values[1::2])
    i = j = np.zeros(1, dtype=np.intp)
    for level in reversed(range(max(len(left), len(right)))):
        if level < len(left):
            i = np.column_stack((2 * i, 2 * i + 1)).ravel()
            j = j.repeat(2)
        if level < len(right):
            j = np.column_stack((2 * j, 2 * j + 1)).ravel()
            i = i.repeat(2)
        x = left[level] if level < len(left) else np.r_[a.low, -a.high][:, None]
        y = right[level] if level < len(right) else np.r_[b.low, -b.high][:, None]
        if level < len(limits):
            limit = limits[level][i]
        keep = x[0, i] + y[3, j] <= limit
        for k in range(1, 6):
            keep &= x[k, i] + y[(k + 3) % 6, j] <= limit
        i, j = i[keep], j[keep]
        if not len(i):
            return None
        if len(i) > 500_000:
            raise ValueError(f"Excessive overlap of {a.name} and {b.name}")
    return a.orders[a.name][i], b.orders[b.name][j]


def _compare(wing, other, basal):
    """Keep counts and a witness triangle pair for each distinct outcome."""
    records = {}
    margins = root_faces = None
    if other.name == THORAX:
        radius, initial = basal
        local = (radius < SOCKET) & initial
        root_faces = local[wing.faces].all(axis=1)
        margins = np.where(root_faces, TOUCH, NEAR)
    pair = _candidates(wing, other, margins)
    if pair is None:
        return 0, records
    first, second = pair
    for start in range(0, len(first), 8192):
        i, j = first[start : start + 8192], second[start : start + 8192]
        ids = wing.faces[i]
        limit = margins[i] if margins is not None else np.full(len(i), NEAR)
        attached = root_faces[i] if root_faces is not None else np.zeros(len(i), dtype=bool)
        gap = _gaps(wing.points[ids], other.points[other.faces[j]], limit)
        hit = gap <= TOUCH
        for kind, mask in (
            ("hits", hit & ~attached),
            ("near", ~hit & ~attached & (gap <= NEAR)),
            ("roots", hit & attached),
        ):
            if not mask.any():
                continue
            record = records.setdefault(kind, {"pairs": 0})
            record["pairs"] += int(mask.sum())
            if kind == "roots":
                span = radius[ids].max(axis=1)
                k = np.where(mask, span, -np.inf).argmax()
                if span[k] <= record.get("outer_vertex_mm", -1):
                    continue
                record["outer_vertex_mm"] = float(span[k])
            else:
                k = np.where(mask, gap, np.inf).argmin()
                if gap[k] >= record.get("gap_mm", np.inf):
                    continue
                record["gap_mm"] = float(gap[k])
            record["triangles"] = [int(i[k]), int(j[k])]
    return len(first), records


def _box_gap(a, b):
    delta = np.maximum(a.low - b.high, b.low - a.high)
    return float(np.linalg.norm(np.maximum(delta, 0)))


def _measure(frame, surfaces, anchors):
    basal = {}
    for wing, hinge in WINGS.items():
        radius = np.linalg.norm(surfaces[wing].points - hinge, axis=1)
        if frame == FRAMES[0]:
            anchors[wing] = radius < SOCKET
        if len(anchors[wing]) != len(radius):
            raise ValueError(f"Changing wing vertex count on {wing}")
        basal[wing] = radius, anchors[wing]

    row = {"frame": frame, "tested": {}, "candidates": {}, "hits": [], "near": [], "roots": []}
    for group, pairs in PAIRS.items():
        row["tested"][group] = row["candidates"][group] = 0
        for subject, target in pairs:
            count, events = _compare(surfaces[subject], surfaces[target], basal.get(subject))
            row["tested"][group] += 1
            row["candidates"][group] += count
            for key, event in events.items():
                member = "wing" if subject in WINGS else "leg"
                row[key].append({member: subject, "target": target, **event})
    row["missing_roots"] = sorted(WINGS.keys() - {item["wing"] for item in row["roots"]})
    row["box_lower_mm"] = {
        group: min(_box_gap(surfaces[a], surfaces[b]) for a, b in PAIRS[group])
        for group in ("perch", "water", "leg_water")
    }
    return row


def judge(rows):
    """Require every comparison and all four attachments at every sample."""
    expected = {group: len(pairs) for group, pairs in PAIRS.items()}
    if tuple(row["frame"] for row in rows) != FRAMES or any(
        row["tested"] != expected for row in rows
    ):
        raise ValueError("Incomplete or unordered departure samples")
    failed = [r["frame"] for r in rows if r["hits"] or r["missing_roots"]]
    return {
        "samples": len(rows),
        "samples_per_frame": SUBSTEPS,
        "pairs_per_sample": expected,
        "object_pairs": len(rows) * sum(expected.values()),
        "triangle_candidates": {
            key: sum(row["candidates"][key] for row in rows) for key in expected
        },
        "socket_mm": SOCKET,
        "contact_mm": TOUCH,
        "warning_mm": NEAR,
        "box_lower_mm": {
            group: min(
                ({"frame": row["frame"], "value": row["box_lower_mm"][group]} for row in rows),
                key=lambda item: item["value"],
            )
            for group in ("perch", "water", "leg_water")
        },
        "failed_samples": len(failed),
        "failed_frames": failed,
        "near_frames": [row["frame"] for row in rows if row["near"]],
        "missing_root_samples": sum(bool(row["missing_roots"]) for row in rows),
        "triangle_pairs": {
            kind: sum(event["pairs"] for row in rows for event in row[kind])
            for kind in ("hits", "near", "roots")
        },
        "closest_warning": min(
            (dict(event, frame=row["frame"]) for row in rows for event in row["near"]),
            key=lambda e: e["gap_mm"],
            default=None,
        ),
        "outer_root": max(
            (dict(event, frame=row["frame"]) for row in rows for event in row["roots"]),
            key=lambda e: e["outer_vertex_mm"],
            default=None,
        ),
    }


def _surface(obj, space, orders):
    if obj.type != "MESH" or obj.hide_render or not obj.visible_camera:
        raise ValueError(f"Expected camera-visible mesh {obj.name}")
    mesh = obj.data
    n, m = len(mesh.vertices), len(mesh.loop_triangles)
    if not (0 < n <= 150_000 and 0 < m <= 300_000):
        raise ValueError(f"Unexpected mesh size on {obj.name}")
    vertices = np.empty((n, 3), np.float32)
    faces = np.empty((m, 3), np.int32)
    mesh.vertices.foreach_get("co", vertices.ravel())
    mesh.loop_triangles.foreach_get("vertices", faces.ravel())
    matrix = space @ np.asarray(obj.matrix_world, dtype=float)
    points = (vertices @ matrix[:3, :3].T + matrix[:3, 3]) * 1000
    if not np.isfinite(points).all() or abs(np.linalg.det(matrix[:3, :3])) < 1e-10:
        raise ValueError(f"Invalid posed geometry on {obj.name}")
    return Surface(obj.name, points, faces, orders)


def _rows(scene):
    import bpy

    orders, anchors = {}, {}
    for frame in FRAMES:
        scene.frame_set(int(frame), subframe=frame % 1)
        if scene.frame_current_final != frame:
            raise ValueError("Unexpected sample clock")
        objects = bpy.context.evaluated_depsgraph_get().objects
        root = np.asarray(objects[ROOT].matrix_world, dtype=float)
        basis = root[:3, :3]
        if (
            not np.allclose(basis.T @ basis, np.eye(3), atol=1e-5, rtol=0)
            or np.linalg.det(basis) < 0
        ):
            raise ValueError("Expected rigid thorax frame")
        space = np.linalg.inv(root)
        surfaces = {name: _surface(objects[name], space, orders) for name in NAMES}
        yield _measure(frame, surfaces, anchors)
        del surfaces


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main(args):
    source, digest, target = args
    scene, out = Path(source), Path(target)
    if scene.suffix != ".blend" or scene.resolve() != scene or not scene.is_file():
        raise ValueError("Expected absolute regular .blend source")
    if out.suffix != ".json" or out.resolve() != out or out.exists() or out.is_symlink():
        raise ValueError("Expected fresh absolute .json output")
    started = monotonic()
    if _digest(scene) != digest:
        raise ValueError("Scene digest mismatch")

    import bpy

    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("Use background Blender with --disable-autoexec")
    witness = _digest(Path(__file__))
    opened = bpy.ops.wm.open_mainfile(filepath=str(scene), load_ui=False, use_scripts=False)
    if (
        "FINISHED" not in opened
        or not Path(bpy.data.filepath).samefile(scene)
        or bpy.data.libraries
        or bpy.data.texts
    ):
        raise ValueError("Expected a self-contained scene without scripts")
    active = bpy.context.scene
    render = active.render
    if (
        active.unit_settings.scale_length != 1
        or render.fps / render.fps_base != 24
        or render.frame_map_old != render.frame_map_new
    ):
        raise ValueError("Unexpected scale or clock")
    rows = list(_rows(active))
    summary = judge(rows)
    if _digest(scene) != digest or _digest(Path(__file__)) != witness:
        raise ValueError("Inputs changed during inspection")
    summary.update(
        scene_sha256=digest,
        witness_sha256=witness,
        blender=bpy.app.version_string,
        seconds=monotonic() - started,
    )
    passed = summary["failed_samples"] == 0
    report = {"pass": passed, "summary": summary, "frames": rows}
    payload = json.dumps(report, allow_nan=False, separators=(",", ":"))
    with out.open("x", encoding="utf-8") as stream:
        stream.write(payload + "\n")
    print(
        json.dumps(
            {
                "pass": passed,
                "failed_samples": summary["failed_samples"],
                "pairs": summary["triangle_pairs"],
                "seconds": summary["seconds"],
            }
        )
    )


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
