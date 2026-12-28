"""Offline AFTER RAIN membrane experiment. Run with python -m experiments.after_rain.strain.

Keep y and the vertical drive fixed. Anchor the smooth section at x=0 even outside
the rim. Finite chords retain some error under exact continuous arclength. Mesh
edges include ribs. These local probes exclude Blender evaluation and rendering.
"""

import json
from functools import partial
from inspect import signature
from itertools import combinations, permutations, product
from statistics import median
from time import perf_counter_ns

import numpy as np

from . import flight, membrane, planform

STEPS = signature(membrane.build).parameters["steps"].default
SEGMENTS = 96
_nodes, _weights = np.polynomial.legendre.leggauss(16)
NODES, WEIGHTS = (_nodes + 1) / 2, _weights / 2


def exact(x, y, side, bend, cup, twist):
    """Integrate X' = sqrt(1 + h'² - (h' + w')²) independently of bow and its modes."""
    q = np.asarray(x) / 60
    s = q[..., None] * NODES
    slope = ((0.059 + 0.01 * side) * y - 1.3) / 60
    base = 0.9 * 0.065 * np.cos(0.065 * 60 * s) + np.expand_dims(slope, -1)
    linear = cup + twist * y / 42
    extra = (np.expand_dims(linear, -1) + 2 * np.expand_dims(bend - cup, -1) * s) / 60
    delta = -extra * (2 * base + extra)
    if not np.all(delta > -1):
        raise ValueError("no forward arclength solution")
    dx = x * np.sum(WEIGHTS * delta / (1 + np.sqrt(1 + delta)), axis=-1)
    return dx, q * (linear + q * (bend - cup))


def sections(points, fore, side):
    """Clip seven fixed-y cuts to the longest continuous interval inside the rim."""
    a, b = STEPS
    grid = points.reshape(a + 1, b + 1, 3)
    rim = np.concatenate((grid[0], grid[1:, -1], grid[-1, -2::-1], grid[-2::-1, 0]))
    x0, y0, _ = rim[:-1].T
    x1, y1, _ = rim[1:].T
    cuts = []
    for y in range(0, 31, 5) if fore else range(-5, -36, -5):
        hit = (y0 > y) != (y1 > y)
        cross = x0[hit] + (y - y0[hit]) * (x1 - x0)[hit] / (y1 - y0)[hit]
        lo, hi = max(np.sort(cross).reshape(-1, 2), key=np.ptp)
        x = np.linspace(lo, hi, SEGMENTS + 1)
        z = 0.9 * np.sin(0.065 * x) + x * ((0.059 + 0.01 * side) * y - 1.3) / 60
        cuts.append(np.column_stack((x, np.full_like(x, y), z)))
    start = np.arange(len(cuts) * (SEGMENTS + 1)).reshape(len(cuts), -1)[:, :-1].ravel()
    # The actual maximum-span vertex is an isolated displacement probe.
    return np.vstack([*cuts, points[points[:, 0].argmax()]]), (start, start + 1)


def measure(points, edges, side, poses, mesh=False):
    """Evaluate identical commands at identical material points, in outward coordinates."""
    x, y, z = points.T
    i, j = edges
    tip = [x.argmax()]

    def lengths(dx, dz):
        u, v = x + dx, z + dz
        return np.sqrt(
            (u[..., i] - u[..., j]) ** 2 + (y[i] - y[j]) ** 2 + (v[..., i] - v[..., j]) ** 2
        )

    commands = np.array([(p.bend, p.cup, p.twist) for p in poses]).T[:, :, None]
    simple = planform.bow(x, y, side, *commands, preserve=False)
    corrected = planform.bow(x, y, side, *commands)
    reference = exact(x, y, side, *commands)
    modes = np.array([m for _, m in planform.modes(x, y, side)])
    weights = np.array([planform.weights(p) for p in poses])
    keys = np.einsum("fk,kdp->dfp", weights, modes)
    rest = lengths(0, 0)

    def error(a, b):
        return np.hypot(a[0] - b[0], a[1] - b[1])

    residual = error(corrected, reference)
    data = {
        "simple_strain": lengths(*simple) / rest - 1,
        "corrected_strain": lengths(*corrected) / rest - 1,
        "exact_strain": lengths(*reference) / rest - 1,
        "simple_error_mm": error(simple, reference),
        "corrected_error_mm": residual,
        "tip_shift_mm": corrected[0][:, tip] - simple[0][:, tip],
        "tip_exact_shift_mm": reference[0][:, tip] - simple[0][:, tip],
        "tip_error_mm": residual[:, tip],
        "key_error_mm": error(keys, corrected),
        "drive_error_mm": np.maximum(
            error(simple, (0, reference[1])), np.abs(corrected[1] - reference[1])
        ),
    }
    if mesh:
        # Emulate metre-space key storage and NumPy mixing separately from the identity.
        basis = (points.T * 0.001).astype("f")
        targets = points.T + np.insert(modes, 1, 0, axis=1)
        deltas = (targets * 0.001).astype("f") - basis
        mixed = basis[:, None] + np.einsum("fk,kdp->dfp", weights.astype("f"), deltas)
        expected = points.T[:, None] + np.insert(np.array(corrected), 1, 0, axis=0)
        data["packed_xyz_mm"] = np.linalg.norm(mixed.astype(float) * 1000 - expected, axis=0)
    return data


def record(stats, wing, times, points, edges, side, poses, grid=None):
    """Pool squared errors by sample count, keeping a witness for each extreme."""
    data = measure(points, edges, side, poses, mesh=grid is not None)
    if grid is not None:
        data.update({"grid_" + k: v[:, grid] for k, v in data.items() if k.endswith("_strain")})
    for name, values in data.items():
        item = stats.setdefault(name, {"n": 0, "rms": 0.0, "max_abs": -1.0})
        total = item["n"] * item["rms"] ** 2 + float(np.sum(values**2))
        item["n"] += values.size
        item["rms"] = (total / item["n"]) ** 0.5
        t, k = np.unravel_index(np.abs(values).argmax(), values.shape)
        peak = float(values[t, k])
        if abs(peak) <= item["max_abs"]:
            continue
        if name.endswith(("_strain", "_shift_mm")):
            item["signed"] = peak
        if name.endswith("_strain"):
            edge = grid[k] if name.startswith("grid_") else k
            k, j = (int(index[edge]) for index in edges)
            item["edge"] = [k, j]
            item["rest_mm"] = float(np.linalg.norm(points[k] - points[j]))
        elif name.startswith("tip_"):
            k = points[:, 0].argmax()
        item["max_abs"] = abs(peak)
        item["at"] = [wing, times[t], *points[k, :2].round(4).tolist()]


def checks(stats):
    """Require an excited control, an accurate reference and improvement on both metrics."""

    def lower(name):
        simple, corrected = stats["simple_" + name], stats["corrected_" + name]
        return all(corrected[k] < simple[k] for k in ("rms", "max_abs"))

    return {
        "simple_exceeds_1pct": stats["simple_strain"]["max_abs"] > 0.01,
        "exact_chord_below_1e-5": stats["exact_strain"]["max_abs"] < 1e-5,
        "same_drive": stats["drive_error_mm"]["max_abs"] < 1e-10,
        "keys_agree": stats["key_error_mm"]["max_abs"] < 1e-10,
        "lower_strain": lower("strain"),
        "lower_error_mm": lower("error_mm"),
    }


def experiment():
    frames = list(range(flight.SHOTS[0][0], flight.SHOTS[-1][1] + 1))
    ticks = [t for t in flight.ticks() if frames[0] <= t <= frames[-1]]
    fast = [t for t in ticks if t % 1]
    corners = list(product(*[(-v, v) for v in planform.LIMITS]))
    stats = {"frames": {}, "subframes": {}, "corners": {}, "mesh": {}}
    mesh_frames = {}
    replay = []
    for side in (-1, 1):
        bend = {t: flight.shape(t, side).bend for t in ticks}
        selected = [frames[0], flight.RELEASE, min(ticks, key=bend.get), max(ticks, key=bend.get)]
        for fore in (True, False):
            wing = ("fore" if fore else "hind") + (".L" if side < 0 else ".R")
            points, faces, _ = membrane.positions(fore, side, STEPS)
            points[:, 0] *= side
            cuts, spans = sections(points, fore, side)
            pairs = faces[:, list(combinations(range(4), 2))].reshape(-1, 2)
            edges = np.unique(np.sort(pairs, axis=1), axis=0).T
            grid = np.flatnonzero(np.isin(edges[1] - edges[0], (1, STEPS[1] + 1)))
            for name, timeline in (("frames", frames), ("subframes", fast)):
                for start in range(0, len(timeline), 32):
                    times = timeline[start : start + 32]
                    poses = [flight.shape(t, side) for t in times]
                    record(stats[name], wing, times, cuts, spans, side, poses)
            limits = [flight.Stroke(0, *c) for c in corners]
            record(stats["corners"], wing, corners, cuts, spans, side, limits)
            mesh_frames[wing] = selected
            for t in selected:
                p = flight.shape(t, side)
                replay.append((*points.T[:2], side, p.bend, p.cup, p.twist))
                record(stats["mesh"], wing, [t], points, edges, side, [p], grid)
    tests = {name: checks(stats[name]) for name in ("frames", "subframes", "corners")}
    mesh = checks(stats["mesh"])
    tests["mesh_inputs"] = {k: mesh[k] for k in ("same_drive", "keys_agree")}
    return {
        "protocol": {
            "strain": "segment length / rest - 1. RMS weights each segment and pose equally",
            "reference": "smooth fixed-y arclength from x=0, 16-point Gauss-Legendre",
            "at": "wing, frame or [bend,cup,twist] mm, outward x,y mm at point or edge start",
            "error": "Euclidean vs exact. Keys vs corrected. Drive tests simple dx=0 and both dz",
            "tip_shift": "Span change vs simple at maximum x. Negative is inward",
            "cuts": "fore y=0..30, hind y=-5..-35 every 5 mm, plus max x tip per wing",
            "segments_per_cut": SEGMENTS,
            "frames": [frames[0], frames[-1]],
            "release": flight.RELEASE,
            "subframes": {"first": fast[0], "last": fast[-1], "n": len(fast)},
            "all_sign_corners_mm": planform.LIMITS,
            "mesh_steps": STEPS,
            "mesh_frames": mesh_frames,
            "mesh": "Ribbed grid edges plus both diagonals. grid_ excludes diagonals. Diagnostic",
            "packed_xyz_mm": "Simulated float32 metre keys and NumPy blend vs float64 positions",
            "scope": "Local float64 probes. No Blender evaluation, surface proof or render timing",
        },
        "measurements": stats,
        "mesh_lower_rms_and_peak_strain": mesh["lower_strain"],
        "checks": tests,
        "pass_1d": all(all(test.values()) for test in tests.values()),
    }, replay


def timing(replay):
    """Warm each method once, then balance all six execution orders."""
    simple = partial(planform.bow, preserve=False)
    methods = {"simple": simple, "corrected": planform.bow, "exact": exact}

    def run(method):
        start = perf_counter_ns()
        for args in replay:
            method(*args)
        return (perf_counter_ns() - start) / 1e6

    samples = {name: [] for name in methods}
    for method in methods.values():
        run(method)
    for order in permutations(methods):
        for name in order:
            samples[name].append(run(methods[name]))
    ms = {name: median(v) for name, v in samples.items()}
    return {
        "scope": "NumPy dx,dz wall time on mesh inputs, warmup then all six orders. Excludes setup",
        "numpy": np.__version__,
        "vertices_per_run": sum(len(args[0]) for args in replay),
        "median_ms": ms,
        "range_ms": {name: [min(v), max(v)] for name, v in samples.items()},
        "relative_to_corrected": {k: v / ms["corrected"] for k, v in ms.items()},
    }


if __name__ == "__main__":
    result, cases = experiment()
    result["timing"] = timing(cases)
    print(json.dumps(result, allow_nan=False, separators=(",", ":")))
    raise SystemExit(0 if result["pass_1d"] else 1)
