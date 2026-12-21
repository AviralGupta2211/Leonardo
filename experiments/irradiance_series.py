"""Repeat single-threaded irradiance comparisons. The HD probes are sparse."""

import argparse
import json
import resource
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter

CASES = [(640, 360, 96), (1280, 720, 12), (1920, 1080, 6)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("executable", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    start = perf_counter()
    args.dest.mkdir()
    exe = str(args.executable.resolve(strict=True))
    subprocess.run([exe, "--test"], check=True)
    groups = {}
    for repeat in range(3):
        for w, h, n in CASES if repeat % 2 == 0 else CASES[::-1]:
            for track in [repeat % 2, 1 - repeat % 2]:
                key = f"{w}x{h}-track{track}"
                process = subprocess.run(
                    [exe, str(w), str(h), str(n), str(track)],
                    text=True,
                    capture_output=True,
                    check=True,
                )
                row = json.loads(process.stdout)
                if (row["track"], row["width"], row["height"], row["frames"]) != (track, w, h, n):
                    raise ValueError("Output for unexpected scene")
                if not (0 <= row["worst_bound_fraction"] <= 1 and row["max_direct_ray_gap"] < 0.01):
                    raise ValueError("Out of specification")
                (args.dest / f"{repeat}-{key}.json").write_text(process.stdout)
                group = groups.setdefault(key, {"runs": []})
                group["runs"].append(row)
                for k in ["edge_integral_s", "separable_s"]:
                    group[k] = statistics.median(item[k] for item in group["runs"])
                group["component_ratio"] = group["edge_integral_s"] / group["separable_s"]
                print(key, repeat + 1, round(group["component_ratio"], 2), flush=True)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    report = {
        "scope": "single direct irradiance term, 96 frames at 360p and sparse HD probes",
        "groups": groups,
        "peak_child_rss_bytes": usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        "child_cpu_seconds": usage.ru_utime + usage.ru_stime,
        "elapsed_with_checks_s": perf_counter() - start,
    }
    (args.dest / "physical.json").write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
