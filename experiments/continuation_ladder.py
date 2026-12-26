"""Experimental depth versus sample count on three pinned Hero poses.

The full4 arm reuses the original nine-frame batches. New batches contain only
frames 1, 48 and 96. The --capture flag runs those batches with raw probes off.
"""

import argparse
import json
from itertools import product
from pathlib import Path
from statistics import fmean

from . import continuation_bench as bench
from . import continuation_quality as quality
from . import continuation_run
from . import continuation_score as scoring
from . import continuation_verify as verify
from .halo_run import digest
from .lathe_schema import require

ARMS = {
    "deep4": ("deep", 4),
    "full8": ("full", 8),
    "deep8": ("deep", 8),
    "full16": ("full", 16),
    "deep16": ("deep", 16),
}
SEEDS = (37, 271)
SHOTS = ("original", "edit")
FRAMES = (1, 48, 96)
CONDITIONS = {"full4": ("full", 4), **ARMS}
STAGES = ("trace_s", "reconstruction_span_s", "display_s")


def plan():
    """Yield 20 batches of three frames. Reverse the entire order for the second seed."""
    pairs = [
        (arm, shot) for i, arm in enumerate(ARMS) for shot in (SHOTS if i % 2 == 0 else SHOTS[::-1])
    ]
    for seed, order in zip(SEEDS, (pairs, pairs[::-1]), strict=True):
        for arm, shot in order:
            policy, samples = ARMS[arm]
            yield (
                f"ladder-{seed}-{shot}-{arm}",
                {
                    "scene": "hero",
                    "name": shot,
                    "policy": policy,
                    "samples": samples,
                    "seed": seed,
                    "height": 1080,
                    "selected": ",".join(map(str, FRAMES)),
                    "stratum": 0,
                    "capture": False,
                },
            )


def capture(parent: Path, finish: Path) -> None:
    """Render only new ladder arms, refusing any existing run directory before starting."""
    jobs = list(plan())
    for run_id, _ in jobs:
        dest = parent / run_id
        require(not dest.exists() and not dest.is_symlink(), f"Existing ladder run: {run_id}")
    for run_id, settings in jobs:
        continuation_run.run(
            build=parent / "build", finish=finish, dest=parent / run_id, **settings
        )


def _receipts(parent, finish):
    """Validate the original screen once. Use only its four full4 batches as references."""
    screen = list(bench.checked(parent, finish))
    scoring._inventory(screen)
    original = dict(screen)
    for seed, shot in product(SEEDS, SHOTS):
        tag = f"{seed}-{shot}-full"
        yield "full4", tag, original[tag]

    for tag, spec in plan():
        receipt = verify.receipt(parent / tag, parent / "build", finish)
        bench.settings_valid(receipt, spec)
        baseline = original[f"{spec['seed']}-{spec['name']}-full"]
        # The fixed depths use the same shader, scene, display table and reconstruction.
        same = ("project", "triangles", "build", "code", "profile")
        require(all(receipt[k] == baseline[k] for k in same), "Ladder input differs from full4")
        yield tag.rsplit("-", 1)[1], tag, receipt


def _index(parent, finish):
    """Index by actual frame number. Frame 48 is third in full4 and second in the ladder."""
    runs, cells, devices = [], {}, set()
    for arm, tag, record in _receipts(parent, finish):
        policy, samples = CONDITIONS[arm]
        frames = scoring.FRAMES if arm == "full4" else FRAMES
        require(
            record["policy"] == policy
            and record["samples"] == samples
            and record["mode"] == (3 if policy == "deep" else 2)
            and record["capture"] is False
            and record["profile"] == 2
            and tuple(record["frames"]) == frames
            and tuple(w["frame"] for w in record["writes"]) == frames,
            "Unexpected ladder conditions or frames",
        )
        for w in record["writes"]:
            devices.add(w["worker"]["device"])
            if w["frame"] in FRAMES:
                key = arm, record["name"], record["seed"], w["frame"]
                require(key not in cells, "Duplicate ladder cell")
                cells[key] = tag, w
        runs.append(
            {
                "run_id": tag,
                "arm": arm,
                "sha256": digest(parent / tag / "result.json"),
                "receipt": record,
            }
        )
    require(len(devices) == 1, "Mixed ladder devices")
    require(set(cells) == set(product(CONDITIONS, SHOTS, SEEDS, FRAMES)), "Missing ladder cells")
    return runs, cells


def _measure(parent, pair, frame, seed, cell, baseline):
    tag, write = cell
    candidate = parent / tag / f"frame_{frame:04d}.png"
    comparison = quality.compare(candidate, *pair)
    pin = write["sha256"]
    require(digest(candidate) == pin, "Ladder candidate changed")
    row, failures, disputed, ref = scoring._probe(frame, seed, pin, comparison)
    stage = {key: write["worker"][key] for key in STAGES}
    row.update(
        run_id=tag,
        gpu_stages=stage,
        gpu_delta_vs_full4={k: stage[k] - baseline["worker"][k] for k in STAGES},
    )
    return row, failures, disputed, ref


def _panel(parent, output, cells, shot, frame):
    """Keep sets only for this pose. Require the same two controls throughout the panel."""
    pair = quality.references(output, shot, frame)
    pins = [digest(path) for path in pair]
    poses = {}
    for arm in CONDITIONS:
        samples = [
            _measure(
                parent,
                pair,
                frame,
                seed,
                cells[arm, shot, seed, frame],
                cells["full4", shot, seed, frame][1],
            )
            for seed in SEEDS
        ]
        rows, failures, disputed, controls = zip(*samples, strict=True)
        if arm == "full4":
            base_rows, base_failures = rows, failures
            ref, mask = controls[0], disputed[0]
        require(
            all(c == ref for c in controls) and all(d == mask for d in disputed),
            "Inconsistent ladder controls",
        )
        poses[arm] = scoring._pose(
            shot, frame, list(rows), failures, disputed, base_rows, base_failures
        )
    require([digest(path) for path in pair] == pins, "Ladder references changed")
    return {"shot": shot, "frame": frame, "sha256": pins, "disagreement": len(mask), **ref}, poses


def evaluate(parent: Path, output: Path) -> dict:
    """Score 60 new stills and the 12 matching old stills, with no further rendering."""
    runs, cells = _index(parent, output / "finish")
    controls, results = [], {arm: [] for arm in CONDITIONS}
    for shot, frame in product(SHOTS, FRAMES):
        control, poses = _panel(parent, output, cells, shot, frame)
        controls.append(control)
        for arm, pose in poses.items():
            results[arm].append(pose)

    summary = {}
    for arm, poses in results.items():
        item = summary[arm] = scoring._pool(poses, summary.get("full4"))
        rows = [row for pose in poses for row in pose["seeds"]]
        for field in ("gpu_stages", "gpu_delta_vs_full4"):
            item[f"mean_{field}"] = {k: fmean(r[field][k] for r in rows) for k in STAGES}

    return {
        "schema": "continuation-ladder/1",
        "scope": "Experimental Hero stills. No temporal, delivery or speed inference.",
        "speed_credit": False,
        "protocol_passed": None,
        "includes_final_delivery": False,
        "baseline": "full4",
        "settings": {
            "frames": list(FRAMES),
            "seeds": list(SEEDS),
            "shots": list(SHOTS),
            "reference_seeds": [101, 211],
            "thresholds": dict(scoring.LIMITS),
            "size": list(scoring.SIZE),
            "blocks_per_frame": scoring.COUNT,
            "arms": {
                arm: {
                    "policy": policy,
                    "mode": continuation_run.DEPTHS[policy],
                    "samples": samples,
                    "batch_size": len(scoring.FRAMES if arm == "full4" else FRAMES),
                    "batch_frames": list(scoring.FRAMES if arm == "full4" else FRAMES),
                }
                for arm, (policy, samples) in CONDITIONS.items()
            },
        },
        "units": {
            "gpu": "Matched GPU stages in seconds, including first frames. Batches differ in size.",
            "batches": "Prior full4 has nine frames. Each new batch has three. No wall comparison.",
            "vs_full": "Paired with full4 by shot, seed and frame. Deltas are arm minus full4.",
            "recurrent": "Both SSIM comparisons fail where the pinned controls agree.",
            "counts": "12 seed probes per arm. Unions and intersections sum over six poses.",
            "wins": "Full4 recurrent and candidate clear. Common wins require both seeds.",
            "pooling": "Mean errors and noise floor, worst spatial gates over both controls.",
        },
        "controls": controls,
        "results": results,
        "summary": summary,
        "runs": runs,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument(
        "--capture",
        action="store_true",
        help="Run the 20 fresh ladder batches before evaluating. No raw probes.",
    )
    args = parser.parse_args(argv)
    require(not args.dest.exists() and not args.dest.is_symlink(), "Choose a new report name")
    if args.capture:
        capture(args.parent, args.output / "finish")
    report = evaluate(args.parent, args.output)
    encoded = json.dumps(report, sort_keys=True, allow_nan=False, separators=(",", ":"))
    with args.dest.open("x", encoding="utf-8") as stream:
        stream.write(encoded + "\n")


if __name__ == "__main__":
    main()
