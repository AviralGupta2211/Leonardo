"""Matched Forge development probes. Only --capture starts Blender."""

import argparse
import math
import re
import subprocess
from hashlib import sha256
from pathlib import Path
from statistics import fmean, median
from time import perf_counter

from PIL import Image, ImageChops

from . import caliper_cycles as worker
from . import direct3_run, take_metrics, window_film
from .alloy_cycles import digest, write
from .forge_design import read_hashed
from .lathe_record import matches, read
from .lathe_schema import require

DIRECT = Path(__file__).resolve().parents[1] / "evidence/66-direct/study.json"
PIN = "dd29bb42d84d8bef92c994eeffefa6e62694a081ecd4d21c340744bdd6f4db26"
SIZE = (1920, 1080)
SHOTS = ("original", "edit")


def controls(root):
    data, pin = read_hashed(DIRECT)
    require(pin == PIN, "Changed Direct study")
    for shot in SHOTS:
        folder = root / f"direct3-{shot}"
        control = data["shots"][shot]
        job = direct3_run.make_job(folder / "design", shot)
        matches(
            control,
            {
                "job": job,
                "movie_receipt": digest(folder / "movie/result.json"),
                "movie": digest(folder / "movie/movie.mp4"),
            },
        )
    return data["shots"]


def references(folder, control):
    # Select by decoded index, never by approximate seeking.
    select = "+".join(f"eq(n\\,{f - 1})" for f in worker.FRAMES)
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-i",
            folder / "movie/movie.mp4",
            "-vf",
            "select=" + select,
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    stride = math.prod(SIZE) * 3
    require(len(raw) == stride * len(worker.FRAMES), "Incomplete Direct decode")
    images = {}
    for i, frame in enumerate(worker.FRAMES):
        rgb = raw[i * stride : (i + 1) * stride]
        require(sha256(rgb).hexdigest() == control["rgb_sha256"][frame - 1], "Wrong Direct RGB")
        images[frame] = Image.frombytes("RGB", SIZE, rgb)
    return images


def capture(blender, source, dest, job):
    dest.mkdir()
    write(dest / "job.json", worker.request(job))
    cmd = [
        blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        source / "design" / (job["shot"] + ".blend"),
        "--python-exit-code",
        "1",
        "-P",
        Path(worker.__file__).resolve(),
        "--",
        dest,
    ]
    with (dest / "cycles.log").open("xb") as log:
        start = perf_counter()
        result = subprocess.run(cmd, check=False, stdout=log, stderr=subprocess.STDOUT)
        wall = perf_counter() - start
    write(
        dest / "clock.json",
        {
            "wall_s": wall,
            "exit": result.returncode,
            "log_sha256": digest(dest / "cycles.log"),
            "script_sha256": digest(Path(worker.__file__)),
            "worker_sha256": digest(dest / "worker.json") if result.returncode == 0 else None,
        },
    )
    result.check_returncode()


def diagnostics(log):
    # Preserve actual progress messages. A sample counter isn't a per-pixel count.
    parts = re.split(r"(?m)^CALIPER (\S+\.tga)\s*$", log)
    events = {}
    for name, chunk in zip(parts[1::2], parts[2::2], strict=True):
        require(name not in events, "Duplicate log marker")
        events[name] = [
            line.rsplit(" | ", 1)[-1]
            for line in chunk.splitlines()
            if " | Sample " in line
            or "Loading denoising kernels" in line
            or "Loading render kernels" in line
            or "Building TLAS" in line
            or "(Saving:" in line
        ]
    return events


def check_rows(report, control, wall):
    job, baseline = control["job"], control["settings"]
    matches(report, {"job": worker.request(job), "direct_settings": baseline})
    require(
        [d["name"] for d in report["hardware"]["metal_devices"]] == baseline["devices"],
        "Different Metal devices",
    )
    rows = report["writes"]
    require(
        [(r["route"], r["frame"]) for r in rows] == list(worker.schedule(job["shot"])),
        "Wrong exposure order",
    )
    initial = baseline | {
        "engine": "CYCLES",
        "use_layer_samples": "USE",
        "adaptive_min_samples": 0,
        "use_sample_subset": False,
        "layer_samples": 0,
        "time_limit": 0.0,
        "store_passes": False,
    }
    for row in rows:
        expected = initial | worker.CHANGES.get(row["route"], {})
        matches(row, {"settings": expected, "pose": control["poses"][row["frame"] - 1]})
        require(0 < row["render_write_s"] <= row["seconds"], "Invalid render timing")
    require(sum(r["seconds"] for r in rows) <= wall < math.inf, "Invalid worker timing")


def compare(frame, ref, image):
    metrics, _ = take_metrics._measure(frame, ref, image, None)
    limits = take_metrics._LIMITS
    failures = [
        k
        for k in ("luma_mae", "rgb_mae", "max_tile_mae")
        if metrics[k] > limits["max_tile_mae" if k == "max_tile_mae" else "max_" + k]
    ]
    failures += [k for k in ("ssim", "min_block_ssim") if metrics[k] < limits["min_ssim"]]
    peak = max(hi for _, hi in ImageChops.difference(ref, image).getextrema())
    return {**metrics, "max_rgb_code_error": peak, "spatial_failures": failures}


def summarize(probes):
    timings = {}
    for route in worker.CHANGES:
        rows = [r for r in probes if r["route"] == route]
        require([r["frame"] for r in rows] == list(worker.FRAMES), "Missing matched frames")
        times = [r["seconds"] for r in rows]
        timings[route] = {
            "total_s": sum(times),
            "mean_s": fmean(times),
            "median_s": median(times),
            "min_block_ssim": min(r["vs_direct"]["min_block_ssim"] for r in rows),
            "failed_frames": [r["frame"] for r in rows if r["vs_direct"]["spatial_failures"]],
            "failed_vs_current": [r["frame"] for r in rows if r["vs_current"]["spatial_failures"]]
            if route != "baseline"
            else None,
        }
    pairs = {}
    by_key = {(r["route"], r["frame"]): r["seconds"] for r in probes}
    for left, right in [("baseline", r) for r in worker.CHANGES if r != "baseline"] + [
        ("raw8", "raw1")
    ]:
        delta = [by_key[left, f] - by_key[right, f] for f in worker.FRAMES]
        pairs[f"{left}_minus_{right}"] = {
            "paired_s": delta,
            "mean_s": fmean(delta),
            "median_s": median(delta),
            "fraction_of_left": sum(delta) / timings[left]["total_s"],
        }
    return {"routes": timings, "differences": pairs}


def score(dest, control, refs):
    clock = read(dest / "clock.json")
    report, receipt = read_hashed(dest / "worker.json")
    log = dest / "cycles.log"
    matches(
        clock,
        {
            "exit": 0,
            "log_sha256": digest(log),
            "worker_sha256": receipt,
            "script_sha256": digest(Path(worker.__file__)),
        },
    )
    matches(report, {"job": read(dest / "job.json")})
    check_rows(report, control, clock["wall_s"])
    text = log.read_text(errors="replace")
    events = diagnostics(text)
    rows = report["writes"]
    names = [f"{r['route']}-{r['frame']}.tga" for r in rows]
    require(list(events) == names, "Missing or unordered render log")
    require(set(names) == {p.name for p in dest.glob("*.tga")}, "Unexpected exposure inventory")

    def image(row):
        path = dest / f"{row['route']}-{row['frame']}.tga"
        require(digest(path) == row["sha256"], "Changed exposure")
        return window_film.read_crop(path, (0, 0, *SIZE))

    current = {r["frame"]: image(r) for r in rows if r["route"] == "baseline"}
    for name, row in zip(names, rows, strict=True):
        frame = row["frame"]
        pixels = current[frame] if row["route"] == "baseline" else image(row)
        row["cycles_progress"] = events[name]
        caps = re.findall(r"Sample \d+/(\d+)", " ".join(events[name]))
        require(all(int(n) == row["settings"]["samples"] for n in caps), "Wrong sample cap")
        row["rgb_sha256"] = sha256(pixels.tobytes()).hexdigest()
        if row["route"] == "warmup":
            continue
        row["direct_rgb_sha256"] = control["rgb_sha256"][frame - 1]
        row["vs_direct"] = compare(frame, refs[frame], pixels)
        if row["route"] != "baseline":
            row["vs_current"] = compare(frame, current[frame], pixels)
    for route in worker.CHANGES:
        hashes = {r["rgb_sha256"] for r in rows if r["route"] == route}
        require(len(hashes) == len(worker.FRAMES), "Repeated image across poses")
    return {
        "project": control["project"],
        "job": report["job"],
        "movie": control["movie"],
        "clock": clock,
        "direct_settings": report["direct_settings"],
        "hardware": report["hardware"],
        "metalrt_log": [line for line in text.splitlines() if "metalrt" in line.lower()],
        "warmup": rows[0],
        "probes": rows[1:],
        **summarize(rows[1:]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("direct", type=Path)
    parser.add_argument("run", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--capture", metavar="BLENDER", type=Path)
    group.add_argument("--score", metavar="NEW_JSON", type=Path)
    args = parser.parse_args(argv)
    root, run = args.direct.resolve(strict=True), args.run.resolve()
    require(not run.is_relative_to(root), "Use a separate output directory")
    shots = controls(root)
    if args.capture:
        blender = args.capture.resolve(strict=True)
        run.mkdir(parents=True)
    if args.score:
        require(not args.score.resolve().is_relative_to(root), "Read-only Direct archive")
        require(not args.score.exists() and not args.score.is_symlink(), "Existing report")
    results = {}
    for shot, control in shots.items():
        folder = root / f"direct3-{shot}"
        dest = run / shot
        if args.capture:
            print(f"Starting {shot}, see {dest / 'cycles.log'}", flush=True)
            capture(blender, folder, dest, control["job"])
            continue
        refs = references(folder, control)
        if args.check:
            print(shot, control["project"], "verified Direct RGB", list(refs))
            continue
        results[shot] = score(dest, control, refs)
        print(shot, results[shot]["hardware"])
        for route, row in results[shot]["routes"].items():
            print(
                shot,
                route,
                f"{row['mean_s']:.4f} s",
                f"local {row['min_block_ssim']:.6f}",
                "failed vs Direct",
                row["failed_frames"],
                "vs current",
                row["failed_vs_current"],
            )
        for label, pair in results[shot]["differences"].items():
            print(shot, label, f"{pair['mean_s']:+.4f} s/frame")
    if args.score:
        write(
            args.score,
            {
                "scope": "Development probes only. No consecutive motion or delivery test.",
                "delivery_qualified": False,
                "decision": "Reject for delivery. Full take and visual review outstanding.",
                "scorer_sha256": digest(Path(__file__)),
                "temporal_assessed": False,
                "direct_study_sha256": PIN,
                "thresholds": take_metrics._LIMITS,
                "frames": list(worker.FRAMES),
                "shots": results,
            },
        )


if __name__ == "__main__":
    main()
