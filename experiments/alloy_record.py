"""Replay and verify the entire Alloy comparison. Keep probes separate from deliveries."""

import argparse
import math
import subprocess
import sys
from pathlib import Path
from statistics import fmean

from . import alloy_control, alloy_run, cards_movie, take_metrics
from .alloy_relief import paired
from .alloy_transfer import build
from .finish_record import check_archive_cost
from .halo_run import digest, write
from .lathe_record import archive, durations, matches, read
from .lathe_run import check
from .lathe_schema import require
from .lumen_run import frames

HERE = Path(__file__).resolve().parent
PROBES = [1, 48, 96]
MOVIE = frames("full")
SHOTS = ("original", "edit")
BASE = "alloy_trace.metal"
RADIAL = "radial.metal"
PAIRED = "paired.metal"


def matrix():
    paths = {
        "direct": (8, 0, "guided", BASE),
        "bounce": (8, 1, "guided", BASE),
        "guide": (8, 2, "guided", BASE),
        "full": (16, 3, "guided", BASE),
        "rich": (64, 3, "guided", BASE),
        "quick4": (4, 1, "guided", BASE),
        "raw16": (16, 3, "raw", BASE),
        "engrave": (8, 2, "guided", RADIAL),
        "turned": (16, 3, "guided", RADIAL),
        "fine": (64, 3, "guided", RADIAL),
        "fasten": (4, 1, "guided", RADIAL),
        "plate": (8, 2, "color", RADIAL),
        "pair": (8, 2, "paired", PAIRED),
        "precise": (16, 3, "paired", PAIRED),
        "edge": (4, 1, "paired", PAIRED),
    }
    yield "pilot", 360, False, (8, 2, "color", BASE)
    for height, prefix, ref, low in ((360, "", "ref", "fast"), (1080, "large", "hd", "quick")):
        yield ref, height, False, (64, 0.02)
        yield low, height, False, (8, 0.05)
        for label, spec in paths.items():
            yield prefix + label, height, False, spec
    yield "cycles", 1080, True, (8, 0.05)
    yield "movie", 1080, True, (8, 2, "paired", PAIRED)
    yield "sprint", 1080, True, (4, 1, "paired", PAIRED)


def shader_path(root, name):
    return (HERE if name == BASE else root) / name


def render(root, name, finish, oidn, blender, entry):
    label, h, full, spec = entry
    dest = root / (label + name)
    flags = [
        "--height",
        str(h),
        "--samples",
        str(spec[0]),
        "--seed",
        "37",
        "--frames",
        "full" if full else "1,48,96",
    ]
    if len(spec) == 2:
        cmd = [
            "experiments.alloy_control",
            root / "design",
            name,
            dest,
            blender,
            "--adaptive",
            str(spec[1]),
        ]
    else:
        _, mode, method, shader = spec
        cmd = [
            "experiments.alloy_run",
            root,
            name,
            dest,
            finish,
            oidn,
            "--mode",
            str(mode),
            "--filter",
            method,
            "--shader",
            shader_path(root, shader),
        ]
    subprocess.run([sys.executable, "-m", *cmd, *flags], check=True)
    if full:
        cards_movie.encode(dest, root / (dest.name + "-lossless"), height=1080)


def positive(*numbers):
    require(
        all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in numbers), "Bad cost"
    )
    return sum(numbers)


def validate_times(r):
    rows = [w["worker"] for w in r["writes"]]
    check(rows, r["frames"])
    matches(r, {"device": rows[0]["device"]})
    child = r["worker"]["wall_s"]
    positive(r["setup_s"], child, rows[0]["setup_s"])
    durations([r["setup_s"], child], r["wall_s"])
    durations([rows[0]["setup_s"], *(t["wall_s"] for t in rows)], child)
    durations([v for w in r["writes"] for v in (w["filter_s"], w["display_png_s"])], child)
    for t in rows:
        matches(t, {"setup_s": rows[0]["setup_s"]})
        durations([t["pose_s"], t["gpu_s"]], t["wall_s"])


def verify(root, name, finish, oidn, entry):
    label, h, full, spec = entry
    dest = root / (label + name)
    r = read(dest / "result.json")
    selected = MOVIE if full else PROBES
    source = alloy_control.inputs(root / "design", name)
    common = {
        "size": [h * 16 // 9, h],
        "frames": selected,
        "samples": spec[0],
        "seed": 37,
        "project": source["project"],
    }
    if len(spec) == 2:
        job = {**common, **source, "backend": "cycles", "adaptive": spec[1], "denoise": True}
        matches(r, alloy_control.verify(dest, job, r["worker"]))
        positive(r["worker"]["wall_s"])
        durations([r["worker"]["wall_s"]], r["wall_s"])
    else:
        _, mode, method, shader = spec
        scene, code = alloy_run.inputs(root, name, finish, oidn, shader_path(root, shader))
        matches(
            r,
            {
                **common,
                "backend": "alloy",
                "triangles": scene["triangles"],
                "code": code,
                "mode": mode,
                "filter": method,
            },
        )
        require([w["frame"] for w in r["writes"]] == selected, "Wrong frame order")
        validate_times(r)
        paths = [dest / f"frame_{f:04d}.png" for f in selected]
        require(set(dest.glob("*.png")) == set(paths), "Unexpected timeline")
        for w, path in zip(r["writes"], paths, strict=True):
            matches(w, {"sha256": alloy_control.frame_hash(path, r["size"])})
    hashes = [w["sha256"] for w in r["writes"]]
    record = {k: v for k, v in r.items() if k not in ("writes", "frames")}
    record.update(sha256=hashes, result_sha256=digest(dest / "result.json"), frames=len(selected))
    if len(spec) > 2:
        record.update(
            gpu_s=sum(w["worker"]["gpu_s"] for w in r["writes"]),
            pose_s=sum(w["worker"]["pose_s"] for w in r["writes"]),
            filter_s=sum(w["filter_s"] for w in r["writes"]),
            display_png_s=sum(w["display_png_s"] for w in r["writes"]),
        )
    return record


def probes(reference, candidate, size):
    rows = []
    for frame in PROBES:
        files = [
            take_metrics._read(folder / f"frame_{frame:04d}.png", tuple(size))
            for folder in (reference, candidate)
        ]
        row, _ = take_metrics._measure(frame, *files, None)
        rows.append(row)
    return {
        "rows": rows,
        "mean_rgb_mae": fmean(r["rgb_mae"] for r in rows),
        "mean_ssim": fmean(r["ssim"] for r in rows),
        "min_block_ssim": min(r["min_block_ssim"] for r in rows),
    }


def delivery(root, stem, record, setup):
    movie = archive(root / stem, root / (stem + "-lossless"), record["sha256"])
    check_archive_cost(movie["timings"])
    return {
        "movie_sha256": movie["movie_sha256"],
        "movie_bytes": movie["movie_bytes"],
        "timings": movie["timings"],
        "prep_s": setup,
        "component_sum_s": positive(setup, record["wall_s"], movie["timings"]["wall_s"]),
        "qualified": False,
    }


def analyse(root, name, finish, oidn, entries, common, extra, blender=None):
    runs = {}
    for entry in entries:
        label, _, full, spec = entry
        if blender:
            render(root, name, finish, oidn, blender, entry)
        record = runs[label] = verify(root, name, finish, oidn, entry)
        if full:
            setup = common if len(spec) == 2 else common + extra
            record["delivery"] = delivery(root, label + name, record, setup)
    for label, r in runs.items():
        reference = "hd" if r["size"][1] == 1080 else "ref"
        if label != reference:
            r["vs_" + reference] = probes(
                root / (reference + name), root / (label + name), r["size"]
            )
        if "delivery" in r and r["backend"] == "alloy":
            scores = take_metrics.compare(
                root / ("cycles" + name), root / (label + name), size=(1920, 1080)
            )
            r["vs_cycles"] = scores
            r["raw_wall_ratio"] = runs["cycles"]["wall_s"] / r["wall_s"]
            r["raw_delivery_ratio"] = (
                runs["cycles"]["delivery"]["component_sum_s"] / r["delivery"]["component_sum_s"]
            )
    return runs


def collect(root, finish, oidn, blender=None):
    checks = read(root / "recheck.json")
    plan = read(root / "design" / "trial.json")
    matches(plan, {"all_inputs_preserved": True})
    rebuild = checks["checks"]
    durations([r["wall_s"] for r in rebuild.values()], checks["elapsed_s"])
    table = build(root)
    require(
        table == (root / RADIAL).read_bytes() and paired(table) == (root / PAIRED).read_bytes(),
        "Changed material response",
    )
    matches(
        rebuild["polish"],
        {
            "script": digest(HERE / "alloy_polish.py"),
            "source": digest(root / "design" / "original.blend"),
            "outputs": {"table.bin": digest(root / "polish" / "table.bin")},
        },
    )
    for lib, file in (("alloy_transfer", RADIAL), ("alloy_relief", PAIRED)):
        matches(rebuild[lib], {"shader": digest(root / file)})
    material = positive(
        *(rebuild[k]["wall_s"] for k in ("polish", "alloy_transfer", "alloy_relief"))
    )
    report = {"rechecks": checks, "response": read(root / "polish" / "receipt.json"), "shots": {}}
    for name in SHOTS:
        design = plan["projects"][name]
        audit = read(root / "design" / (name + "-report.json"))
        matches(design, {"audit": audit})
        matches(design["observed_geometry"], {"passed": True, "frames_checked": 96})
        matches(design["separation"], {"passed": True})
        prep = positive(
            *(
                design[k]
                for k in ("plan_wall_s", "build_s", "reopen_s", "geometry_s", "separation_s")
            )
        )
        dest = root / ("export" + name)
        scene = read(dest / "scene.json")
        matches(
            rebuild[name],
            {
                "source": audit["blend_sha256"],
                "script": digest(HERE / "alloy_extract.py"),
                "outputs": {key: digest(dest / key) for key in ("tri.bin", "scene.json")},
            },
        )
        require([r["frame"] for r in scene["frames"]] == MOVIE, "Incomplete motion")
        matches(scene, {"project": audit["blend_sha256"], "triangles": digest(dest / "tri.bin")})
        extra = positive(rebuild[name]["wall_s"], material)
        runs = analyse(root, name, finish, oidn, list(matrix()), prep, extra, blender)
        report["shots"][name] = {
            "design": design,
            "objects": len(scene["objects"]),
            "triangles": sum(o["count"] for o in scene["objects"]),
            "runs": runs,
        }
        print(name, len(runs), flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("finish", type=Path)
    p.add_argument("oidn", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--render", metavar="BLENDER")
    a = p.parse_args()
    write(a.output, collect(a.root, a.finish, a.oidn, a.render))
