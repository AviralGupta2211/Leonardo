"""Repeat the revised product study or revalidate existing render and movie receipts."""

import argparse
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from typing import NamedTuple

from . import cards_movie, halo_score, lathe_record
from .finish_design import revised
from .finish_run import identities
from .halo_run import digest, write
from .lathe_diagnostics import diagnose
from .lathe_panels import plates
from .lathe_record import SUBJECTS, Arm, archive, durations, matches, read, settings
from .lathe_run import check
from .lathe_schema import require


class Film(NamedTuple):
    arm: Arm
    method: str = "cycles"


METHODS = [
    ("raw", 8, 4, "raw"),
    ("color", 8, 4, "color"),
    ("guided", 8, 4, "guided"),
    ("guided16", 16, 4, "guided"),
    ("disk", 8, 5, "guided"),
    ("hybrid", 8, 6, "guided"),
]


def matrix(edited):
    entries = {}
    pairs = []
    for h in [360] if edited else [360, 1080]:
        prefix, ref, fast = (
            ("", "reference", "fast") if h == 360 else ("hd", "hdReference", "hdFast")
        )
        entries[ref] = Film(Arm(h, 64, threshold=0.02))
        entries[fast] = Film(Arm(h, 8, threshold=0.05))
        pairs.append((ref, fast))
        for label, n, mode, option in METHODS:
            entries[prefix + label] = Film(Arm(h, n, mode), option)
            pairs.append((ref, prefix + label))
    entries["movie"] = Film(Arm(1080, 8, 4, selected="full"), "color")
    if not edited:
        entries["conventional"] = Film(Arm(1080, 8, threshold=0.05, selected="full"))
        pairs.append(("conventional", "movie"))
    return entries, pairs


def files(root, oidn, method):
    return SimpleNamespace(
        binary=root / "finish",
        lut=root / "agx.png",
        display=root / "display.dylib",
        oidn=oidn,
        filter=method,
    )


def render(root, name, label, film, blender, oidn):
    a = film.arm
    if film.method == "cycles":
        lathe_record.run(root, name, label, a, blender)
        return
    f = files(root, oidn, film.method)
    cmd = [
        sys.executable,
        "-m",
        "experiments.finish_run",
        root / (name + ".json"),
        root / (label + name),
        f.binary,
        f.display,
        f.lut,
        "--oidn",
        oidn,
        "--height",
        str(a.height),
        "--samples",
        str(a.samples),
        "--mode",
        str(a.mode),
        "--filter",
        film.method,
        "--frames",
        a.selected,
        "--seed",
        str(a.seed),
    ]
    subprocess.run(cmd, check=True)


def project(root, name):
    scene = root / (name + ".json")
    require(revised(name) == scene.read_bytes(), "Revised design changed")
    audit = root / (name + "-audit.json")
    receipt = read(root / (name + "-project.json"))
    matches(receipt, {"audit_sha256": digest(audit), "machine": "arm64"})
    durations(
        [receipt[k]["wall_s"] for k in ("construction", "export", "reopen")], receipt["wall_s"]
    )
    report = read(audit)
    matches(
        report,
        {
            "passed": True,
            "frames_checked": 96,
            "fps": 24,
            "resolution": [1920, 1080],
            "source_sha256": digest(scene),
            "blend_sha256": digest(root / (name + ".blend")),
        },
    )
    return {"audit": report, "build": receipt}


def validate_times(r):
    rows = r["writes"]
    w = r["worker"]["wall_s"]
    durations([w, r["prepare_s"], r["filter_setup_s"]], r["wall_s"])
    # Only adjacent frames can overlap. The native writer must hand off
    # the current frame before the next frame can begin rendering.
    durations([v["worker"]["wall_s"] for v in rows], w)
    durations([v[k] for v in rows for k in ("display_s", "png_s", "filter_s")], w)
    durations([v["worker"]["gpu_s"] for v in rows], w)
    gpu_done = host_done = 0.0
    for row in rows:
        gpu = row["worker"]
        require(gpu["gpu_s"] <= gpu["wall_s"], "GPU timing exceeds native elapsed")
        # One frame may be in flight on Metal while Python processes its predecessor.
        host_start = max(gpu_done + gpu["wall_s"], host_done)
        gpu_done = host_start
        host_done = host_start + sum(row[k] for k in ("filter_s", "display_s", "png_s"))
    require(host_done <= w, "Impossible pipeline timing")
    for k in ("filter_s", "display_s", "png_s", "gpu_s"):
        values = [v["worker"][k] if k == "gpu_s" else v[k] for v in rows]
        matches(r, {k: sum(values)})
    # Even raw runs bracket the no-op with two timer reads.
    require(r["filter"] == "raw" or r["filter_s"] > 0, "Inconsistent filter timing")


def verify(root, name, label, film, code):
    a = film.arm
    if film.method == "cycles":
        return lathe_record.verify(root, name, label, a, None)
    folder = root / (label + name)
    r = read(folder / "result.json")
    matches(
        r,
        {
            **settings(a, root / (name + ".json")),
            "backend": "finish",
            "mode": a.mode,
            "filter": film.method,
            "code": code,
            "machine": "arm64",
        },
    )
    require([v["frame"] for v in r["writes"]] == r["frames"], "Wrong frame list")
    rows = [v["worker"] for v in r["writes"]]
    check(rows, r["frames"])
    matches(r, {"device": rows[0]["device"]})
    validate_times(r)
    require(
        {p.name for p in folder.glob("*.png")} == {f"frame_{i:04d}.png" for i in r["frames"]},
        "Unexpected timeline",
    )
    for row in r["writes"]:
        require(row["sha256"] == digest(folder / f"frame_{row['frame']:04d}.png"), "Changed PNG")
    r["receipt_sha256"] = digest(folder / "result.json")
    r["sha256"] = [row["sha256"] for row in r["writes"]]
    r["frame_s"] = [row["worker"]["wall_s"] for row in r.pop("writes")]
    return r


def check_archive_cost(t):
    durations(
        [
            t["png_verify_decode_and_raw_write_s"],
            t["png_and_rgb24_sha256_s"],
            *(t[k]["wall_s"] for k in ("encode", "probe", "decode")),
            t["verification_s"],
        ],
        t["wall_s"],
    )


def delivery(root, name, label, run, built, execute):
    stem = name if label == "movie" else name + "-Cycles"
    dest = root / (stem + "-lossless")
    src = root / (label + name)
    if execute:
        cards_movie.encode(src, dest, height=1080)
    movie = archive(src, dest, run["sha256"])
    check_archive_cost(movie["timings"])
    start = perf_counter()
    checks = diagnose(src, root / (name + ".json"))
    seconds = perf_counter() - start
    checks["rows"] = [r for r in checks["rows"] if r["issues"]]
    stages = [built["build"]["wall_s"], run["wall_s"], movie["timings"]["wall_s"], seconds]
    require(all(math.isfinite(t) and t > 0 for t in stages), "Invalid delivery costs")
    return {
        "movie": movie,
        "checks": checks,
        "diagnostics_s": seconds,
        "component_sum_s": sum(stages),
        "integrity_passed": checks["passed"],
        "qualified": False,
    }


def collect(root, oidn, render_with=None):
    projects, runs, comparisons, movies = {}, {}, {}, {}
    cache = {method: identities(files(root, oidn, method)) for method in ("raw", "guided", "color")}
    gpus = set()
    for name, (_, edited) in SUBJECTS.items():
        projects[name] = project(root, name)
        entries, pairs = matrix(edited)
        for label, film in entries.items():
            key = label + name
            if render_with:
                render(root, name, label, film, render_with, oidn)
            r = runs[key] = verify(root, name, label, film, cache.get(film.method))
            gpus.add(
                r["devices"][0].split(" (GPU - ")[0] if film.method == "cycles" else r["device"]
            )
            if film.arm.selected == "full":
                movies[key] = delivery(root, name, label, r, projects[name], bool(render_with))
        for left, right in pairs:
            a, b = left + name, right + name
            comparisons[a + "-" + b] = halo_score.compare(root / a, root / b)
    require(len(gpus) == 1, "Mixed devices")
    require(
        len({r["blender"] for r in runs.values() if r["backend"] == "cycles"}) == 1,
        "Mixed Blender versions",
    )
    with TemporaryDirectory() as tmp:
        panels = plates(root, Path(tmp) / "panels", 991, "color", "reference")
    return {
        "qualified": False,
        "integrity_passed": all(v["integrity_passed"] for v in movies.values()),
        "projects": projects,
        "runs": runs,
        "comparisons": comparisons,
        "movies": movies,
        "panels": panels,
        "frames": sum(len(r["frames"]) for r in runs.values()),
        "render_s": sum(r["wall_s"] for r in runs.values()),
        "compare_s": sum(q["wall_s"] for q in comparisons.values()),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("oidn", type=Path)
    p.add_argument("file", type=Path)
    p.add_argument("--render", metavar="BLENDER")
    a = p.parse_args()
    result = collect(a.root, a.oidn, a.render)
    write(a.file, result)
    if not result["integrity_passed"]:
        raise SystemExit("At least one timeline failed diagnostics")
