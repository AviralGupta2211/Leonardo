"""Evaluate a frozen union of guard frames against a fourth seed.

The only inputs to selection are the three full, original takes used in study 1.
Seed 1229 is opened only by audit(), after selection and all rerenders.
"""

import argparse
from itertools import combinations
from pathlib import Path
from time import perf_counter

from experiments import dial_patch as policy
from experiments import dial_score as verify
from experiments import take_metrics
from experiments.meridian_convergence import digest, frame_name, write_json

TRAIN = (37, 193, 811)
TEST = 1229
SEEDS = (*TRAIN, TEST)


def select(report):
    cases = report["unchanged"]["comparisons"]
    if set(cases) != {f"{a}_vs_{b}" for a, b in verify._PAIRS}:
        raise ValueError("unexpected calibration pair")
    misses = set()
    targets = set()
    for case in cases.values():
        bad, guard = policy.choose(case["frame_metrics"])
        misses.update(bad)
        targets.update(guard)
    chosen = sorted(targets)
    if not chosen or len(chosen) > 24:
        raise ValueError("outside the sparse rerender budget")
    previous = report["target_frames"]
    if not set(previous).issubset(targets):
        raise ValueError("inconsistent first-round selection")
    return {
        "diagnostic_seeds": list(TRAIN),
        "holdout_seed": TEST,
        "failures": sorted(misses),
        "frames": chosen,
        "new_frames": {
            f"s{s}": [i for i in chosen if s not in policy.SEEDS or i not in previous]
            for s in SEEDS
        },
        "reused": previous,
    }


def run(root, project, blender):
    start = perf_counter()
    out = root / "union"
    out.mkdir()
    report = verify.score(root, project)
    selection = select(report)
    write_json(out / "selection.json", selection)
    timings = {}
    for seed in SEEDS:
        name = f"s{seed}"
        frames = selection["new_frames"][name]
        if frames:
            timings[name] = policy.rerender(blender, project, out / name, seed, frames)
    elapsed = perf_counter() - start
    write_json(
        out / "controller.json",
        {
            "process_wall_s": timings,
            "wall_s": elapsed,
            "selection_and_overhead_s": elapsed - sum(timings.values()),
        },
    )


def comparisons(originals, patches, apply):
    """Choose a resolution of every individual frame before decoding."""
    start = perf_counter()
    timeline = {}
    for seed in SEEDS:
        timeline[seed] = originals[seed].copy()
        if seed in apply:
            timeline[seed].update(patches[seed])
    pairs = list(combinations(SEEDS, 2))
    scores = {p: [] for p in pairs}
    previous = dict.fromkeys(pairs)
    for i in verify._FRAMES:
        name = frame_name(i)
        images = {}
        for seed, track in timeline.items():
            path, signature = track[name]
            if digest(path) != signature:
                raise ValueError("changed input")
            images[seed] = take_metrics._read(path, verify._SIZE)
        for a, b in pairs:
            row, previous[a, b] = take_metrics._measure(i, images[a], images[b], previous[a, b])
            scores[a, b].append(row)
    result = {}
    for (a, b), rows in scores.items():
        stats = take_metrics._summary(rows, verify._SIZE)
        # Worst scores and frame identities for each transition, with full replay.
        stats.pop("frame_metrics")
        stats["failed_frames"] = [r["frame"] for r in rows if verify._failed(r)]
        stats["local_floor_by_frame"] = [r["min_block_ssim"] for r in rows]
        result[f"s{a}_vs_s{b}"] = stats
    return {
        "pairs": result,
        "passed": all(r["protocol_passed"] for r in result.values()),
        "ordered_sha256": {
            f"s{s}": verify._digest(h for _, h in track.values()) for s, track in timeline.items()
        },
        "wall_s": perf_counter() - start,
    }


def next_frames(arm, used):
    missed = {i for record in arm["pairs"].values() for i in record["failed_frames"]}
    return sorted(
        {i + j for i in missed for j in (-1, 0, 1) if 1 <= i + j <= 96 and i + j not in used}
    )


def audit(root, project, refit_blender=None):
    start = perf_counter()
    report = verify.score(root, project)
    selected = select(report)
    if selected != verify._read(root / "union" / "selection.json"):
        raise ValueError("selection no longer matches")
    bindings = {}
    paths = {}
    cost = 0
    hashes = set()

    def read(folder, seed, frames, partial=False):
        nonlocal cost
        key = f"s{seed}"
        path = folder / key if folder else Path(key)
        record = verify._verify(
            root / path, seed, frames, report["project_sha256"], bindings, patch=partial
        )
        cost += record["process_wall_s"]
        paths[str(path)] = record
        output = {}
        for name, signature in record["frame_sha256"].items():
            if signature in hashes:
                raise ValueError("duplicated source frame")
            hashes.add(signature)
            output[name] = (root / path / name, signature)
        return output

    originals = {}
    patches = {}
    for seed in SEEDS:
        originals[seed] = read(None, seed, verify._FRAMES)
        patches[seed] = {}
        if seed in policy.SEEDS and selected["reused"]:
            patches[seed].update(read(Path("patch"), seed, selected["reused"], True))
        new = selected["new_frames"][f"s{seed}"]
        if new:
            patches[seed].update(read(Path("union"), seed, new, True))
        if sorted(patches[seed]) != [frame_name(f) for f in selected["frames"]]:
            raise ValueError("incorrect patch timeline")
    if refit_blender is not None:
        # This final attempt has no hidden seed. Recompute from verified frames,
        # preserve the frozen outcome, and limit the cost to eight new times per seed.
        prior = comparisons(originals, patches, SEEDS)
        new_frames = next_frames(prior, selected["frames"])
        if not new_frames or len(new_frames) > 8:
            raise ValueError("no eligible targeted refit")
        out = root / "refit"
        out.mkdir()
        write_json(out / "frames.json", new_frames)
        earlier = cost
        for seed in SEEDS:
            policy.rerender(refit_blender, project, out / f"s{seed}", seed, new_frames)
            patches[seed].update(read(Path("refit"), seed, new_frames, True))
        after = comparisons(originals, patches, SEEDS)
        if digest(project) != report["project_sha256"]:
            raise ValueError("source changed")
        return {
            "scope": "Four development seeds, all inspected. No held-out result.",
            "project_sha256": report["project_sha256"],
            "additional_frames": new_frames,
            "extra_render_s": cost - earlier,
            "total_render_s": cost,
            "wall_s_including_render": perf_counter() - start,
            "before": prior,
            "after": after,
            "additional_receipts": {k: v for k, v in paths.items() if k.startswith("refit/")},
        }
    arms = {
        name: comparisons(originals, patches, arm)
        for name, arm in [("original", ()), ("tested_at_192", TRAIN), ("same_policy", SEEDS)]
    }
    return {
        "selection": selected,
        "project_sha256": report["project_sha256"],
        "device": bindings,
        "receipts": paths,
        "arms": arms,
        "total_render_s_including_round_one": cost,
        "audit_wall_s": perf_counter() - start,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("first", "run", "audit", "refit"))
    parser.add_argument("root", type=Path)
    parser.add_argument("project", type=Path)
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    root, project = args.root.resolve(), args.project.resolve()
    if args.action == "run":
        run(root, project, args.blender)
    elif args.action == "first":
        write_json(root / "report.json", verify.score(root, project))
    elif args.action == "refit":
        write_json(root / "refit" / "report.json", audit(root, project, args.blender))
    else:
        write_json(root / "union" / "report.json", audit(root, project))
