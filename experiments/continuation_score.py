"""Offline quality diagnostics for the fixed Hero continuation screen.

Run python -m experiments.continuation_score PARENT OUTPUT DEST. The bench checker
verifies every run and frame. Only poses with two pinned Witness controls are scored.
The resulting stills cannot establish temporal quality, delivery or speed.
"""

import argparse
import json
import math
from itertools import product
from pathlib import Path
from statistics import fmean

from . import continuation_quality as quality
from . import take_metrics
from .halo_run import digest
from .lathe_schema import require
from .priority_shader import COUNT
from .quota_record import SIZE

ARMS = ("full", "shallow", "uniform", "adaptive", "tiered", "extra")
SHOTS = ("original", "edit")
SEEDS = (37, 271)
FRAMES = (1, 47, 48, 49, 58, 59, 68, 69, 96)
PROBES = (1, 48, 96)
LIMITS = dict(quality._LIMITS)
FIELDS = {
    "max_luma_mae": "luma_mae",
    "max_rgb_mae": "rgb_mae",
    "max_tile_mae": "max_tile_mae",
    "max_temporal_mae": "temporal_mae",
    "min_ssim": "ssim",
    "min_block_ssim": "min_block_ssim",
}
ERRORS = ("signed_mse", "mse_xa", "mse_xb", "noise_floor")
COUNTS = ("failures_xa", "failures_xb", "failures_both", "failures_ab", "recurrent")
PAIRED = ("recurrent", "signed_mse", "peak_rgb8") + tuple(
    key for key in FIELDS if key != "max_temporal_mae"
)


def _inventory(checked):
    """Consume the entire checked plan before scoring, retaining only the frame pins."""
    expected = {
        f"{seed}-{shot}-{arm}": (seed, shot, arm) for seed, shot, arm in product(SEEDS, SHOTS, ARMS)
    }
    pins, bindings = {}, set()
    for run_id, receipt in checked:
        require(run_id in expected, "Unexpected or duplicate run")
        seed, shot, arm = expected.pop(run_id)
        require(
            receipt["scene"] == "hero"
            and receipt["name"] == shot
            and receipt["seed"] == seed
            and receipt["policy"] == ("shallow" if arm == "extra" else arm)
            and receipt["samples"] == (6 if arm == "extra" else 4)
            and receipt["size"] == list(SIZE)
            and receipt["frames"] == list(FRAMES),
            "Mixed quality cells",
        )
        bindings.add((receipt["build"], receipt["code"]["agx.png"]))
        writes = receipt["writes"]
        require([w["frame"] for w in writes] == list(FRAMES), "Incomplete frame grid")
        pins[run_id] = {w["frame"]: w["sha256"] for w in writes if w["frame"] in PROBES}
    require(not expected and len(bindings) == 1, "Missing runs or mixed build and display")
    return pins


def _gates(values):
    gates = {}
    for key, limit in LIMITS.items():
        value = values[key]
        if key == "max_temporal_mae":
            require(value is None, "Unexpected temporal measurement")
            gates[key] = None
        else:
            require(math.isfinite(value), "Nonfinite spatial metric")
            gates[key] = value >= limit if key.startswith("min_") else value <= limit
    return gates


def _spatial(item, frame):
    """Retain only scalar measurements and the six gate results for this comparison."""
    require(type(item["frame"]) is int and item["frame"] == frame, "Mismatched comparison frame")
    peak = item["peak_rgb8"]
    require(type(peak) is int and 0 <= peak <= 255, "Invalid RGB peak")
    values = {gate: item[field] for gate, field in FIELDS.items()}
    gates = _gates(values)
    require(gates == item["gates"], "Mismatched gate result")
    return {**{key: item[key] for key in FIELDS.values()}, "peak_rgb8": peak, "gates": gates}


def _extremes(rows):
    values = {}
    for key, field in FIELDS.items():
        if key == "max_temporal_mae":
            values[key] = None
        else:
            extreme = min if key.startswith("min_") else max
            values[key] = extreme(row[field] for row in rows)
    return {**values, "peak_rgb8": max(row["peak_rgb8"] for row in rows), "gates": _gates(values)}


def _cells(boxes, count):
    """Turn unique aligned half-open boxes, including the final 8-pixel row, into a set."""
    cells = set()
    for box in boxes:
        x, y, _, _ = box
        require(all(type(i) is int for i in box), "Invalid block coordinates")
        index = y // 16 * (SIZE[0] // 16) + x // 16
        require(0 <= index < COUNT and take_metrics._box(index, SIZE) == box, "Off-grid block")
        cells.add(index)
    require(len(cells) == len(boxes) == count, "Duplicate or missing blocks")
    return cells


def _probe(frame, seed, pin, row):
    """Split a comparison into public numeric fields and short-lived registered grids."""
    require(
        row["speed_credit"] is False
        and row["protocol_passed"] is None
        and not row["missing_references"]
        and row["thresholds"] == LIMITS
        and row["blocks"] == COUNT,
        "Invalid diagnostic or missing controls",
    )
    sides = {k: _spatial(row[k], frame) for k in ("a", "b")}
    require(all(math.isfinite(row[k]) for k in ERRORS), "Nonfinite paired error")
    require(
        all(type(row[k]) is int and 0 <= row[k] <= COUNT for k in COUNTS), "Invalid block count"
    )
    control = {
        "ab": _spatial(row["ab"], frame),
        "references_qualified": row["references_qualified"],
        "noise_floor": row["noise_floor"],
    }
    qualified = False not in control["ab"]["gates"].values()
    require(control["references_qualified"] is qualified, "Invalid reference qualification")
    disputed = _cells(row["disagreement_xyxy"], row["failures_ab"])
    failed = _cells(row["recurrent_xyxy"], row["recurrent"])
    require(
        disputed.isdisjoint(failed)
        and len(failed) == row["failures_both_with_agreement"]
        and len(failed) <= row["failures_both"] <= min(row["failures_xa"], row["failures_xb"])
        and row["failures_both"] - len(failed) <= len(disputed),
        "Inconsistent recurrent grid",
    )
    box, ssim = row["worst_recurrent_xyxy"], row["worst_recurrent_ssim"]
    if failed:
        require(
            box in row["recurrent_xyxy"]
            and math.isfinite(ssim)
            and ssim < LIMITS["min_block_ssim"],
            "Invalid worst recurrent block",
        )
    else:
        require(box is None and ssim is None, "Unexpected worst recurrent block")
    probe = {
        "seed": seed,
        "sha256": pin,
        **{k: row[k] for k in ERRORS + COUNTS},
        **sides,
        **_extremes(sides.values()),
        "worst_recurrent_xyxy": box,
        "worst_recurrent_ssim": ssim,
    }
    return probe, failed, disputed, control


def _delta(row, full):
    return {k: row[k] - full[k] for k in PAIRED}


def _changes(current, full):
    return {
        "wins": len(full - current),
        "losses": len(current - full),
        "retained": len(full & current),
    }


def _worst(rows):
    """Select the weakest per-seed recurrence, retaining its own half-open box."""
    worst = min(
        (r for r in rows if r["recurrent"]), key=lambda r: r["worst_recurrent_ssim"], default=None
    )
    if worst is None:
        return None
    return {
        "seed": worst["seed"],
        "ssim": worst["worst_recurrent_ssim"],
        "xyxy": worst["worst_recurrent_xyxy"],
    }


def _pose(shot, frame, rows, grids, disputed, full_rows, full_grids):
    for row, grid, base, prior in zip(rows, grids, full_rows, full_grids, strict=True):
        row["vs_full"] = {**_changes(grid, prior), "delta": _delta(row, base)}
    common, union = set.intersection(*grids), set.union(*grids)
    prior_common, prior_union = set.intersection(*full_grids), set.union(*full_grids)
    return {
        "shot": shot,
        "frame": frame,
        "seeds": rows,
        "recurrent_intersection": len(common),
        "recurrent_union": len(union),
        "disagreement_intersection": len(set.intersection(*disputed)),
        "disagreement_union": len(set.union(*disputed)),
        "worst_recurrent": _worst(rows),
        "vs_full": {
            "delta_intersection": len(common) - len(prior_common),
            "delta_union": len(union) - len(prior_union),
            "intersection_wins": len(prior_common - common),
            "intersection_losses": len(common - prior_common),
            "union_wins": len(prior_union - union),
            "union_losses": len(union - prior_union),
            # A win on both seeds needs a failure on both controls at each full seed
            # and no recurrence at either candidate seed. A changed intersection is weaker.
            "common_wins": len(prior_common - union),
            "common_losses": len(common - prior_union),
        },
    }


def _paired_counts(poses, key):
    """Count lower-error wins per matched seed, then same-direction wins on both seeds."""
    sign = -1 if key.startswith("min_") else 1
    pairs = [[sign * r["vs_full"]["delta"][key] for r in p["seeds"]] for p in poses]
    return {
        "wins": sum(x < 0 for pair in pairs for x in pair),
        "losses": sum(x > 0 for pair in pairs for x in pair),
        "ties": sum(x == 0 for pair in pairs for x in pair),
        "common_wins": sum(max(pair) < 0 for pair in pairs),
        "common_losses": sum(min(pair) > 0 for pair in pairs),
    }


def _pool(poses, full):
    rows = [r for p in poses for r in p["seeds"]]
    sides = [r[key] for r in rows for key in ("a", "b")]
    grids = (
        "recurrent_intersection",
        "recurrent_union",
        "disagreement_intersection",
        "disagreement_union",
    )
    worst = min(
        (p for p in poses if p["worst_recurrent"]),
        key=lambda p: p["worst_recurrent"]["ssim"],
        default=None,
    )
    summary = {
        "probes": len(rows),
        "seed_blocks": len(rows) * COUNT,
        "pose_blocks": len(poses) * COUNT,
        **{k: fmean(r[k] for r in rows) for k in ERRORS},
        **{k: sum(r[k] for r in rows) for k in COUNTS},
        **{k: sum(p[k] for p in poses) for k in grids},
        **_extremes(sides),
        "worst_recurrent": None
        if worst is None
        else {
            "shot": worst["shot"],
            "frame": worst["frame"],
            **worst["worst_recurrent"],
        },
    }
    summary["vs_full"] = {
        **{k: sum(r["vs_full"][k] for r in rows) for k in ("wins", "losses", "retained")},
        **{k: sum(p["vs_full"][k] for p in poses) for k in poses[0]["vs_full"]},
        "delta": _delta(summary, full if full is not None else summary),
        "paired_counts": {k: _paired_counts(poses, k) for k in PAIRED},
    }
    return summary


def score(parent: Path, output: Path) -> dict:
    """Validate 24 runs, then compare one pose at a time and discard its block sets."""
    from .continuation_bench import checked

    pins = _inventory(checked(parent, output / "finish"))
    controls, results = [], {arm: [] for arm in ARMS}
    for shot, frame in product(SHOTS, PROBES):
        paths = quality.references(output, shot, frame)
        hashes = [digest(path) for path in paths]
        control = disagreement = None
        for arm in ARMS:
            rows, grids, disputed = [], [], []
            for seed in SEEDS:
                run_id = f"{seed}-{shot}-{arm}"
                path = parent / run_id / f"frame_{frame:04d}.png"
                pin = pins[run_id][frame]
                row, failed, ab, ref = _probe(frame, seed, pin, quality.compare(path, *paths))
                require(digest(path) == pin, "Candidate changed after receipt verification")
                row["run_id"] = run_id
                if control is None:
                    control, disagreement = ref, ab
                    controls.append(
                        {
                            "shot": shot,
                            "frame": frame,
                            "sha256": hashes,
                            "disagreement": len(ab),
                            **ref,
                        }
                    )
                require(ref == control and ab == disagreement, "Mixed reference controls")
                rows.append(row)
                grids.append(failed)
                disputed.append(ab)
            if arm == "full":
                full_rows, full_grids = rows, grids
            results[arm].append(_pose(shot, frame, rows, grids, disputed, full_rows, full_grids))
        require([digest(path) for path in paths] == hashes, "Controls changed during scoring")
    summary = {}
    for arm, poses in results.items():
        summary[arm] = _pool(poses, summary.get("full"))
    return {
        "schema": "continuation-quality/1",
        "protocol_passed": None,
        "speed_credit": False,
        "includes_final_delivery": False,
        "scope": "Paired development stills only. No temporal or delivery verdict.",
        "settings": {
            "scene": "hero",
            "size": list(SIZE),
            "seeds": list(SEEDS),
            "samples": {arm: 6 if arm == "extra" else 4 for arm in ARMS},
            "policy": {arm: "shallow" if arm == "extra" else arm for arm in ARMS},
            "reference_seeds": [101, 211],
            "frames": list(FRAMES),
            "reference_frames": list(PROBES),
            "unscored_frames": sorted(set(FRAMES) - set(PROBES)),
            "block_side": take_metrics._BLOCK,
            "blocks_per_frame": COUNT,
            "thresholds": dict(LIMITS),
        },
        "units": {
            "controls": "A and B are Witness seeds 101 and 211 at the same shot and frame.",
            "recurrent": "Fails both SSIM comparisons where the controls agree.",
            "disagreement": "The two controls fail the block SSIM floor against one another.",
            "counts": "Seed counts sum over 12 probes. Intersections and unions sum over 6 poses.",
            "pooling": "Mean MSE and noise floor. Spatial extremes over both controls and seeds.",
            "delta": "Arm minus full at matched shot, frame and seed, or pooled minus pooled.",
            "wins": "Full recurrent, arm clear. Losses reverse this. Common requires both seeds.",
            "intersection_wins": "Removed from the two-seed intersection, possibly on one seed.",
            "union_wins": "Removed from the two-seed union, possibly a one-seed failure.",
            "paired_counts": "Metric wins per probe. Common counts require both seeds at a pose.",
            "worst_recurrent": "Minimum better-of-two SSIM over seeds. Half-open pixel xyxy.",
        },
        "controls": controls,
        "summary": summary,
        "results": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "output", "dest"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(argv)
    require(not args.dest.exists(), "Choose a new report name")
    data = score(args.parent, args.output)
    text = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))
    with args.dest.open("x", encoding="utf-8") as stream:
        stream.write(text + "\n")


if __name__ == "__main__":
    main()
