"""Offline audit of independent Cycles reference stills for Leonardo IV.

Run python -m experiments.reference_iv PARENT OUTPUT DEST [--escalation].
PARENT holds the new control batches. OUTPUT contains forge/hero. DEST must be new.
The default checks cap64 and fixed 256. Escalation adds fixed 1024 at frame 96 only.

Capture separately for each SHOT (original, edit) and SEED (4021, 6043) with
python -m experiments.alloy_control OUTPUT/forge/hero/design SHOT PARENT/256-SEED-SHOT
BLENDER --height 1080 --frames 1,48,96 --samples 256 --seed SEED --adaptive 0
on one command line. For escalation change both 256s to 1024, use seeds 8069 and
10037 and pass --frames 96. This module never launches a renderer or selects a winner.
"""

import argparse
import json
import math
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
from statistics import fmean
from time import time_ns
from typing import NamedTuple

from PIL import ImageChops, ImageFile

from . import alloy_control, rescue_metric, take_metrics, witness_math, witness_runs
from .lathe_schema import require, unique
from .quota_record import pinned

ARCHIVE = Path(__file__).resolve().parents[1] / "evidence/77-priority/priority-6-2.json"
ARCHIVE_SHA256 = "3912b4c647d47251d884b5f19fa85e1b7242ad841a4d6baae4c76e0d85162be6"
SHOTS = ("original", "edit")
SEEDS = {64: (101, 211), 256: (4021, 6043), 1024: (8069, 10037)}
FRAMES = {64: (1, 48, 96), 256: (1, 48, 96), 1024: (96,)}
SIZE = (1920, 1080)
BLOCK = take_metrics._BLOCK
LIMITS = {**take_metrics._LIMITS, "min_block_ssim": take_metrics._LIMITS["min_ssim"]}
FIELDS = {
    "max_luma_mae": "luma_mae",
    "max_rgb_mae": "rgb_mae",
    "max_tile_mae": "max_tile_mae",
    "max_temporal_mae": "temporal_mae",
    "min_ssim": "ssim",
    "min_block_ssim": "min_block_ssim",
}
PIPELINE = {
    "device": "GPU",
    "compute_device_type": "METAL",
    "use_animated_seed": False,
    "denoiser": "OPENIMAGEDENOISE",
    "denoising_use_gpu": True,
    "pixel_filter_type": "BOX",
    "use_persistent_data": True,
    "bounces": {"max_bounces": 3, "diffuse_bounces": 1, "glossy_bounces": 2},
    "view": "AgX",
    "look": "AgX - Medium High Contrast",
    "camera": "Track",
}


class Case(NamedTuple):
    level: int
    shot: str
    seed: int
    folder: Path


def plan(parent: Path, output: Path, escalation=False):
    """The only allowed control runs, including both seeds for every selected setting."""
    for level in (64, 256, 1024) if escalation else (64, 256):
        for shot, seed in product(SHOTS, SEEDS[level]):
            folder = (
                output / "forge/hero" / f"seed{seed}{shot}"
                if level == 64
                else parent / f"{level}-{seed}-{shot}"
            )
            yield Case(level, shot, seed, folder)


def _inputs(design):
    """Pin the project and audit identity as well as the archived seed-to-frame mapping."""
    raw = ARCHIVE.read_bytes()
    require(sha256(raw).hexdigest() == ARCHIVE_SHA256, "Changed reference manifest")
    study = json.loads(raw, object_pairs_hook=unique)
    require(study["settings"]["reference_seeds"] == list(SEEDS[64]), "Wrong control order")
    sources = {shot: alloy_control.inputs(design, shot) for shot in SHOTS}
    # Only design fingerprints from the public manifest. No candidate pixels or scores.
    for binding in study["results"]["uniform"]:
        shot = binding["shot"]
        require(
            sources[shot]["project"] == binding["project"]
            and sources[shot]["audit_sha256"] == binding["code"][shot + "-report.json"],
            "Unrecognized Hero project or audit",
        )
    pins = {
        (shot, seed, frame): value
        for shot, frame in product(SHOTS, FRAMES[64])
        for seed, value in zip(SEEDS[64], study["reference_sha256"][f"{shot}-{frame}"], strict=True)
    }
    return sources, pins


def _files(case, design):
    """Verify the receipt sequence, including the one-frame escalation layout."""
    folder = case.folder
    names = [f"frame_{f:04d}.png" for f in FRAMES[case.level]]
    require(folder.is_dir() and not folder.is_symlink(), "Invalid control directory")
    require(
        {p.name for p in folder.iterdir() if p.suffix.lower() == ".png"} == set(names),
        "Unexpected control frames",
    )
    times = [
        max(
            (design / (case.shot + suffix)).stat().st_mtime_ns
            for suffix in (".blend", ".json", "-report.json", "-report.measured.json")
        )
    ]
    for name in ("job.json", *names, "worker.json", "result.json"):
        path = folder / name
        require(path.is_file() and not path.is_symlink(), "Expected regular control file")
        times.append(path.stat().st_mtime_ns)
    require(times == sorted(times) and times[-1] <= time_ns(), "Inconsistent control timestamps")


def _nonnegative(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def _receipt(case, source, pins):
    """Rebuild the expected job independently, then reconcile worker, file hashes and result."""
    level, shot, seed, folder = case
    recorded = witness_runs._read(folder / "job.json")
    # alloy_control.run can receive integer zero, while the CLI parses it as 0.0.
    adaptive = recorded.get("adaptive")
    require(
        _nonnegative(adaptive) and adaptive == (0.02 if level == 64 else 0),
        "Unexpected adaptive threshold",
    )
    job = {
        **source,
        "backend": "cycles",
        "size": list(SIZE),
        "frames": list(FRAMES[level]),
        "samples": level,
        "seed": seed,
        "adaptive": adaptive,
        "denoise": True,
    }
    witness_runs._match(recorded, {**job, "dest": str(folder.resolve())}, "job.json")
    raw_result = (folder / "result.json").read_bytes()
    result = json.loads(raw_result, object_pairs_hook=unique)
    witness_runs._check_times(folder, result)
    worker = result["worker"]
    require(
        _nonnegative(worker["cpu_s"])
        and type(worker["peak_rss_bytes"]) is int
        and worker["peak_rss_bytes"] > 0,
        "Invalid worker resources",
    )
    checked = alloy_control.verify(folder, job, worker)
    expected = {**job, **PIPELINE, "use_adaptive_sampling": level == 64}
    require(
        checked.keys() == {*expected, "blender", "devices", "dither_intensity", "writes", "worker"},
        "Unexpected control pipeline fields",
    )
    witness_runs._match({k: checked[k] for k in expected}, expected, "pipeline")
    require(
        _nonnegative(checked["dither_intensity"]) and checked["dither_intensity"] == 0,
        "Invalid dither",
    )
    checked.update(driver_cpu_s=result["driver_cpu_s"], wall_s=result["wall_s"])
    witness_runs._match(result, checked, "result.json")
    version, devices = checked["blender"], checked["devices"]
    require(
        isinstance(version, str)
        and version.strip()
        and isinstance(devices, list)
        and devices
        and all(isinstance(s, str) and s.strip() for s in devices),
        "Invalid worker identity",
    )
    writes = []
    for frame, w in zip(FRAMES[level], checked["writes"], strict=True):
        require(type(w["frame"]) is int and w["frame"] == frame, "Wrong frame identity")
        if level == 64:
            require(w["sha256"] == pins[shot, seed, frame], "Changed cap64 frame")
        writes.append({"frame": frame, "sha256": w["sha256"], "seconds": w["seconds"]})
    # Never export job destinations, free-form device names, logs or raw worker dictionaries.
    public = {
        "shot": shot,
        "samples": level,
        "seed": seed,
        "adaptive": job["adaptive"],
        "writes": writes,
        "wall_s": checked["wall_s"],
        "driver_cpu_s": checked["driver_cpu_s"],
        "worker_wall_s": worker["wall_s"],
        "worker_cpu_s": worker["cpu_s"],
        "peak_rss_bytes": worker["peak_rss_bytes"],
        "receipt_sha256": sha256(raw_result).hexdigest(),
    }
    return (version, tuple(devices)), public


def _verify(parent, output, escalation):
    design = output / "forge/hero/design"
    sources, pins = _inputs(design)
    runs, images, identities, files = [], {}, set(), set()
    for case in plan(parent, output, escalation):
        _files(case, design)
        identity, record = _receipt(case, sources[case.shot], pins)
        identities.add(identity)
        require(len(identities) == 1, "Mixed Blender versions or device sets")
        runs.append(record)
        for w in record["writes"]:
            path = case.folder / f"frame_{w['frame']:04d}.png"
            stat = path.stat()
            file_id = stat.st_dev, stat.st_ino
            require(file_id not in files, "Reused control file")
            files.add(file_id)
            images[case.level, case.shot, w["frame"], case.seed] = path, w["sha256"]
    return sources, runs, images


class Pair(NamedTuple):
    row: dict
    scores: list[float]
    bad: set[int]
    tiles: set[int]
    sse: int


def _measure(frame, a, b):
    """Use the existing still metrics and rounded per-channel means, including edge blocks."""
    row, _ = take_metrics._measure(frame, a, b, None)
    tiles = ImageChops.difference(a, b).reduce(BLOCK).tobytes()
    return row, rescue_metric.scores(a, b), tiles, witness_math._squared_error(a, b)


def _pair(frame, a, b):
    """Apply the five spatial gates. The temporal measurement is always absent."""
    row, scores, tiles, sse = _measure(frame, a, b)
    require(len(tiles) == 3 * len(scores) and len(scores) > 0, "Invalid block grid")
    bad = {i for i, x in enumerate(scores) if x < LIMITS["min_block_ssim"]}
    hot = {
        i
        for i in range(len(scores))
        if max(tiles[3 * i : 3 * i + 3]) / 255 > LIMITS["max_tile_mae"]
    }
    gates = {}
    for gate, field in FIELDS.items():
        v = row[field]
        if gate == "max_temporal_mae":
            require(v is None, "Unexpected temporal measurement")
            gates[gate] = None
        else:
            require(math.isfinite(v), "Nonfinite measurement")
            gates[gate] = v >= LIMITS[gate] if gate.startswith("min_") else v <= LIMITS[gate]
    require(
        len(scores) == math.ceil(a.width / BLOCK) * math.ceil(a.height / BLOCK)
        and all(math.isfinite(x) for x in scores)
        and math.isclose(min(scores), row["min_block_ssim"], abs_tol=1e-12)
        and bool(bad) != gates["min_block_ssim"]
        and bool(hot) != gates["max_tile_mae"],
        "Inconsistent block measurement",
    )
    row.update(
        blocks=len(scores),
        disagreements=len(bad),
        high_mae_tiles=len(hot),
        block_ssim_p01=sorted(scores)[(len(scores) - 1) // 100],
        mse=sse / (a.width * a.height * 3 * 255**2),
        gates=gates,
        spatial_passed=False not in gates.values(),
    )
    return Pair(row, scores, bad, hot, sse)


def mean_shift(within_a, within_b, cross, pixels):
    """Estimate squared distance of two setting means in normalized displayed RGB.

    Each argument contains integer sums of squared RGB8 differences. For independent
    seeds with a common mean within each setting, the expected cross MSE is the
    squared mean shift plus each setting's variance. Each within-pair MSE estimates
    twice its variance. Subtract in integers before scaling. No pixel independence
    is needed. A negative estimate is possible and is retained.
    """
    if len(cross) != 4 or type(pixels) is not int or pixels <= 0:
        raise ValueError("Expected four cross comparisons and positive pixel count")
    scale = pixels * 3 * 255**2
    require(
        all(type(x) is int and 0 <= x <= scale for x in (within_a, within_b, *cross)),
        "Invalid sum of squared errors",
    )
    return (sum(cross) - 2 * (within_a + within_b)) / (4 * scale)


def _movement(before, after):
    return {
        "wins": len(before - after),
        "new": len(after - before),
        "unresolved": len(before & after),
        "union": len(before | after),
    }


def _worst(indices, pairs, size):
    """Least similar even under the best of the specified comparisons. Break ties by raster."""
    if not indices:
        return None
    score, i = min((max(p.scores[i] for p in pairs), i) for i in indices)
    return {"best_ssim": score, "xyxy": take_metrics._box(i, size)}


def _change(frame, levels, pictures, pairs):
    lo, hi = levels
    a, b = pairs[lo], pairs[hi]
    size = pictures[lo, SEEDS[lo][0]].size
    cross = {
        (x, y): _pair(frame, pictures[lo, x], pictures[hi, y])
        for x, y in product(SEEDS[lo], SEEDS[hi])
    }
    persistent = set.intersection(*(p.bad for p in cross.values()))
    any_bad = set.union(*(p.bad for p in cross.values()))
    stable_shift = persistent - a.bad - b.bad
    return {
        **_movement(a.bad, b.bad),
        "high_mae_tiles": _movement(a.tiles, b.tiles),
        "worst_unresolved": _worst(a.bad & b.bad, (a, b), size),
        "delta_disagreements": len(b.bad) - len(a.bad),
        "delta": {k: None if a.row[k] is None else b.row[k] - a.row[k] for k in FIELDS.values()},
        "cross": [{"seeds": list(seeds), **p.row} for seeds, p in cross.items()],
        "cross_any": len(any_bad),
        "cross_partial_indices": sorted(any_bad - persistent),
        "cross_all": len(persistent),
        "cross_all_indices": sorted(persistent),
        "cross_all_within_agreement": len(stable_shift),
        "worst_shift": _worst(stable_shift, cross.values(), size),
        "mean_cross_mse": fmean(p.row["mse"] for p in cross.values()),
        "signed_mean_shift_mse": mean_shift(
            a.sse, b.sse, [p.sse for p in cross.values()], math.prod(size)
        ),
    }


def _pose(images, shot, frame, levels):
    """Load only one matched pose. Every decoded image is bound to its checked receipt."""
    pictures = {
        (level, seed): pinned(*images[level, shot, frame, seed], size=SIZE)
        for level in levels
        for seed in SEEDS[level]
    }
    pairs = {
        level: _pair(frame, *(pictures[level, seed] for seed in SEEDS[level])) for level in levels
    }
    return {
        "shot": shot,
        "frame": frame,
        "within": {
            str(level): {
                **p.row,
                "variance_estimate": p.row["mse"] / 2,
                "disagreement_indices": sorted(p.bad),
                "high_mae_indices": sorted(p.tiles),
            }
            for level, p in pairs.items()
        },
        "changes": {
            f"{lo}_to_{hi}": _change(frame, (lo, hi), pictures, pairs)
            for lo, hi in combinations(levels, 2)
        },
        "unresolved_all_levels": sorted(set.intersection(*(p.bad for p in pairs.values()))),
    }


def _worst_gates(rows):
    result = {}
    for gate, field in FIELDS.items():
        if field == "temporal_mae":
            result[gate] = None
            continue
        choose = min if gate.startswith("min_") else max
        w = choose(rows, key=lambda r: r[field])
        record = {"shot": w["shot"], "frame": w["frame"], "value": w[field]}
        if field == "min_block_ssim":
            record["xyxy"] = w["min_block_xyxy"]
        if field == "max_tile_mae":
            record.update(xyxy=w["worst_tile_xyxy"], channel=w["worst_tile_channel"])
        if "seeds" in w:
            record["seeds"] = w["seeds"]
        result[gate] = record
    return result


def _aggregate(rows):
    """Each row is one frame pair. Cross-setting rows share images and are correlated."""
    total = sum(r["blocks"] for r in rows)
    bad = sum(r["disagreements"] for r in rows)
    return {
        "pairs": len(rows),
        "blocks": total,
        "disagreements": bad,
        "disagreement_fraction": bad / total,
        "high_mae_tiles": sum(r["high_mae_tiles"] for r in rows),
        "failed_pairs": sum(not r["spatial_passed"] for r in rows),
        "gate_failures": {
            k: None if k == "max_temporal_mae" else sum(not r["gates"][k] for r in rows)
            for k in FIELDS
        },
        "mean": {k: fmean(r[k] for r in rows) for k in ("luma_mae", "rgb_mae", "ssim", "mse")},
        "worst": _worst_gates(rows),
    }


def _summarize(level, poses, runs):
    rows = [
        {"shot": p["shot"], **p["within"][str(level)]} for p in poses if str(level) in p["within"]
    ]
    batches = [r for r in runs if r["samples"] == level]
    return {
        **_aggregate(rows),
        "seeds": list(SEEDS[level]),
        "frames": list(FRAMES[level]),
        "adaptive": batches[0]["adaptive"],
        "failed_poses": [[r["shot"], r["frame"]] for r in rows if not r["spatial_passed"]],
        "sum_wall_s": math.fsum(r["wall_s"] for r in batches),
        "sum_render_s": math.fsum(w["seconds"] for r in batches for w in r["writes"]),
        "max_worker_rss_bytes": max(r["peak_rss_bytes"] for r in batches),
    }


def _changes(key, poses):
    """Compare only the common poses, including frame 96 alone for escalation."""
    matched = [p for p in poses if key in p["changes"]]
    rows = [p["changes"][key] for p in matched]
    cross = [{"shot": p["shot"], **r} for p in matched for r in p["changes"][key]["cross"]]
    lo, hi = key.split("_to_")
    movement = ("wins", "new", "unresolved", "union")
    return {
        "poses": len(rows),
        "matched_blocks": sum(p["within"][lo]["blocks"] for p in matched),
        "matched_disagreements": {
            n: sum(p["within"][n]["disagreements"] for p in matched) for n in (lo, hi)
        },
        "mean_delta": {
            k: None if k == "temporal_mae" else fmean(r["delta"][k] for r in rows)
            for k in FIELDS.values()
        },
        **{
            k: sum(r[k] for r in rows)
            for k in (
                *movement,
                "delta_disagreements",
                "cross_any",
                "cross_all",
                "cross_all_within_agreement",
            )
        },
        "high_mae_tiles": {k: sum(r["high_mae_tiles"][k] for r in rows) for k in movement},
        "fewer": sum(r["delta_disagreements"] < 0 for r in rows),
        "more": sum(r["delta_disagreements"] > 0 for r in rows),
        "unchanged": sum(r["delta_disagreements"] == 0 for r in rows),
        "signed_mean_shift_mse": fmean(r["signed_mean_shift_mse"] for r in rows),
        "cross": _aggregate(cross),
    }


def audit(parent: Path, output: Path, *, escalation=False) -> dict:
    """Return a sanitized report. Failure of a spatial gate is data, never a missing run."""
    require(not ImageFile.LOAD_TRUNCATED_IMAGES, "Disable truncated image loading")
    sources, runs, images = _verify(parent, output, escalation)
    levels = (64, 256, 1024) if escalation else (64, 256)
    poses = [
        _pose(images, shot, frame, [n for n in levels if frame in FRAMES[n]])
        for shot, frame in product(SHOTS, FRAMES[64])
    ]
    summary = {str(n): _summarize(n, poses, runs) for n in levels}
    return {
        "schema": "reference-iv/1",
        "scope": "Reference stills only. No candidates, substitution or delivery verdict.",
        "speed_credit": False,
        "protocol_passed": None,
        "references_frozen": False,
        "escalation": escalation,
        "any_failure_256": bool(summary["256"]["failed_pairs"]),
        "archive_sha256": ARCHIVE_SHA256,
        "sources": sources,
        "pipeline": {
            **PIPELINE,
            "backend": "cycles",
            "denoise": True,
            "dither_intensity": 0,
            "size": list(SIZE),
            "same_version_and_devices": True,
        },
        "thresholds": dict(LIMITS),
        "grid": {
            "block_side": BLOCK,
            "columns": math.ceil(SIZE[0] / BLOCK),
            "rows": math.ceil(SIZE[1] / BLOCK),
            "locations": "Zero-based raster indices. Pixel xyxy is half-open and clipped.",
        },
        "interpretation": {
            "disagreement": "Luma block SSIM below 0.92. RGB tile failures are separate.",
            "changes": "On the same shot and frame, wins clear, new appear and unresolved persist.",
            "delta": "Higher setting minus lower on matched within-setting seed pairs.",
            "cross_all": "Block fails all four lower versus higher seed pairs.",
            "cross_partial_indices": "Locations failing one to three of the four cross pairs.",
            "cross_all_within_agreement": "Cross-all failures passing both within-setting pairs.",
            "variance_estimate": "Half the within-setting RGB MSE in normalized display codes.",
            "signed_mean_shift_mse": "Mean cross MSE minus both variance estimates, signed.",
            "runtime": "Recorded control cost only. Summed batch wall times may overlap.",
        },
        "limits": [
            "Mean-shift estimation assumes independent seeds with equal means within each setting.",
            "Two seeds per setting. Cross pairs reuse images. Blocks and poses are correlated.",
            "No confidence or population claim. AgX and denoising may hide shared errors.",
            "Adaptivity and cap both change from 64 to 256. Escalation covers frame 96 only.",
            "Receipts bind settings and bytes. No temporal or independent bias validation.",
        ],
        "runs": runs,
        "poses": poses,
        "summary": summary,
        "changes": {
            k: _changes(k, poses) for k in sorted({k for p in poses for k in p["changes"]})
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    for name in ("parent", "output", "dest"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--escalation", action="store_true", help="Also require both 1024 pairs")
    args = parser.parse_args(argv)
    require(not args.dest.exists() and not args.dest.is_symlink(), "Choose a fresh report name")
    report = audit(args.parent, args.output, escalation=args.escalation)
    data = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    with args.dest.open("x", encoding="utf-8") as stream:
        stream.write(data + "\n")


if __name__ == "__main__":
    main()
