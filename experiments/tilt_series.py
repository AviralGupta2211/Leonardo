"""Measure the three tilted-light tracks with rotated method order."""

import argparse
import hashlib
import json
import resource
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

METHODS = ("fixed", "adaptive", "equal_rays", "full_rays", "angular")


def summarize(rows):
    if len(rows) != 5 or sorted(r["order"] for r in rows) != list(range(5)):
        raise ValueError("missing order")
    for row in rows:
        if (
            row["track"] != rows[0]["track"]
            or row["count"] != 96
            or row["repeats"] != 512
            or row["side"] != 512
            or abs(row["mean_probability"] - 0.25) > 1e-10
            or row["grid_errors"]["max_abs"] > 0.005
            or row["methods"].keys() != set(METHODS)
        ):
            raise ValueError("mismatched track or failed controls")
    return {
        "max_grid_gap": max(r["grid_errors"]["max_abs"] for r in rows),
        "median_cold_flux_s": median(r["cold_flux_s"] for r in rows),
        "median_midpoint_s": median(r["midpoint_s"] for r in rows),
        "method_medians": {
            method: {
                field: median(r["methods"][method][field] for r in rows)
                for field in rows[0]["methods"][method]
            }
            for method in METHODS
        },
    }


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(folder, output):
    start = perf_counter()
    study = folder / "tilt_study"
    texture = folder / "tilt_texture"
    report = {"executables": {file.name: digest(file) for file in (study, texture)}}
    report["sources"] = {
        p.name: digest(p)
        for p in sorted(Path(__file__).resolve().parent.glob("tilt*"))
        if p.suffix in {".h", ".cpp"}
    }
    output.mkdir()

    def child(program, *args):
        return json.loads(
            subprocess.run([program, *map(str, args)], check=True, stdout=subprocess.PIPE).stdout
        )

    def write(name, data):
        with (output / name).open("x") as f:
            json.dump(data, f, indent=2, allow_nan=False)
            f.write("\n")

    begin = resource.getrusage(resource.RUSAGE_CHILDREN)
    rows = {i: [] for i in range(3)}
    for order in range(5):
        for j in range(3):
            k = (j + order) % 3
            rows[k].append(child(study, k, 96, 512, 512, order))
    report["runs"] = rows
    report["summary"] = {k: summarize(v) for k, v in rows.items()}
    report["uniform_wall_s"] = perf_counter() - start
    t = perf_counter()
    extra = child(texture)
    report["texture_wall_s"] = perf_counter() - t
    end = resource.getrusage(resource.RUSAGE_CHILDREN)
    report["child_cpu_s"] = end.ru_stime + end.ru_utime - begin.ru_stime - begin.ru_utime
    report["child_peak_rss_bytes"] = end.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    write("textured.json", extra)
    write("uniform.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.folder.resolve(), args.output)
