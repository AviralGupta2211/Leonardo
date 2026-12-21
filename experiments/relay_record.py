"""Profile the fused pipeline on the audited 59 mm Forge cameras."""

import argparse
import subprocess
import sys
from pathlib import Path

from PIL import ImageChops

from . import alloy_record, cards_movie, relay_run, take_metrics
from .alloy_control import frame_hash
from .alloy_record import MOVIE, PROBES, RADIAL, SHOTS, positive, probes
from .alloy_transfer import build
from .forge_design import run as inspect_design
from .forge_record import material_cost
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_run import check
from .lathe_schema import require
from .relay_shader import VARIANTS, source

GRID = (
    ("neutral", 4, 1, 0, "tangent"),
    ("trace1", 1, 1, 3, "tangent"),
    ("trace2", 2, 1, 3, "tangent"),
    ("trace3", 3, 1, 3, "tangent"),
    ("trace4", 4, 1, 3, "tangent"),
    ("trace8", 8, 2, 3, "tangent"),
    ("single", 2, 1, 1, "tangent"),
    ("double", 2, 1, 2, "tangent"),
    ("four", 2, 1, 4, "tangent"),
    ("five", 2, 1, 5, "tangent"),
    ("color", 2, 1, 3, "color"),
    ("geometric", 2, 1, 3, "geometry"),
    ("planar", 2, 1, 3, "flat"),
    ("deep", 2, 3, 3, "tangent"),
    ("flatlight", 2, 0, 3, "tangent"),
    ("bound", 2, 1, 3, "bound"),
    ("wide3", 2, 1, 3, "wide"),
    ("wide4", 2, 1, 4, "wide"),
    ("joint4", 2, 1, 4, "joint"),
    ("joint5", 2, 1, 5, "joint"),
    ("joint8", 8, 2, 5, "joint"),
    ("jointdeep", 2, 2, 5, "joint"),
    ("joint1", 1, 1, 5, "joint"),
)
SIZE = (1920, 1080)
IDENTITY = ("identity", 1080, False, (4, 1, "raw", RADIAL))
HD = ("hd", 1080, False, (64, 0.02))
CYCLES = ("cycles", 1080, True, (8, 0.05))
BASE = ("movie", 1080, True, (8, 2, "paired", "paired.metal"))


def check_times(r):
    rows = [w["worker"] for w in r["writes"]]
    check(rows, r["frames"])
    worker = r["worker"]["wall_s"]
    positive(r["setup_s"], worker, rows[0]["setup_s"])
    durations([r["setup_s"], worker], r["wall_s"])
    durations([rows[0]["setup_s"], *(w["wall_s"] for w in rows)], worker)
    for t, w in zip(rows, r["writes"], strict=True):
        matches(t, {"device": r["device"], "setup_s": rows[0]["setup_s"]})
        matches(w, {"filter_s": 0.0})
        durations([t["pose_s"], t["gpu_s"]], t["wall_s"])
        # Writers in two threads overlap each other and the next dispatch.
        durations([r["setup_s"], w["display_png_s"]], r["wall_s"])
    durations([w["display_png_s"] for w in r["writes"]], 2 * (r["wall_s"] - r["setup_s"]))


def config(root, finish, name, entry, full):
    label, spp, mode, passes, v = entry
    return [
        sys.executable,
        "-m",
        "experiments.relay_run",
        root,
        name,
        root / (label + name),
        finish,
        root / "kernels" / (v + ".metal"),
        "--iterations",
        str(passes),
        "--height",
        "1080",
        "--samples",
        str(spp),
        "--mode",
        str(mode),
        "--frames",
        "full" if full else "1,48,96",
        "--seed",
        "37",
    ]


def verify(root, finish, name, entry, full=False):
    label, spp, mode, passes, v = entry
    folder = root / (label + name)
    scene, code = relay_run.inputs(root, name, finish, root / "kernels" / (v + ".metal"))
    require(
        all(abs(f["camera"][3] - 36 / (2 * 59)) < 1e-7 for f in scene["frames"]), "Unexpected lens"
    )
    r = read(folder / "result.json")
    selected = MOVIE if full else PROBES
    matches(
        r,
        {
            "backend": "relay",
            "size": list(SIZE),
            "frames": selected,
            "seed": 37,
            "samples": spp,
            "iterations": passes,
            "mode": mode,
            "code": code,
            "project": scene["project"],
            "triangles": scene["triangles"],
        },
    )
    require([w["frame"] for w in r["writes"]] == selected, "Wrong frame order")
    check_times(r)
    paths = [folder / f"frame_{i:04d}.png" for i in selected]
    require(set(folder.glob("*.png")) == set(paths), "Unexpected timeline")
    for w, path in zip(r["writes"], paths, strict=True):
        matches(w, {"sha256": frame_hash(path, SIZE)})
    writes = r.pop("writes")
    r.update(
        variant=v,
        sha256=[w["sha256"] for w in writes],
        frames=len(selected),
        result_sha256=digest(folder / "result.json"),
        gpu_s=sum(w["worker"]["gpu_s"] for w in writes),
        pose_s=sum(w["worker"]["pose_s"] for w in writes),
    )
    return r


def roundtrip(root, name):
    results = []
    for i in PROBES:
        ref, test = [
            take_metrics._read(root / (k + name) / f"frame_{i:04d}.png", SIZE)
            for k in ("identity", "neutral")
        ]
        delta = ImageChops.difference(ref, test)
        histogram = delta.histogram()
        results.append(
            {
                "frame": i,
                "peak_code": max(v[1] for v in delta.getextrema()),
                "different_channels": sum(histogram) - sum(histogram[::256]),
            }
        )
    return results


TAKES = (
    ("rapid", 2, 1, 4, "joint"),
    ("quality", 8, 2, 3, "tangent"),
)


def collect(assembly, alloy, finish, oidn, execute=False):
    root = assembly / "hero"
    report = {}
    table = build(alloy)
    for v in VARIANTS:
        require(
            (root / "kernels" / (v + ".metal")).read_bytes() == source(table, v), "Wrong shader"
        )
    inspect_design(alloy / "design", root, "hero")
    controls = read(assembly / "study.json")
    for name in SHOTS:
        receipt = read(root / "design" / (name + "-receipt.json"))
        timing = receipt["timing"]
        require(receipt == controls["shots"][name]["hero"]["build"], "Project changed")
        prep = positive(timing["wall_s"] - timing["extract_s"]) + positive(
            timing["extract_s"], material_cost(alloy)
        )
        baseline = controls["shots"][name]["hero"]["runs"]
        checks = {}
        for entry in (HD, CYCLES, BASE, IDENTITY):
            label = entry[0]
            if label == "identity" and execute:
                alloy_record.render(root, name, finish, oidn, None, entry)
            r = checks[label] = alloy_record.verify(root, name, finish, oidn, entry)
            if label != "identity":
                matches(baseline[label], r)
            if entry[2]:
                t = prep if label == "movie" else positive(timing["wall_s"] - timing["extract_s"])
                movie = alloy_record.delivery(root, label + name, r, t)
                matches(baseline[label]["delivery"], movie)
                r["delivery"] = movie
        runs = {}
        for full, entries in ((False, GRID), (True, TAKES)):
            for entry in entries:
                label = entry[0]
                if execute:
                    subprocess.run(config(root, finish, name, entry, full), check=True)
                run = runs[label] = verify(root, finish, name, entry, full)
                folder = root / (label + name)
                run["vs_hd"] = probes(root / ("hd" + name), folder, SIZE)
                if full:
                    if execute:
                        cards_movie.encode(folder, root / (folder.name + "-lossless"), height=1080)
                    run["delivery"] = alloy_record.delivery(root, folder.name, run, prep)
                    run["vs_cycles"] = take_metrics.compare(
                        root / ("cycles" + name), folder, size=SIZE
                    )
                    run["raw_wall_ratio"] = checks["cycles"]["wall_s"] / run["wall_s"]
                    run["raw_delivery_ratio"] = (
                        checks["cycles"]["delivery"]["component_sum_s"]
                        / run["delivery"]["component_sum_s"]
                    )
        report[name] = {"reference": checks, "runs": runs, "unfiltered": roundtrip(root, name)}
        print(name, len(runs), flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("assembly", "alloy", "finish", "oidn", "output"):
        p.add_argument(k, type=Path)
    p.add_argument("--render", action="store_true")
    a = p.parse_args()
    write(a.output, collect(a.assembly, a.alloy, a.finish, a.oidn, a.render))
