"""Measure the four standing legs directly on the evaluated departure shot.

In trusted Blender only, use --background --factory-startup --disable-autoexec
--python-exit-code 1 -P experiments/liftoff/ground.py -- /abs/Scene.blend SHA256 /abs/New.json

Lengths are bough-local mm. The blade is an open sheet. Test vertical clearance
over shared XY, including triangle interiors, before shader bump. Only the small
fan incident to the actual pad tip can straddle the sheet under load. Neither a
sole empty nor a predicted trajectory supplies a contact point. Eighth frames
bound sampling, not continuous motion. Support fractions describe the projection
of the thorax pivot. No forces or centre of mass are inferred.

Read pass for physical diagnostics. In summary.preparation, end_minus_min is
the rise or extension from the deepest crouch to f181, including the flat
control. Each extremum carries its sample time. Limits are shot-specific
engineering tolerances and do not imply a biological or aesthetic verdict.
"""

import hashlib
import itertools
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

import numpy as np

BOUGH = "Bough   /   after rain"
BLADE = "Perch | Lanceolate blade"
BODY = "Thorax • Velvet and tegulae"
ROOT = "Thorax   /   departure"
PARTS = ("Coxa", "Femur", "Tibia", "Tarsus")
PINS = {"Mid.L": (-6.2, 6), "Mid.R": (6.2, 6), "Hind.L": (-7.6, -9.2), "Hind.R": (7.6, -9.2)}
RELEASE = 181
SUBSTEPS = 8
FRAMES = tuple(i / SUBSTEPS for i in range(171 * SUBSTEPS, 191 * SUBSTEPS + 1))


def _cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def _weights(xy, tri):
    """Barycentric weights for XY in the projected triangles. NaN outside."""
    a, b, c = np.moveaxis(tri, -2, 0)
    det = _cross(b - a, c - a)
    det = np.where(abs(det) > 1e-14, det, np.nan)
    u = _cross(b - xy, c - xy) / det
    v = _cross(c - xy, a - xy) / det
    weights = np.stack((u, v, 1 - u - v), axis=-1)
    return np.where((weights >= -1e-9).all(axis=-1, keepdims=True), weights, np.nan)


def _intervals(a, b):
    """Exact range of a.z - b.z for each pair of linearly interpolated surfaces.

    Extrema occur at vertices of the overlap polygon. Include both sets of
    contained corners and all nine edge crossings, even for a vertical leg face.
    """

    def corners(x, y):
        w = _weights(x[:, :, :2], y[:, None, :, :2])
        return x[:, :, 2] - (w * y[:, None, :, 2]).sum(axis=-1)

    p, q = a[:, :, None], b[:, None, :]
    u, v = np.roll(p, -1, axis=1) - p, np.roll(q, -1, axis=2) - q
    det = _cross(u, v)
    det = np.where(abs(det) > 1e-14, det, np.nan)
    s, t = _cross(q - p, v) / det, _cross(q - p, u) / det
    inside = (np.minimum(s, t) >= -1e-9) & (np.maximum(s, t) <= 1 + 1e-9)
    dz = p[..., 2] - q[..., 2] + s * u[..., 2] - t * v[..., 2]
    edges = np.where(inside, dz, np.nan).reshape(len(a), 9)
    values = np.column_stack((corners(a, b), -corners(b, a), edges))
    return np.fmin.reduce(values, axis=1, initial=np.inf), np.fmax.reduce(
        values, axis=1, initial=-np.inf
    )


class Blade:
    def __init__(self, points, faces):
        self.tri = points[faces]
        self.lo, self.hi = self.tri.min(axis=1), self.tri.max(axis=1)

    def _candidates(self, low, high):
        return np.flatnonzero(
            (self.lo[:, 0] <= high[0])
            & (self.hi[:, 0] >= low[0])
            & (self.lo[:, 1] <= high[1])
            & (self.hi[:, 1] >= low[1])
        )

    def seat(self, point):
        """Return the topmost projected seat and its material coordinates."""
        ids = self._candidates(point, point)
        tri = self.tri[ids]
        w = _weights(point[:2], tri[:, :, :2])
        z = (w * tri[:, :, 2]).sum(axis=1)
        if not np.isfinite(z).any():
            return None, None
        i = np.nanargmax(z)
        return float(point[2] - z[i]), (int(ids[i]), w[i])

    def clearance(self, triangles, fan):
        """Bound every face. Only cull pairs already separated in XY or high in Z.

        'lower_mm' can understate airborne clearance. Negative minima and all
        contact crossings are measured, never inferred from a box overlap.
        """
        low, high = triangles.min(axis=1), triangles.max(axis=1)
        leaf = self._candidates(low.min(axis=0), high.max(axis=0))
        roof = self.hi[leaf, 2].max() if leaf.size else self.hi[:, 2].max()
        # Keep a quarter millimetre around the blade for narrow-phase work.
        # For culled faces use their actual lowest Z minus the highest leaf Z
        # in the footprint. Off the blade, bound height over the whole leaf.
        dz = low[:, 2] - roof
        near = np.flatnonzero(dz <= 0.25)
        bound = dz.min()
        if near.size and leaf.size:
            bound = dz[dz > 0.25].min() if near.size < len(dz) else 0.25
        result = {
            "lower_mm": float(bound),
            "other_lower_mm": float(bound),
            "fan_pairs": 0,
            "other_pairs": 0,
            "worst_pair": None,
        }
        if not near.size or not leaf.size:
            return result
        if len(near) * len(leaf) > 8_000_000:
            raise ValueError("Unexpected leg/blade overlap extent")
        i, j = np.nonzero(
            (low[near, None, 0] <= self.hi[leaf, 0])
            & (high[near, None, 0] >= self.lo[leaf, 0])
            & (low[near, None, 1] <= self.hi[leaf, 1])
            & (high[near, None, 1] >= self.lo[leaf, 1])
        )
        if len(i) > 50_000:
            raise ValueError("Excessive triangle pair count")
        i, j = near[i], leaf[j]
        lower, upper = _intervals(triangles[i], self.tri[j])
        hit = (lower <= 0) & (upper >= 0)
        if lower.min(initial=np.inf) < bound:
            k = lower.argmin()
            result.update(lower_mm=float(lower[k]), worst_pair=[int(i[k]), int(j[k])])
        result.update(
            other_lower_mm=float(lower[~fan[i]].min(initial=bound)),
            fan_pairs=int((hit & fan[i]).sum()),
            other_pairs=int((hit & ~fan[i]).sum()),
        )
        return result


def _max_norm(vectors):
    return float(np.linalg.norm(vectors, axis=-1).max())


def anatomy(caps, pad):
    """Paired cap centres come from actual tube polygons, in proximal order."""
    _coxa, femur, tibia, tarsus = caps
    hip, knee, ankle = femur[0], tibia[0], tarsus[0]
    a, b = hip - knee, ankle - knee
    angle = math.degrees(math.atan2(np.linalg.norm(np.cross(a, b)), a @ b))
    chain = np.vstack(caps)
    lengths = np.linalg.norm(chain[::2] - chain[1::2], axis=1)
    return {
        "lengths_mm": lengths.tolist(),
        "joint_gap_mm": _max_norm(chain[1:-1:2] - chain[2::2]),
        "pad_end_mm": math.dist(tarsus[-1], pad),
        "knee_deg": angle,
        "hip_ankle_mm": math.dist(hip, ankle),
        "hip_pad_mm": math.dist(hip, pad),
        "hip_height_mm": float(hip[2] - pad[2]),
    }


def _angle(rotations):
    """Largest principal rotation, including reversals near zero and 180 degrees."""
    skew = rotations - rotations.swapaxes(-1, -2)
    sine = np.linalg.norm(skew, axis=(-2, -1)) / math.sqrt(8)
    cosine = (np.trace(rotations, axis1=-2, axis2=-1) - 1) / 2
    return float(np.degrees(np.arctan2(sine, cosine)).max())


class Motion:
    """Successive differences of all leg vertices and absolute and joint rotations."""

    def __init__(self):
        self.last = self.velocity = None

    def sample(self, points, rotations):
        metrics = {}
        relative = rotations[:-1].transpose(0, 2, 1) @ rotations[1:]
        axes = np.vstack((rotations, relative))
        if self.last is not None:
            previous, basis = self.last
            step, turn = points - previous, axes @ basis.transpose(0, 2, 1)
            metrics.update(step_mm=_max_norm(step), turn_deg=_angle(turn))
            if self.velocity is not None:
                delta, spin = self.velocity
                metrics.update(
                    step_change_mm=_max_norm(step - delta),
                    turn_change_deg=_angle(turn @ spin.transpose(0, 2, 1)),
                )
            self.velocity = step, turn
        self.last = points, axes
        return metrics


def _island(faces, seed):
    """Isolate the named tube or pad, excluding scales, spines and neighbouring shells."""
    used = np.zeros(faces.max() + 1, dtype=bool)
    used[seed] = True
    for _ in range(32):
        group = faces[used[faces].any(axis=1)]
        if used[group].all():
            if not len(group):
                raise ValueError("Isolated landmark")
            return group
        used[group] = True
    raise ValueError("Unexpected mesh connectivity")


def _landmarks(mesh, kind, faces):
    # In this asset the main tubes have 14-sided caps and the five instep
    # tubes have ten-sided caps. The thorax shell has two 48-sided caps.
    sides = {BODY: 48, "Tarsus": 10}.get(kind, 14)
    caps = np.array([tuple(p.vertices) for p in mesh.polygons if p.loop_total == sides])
    # Femur and tibia each carry two short decorative bands, also 14-sided.
    # Only the first pair belongs to the shaft.
    if kind in ("Femur", "Tibia") and len(caps) == 6:
        caps = caps[:2]
    if len(caps) != (10 if kind == "Tarsus" else 2):
        raise ValueError(f"Unexpected cap layout on {kind}")
    tip = None
    shells = ()
    if kind in (BODY, "Coxa"):
        shells = (_island(faces, caps[0, 0]),)
    elif kind == "Tarsus":
        vertices = [
            v
            for p in mesh.polygons
            if p.loop_total == 3 and mesh.materials[p.material_index].name == "Rain • Membrane"
            for v in p.vertices
        ]
        tips = np.flatnonzero(np.bincount(vertices) == 16)
        if len(tips) != 1:
            raise ValueError("Expected one sixteen-sided membrane fan")
        tip = int(tips[0])
        shells = (_island(faces, tip), _island(faces, caps[-1, 0]))
    return caps, tip, shells


def _tree(points, faces):
    from mathutils.bvhtree import BVHTree

    ids, indices = np.unique(faces.ravel(), return_inverse=True)
    return BVHTree.FromPolygons(
        points[ids].tolist(), indices.reshape(-1, 3).tolist(), all_triangles=True
    )


def _pose(obj, space):
    matrix = space @ np.asarray(obj.matrix_world, dtype=float)
    if not np.isfinite(matrix).all():
        raise ValueError(f"Invalid transform on {obj.name}")
    matrix[:3, 3] *= 1000
    return matrix


def _rigidity(axes):
    return max(float(abs(axes.T @ axes - np.eye(3)).max()), abs(float(np.linalg.det(axes)) - 1))


@dataclass
class Mesh:
    points: np.ndarray
    faces: np.ndarray
    pose: np.ndarray
    caps: np.ndarray | None
    tip: int | None
    shells: tuple
    drift: float


def _mesh(obj, space, reference, kind):
    if obj.type != "MESH" or obj.hide_render or not obj.visible_camera:
        raise ValueError(f"Missing visible mesh {obj.name}")
    mesh = obj.data
    if not (0 < len(mesh.vertices) <= 150_000 and 0 < len(mesh.loop_triangles) <= 300_000):
        raise ValueError(f"Invalid mesh size on {obj.name}")
    vertices = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    faces = np.empty((len(mesh.loop_triangles), 3), dtype=np.int32)
    mesh.vertices.foreach_get("co", vertices.ravel())
    mesh.loop_triangles.foreach_get("vertices", faces.ravel())
    if not np.isfinite(vertices).all():
        raise ValueError(f"Nonfinite vertex on {obj.name}")
    if obj.name not in reference:
        landmarks = _landmarks(mesh, kind, faces) if kind != BLADE else (None, None, ())
        reference[obj.name] = vertices, faces, landmarks
    rest, topology, (caps, tip, shells) = reference[obj.name]
    if rest.shape != vertices.shape or not np.array_equal(faces, topology):
        raise ValueError(f"Changing topology on {obj.name}")
    pose = _pose(obj, space)
    points = (vertices @ pose[:3, :3].T) * 1000 + pose[:3, 3]
    drift = _max_norm(vertices - rest) * 1000
    centres = points[caps].mean(axis=1) if caps is not None else None
    return Mesh(
        points, faces, pose, centres, tip, tuple(_tree(points, group) for group in shells), drift
    )


def _leg(frame, name, parts, marker, body, blade, anchors, motion):
    coxa, _, _, foot = parts
    pad = foot.points[foot.tip]
    gap, seat = blade.seat(pad)
    if frame == FRAMES[0] and seat is not None:
        idx, weights = seat
        anchors[name] = idx, weights, pad - weights @ blade.tri[idx]
    slip = None
    if name in anchors and frame <= RELEASE:
        idx, weights, offset = anchors[name]
        slip = math.dist(pad - weights @ blade.tri[idx], offset)
    triangles = np.vstack([m.points[m.faces] for m in parts])
    fan = np.zeros(len(triangles), dtype=bool)
    fan[-len(foot.faces) :] = (foot.faces == foot.tip).any(axis=1)
    if fan.sum() != 16:
        raise ValueError("Unsupported contact patch")
    clearance = blade.clearance(triangles, fan)
    if clearance["worst_pair"] is not None:
        i, j = clearance["worst_pair"]
        for kind, mesh in zip(PARTS, parts, strict=True):
            if i < len(mesh.faces):
                clearance["worst_pair"] = [kind, i, j]
                break
            i -= len(mesh.faces)
    xyz = np.vstack([body.pose[:3, 3], *(m.points for m in parts)])
    rotations = np.stack([m.pose[:3, :3] for m in (body, *parts)])
    return {
        "pad_mm": pad.tolist(),
        "pad_vertex": foot.tip,
        "leaf_face": seat[0] if seat is not None else None,
        "marker_error_mm": math.dist(marker, pad),
        "gap_mm": gap,
        "slip_mm": slip,
        "fan_radius_mm": _max_norm(triangles[fan] - pad),
        "socket_mm": ((coxa.caps[0] - body.pose[:3, 3]) @ rotations[0]).tolist(),
        "socket_pairs": len(coxa.shells[0].overlap(body.shells[0])),
        "pad_attachment_pairs": len(foot.shells[0].overlap(foot.shells[1])),
        "shape_drift_mm": max(m.drift for m in parts),
        "rigidity_error": max(map(_rigidity, rotations)),
        **anatomy([m.caps for m in parts], pad),
        **clearance,
        **motion.sample(xyz, rotations),
    }


def _required_gap(frame):
    # Require daylight at the first fractional sample. Retain the original
    # whole-frame clearance floors from 182 and 186 for the entire leg.
    if frame >= 186:
        return 5.0
    if frame >= 182:
        return 0.1
    return 0.0001


def _nonadjacent(limbs):
    """Exclude neighbouring parts sharing a joint, test all other leg pairs."""
    bounds = {k: (m.points.min(axis=0), m.points.max(axis=0)) for k, m in limbs.items()}
    trees, hits = {}, {}
    for a, b in itertools.combinations(limbs, 2):
        if a[0] == b[0] and abs(a[1] - b[1]) == 1:
            continue
        if (bounds[a][0] > bounds[b][1]).any() or (bounds[b][0] > bounds[a][1]).any():
            continue
        for key in (a, b):
            if key not in trees:
                trees[key] = _tree(limbs[key].points, limbs[key].faces)
        pairs = trees[a].overlap(trees[b])
        if pairs:
            hits[f"{a[0]} {PARTS[a[1]]} / {b[0]} {PARTS[b[1]]}"] = len(pairs)
    return hits


def _rows(scene):
    import bpy

    reference, anchors = {}, {}
    motions = {name: Motion() for name in PINS}
    for frame in FRAMES:
        scene.frame_set(int(frame), subframe=frame % 1)
        if scene.frame_current_final != frame:
            raise ValueError("Unexpected sample clock")
        objects = bpy.context.evaluated_depsgraph_get().objects
        bough = np.asarray(objects[BOUGH].matrix_world, dtype=float)
        space = np.linalg.inv(bough)
        leaf = _mesh(objects[BLADE], space, reference, BLADE)
        blade = Blade(leaf.points, leaf.faces)
        body = _mesh(objects[BODY], space, reference, BODY)
        root = _pose(objects[ROOT], space)
        legs, limbs = {}, {}
        for name in PINS:
            parts = [_mesh(objects[f"{name} • {kind}"], space, reference, kind) for kind in PARTS]
            limbs.update({(name, i): mesh for i, mesh in enumerate(parts)})
            sole = objects["Sole   /   " + name]
            if sole.type != "EMPTY":
                raise ValueError(f"Unexpected marker type on {name}")
            legs[name] = _leg(
                frame, name, parts, _pose(sole, space)[:3, 3], body, blade, anchors, motions[name]
            )
        yield {
            "frame": frame,
            "thorax_mm": body.pose[:3, 3].tolist(),
            "root_error_mm": math.dist(root[:3, 3], body.pose[:3, 3]),
            "body_drift_mm": body.drift,
            "basis_error": max(_rigidity(bough[:3, :3]), _rigidity(leaf.pose[:3, :3])),
            "legs": legs,
            "nonadjacent": _nonadjacent(limbs),
        }


def _range(samples):
    if not samples:
        return None
    low = min(samples, key=samples.get)
    high = max(samples, key=samples.get)
    return {
        "min": samples[low],
        "min_frame": low,
        "max": samples[high],
        "max_frame": high,
        "excursion": samples[high] - samples[low],
        "end_minus_min": samples[max(samples)] - samples[low],
        "end_minus_start": samples[max(samples)] - samples[min(samples)],
    }


def _fraction(xy, a, b):
    v = b - a
    if v @ v < 1e-10:
        raise ValueError("Collapsed support")
    return float((xy - a) @ v / (v @ v))


def _observations(rows):
    loaded = [r for r in rows if r["frame"] <= RELEASE]
    for old, row in itertools.pairwise(rows):
        row["rise_mm_per_frame"] = SUBSTEPS * (row["thorax_mm"][2] - old["thorax_mm"][2])
    for row in loaded:
        ml, mr, hl, hr = (np.array(row["legs"][k]["pad_mm"][:2]) for k in PINS)

        # Express thorax XY as a fraction between opposite support midpoints.
        xy = row["thorax_mm"][:2]
        row["mid_fraction"] = _fraction(xy, (hl + hr) / 2, (ml + mr) / 2)
        row["right_fraction"] = _fraction(xy, (ml + hl) / 2, (mr + hr) / 2)
    return {
        "thorax_z_mm": _range({r["frame"]: r["thorax_mm"][2] for r in loaded}),
        **{
            key: _range({r["frame"]: r[key] for r in loaded if key in r})
            for key in ("mid_fraction", "right_fraction", "rise_mm_per_frame")
        },
        "legs": {
            name: {
                key: _range({r["frame"]: r["legs"][name][key] for r in loaded})
                for key in ("hip_ankle_mm", "hip_pad_mm", "hip_height_mm", "knee_deg")
            }
            for name in PINS
        },
    }


def judge(rows):
    """Judge physical safety only. Do not require or promote a preparation."""
    if tuple(r["frame"] for r in rows) != FRAMES or any(
        r["legs"].keys() != PINS.keys() for r in rows
    ):
        raise ValueError("Need all four legs at every eighth frame in order")
    checks = {}

    def check(key, value, limit, minimum=False):
        if not math.isfinite(value):
            raise ValueError(f"Nonfinite {key} at {frame}")
        c = checks.setdefault(key, {"count": 0, "failed": 0})
        c["count"] += 1
        margin = value - limit if minimum else limit - value
        if margin < c.get("margin", math.inf):
            c.update(
                frame=frame,
                part=name,
                value=value,
                limit=limit,
                minimum=minimum,
                margin=margin,
                **{"pass": margin >= 0},
            )
        if margin < 0:
            c["failed"] += 1
            row["failures"].append([name, key])

    for row in rows:
        frame, name = row["frame"], "body"
        row["failures"] = []
        for key in ("basis_error", "root_error_mm", "body_drift_mm"):
            check(key, row[key], 1e-4)
        name = "legs"
        check("nonadjacent_pairs", sum(row["nonadjacent"].values()), 0)
        for name, leg in row["legs"].items():
            first = rows[0]["legs"][name]
            for key in ("shape_drift_mm", "rigidity_error", "marker_error_mm", "joint_gap_mm"):
                check(key, leg[key], 1e-4)
            check("fan_radius_mm", leg["fan_radius_mm"], 0.16)
            check("segment_length_mm", min(leg["lengths_mm"]), 0.01, True)
            check("socket_pairs", leg["socket_pairs"], 1, True)
            check("pad_attachment_pairs", leg["pad_attachment_pairs"], 1, True)
            check("socket_drift_mm", math.dist(leg["socket_mm"], first["socket_mm"]), 1e-4)
            check(
                "stretch_mm",
                max(
                    abs(a - b) for a, b in zip(leg["lengths_mm"], first["lengths_mm"], strict=True)
                ),
                1e-4,
            )
            check("pad_end_drift_mm", abs(leg["pad_end_mm"] - first["pad_end_mm"]), 1e-4)
            check("other_pairs", leg["other_pairs"], 0)
            check("other_lower_mm", leg["other_lower_mm"], 1e-5, True)
            # One micron covers the measured tessellation offset at the sole.
            # No other part of a leg receives a penetration allowance.
            if frame <= RELEASE:
                check("pinned_xy_mm", math.dist(leg["pad_mm"][:2], PINS[name]), 0.001)
                check("initial_seat", int(leg["slip_mm"] is not None), 1, True)
                if leg["slip_mm"] is not None:
                    check("slip_mm", leg["slip_mm"], 0.001)
                check("over_blade", int(leg["gap_mm"] is not None), 1, True)
                if leg["gap_mm"] is not None:
                    check("contact_mm", abs(leg["gap_mm"]), 0.001)
                check("loaded_lower_mm", leg["lower_mm"], -0.001, True)
            else:
                check("released_fan_pairs", leg["fan_pairs"], 0)
                check("released_lower_mm", leg["lower_mm"], _required_gap(frame), True)
            # Per eighth frame, compare vector and rotation increments. Separate
            # speed and change limits catch both fast sweeps and sudden reversals.
            if frame > FRAMES[0]:
                check("step_mm", leg["step_mm"], 1.25)
                check("turn_deg", leg["turn_deg"], 2.0)
            if frame > FRAMES[1]:
                check("step_change_mm", leg["step_change_mm"], 0.12)
                check("turn_change_deg", leg["turn_change_deg"], 0.5)

    return {
        "samples": len(rows),
        "samples_per_frame": SUBSTEPS,
        "leg_samples": len(rows) * len(PINS),
        "loaded_leg_samples": sum(r["frame"] <= RELEASE for r in rows) * len(PINS),
        "airborne_leg_samples": sum(r["frame"] > RELEASE for r in rows) * len(PINS),
        "failed_samples": sum(bool(r["failures"]) for r in rows),
        "loaded_fan_pairs": sum(
            leg["fan_pairs"] for r in rows if r["frame"] <= RELEASE for leg in r["legs"].values()
        ),
        "checks": checks,
        "preparation": _observations(rows),
        "knee_deg": {
            name: _range({r["frame"]: r["legs"][name]["knee_deg"] for r in rows}) for name in PINS
        },
        "loaded_gap_mm": {
            name: _range(
                {
                    r["frame"]: r["legs"][name]["gap_mm"]
                    for r in rows
                    if r["frame"] <= RELEASE and r["legs"][name]["gap_mm"] is not None
                }
            )
            for name in PINS
        },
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
        raise ValueError("Expected an absolute, regular .blend file")
    if not out.is_absolute() or out.suffix != ".json" or out.is_symlink() or out.exists():
        raise ValueError("Expected a fresh absolute JSON output")
    if _digest(scene) != digest:
        raise ValueError("Scene digest mismatch")

    import bpy

    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("Use background Blender with --disable-autoexec")
    started = monotonic()
    witness = _digest(Path(__file__))
    result = bpy.ops.wm.open_mainfile(filepath=str(scene), load_ui=False, use_scripts=False)
    if (
        "FINISHED" not in result
        or not Path(bpy.data.filepath).samefile(scene)
        or bpy.data.libraries
        or bpy.data.texts
    ):
        raise ValueError("Expected a self-contained scene without scripts")
    active = bpy.context.scene
    r = active.render
    if (
        active.unit_settings.scale_length != 1
        or r.fps / r.fps_base != 24
        or r.frame_map_old != r.frame_map_new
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
    payload = json.dumps(
        {"pass": passed, "summary": summary, "frames": rows}, separators=(",", ":"), allow_nan=False
    )
    with out.open("x", encoding="utf-8") as stream:
        stream.write(payload + "\n")
    print(
        json.dumps(
            {
                "pass": passed,
                "failed_samples": summary["failed_samples"],
                "seconds": summary["seconds"],
            }
        )
    )


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
