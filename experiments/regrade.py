"""A second, locally planned exposure edit on a retained, verified capture.

Minimize sum((ev - desired)**2) + smooth * sum((ev[i]-ev[i-1])**2).
The display response is a first-order approximation. Test it against the
actual ungraded renders, then compare an independent full rerender to reuse.
"""

import argparse
import math
import time
from pathlib import Path
from statistics import fmean

from . import radiance as lab

TARGET = 0.44
GAIN = 0.14
SMOOTH = 8.0


def _bounded(ev):
    return min(0.75, max(0.125, ev))


def solve(levels):
    if len(levels) < 2 or not all(math.isfinite(v) and 0 <= v <= 1 for v in levels):
        raise ValueError("Invalid normalized brightness")
    y = [_bounded((TARGET - v) / GAIN) for v in levels]
    # SPD tridiagonal normal equations. Endpoints have only one neighbour.
    d = [1 + SMOOTH] + [1 + 2 * SMOOTH] * (len(y) - 2) + [1 + SMOOTH]
    for i in range(1, len(y)):
        ratio = SMOOTH / d[i - 1]
        d[i] -= ratio * SMOOTH
        y[i] += ratio * y[i - 1]
    y[-1] /= d[-1]
    for i in range(len(y) - 2, -1, -1):
        y[i] = (y[i] + SMOOTH * y[i + 1]) / d[i]
    # The exact solution lies within the target bounds. Clip roundoff only
    # after back substitution so it cannot propagate to neighbouring frames.
    return [_bounded(ev) for ev in y]


def score(before, after):
    if len(before) != len(after) or not before:
        raise ValueError("Expected registered frames")

    def error(row):
        return fmean(abs(v - TARGET) for v in row)

    # Normalizing two frame means can lose one ulp at the brighter level.
    # Apply that allowance per frame and retain the raw measured minimum.
    lifted = all(b - a >= 1 / 255 - math.ulp(b) for a, b in zip(before, after, strict=True))
    original, edited = error(before), error(after)
    # Reject ties after normalized frame means, subtraction and averaging.
    # Even 1/5 of one code in one pixel at 4096x2304 across 240 frames
    # changes MAE by more than 3e-13. The target is 112.2 codes.
    improved = original - edited > 4 * math.ulp(1.0)
    return {
        "original_mae": original,
        "edited_mae": edited,
        "minimum_lift": min(b - a for a, b in zip(before, after, strict=True)),
        "passed": lifted and improved,
    }


def levels(folder, cfg):
    return [
        lab._mean_code(folder / f"frames/frame_{n:04}.png", (cfg.width, cfg.width * 9 // 16)) / 255
        for n in range(1, cfg.frames + 1)
    ]


def run(root, previous, out):
    start, process = time.perf_counter(), lab.cpu()
    root, previous, out = (p.resolve() for p in (root, previous, out))
    out.mkdir(parents=True)
    rows = {}
    result = {
        "status": "error",
        "matched_quality": "unverified",
        "stages": rows,
        "manual_edits": 0,
        "target": TARGET,
        "gain": GAIN,
        "smooth": SMOOTH,
    }
    active = "setup"
    try:
        original_summary = lab.sha(previous / "summary.json")
        prior = lab.read(previous / "summary.json")
        evidence, take, cfg, source = lab._source(root)
        if (
            prior["status"] != "technical_pass"
            or prior["source"] != take["project"]
            or prior["source_evidence"] != take["evidence"]
        ):
            raise ValueError("Expected an earlier experiment on this source")
        # Recompute the prior measurements and verdict before using the cache.
        audit = lab.recheck(root, previous, prior)
        if (
            audit["passed"] is not True
            or audit["source_report_sha256"] != evidence["report_sha256"]
        ):
            raise ValueError("Prior audit did not qualify this source report")
        lab._check_file(previous / "summary.json", original_summary)
        cache = previous / "capture"
        exe = [lab.locate_blender(None), "--background", "--factory-startup", "--disable-autoexec"]
        original = lab.inspect(exe, source, out, "source")
        observed = lab.sha(out / "source.json")
        if any(original["exposures"]) or original["exposure_keys"]:
            raise ValueError("Expected ungraded source")
        before = levels(cache, cfg)
        curve = solve(before)
        result.update(
            setup_s=time.perf_counter() - start,
            source=take["project"],
            capture=original_summary,
            original_observer=observed,
            curve=curve,
            order=["full", "replay"],
        )
        identities = {}
        for name in result["order"]:
            active = name
            print(name, flush=True)
            rows[name] = lab.stage(
                exe, source, out / name, original, cfg, take["project"], curve=curve, cache=cache
            )
            identities[name] = lab.sha(out / name / "stage.json")
        active = "comparison"
        size = cfg.width, cfg.width * 9 // 16
        comparison = lab.compare(out / "full/frames", out / "replay/frames", cfg.frames, size)
        grades = {k: score(before, levels(out / k, cfg)) for k in rows}
        for name, row in rows.items():
            path = out / name
            lab._check_file(path / "stage.json", identities[name])
            lab._check_file(path / "worker.json", row["worker_sha256"])
            lab._check_file(out / (name + "-job.json"), row["job_sha256"])
            lab._check_file(path / "observed.json", row["observer"])
            lab._check_file(path / "shot.blend", row["project"])
            lab._check_file(path / "preview.mp4", row["movie_sha256"])
            lab._sequence(path / "frames", "png", cfg.frames, row["png_sha256"])
            lab.verify(original, lab.read(path / "observed.json"), curve)
            for key in (
                "version",
                "device_name",
                "device",
                "view_transform",
                "look",
                "gamma",
                "display_device",
                "engine",
                "samples",
            ):
                if row["worker"][key] != prior["stages"]["capture"]["worker"][key]:
                    raise ValueError("Changed capture settings")
        lab._check_file(previous / "summary.json", original_summary)
        lab._check_file(out / "source.json", observed)
        lab._retained(root, previous, prior, evidence, cfg)
        lab._check_file(source, take["project"])
        passed = (
            comparison["protocol_passed"]
            and all(v["passed"] for v in grades.values())
            and all(r["pixels"]["passed"] for r in rows.values())
        )
        result.update(
            status="technical_pass" if passed else "unresolved",
            grades=grades,
            comparison=comparison,
            stage_sha256=identities,
            source_preserved=True,
        )
    except Exception as exc:
        result.update(error=type(exc).__name__, failed_stage=active)
        raise
    finally:
        result.update(total_s=time.perf_counter() - start, cpu_s=lab.cpu() - process)
        lab.write(out / "summary.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "previous", "out"):
        p.add_argument(arg, type=Path)
    args = p.parse_args()
    summary = run(args.source, args.previous, args.out)
    print(summary["status"])
    if summary["status"] != "technical_pass":
        raise SystemExit(3)
