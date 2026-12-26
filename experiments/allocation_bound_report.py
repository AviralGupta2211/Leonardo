"""Can perfect allocation alone close the gap on the frozen 4/8/16 ladder?

The unit of cost is a primary sample. A block here is a selection of a score from
a complete, already denoised render. No spatial stitching or cost inference is valid.
"""

import argparse
import json
from hashlib import sha256
from itertools import product
from pathlib import Path

from . import allocation_bound as bound
from . import allocation_inputs as source
from .lathe_record import read
from .lathe_schema import require

SIZE = (1920, 1080)
SIDE = 16
LEVELS = (4, 8, 16)
CONTROLS = ("64", "2048")
PIXELS = tuple(
    min(SIDE, SIZE[0] - x) * min(SIDE, SIZE[1] - y)
    for y in range(0, SIZE[1], SIDE)
    for x in range(0, SIZE[0], SIDE)
)
CASES = tuple(product(("original", "edit"), (1, 48, 96), (37, 271)))
# Fixed across poses and seeds. Every raster cell gets one public, data-free key.
SHUFFLE = tuple(sorted(range(len(PIXELS)), key=lambda i: sha256(f"185/{i}".encode()).digest()))


def _encoded(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"


def _pins(values, count):
    require(
        type(values) is list
        and len(values) == count
        and all(
            type(v) is str and len(v) == 64 and all(c in "0123456789abcdef" for c in v)
            for v in values
        )
        and len(set(values)) == count,
        "Invalid or duplicated image pins",
    )


def _validate(doc):
    require(set(doc) == {"poses", "runs"}, "Unexpected allocation fields")
    runs = doc["runs"]
    require(type(runs) is list and type(doc["poses"]) is list, "Wrong allocation lists")
    require(
        all(set(r) == {"arm", "run_id", "sha256"} for r in runs),
        "Extra receipt fields",
    )
    tags = {
        ((f"{seed}-{shot}-full" if n == 4 else f"ladder-{seed}-{shot}-full{n}"), f"full{n}")
        for shot, _, seed in CASES
        for n in LEVELS
    }
    require(
        len(runs) == 12 and {(r["run_id"], r["arm"]) for r in runs} == tags,
        "Wrong receipt inventory",
    )
    _pins([r["sha256"] for r in runs], len(runs))
    index = {}
    images = set()
    pose_keys = {
        "shot",
        "frame",
        "seed",
        "pilot_seed",
        "pilot_sha256",
        "order",
        "candidate_sha256",
        "panels",
    }
    for row, key in zip(doc["poses"], CASES, strict=True):
        shot, frame, seed = key
        other = source.PILOT[seed]
        require(
            set(row) == pose_keys
            and all(type(row[k]) is int for k in ("frame", "seed", "pilot_seed"))
            and (row["shot"], row["frame"], row["seed"]) == key
            and row["pilot_seed"] == other
            and set(row["panels"]) == set(CONTROLS),
            "Wrong view, seed or reference set",
        )
        _pins(row["candidate_sha256"], 3)
        require(not images.intersection(row["candidate_sha256"]), "Candidate pin reused")
        images.update(row["candidate_sha256"])
        index[key] = row
    for (shot, frame, seed), row in index.items():
        partner = index[shot, frame, row["pilot_seed"]]
        require(
            partner["candidate_sha256"][0] == row["pilot_sha256"]
            and row["candidate_sha256"][0] != row["pilot_sha256"],
            "Pilot mismatch",
        )
        for level, panel in row["panels"].items():
            require(set(panel) == {"controls", "disputed", "failures"}, "Extra panel fields")
            other = partner["panels"][level]
            _pins(panel["controls"], 2)
            require(
                panel["controls"] == other["controls"]
                and panel["disputed"] == other["disputed"]
                and not set(panel["controls"]) & set(row["candidate_sha256"]),
                "Wrong controls",
            )
            if seed == 37:
                require(images.isdisjoint(panel["controls"]), "Cross-view control pin reused")
                images.update(panel["controls"])
            require(
                type(panel["failures"]) is list and len(panel["failures"]) == 3,
                "Expected 4/8/16 failures",
            )
            for ids in [panel["disputed"], *panel["failures"]]:
                require(
                    all(type(i) is int and 0 <= i < len(PIXELS) for i in ids)
                    and ids == sorted(set(ids)),
                    "Invalid block list",
                )
            require(
                all(set(panel["disputed"]).isdisjoint(f) for f in panel["failures"]),
                "Disputed block scored",
            )
        require(
            set(row["panels"]["64"]["controls"]).isdisjoint(row["panels"]["2048"]["controls"]),
            "Reference pair reused",
        )


def _choice(plan, by_level, pilot=False):
    location = {v: i for i, v in enumerate(LEVELS)}
    failures = {i for i, n in enumerate(plan) if i in by_level[location[n]]}
    base = by_level[0]
    primaries = sum(p * n for p, n in zip(PIXELS, plan, strict=True))
    extra = 4 * sum(PIXELS) if pilot else 0
    return {
        "recurrent": len(failures),
        "repaired": len(base - failures),
        "introduced": len(failures - base),
        "primaries": primaries,
        "pilot": extra,
        "total": primaries + extra,
        "blocks": [plan.count(n) for n in LEVELS],
        "schedule_sha256": sha256(bytes(plan)).hexdigest(),
    }


def _blind(order):
    # Compute all schedules without seeing a target failure. Random needs no pilot.
    return {
        name: bound.ranked(ranking, PIXELS, 8 * sum(PIXELS))
        for name, ranking in (("detail", order), ("inverted", order[::-1]), ("random", SHUFFLE))
    }


def _evaluate(panel, blind):
    failures = tuple(set(ids) for ids in panel["failures"])
    rows = [tuple(i in f for f in failures) for i in range(len(PIXELS))]
    persistent = set.intersection(*failures)
    scores = {}
    for n in LEVELS:
        limit = n * sum(PIXELS)
        uniform = (n,) * len(PIXELS)
        optimal = bound.oracle(rows, PIXELS, limit)
        scores[f"uniform{n}"] = _choice(uniform, failures)
        best = scores[f"oracle{n}"] = _choice(optimal, failures)
        require(
            best["primaries"] <= limit and best["recurrent"] <= scores[f"uniform{n}"]["recurrent"],
            "Oracle dominated",
        )
    for name, schedule in blind.items():
        candidate = scores[name] = _choice(schedule, failures, name != "random")
        require(
            candidate["primaries"] <= 8 * sum(PIXELS)
            and candidate["recurrent"] >= scores["oracle8"]["recurrent"],
            "Invalid allocation",
        )
    require(scores["oracle16"]["recurrent"] == len(persistent), "Inconsistent lower bound")
    return {
        "excluded": len(panel["disputed"]),
        "persistent": sorted(persistent),
        "regressions_8_to_16": len(failures[2] - failures[1]),
        "cleared_8_to_16": len(failures[1] - failures[2]),
        "scores": scores,
    }


def _summary(poses):
    fields = ("recurrent", "repaired", "introduced", "primaries", "pilot", "total")
    totals = {}
    for name in poses[0]["scores"]:
        choices = [p["scores"][name] for p in poses]
        row = totals[name] = {key: sum(c[key] for c in choices) for key in fields}
        row["blocks"] = [sum(c["blocks"][i] for c in choices) for i in range(3)]
        row["effective_spp"] = row["primaries"] / (len(poses) * sum(PIXELS))
        row["charged_spp"] = row["total"] / (len(poses) * sum(PIXELS))
        row["beats_uniform8"] = sum(
            p["scores"][name]["recurrent"] < p["scores"]["uniform8"]["recurrent"] for p in poses
        )
    paired = []
    for a, b in zip(poses[::2], poses[1::2], strict=True):
        paired.append(
            {
                "shot": a["shot"],
                "frame": a["frame"],
                "both_seeds": len(set(a["persistent"]) & set(b["persistent"])),
            }
        )
    return {
        "scores": totals,
        "pose_intersections": paired,
        "persistent_both": sum(p["both_seeds"] for p in paired),
        "excluded_per_pose": sum(p["excluded"] for p in poses[::2]),
        "regressions_8_to_16": sum(p["regressions_8_to_16"] for p in poses),
        "cleared_8_to_16": sum(p["cleared_8_to_16"] for p in poses),
    }


def report(doc):
    _validate(doc)
    panels = {k: [] for k in CONTROLS}
    for row in doc["poses"]:
        meta = {k: row[k] for k in ("shot", "frame", "seed", "pilot_seed")}
        blind = _blind(row["order"])
        for level in CONTROLS:
            panels[level].append({**meta, **_evaluate(row["panels"][level], blind)})
    return {
        "schema": "allocation-bound/1",
        "primary_levels": list(LEVELS),
        "size": list(SIZE),
        "block_side": SIDE,
        "blocks_per_view": len(PIXELS),
        "pixels_per_view": sum(PIXELS),
        "inputs_sha256": sha256(_encoded(doc).encode()).hexdigest(),
        "summary": {k: _summary(v) for k, v in panels.items()},
        "poses": panels,
        "speed_credit": False,
        "temporal_qualified": False,
        "protocol_passed": None,
        "limits": [
            "The oracle reads the answer and chooses complete denoised block scores.",
            "The lower bound applies only to these three choices at these views.",
            "Ranking consumes another seed's 4 spp image and is charged per target.",
            "Random is one fixed data-free permutation. No pilot is needed.",
            "Controls are compared separately and disputed locations are excluded.",
            "Neither wall time nor stitching, spatial seams or motion are measured.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--captures", nargs=3, type=Path, metavar=("STUDY", "OUTPUT", "REFS"))
    group.add_argument("--blocks", type=Path)
    args = parser.parse_args(argv)
    require(not args.dest.exists() and not args.dest.is_symlink(), "Choose a fresh folder")
    doc = read(args.blocks) if args.blocks else source.collect(*args.captures)
    result = report(doc)
    args.dest.mkdir()
    for name, value in (("blocks", doc), ("bound", result)):
        with (args.dest / f"{name}.json").open("x") as f:
            f.write(_encoded(value))


if __name__ == "__main__":
    main()
