"""Paired fixed-depth and conditionally truncated Metal trials. No reference in the trace."""

import argparse
import json
from itertools import product
from pathlib import Path
from statistics import fmean

from . import continuation_ladder as ladder
from . import continuation_quality as quality
from . import continuation_score as score
from . import lobe_run
from .halo_run import digest
from .lathe_schema import require

POLICIES = ("full", "deep", "two", "budget")
SAMPLES = (4, 8, 16)
SHOTS = ("original", "edit")
SEEDS = (37, 271)
FRAMES = (1, 48, 96)


def plan():
    pairs = []
    for n in SAMPLES:
        for i, p in enumerate(POLICIES):
            for shot in SHOTS if i % 2 == 0 else SHOTS[::-1]:
                pairs.append((p, n, shot))
    for seed, items in zip(SEEDS, (pairs, pairs[::-1]), strict=True):
        for policy, n, shot in items:
            yield (
                f"lobe-{seed}-{shot}-{policy}{n}",
                {
                    "policy": policy,
                    "name": shot,
                    "seed": seed,
                    "samples": n,
                    "selected": "1,48,96",
                },
            )


def capture(parent, finish):
    for tag, _ in plan():
        require(
            not (parent / tag).exists() and not (parent / tag).is_symlink(), "Existing study run"
        )
    for tag, kwargs in plan():
        lobe_run.run(parent, finish, tag, **kwargs)


def collect(parent, finish):
    cells, runs = {}, []
    devices, builds = set(), set()
    for tag, kwargs in plan():
        r = lobe_run.receipt(parent, finish, tag, **kwargs)
        builds.add(r["build"])
        for w in r["writes"]:
            devices.add(w["worker"]["device"])
            key = r["samples"], r["policy"], r["name"], w["frame"], r["seed"]
            require(key not in cells, "Repeated study cell")
            cells[key] = tag, w
        runs.append({"run_id": tag, "receipt": r, "sha256": digest(parent / tag / "result.json")})
    require(
        len(builds) == len(devices) == 1
        and set(cells) == set(product(SAMPLES, POLICIES, SHOTS, FRAMES, SEEDS)),
        "Incomplete or mixed panel",
    )
    return cells, runs


def panel(parent, output, cells, n, shot, frame):
    paths = quality.references(output, shot, frame)
    hashes = [digest(p) for p in paths]
    results = {}
    prior = None
    for policy in POLICIES:
        probes = []
        for seed in SEEDS:
            base = cells[n, "full", shot, frame, seed][1]
            tag, w = cells[n, policy, shot, frame, seed]
            png = parent / tag / f"frame_{frame:04d}.png"
            scorecard = quality.compare(png, *paths)
            require(digest(png) == w["sha256"], "Changed image")
            record, failed, disputed, control = score._probe(frame, seed, w["sha256"], scorecard)
            record["run_id"] = tag
            record["stages"] = {k: w["worker"][k] for k in ladder.STAGES}
            record["stage_delta"] = {k: w["worker"][k] - base["worker"][k] for k in ladder.STAGES}
            probes.append((record, failed, disputed, control))
        rows, failures, masks, controls = zip(*probes, strict=True)
        if prior is None:
            prior = rows, failures, masks[0], controls[0]
        require(
            all(m == prior[2] for m in masks) and all(c == prior[3] for c in controls),
            "Unstable control",
        )
        results[policy] = score._pose(shot, frame, list(rows), failures, masks, prior[0], prior[1])
    require([digest(p) for p in paths] == hashes, "Changed development control")
    return results, {
        "name": shot,
        "frame": frame,
        "sha256": hashes,
        "disagreement": len(prior[2]),
        **prior[3],
    }


def evaluate(parent, output):
    cells, runs = collect(parent, output / "finish")
    controls = {}
    studies = {}
    for n in SAMPLES:
        results = {p: [] for p in POLICIES}
        for shot, frame in product(SHOTS, FRAMES):
            poses, c = panel(parent, output, cells, n, shot, frame)
            require(controls.setdefault(f"{shot}-{frame}", c) == c, "Mixed references")
            for p in POLICIES:
                results[p].append(poses[p])
        summary = {}
        for p, poses in results.items():
            pool = score._pool(poses, summary.get("full"))
            example = [r for pose in poses for r in pose["seeds"]]
            pool["mean_stage_s"] = {
                k: fmean(r["stages"][k] for r in example) for k in ladder.STAGES
            }
            pool["total_s"] = sum(
                r["receipt"]["wall_s"]
                for r in runs
                if r["receipt"]["policy"] == p and r["receipt"]["samples"] == n
            )
            summary[p] = pool
        studies[n] = {"summary": summary, "results": results}
    return {
        "schema": "lobe-study/1",
        "speed_credit": False,
        "protocol_passed": None,
        "scope": "Six Hero stills per seed. Deltas versus full at the same primary count.",
        "thresholds": score.LIMITS,
        "controls": controls,
        "studies": studies,
        "runs": runs,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("parent", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("--capture", action="store_true")
    args = p.parse_args()
    require(not args.report.exists(), "Existing output")
    if args.capture:
        capture(args.parent, args.output / "finish")
    document = evaluate(args.parent, args.output)
    with args.report.open("x") as f:
        json.dump(document, f, sort_keys=True, separators=(",", ":"), allow_nan=False)
        f.write("\n")
