"""Reconstruct fixed-sample spatial agreement from six integers per luma block."""

import argparse
import json
import math
from pathlib import Path

from .lathe_record import read
from .lathe_schema import require
from .reference_iv import BLOCK, FIELDS, LIMITS, SIZE, pinned
from .reference_pair import SEEDS, _failures
from .reference_witness import moments, score


def _gates(row):
    """Reapply thresholds to the recorded measurements, independently of pass flags."""
    gates = {}
    for name, field in FIELDS.items():
        v = row[field]
        if name == "max_temporal_mae":
            require(v is None, "Unexpected motion")
            gates[name] = None
        else:
            require(type(v) in (int, float) and math.isfinite(v), "Nonfinite measurement")
            require((-1 if name.startswith("min_") else 0) <= v <= 1, "Invalid measurement range")
            gates[name] = v >= LIMITS[name] if name.startswith("min_") else v <= LIMITS[name]
    passed = False not in gates.values()
    require(
        set(row["gates"]) == set(gates)
        and all(row["gates"][k] is v for k, v in gates.items())
        and row["spatial_passed"] is passed,
        "Wrong spatial gate",
    )
    return passed


def schedule(report):
    """Bind every moment file to the two recorded PNG identities and one pose."""
    require(report["thresholds"] == LIMITS and report["schema"] == "reference-pair/1", "Protocol")
    required = {}
    requested = report["escalation_requested"]
    require(type(requested) is bool, "Invalid escalation flag")
    for part, level in (("primary", 2048), ("escalation", 4096)):
        panel = report[part]
        if level == 4096:
            require(report["required_4096"] == required, "Wrong escalation selection")
            require((panel is not None) == (requested and bool(required)), "Missing or extra panel")
            planned = {
                (s, seed): frames
                for s, frames in required.items()
                for seed in SEEDS[4096]
                if requested
            }
            supplied = [r for r in report["runs"] if r["samples"] == 4096]
            require(
                len(supplied) == len(planned)
                and {(r["shot"], r["seed"]): [w["frame"] for w in r["writes"]] for r in supplied}
                == planned,
                "Wrong follow-up receipts",
            )
            if panel is None:
                continue
        require(panel is not None, "Missing primary")
        coverage = (
            {"original": [1, 48, 96], "edit": [1, 48, 96]}
            if level == 2048
            else report["required_4096"]
        )
        wanted = {(s, f) for s, frames in coverage.items() for f in frames}
        seen = set()
        require(panel["samples"] == level and panel["frames_by_shot"] == coverage, "Wrong panel")
        for pose in panel["poses"]:
            s, f = pose["shot"], pose["frame"]
            require((s, f) in wanted - seen, "Unexpected or repeated view")
            seen.add((s, f))
            pair = pose["within"][str(level)]
            require(pair["frame"] == f, "Mismatched view")
            if not _gates(pair) and level == 2048:
                required.setdefault(s, []).append(f)
            hashes = []
            for seed in SEEDS[level]:
                (digest,) = (
                    w["sha256"]
                    for r in report["runs"]
                    if (r["samples"], r["shot"], r["seed"]) == (level, s, seed)
                    for w in r["writes"]
                    if w["frame"] == f
                )
                hashes.append(digest)
            name = f"{level}-{s}-{f:04}.json"
            yield name, (level, s, f), hashes, pose["within"][str(level)]
        require(seen == wanted, "Incomplete views")
        failed = list(_failures(panel["poses"], level))
        require(
            panel["failures"] == failed and panel["spatial_passed"] is (not failed),
            "Inconsistent failure list",
        )


def replay(document, hashes, expected):
    require(
        document["sha256"] == hashes
        and document["schema"] == "reference-grid/1"
        and document["size"] == list(SIZE),
        "Changed inputs",
    )
    rows = document["moments"]
    width, height = SIZE
    columns = math.ceil(width / BLOCK)
    require(
        len(rows) == columns * math.ceil(height / BLOCK)
        and all(
            row
            and row[0]
            == min(width - (i % columns) * BLOCK, BLOCK)
            * min(height - (i // columns) * BLOCK, BLOCK)
            for i, row in enumerate(rows)
        ),
        "Wrong grid",
    )
    scores = list(map(score, rows))
    failed = [i for i, value in enumerate(scores) if value < LIMITS["min_block_ssim"]]
    weakest = min(range(len(scores)), key=scores.__getitem__)
    y, x = divmod(weakest, columns)
    box = [x * BLOCK, y * BLOCK, min(width, (x + 1) * BLOCK), min(height, (y + 1) * BLOCK)]
    _gates(expected)
    require(
        box == expected["min_block_xyxy"]
        and (not failed) is expected["gates"]["min_block_ssim"]
        and failed == expected["disagreement_indices"]
        and len(failed) == expected["disagreements"]
        and math.isclose(min(scores), expected["min_block_ssim"], abs_tol=1e-12, rel_tol=0)
        and math.isclose(math.fsum(scores) / len(rows), expected["ssim"], abs_tol=1e-12, rel_tol=0),
        "Mismatch in integer replay",
    )
    return scores


def export(parent, report, dest):
    schedule_rows = list(schedule(report))
    dest.mkdir()
    for name, (level, shot, frame), hashes, pair in schedule_rows:
        paths = (
            parent / f"{level}-{seed}-{shot}" / f"frame_{frame:04}.png" for seed in SEEDS[level]
        )
        images = [pinned(p, h, size=SIZE) for p, h in zip(paths, hashes, strict=True)]
        data = {
            "schema": "reference-grid/1",
            "sha256": hashes,
            "size": list(SIZE),
            "moments": list(moments(*images)),
        }
        replay(data, hashes, pair)
        with (dest / name).open("x") as f:
            json.dump(data, f, allow_nan=False, sort_keys=True, separators=(",", ":"))
            f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("parent", "report", "dest"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    export(args.parent, read(args.report), args.dest)
