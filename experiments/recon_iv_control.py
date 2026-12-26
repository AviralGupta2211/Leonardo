"""Verify retained reconstruction controls without running a worker or measuring time."""

import argparse
import json
import math
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path

from . import recon_iv_filter as oracle
from . import recon_iv_plan as plan
from .halo_run import digest
from .lathe_schema import require

# Unit-plus-relative bounds in float32 epsilons. The joint weights, normalization
# and contrast recovery involve more operations than the four-term box mean.
TOLERANCE = {"reduce": 4 * 2**-23, "resolve": 64 * 2**-23}
CHILDREN = tuple(product(range(2), repeat=2))


def _points(w, h):
    def axis(n, steps):
        return sorted({i * (n - 1) // steps for i in range(steps + 1)})

    return {"x": axis(w // 2, 16), "y": axis(h // 2, 10)}


def _arrays(folder, i, w, h, hashes):
    import numpy as np

    arrays = {}
    for kind, expected in hashes.items():
        divisor = 2 if kind in ("small", "low") else 1
        planes = 4 if kind in ("film", "small") else 1
        shape = planes, h // divisor, w // divisor, 3
        path = folder / f"{kind}-{i}.f32"
        data = np.memmap(path, mode="r", dtype="<f4").reshape(shape)
        require(sha256(data).hexdigest() == expected, f"Changed {kind} array")
        require(all(np.isfinite(p).all() for p in data), f"Nonfinite {kind} array")
        if planes == 4:
            normals = data[2]
            norm2 = np.einsum("ijk,ijk->ij", normals, normals, dtype="float64")
            require(norm2.max() <= 1.001, f"Invalid {kind} normal")
            require(data[3].min() >= 0 and data[3].max() <= 1, f"Invalid {kind} albedo")
        if kind == "small":
            require(not data[1].any(), "Nonzero reduced detail")
        arrays[kind] = data
    return arrays


def _compare(stats, actual, expected, x, y, plane=0):
    for c, (value, target) in enumerate(zip(actual, expected, strict=True)):
        error = abs(float(value) - target)
        scaled = error / (1 + abs(target))
        require(math.isfinite(scaled), "Nonfinite oracle comparison")
        stats["channels"] += 1
        stats["max_abs"] = max(stats["max_abs"], error)
        if scaled > stats["max_scaled"]:
            stats["max_scaled"] = scaled
            stats["worst_scaled_xy_plane_channel"] = [x, y, plane, c]


def _probe(data, points, variant, spp):
    """An aligned one-cell halo contains all bilinear and full-resolution neighbor taps."""
    _, h, w, _ = data["small"].shape
    stats = {key: {"channels": 0, "max_abs": 0.0, "max_scaled": 0.0} for key in TOLERANCE}
    for x, y in product(points["x"], points["y"]):
        left, right = max(0, x - 1), min(w, x + 2)
        top, bottom = max(0, y - 1), min(h, y + 2)
        width, height = 2 * (right - left), 2 * (bottom - top)
        film = data["film"][:, 2 * top : 2 * bottom, 2 * left : 2 * right].reshape(-1, 3).tolist()
        small = data["small"][:, top:bottom, left:right].reshape(-1, 3).tolist()
        low = data["low"][:, top:bottom, left:right].reshape(-1, 3).tolist()
        reduced = oracle.reduce_film(film, width, height)
        q = (y - top) * (right - left) + x - left
        for plane in range(4):
            target = reduced[plane * (right - left) * (bottom - top) + q]
            _compare(stats["reduce"], data["small"][plane, y, x], target, x, y, plane)

        # Use the captured inputs to isolate resolution error from reduction roundoff.
        resolved = oracle.resolve(film, small, low, width, height, variant=variant, spp=spp)
        for dx, dy in CHILDREN:
            i, j = 2 * x + dx, 2 * y + dy
            target = resolved[(j - 2 * top) * width + i - 2 * left]
            _compare(stats["resolve"], data["resolved"][0, j, i], target, i, j)
    for stage, limit in TOLERANCE.items():
        require(stats[stage]["channels"] > 0, "Empty oracle grid")
        require(stats[stage]["max_scaled"] <= limit, f"{stage} exceeds tolerance: {stats[stage]}")
    return stats


def _frame(folder, index, size, hashes, points, variant, samples):
    expected = {"film", "resolved"} | ({"low", "small"} if variant else set())
    require(set(hashes) == expected, "Unexpected array set")
    data = _arrays(folder, index, *size, hashes)
    stats = _probe(data, points, variant, samples) if variant else None
    return sum(a.size for a in data.values()), stats


def _differences(pose):
    resolved = pose["array_sha256"]["resolved"]
    png = pose["png_sha256"]
    pairs = [*combinations(("balanced", "high", "default"), 2), ("fast", "default")]
    return {
        f"{a}_vs_{b}": {"resolved": resolved[a] != resolved[b], "png": png[a] != png[b]}
        for a, b in pairs
    }


def verify(parent: Path, finish: Path) -> dict:
    receipts, poses, grids = {}, {}, {}
    arrays = values = frames = 0
    trace = {}
    for arm, trial in plan.controls():
        folder = parent / trial.tag
        path = folder / "result.json"
        require(trial.tag not in receipts and not path.is_symlink(), "Invalid control receipt")
        receipts[trial.tag] = digest(path)
        record = trial.receipt(parent, finish)
        require(digest(path) == receipts[trial.tag], "Changed control receipt")
        settings = {k: record[k] for k in ("build", "profile", "mode", "samples", "seed")}
        trace = trace or settings
        require(trace == settings and record["capture"] is True, "Different control settings")
        size = record["size"]
        grid = grids.setdefault(f"{size[0]}x{size[1]}", _points(*size))
        for i, row in enumerate(record["writes"], 1):
            key = (trial.scene, trial.name, row["frame"])
            if key not in poses:
                poses[key] = {
                    "scene": trial.scene,
                    "name": trial.name,
                    "frame": row["frame"],
                    "size": size,
                    "array_sha256": {"resolved": {}},
                    "png_sha256": {},
                    "oracle": {},
                }
            pose = poses[key]
            require(size == pose["size"] and arm not in pose["png_sha256"], "Mismatched pose")
            sha = pose["array_sha256"]
            raw = row["raw"]
            for kind in ("film", "small", "low") if trial.variant else ("film",):
                require(sha.setdefault(kind, raw[kind]) == raw[kind], f"Different {kind} at {key}")
            sha["resolved"][arm] = raw["resolved"]
            pose["png_sha256"][arm] = row["sha256"]
            count, stats = _frame(folder, i, size, raw, grid, trial.variant, trial.samples)
            if stats:
                pose["oracle"][arm] = stats
            values += count
            arrays += len(raw)
            frames += 1

    require(len(receipts) == 14 and len(poses) == 4 and frames == 28, "Incomplete controls")
    for pose in poses.values():
        require(set(pose["png_sha256"]) == set(plan.ARMS), "Missing control method")
        require(set(pose["oracle"]) == {"linear", "guided", "detail"}, "Missing half method")
        pose["differs"] = _differences(pose)
    summary = {}
    for stage, limit in TOLERANCE.items():
        checks = [s[stage] for p in poses.values() for s in p["oracle"].values()]
        channels = sum(s["channels"] for s in checks)
        summary[stage] = {
            "pixels": channels // (12 if stage == "reduce" else 3),
            "channels": channels,
            "max_abs": max(s["max_abs"] for s in checks),
            "max_scaled": max(s["max_scaled"] for s in checks),
            "scaled_tolerance": limit,
        }
    return {
        "schema": "recon-iv-control/1",
        "frames": frames,
        "arrays": arrays,
        "finite_values": values,
        "trace": trace,
        "methods_quality_variant": plan.ARMS,
        "receipt_sha256": receipts,
        "identical_per_pose": {"film_all_methods": True, "small_and_low_half_methods": True},
        "low_grid_cartesian_xy": grids,
        "full_grid": "For each low (x,y) test (2*x+dx,2*y+dy) for dx,dy in {0,1}.",
        "scaled_error": "abs(device-oracle)/(1+abs(oracle))",
        "oracle": summary,
        "poses": list(poses.values()),
        "limitations": [
            "Oracle checks are sparse. Hash and finiteness checks cover complete arrays.",
            "Resolve uses captured reduced guides and OIDN output. OIDN is not modeled.",
            "Byte comparisons cover these poses only. No timing or image quality inference.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "finish", "dest"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    require(not args.dest.exists() and not args.dest.is_symlink(), "Choose a new report name")
    result = verify(args.parent, args.finish)
    text = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)
    with args.dest.open("x") as out:
        out.write(text + "\n")
    print(json.dumps(result["oracle"], sort_keys=True))


if __name__ == "__main__":
    main()
