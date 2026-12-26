"""Audit the predeclared Hero stills without rendering or selecting a reference.

python -m experiments.reference_pair PARENT OUTPUT DEST [--escalation]

PARENT contains fixed-sample alloy_control batches named SAMPLES-SEED-SHOT.
OUTPUT contains forge/hero/design. The primary pair uses seeds 12011 and 14009
for original and edit at frames 1,48,96. The default run ignores escalation data.
Only the failures of the 2048 seed pair determine required_4096. Capture exactly
those frames in one batch per affected shot and seed, using 16001 and 18013,
--height 1080 --samples 4096 --adaptive 0 and --frames in the reported order.
Rerun with --escalation and a new destination. The two panels stay separate.
Identical decoded RGB across high-sample seeds puts the audit on hold before publication.
"""

import argparse
import json
import math
from pathlib import Path

from . import reference_iv as iv
from .duet import _bind
from .lathe_schema import require

SEEDS = {
    256: iv.SEEDS[256],
    1024: iv.SEEDS[1024],
    2048: (12011, 14009),
    4096: (16001, 18013),
}
FRAMES = {256: iv.FRAMES[256], 1024: iv.FRAMES[1024], 2048: (1, 48, 96)}


def _batches(parent, required):
    """Bind each receipt to its own shot's frames. None leaves 4096 entirely unopened."""
    batches = {}
    for level, seeds in SEEDS.items():
        if level == 4096 and required is None:
            continue
        coverage = required if level == 4096 else {shot: FRAMES[level] for shot in iv.SHOTS}
        expected = set()
        for shot, frames in coverage.items():
            for seed in seeds:
                folder = parent / f"{level}-{seed}-{shot}"
                expected.add(folder)
                batches[iv.Case(level, shot, seed, folder)] = frames
        if level >= 2048:
            found = {p for p in parent.glob(f"{level}-*") if p.is_dir() or p.is_symlink()}
            require(found == expected, f"Unexpected or missing {level} batches")
    return batches


def _verify(parent, output, required=None):
    """Use #169's verifier with call-local schedules. Never patch its module globals."""
    batches = _batches(parent, required)

    def scheduled(check):
        def run(case, *args):
            return _bind(check, FRAMES={case.level: batches[case]})(case, *args)

        return run

    verify = _bind(
        iv._verify,
        plan=lambda *_: batches,
        _files=scheduled(iv._files),
        _receipt=scheduled(iv._receipt),
    )
    return verify(parent, output, required is not None)


def _pose(images, shot, frame, level):
    """Compare each seed against both seeds of each available lower setting."""
    lower = [n for n in FRAMES if n < level and frame in FRAMES[n]]
    levels = [*lower, level]
    pictures = {
        (n, seed): iv.pinned(*images[n, shot, frame, seed], size=iv.SIZE)
        for n in levels
        for seed in SEEDS[n]
    }
    pairs = {n: iv._pair(frame, *(pictures[n, seed] for seed in SEEDS[n])) for n in levels}

    def require_distinct(seeds, error):
        # The RGB8 sum of squares is exact. Normalizing to MSE preserves exact zero.
        require(
            error > 0,
            f"Hold {level} spp {shot} frame {frame}. Seeds {seeds[0]} and {seeds[1]} have "
            "identical decoded RGB pixels. Independence is unverified.",
        )

    require_distinct(SEEDS[level], pairs[level].sse)
    change = _bind(iv._change, SEEDS=SEEDS)
    changes = {f"{n}_to_{level}": change(frame, (n, level), pictures, pairs) for n in lower}
    if level == 4096:
        for row in changes["2048_to_4096"]["cross"]:
            require_distinct(row["seeds"], row["mse"])
    return {
        "shot": shot,
        "frame": frame,
        "within": {
            str(n): {
                **pair.row,
                "disagreement_indices": sorted(pair.bad),
                "high_mae_indices": sorted(pair.tiles),
                "variance_estimate": pair.row["mse"] / 2,
            }
            for n, pair in pairs.items()
        },
        "changes": changes,
    }


def _failures(poses, level):
    """Keep one record per failed view, including exact values and local gate locations."""
    for pose in poses:
        row = pose["within"][str(level)]
        if row["spatial_passed"]:
            continue
        gates = {}
        for gate, worst in iv._worst_gates([{"shot": pose["shot"], **row}]).items():
            if row["gates"][gate] is False:
                gates[gate] = {k: v for k, v in worst.items() if k not in ("shot", "frame")}
        yield {"shot": pose["shot"], "frame": pose["frame"], "gates": gates}


def _panel(images, runs, level, coverage):
    """Report only this pair's outcomes and cost. Cross comparisons are diagnostic."""
    poses = [
        _pose(images, shot, frame, level) for shot, frames in coverage.items() for frame in frames
    ]
    frames = sorted({p["frame"] for p in poses})
    summarize = _bind(iv._summarize, SEEDS=SEEDS, FRAMES={level: frames})
    summary = summarize(level, poses, runs)
    # A flat frame list would imply the same 4096 selection for both shots.
    summary["distinct_frames"] = summary.pop("frames")
    failures = list(_failures(poses, level))
    return {
        "samples": level,
        "frames_by_shot": coverage,
        "spatial_passed": not failures,
        "failures": failures,
        "summary": summary,
        "poses": poses,
        "changes": {
            k: iv._changes(k, poses) for k in sorted({k for p in poses for k in p["changes"]})
        },
    }


def audit(parent: Path, output: Path, *, escalation=False) -> dict:
    """Recompute the primary result first, even when the selectively sampled runs exist."""
    require(not iv.ImageFile.LOAD_TRUNCATED_IMAGES, "Disable truncated image loading")
    sources, runs, images = _verify(parent, output)
    coverage = {shot: list(FRAMES[2048]) for shot in iv.SHOTS}
    primary = _panel(images, runs, 2048, coverage)
    required = {}
    for failed in primary["failures"]:
        required.setdefault(failed["shot"], []).append(failed["frame"])

    followup = None
    if escalation:
        # Verify both stages together for shared device identity and file alias checks.
        # The data that selected the subset must still match the first pass byte for byte.
        current, verified, images = _verify(parent, output, required)
        require(current == sources and verified[: len(runs)] == runs, "Changed primary controls")
        runs = verified
        if required:
            followup = _panel(images, runs, 4096, required)

    return {
        "schema": "reference-pair/1",
        "scope": "Hero reference stills only. No candidate or delivery verdict.",
        "speed_credit": False,
        "protocol_passed": None,
        "references_frozen": False,
        "archive_sha256": iv.ARCHIVE_SHA256,
        "sources": sources,
        "pipeline": {
            **iv.PIPELINE,
            "backend": "cycles",
            "size": list(iv.SIZE),
            "adaptive": 0,
            "denoise": True,
            "dither_intensity": 0,
            "same_version_and_devices": True,
        },
        "grid": {
            "block_side": iv.BLOCK,
            "columns": math.ceil(iv.SIZE[0] / iv.BLOCK),
            "rows": math.ceil(iv.SIZE[1] / iv.BLOCK),
            "locations": "Zero-based raster indices with clipped, half-open pixel boxes.",
        },
        "thresholds": dict(iv.LIMITS),
        "runs": runs,
        "controls": {str(n): iv._summarize(n, primary["poses"], runs) for n in (256, 1024)},
        "primary": primary,
        "escalation_seeds": list(SEEDS[4096]),
        "required_4096": required,
        "escalation_requested": escalation,
        "escalation": followup,
        "limits": [
            "Only within-2048 spatial gate failures select the separate 4096 subset.",
            "Distinct high-sample RGB pixels rule out exact copies but cannot prove independence.",
            "Within pairs use both listed seeds. Each cross comparison uses all four pairings.",
            "Disagreements count luma SSIM blocks below the floor. RGB tile failures are separate.",
            "Wins clear earlier failures. New blocks appear. Unresolved blocks fail both pairs.",
            "cross_all counts blocks failing all four pairings. Partial indices exclude these.",
            "Signed mean-shift MSE subtracts half each within MSE from the mean cross MSE.",
            "The estimate assumes independent seeds across and within settings with fixed means.",
            "Selection on 2048 errors can bias estimated changes on the 4096 subset.",
            "Cross pairs share images. Sparse stills cannot test motion or exclude shared bias.",
            "Costs are recorded render and batch times. No speed credit or pooled verdict.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    for name in ("parent", "output", "dest"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--escalation", action="store_true", help="Require exact 4096 coverage")
    args = parser.parse_args(argv)
    require(not args.dest.exists() and not args.dest.is_symlink(), "Choose a fresh report name")
    report = audit(args.parent, args.output, escalation=args.escalation)
    data = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    with args.dest.open("x", encoding="utf-8") as stream:
        stream.write(data + "\n")


if __name__ == "__main__":
    main()
