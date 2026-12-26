"""Two-way repeatability checks on the frozen full-resolution allocation panel."""

import argparse
import json
import math
from hashlib import sha256
from pathlib import Path

import numpy as np

from . import allocation_bound_report as ladder
from . import allocation_residual as residual
from .lathe_schema import require
from .quota_record import pinned

ROOT = Path(__file__).resolve().parents[1] / "evidence" / "185-allocation"
BLOCKS = "8d7e9d2a443f9d504dda9bc0f06996fbfb837a6d2cd04016465a617faefd2047"
BOUND = "1f93cbfcd5ab493b9acbbd4d1a65ac06f5aaa667e5db6dc3f95c6b658dccdd97"
LEVELS = (4, 8, 16)
MODELS = ("offset", "contrast", "shift")
GROUPS = ("all", "persistent", "other")


def load(root=ROOT):
    data = (root / "blocks.json").read_bytes()
    result = (root / "bound.json").read_bytes()
    require(
        sha256(data).hexdigest() == BLOCKS and sha256(result).hexdigest() == BOUND,
        "Changed #185 panel",
    )
    doc = json.loads(data)
    require(ladder._encoded(ladder.report(doc)).encode() == result, "Different #185 replay")
    return doc


def _mask(pair):
    a, b = pair
    require(
        (a["seed"], b["seed"]) == (37, 271) and (a["shot"], a["frame"]) == (b["shot"], b["frame"]),
        "Unaligned view",
    )
    p, q = [row["panels"]["2048"] for row in pair]
    require(p["controls"] == q["controls"] and p["disputed"] == q["disputed"], "Mixed controls")
    eligible = set(range(len(ladder.PIXELS))) - set(p["disputed"])
    persistent = set.intersection(*(set(ids) for ids in [*p["failures"], *q["failures"]]))
    require(persistent <= eligible, "Disputed blocks in group")
    return eligible, persistent


def _luma(path, digest):
    return np.array(pinned(path, digest, size=ladder.SIZE).convert("L"), dtype=np.uint8)


def _pose(study, refs, pair, seen=None):
    if seen is None:
        seen = set()

    def read(path, digest):
        image = _luma(path, digest)
        stamp = sha256(image.tobytes()).digest()
        require(stamp not in seen, "Duplicate decoded luma")
        seen.add(stamp)
        return image

    eligible, persistent = _mask(pair)
    a = pair[0]
    shot, frame = a["shot"], a["frame"]
    name = f"frame_{frame:04}.png"
    controls = [
        read(refs / f"2048-{seed}-{shot}" / name, h)
        for seed, h in zip((12011, 14009), a["panels"]["2048"]["controls"], strict=True)
    ]
    results = {}
    for i, n in enumerate(LEVELS):
        images = []
        for row in pair:
            seed = row["seed"]
            tag = f"{seed}-{shot}-full" if n == 4 else f"ladder-{seed}-{shot}-full{n}"
            images.append(read(study / tag / name, row["candidate_sha256"][i]))
        results[str(n)] = residual.analyze(images, controls, eligible, persistent)
    return {"shot": shot, "frame": frame, "results": results}


def aggregate(groups):
    """Weight by pixels, including partial strips. Never average per-pose means equally."""
    pixels = sum(g["n"] for g in groups)
    require(pixels > 0, "Empty panel")
    data = {"n": pixels, "blocks": sum(g["blocks"] for g in groups)}
    for comp in ("total", "dc", "ac"):
        data[comp] = {
            key: math.fsum(g[comp][key] for g in groups) / pixels for key in groups[0][comp]
        }
    for g in groups:
        if g["n"]:
            pairs = sorted((r["train"], r["test"]) for r in g["fits"])
            require(pairs == [(0, 1), (1, 0)], "Missing or repeated direction")

    def better(fit, model):
        old, new = fit["baseline_mse"], fit[model]["mse"]
        return old - new > 32 * math.ulp(1.0) * max(1.0, old, new)

    projected = {}
    for model in MODELS:
        directions = [(g["n"], row) for g in groups if g["n"] for row in g["fits"]]
        mse = math.fsum(n * fit[model]["mse"] for n, fit in directions) / (2 * pixels)
        baseline = data["total"]["sse"]
        projected[model] = {
            "mse": mse,
            "delta": mse - baseline,
            "better_directions": sum(better(f, model) for _, f in directions),
            "directions": len(directions),
            **{k: sum(f[model][k] for _, f in directions) for k in ("wins", "losses", "ties")},
        }
    data["projected"] = projected
    return data


def summarize(poses):
    return {
        str(n): {group: aggregate([p["results"][str(n)][group] for p in poses]) for group in GROUPS}
        for n in LEVELS
    }


def evaluate(study, refs, root=ROOT):
    doc = load(root)
    rows = doc["poses"]
    seen = set()
    poses = [_pose(study, refs, rows[i : i + 2], seen) for i in range(0, len(rows), 2)]
    summary = summarize(poses)
    for counts in summary.values():
        a, p, o = (counts[key] for key in GROUPS)
        require(
            a["blocks"] == 48956
            and p["blocks"] == 541
            and p["blocks"] + o["blocks"] == a["blocks"]
            and p["n"] + o["n"] == a["n"],
            "Unexpected allocation population",
        )
    return {
        "schema": "allocation-residual/1",
        "inputs": {
            "blocks_sha256": BLOCKS,
            "bound_sha256": BOUND,
            "candidates": 36,
            "references": 12,
            "candidate_seeds": [37, 271],
            "reference_seeds": [12011, 14009],
        },
        "units": "Squared display luma codes. Per-group sums in poses, per-pixel means in summary.",
        "poses": poses,
        "summary": summary,
        "protocol_passed": None,
        "speed_credit": False,
        "limits": [
            "Views and counts share inputs. Independent seed behavior is an assumption.",
            "Masks use both seeds. Even held-out results in a selected group can be biased.",
            "Per-pose fits read a reference and are evaluated on the other seed in both directions.",
            "Offsets and linearized shifts measure sensitivity. Neither is a delivery correction.",
            "No RGB, temporal, material, geometry or speed verdict.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("study", "refs", "destination"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--control", type=Path, default=ROOT)
    args = parser.parse_args()
    require(not args.destination.exists() and not args.destination.is_symlink(), "Use a new path")
    value = evaluate(args.study, args.refs, args.control)
    with args.destination.open("x") as stream:
        stream.write(ladder._encoded(value))
