"""Serial, reversed-order transport screen. No film or speed acceptance credit."""

import argparse
import math
from pathlib import Path
from statistics import fmean, median

from . import continuation_run, continuation_verify
from .halo_run import digest, write
from .lathe_schema import require
from .lumen_run import frames

SELECTED = "1,47,48,49,58,59,68,69,96"
ARMS = ("shallow", "adaptive", "full", "tiered", "extra", "uniform")
SEEDS = (37, 271)
SHOTS = ("original", "edit")
SPANS = ("trace_s", "reconstruction_span_s", "display_s", "gpu_s", "pose_s", "wall_s")


def plan():
    """Reverse the entire first pass in the second. The coin is separate from the path seed."""
    pairs = [
        (a, shot) for i, a in enumerate(ARMS) for shot in (SHOTS if i % 2 == 0 else SHOTS[::-1])
    ]
    for seed, coin, order in zip(
        SEEDS, (3719924109, 1520873211), (pairs, pairs[::-1]), strict=True
    ):
        for arm, name in order:
            yield (
                f"{seed}-{name}-{arm}",
                {
                    "scene": "hero",
                    "name": name,
                    "selected": SELECTED,
                    "height": 1080,
                    "samples": 6 if arm == "extra" else 4,
                    "policy": "shallow" if arm == "extra" else arm,
                    "probability": 0.25 if arm in ("adaptive", "tiered") else 0.5,
                    "seed": seed,
                    "coin_seed": coin,
                    "stratum": 0,
                    "capture": False,
                },
            )


def run(parent, finish):
    jobs = list(plan())
    require(not any((parent / name).exists() for name, _ in jobs), "Use a fresh study directory")
    for name, settings in jobs:
        continuation_run.run(build=parent / "build", finish=finish, dest=parent / name, **settings)


def settings_valid(r, spec):
    direct = ("scene", "name", "samples", "policy", "seed", "stratum", "capture")
    simple = spec["policy"] in continuation_run.FIXED
    require(
        all(r[k] == spec[k] and type(r[k]) is type(spec[k]) for k in direct)
        and r["size"] == [1920, spec["height"]]
        and r["frames"] == frames(spec["selected"])
        and r["probability"] == (None if simple else spec["probability"])
        and r["coin_seed"] == (None if simple else spec["coin_seed"]),
        "Invalid experimental condition",
    )


def checked(parent, finish):
    """Bind every receipt to the same verified input for its shot, build, LUT and device."""
    identity = {}
    devices = set()
    for name, spec in plan():
        r = continuation_verify.receipt(parent / name, parent / "build", finish)
        settings_valid(r, spec)
        binding = r["project"], r["triangles"], r["build"], r["code"]["agx.png"]
        require(identity.setdefault(spec["name"], binding) == binding, "Mismatched input")
        devices.update(w["worker"]["device"] for w in r["writes"])
        require(len(devices) == 1, "Mixed or missing device")
        yield name, r


def costs(r):
    stages = [w["worker"] for w in r["writes"]]
    require(len(stages) > 1, "Need at least two samples")
    return {
        "batch_wall_s": r["wall_s"],
        "driver_setup_s": r["setup_s"],
        "worker_s": r["worker"]["wall_s"],
        "worker_setup_s": stages[0]["setup_s"],
        "cpu_s": r["worker"]["cpu_s"],
        "worker_rss_bytes": r["worker"]["peak_rss_bytes"],
        "png_cpu_wall_sum_s": sum(w["display_png_s"] for w in r["writes"]),
        "all_frames": {k: sum(w[k] for w in stages) for k in SPANS},
        "post_first_median": {k: median(w[k] for w in stages[1:]) for k in SPANS},
        "post_first_mean": {k: fmean(w[k] for w in stages[1:]) for k in SPANS},
    }


def timing(parent, finish):
    rows = []
    pooled = {}
    for name, r in checked(parent, finish):
        cost = costs(r)
        arm = name.split("-")[-1]
        pooled.setdefault(arm, []).append(cost)
        rows.append(
            {
                "run_id": name,
                "sha256": digest(parent / name / "result.json"),
                "cost": cost,
                "receipt": r,
            }
        )
    summary = {}
    for arm, values in pooled.items():
        count = len(values) * len(frames(SELECTED))
        require(count == 36, "Unbalanced study")
        summary[arm] = {
            "frame_count": count,
            "batch_wall_per_frame_s": math.fsum(c["batch_wall_s"] for c in values) / count,
            "post_first_per_frame_s": {
                k: fmean(v["post_first_mean"][k] for v in values) for k in SPANS
            },
            "all_per_frame_s": {
                k: math.fsum(v["all_frames"][k] for v in values) / count for k in SPANS
            },
        }
    return {
        "schema": "continuation-timing/1",
        "speed_credit": False,
        "includes_final_delivery": False,
        "summary": summary,
        "runs": rows,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("parent", type=Path)
    p.add_argument("finish", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("--verify-only", action="store_true")
    args = p.parse_args()
    require(not args.report.exists(), "Choose a new report name")
    if not args.verify_only:
        run(args.parent, args.finish)
    write(args.report, timing(args.parent, args.finish))
