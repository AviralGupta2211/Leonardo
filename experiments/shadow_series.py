"""Measure area visibility kernels, separately from preview, compiler and audit cost."""

import argparse
import json
import resource
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter

SIZES = [(640, 360), (1280, 720), (1920, 1080)]


def aggregate(rows):
    dimensions = {(r["width"], r["height"], r["frames"], r["track"]) for r in rows}
    if len(dimensions) != 1 or any(r["frames"] != 96 for r in rows):
        raise ValueError("Incompatible workloads")
    if any(
        not 0 <= r["max_abs_error"] <= 1e-11 or not 0 <= r["max_ray_difference"] <= 0.04
        for r in rows
    ):
        raise ValueError("Rejected visibility estimate")
    keys = ["sweep_s", "axis_s"]
    if rows[0]["track"] == 0:
        keys.append("pair_s")
    estimates = {k: statistics.median(row[k] for row in rows) for k in keys}
    best = min((k for k in keys if k != "axis_s"), key=estimates.get)
    return {
        "seconds_median": estimates,
        "fastest_control": best,
        "relative_to_fastest": estimates[best] / estimates["axis_s"],
        "relative_to_sweep": estimates["sweep_s"] / estimates["axis_s"],
        "runs": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("executable", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()
    if args.repeats < 1:
        p.error("At least one repetition required")
    start = perf_counter()
    args.dest.mkdir()
    exe = str(args.executable.resolve(strict=True))
    subprocess.run([exe, "--test"], check=True)
    groups = {}
    for i in range(args.repeats):
        sizes = SIZES if i % 2 == 0 else SIZES[::-1]
        for w, h in sizes:
            for track in (i % 2, 1 - i % 2):
                name = f"{w}x{h}-track{track}"
                cmd = [exe, str(w), str(h), "96", str(track)]
                result = subprocess.run(cmd, capture_output=True, text=True, check=True)
                row = json.loads(result.stdout)
                if (row["width"], row["height"], row["track"]) != (w, h, track):
                    raise ValueError("Incorrect benchmark output")
                group = groups.setdefault(name, [])
                group.append(row)
                print(name, len(group), aggregate(group)["relative_to_fastest"], flush=True)
    cost = resource.getrusage(resource.RUSAGE_CHILDREN)
    data = {
        "scope": "direct visibility of a uniform aperture only",
        "groups": {name: aggregate(rows) for name, rows in sorted(groups.items())},
        "peak_child_rss_bytes": cost.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        "child_cpu_seconds": cost.ru_utime + cost.ru_stime,
        "elapsed_with_checks_s": perf_counter() - start,
    }
    (args.dest / "series.json").write_text(json.dumps(data, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
