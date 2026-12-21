"""Run one native or bordered Interval delivery. See window.md for comparisons."""

import argparse
import hashlib
import json
import math
import os
import resource
import subprocess
import sys
from contextlib import closing
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from . import dispatch_control, interval_run, stream_sink, window_cycles, window_film, window_plan
from .alloy_cycles import BOUNCES, LOOK, digest, write
from .lathe_record import durations
from .lathe_schema import require, unique


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def inputs(path):
    """Bind the original Interval build and the exact blend that will be opened."""
    path = path.expanduser().resolve(strict=True)
    if path.is_dir():
        path = path / "interval.blend"
    require(path.name == "interval.blend" and path.is_file(), "Expected stage/interval.blend")
    saved, source = interval_run._read_worker(path.parent)
    job = source["job"]
    require(
        job["mode"] == "build"
        and job["shot"] in ("original", "edit")
        and saved["derived"] == source["derived"] == digest(path),
        "Changed Interval build",
    )
    return path, {
        "shot": job["shot"],
        "project": source["derived"],
        "parent": job["project"],
        "scene_sha256": job["scene_sha256"],
        "build_sha256": digest(path.parent / "result.json"),
    }


def make_job(source, args):
    full = args.frames == "full"
    adaptive = args.adaptive
    if adaptive is None:
        adaptive = 0.02 if args.samples >= 64 else 0.05
    require(
        1 <= args.samples <= 65536
        and 0 <= adaptive <= 1
        and 0 <= args.seed <= 2147483647
        and 16 <= args.margin <= args.height
        and 1 <= args.runs <= 96,
        "Invalid sampling or window parameters",
    )
    return {
        **source,
        "mode": args.mode,
        "size": [args.height * 16 // 9, args.height],
        "frames": list(window_plan.FRAMES if full else window_plan.PILOT),
        "samples": args.samples,
        "adaptive": adaptive,
        "seed": args.seed,
        "grid": args.grid,
        "margin": args.margin,
        "runs": args.runs,
        "transport": args.transport,
        "movie": full,
        "save_png": not full or args.keep_frames,
    }


def check_worker(job, plan, report, elapsed):
    """Replay the plan and verify the native settings and actual requested poses."""
    require(report["job"] == job, "Different render job")
    require(plan == window_plan.schedule(job, plan["bounds"]), "Inconsistent 96-pose plan")
    settings = report["settings"]
    expected = {
        "device": "GPU",
        "compute_device_type": "METAL",
        "samples": job["samples"],
        "seed": job["seed"],
        "use_animated_seed": False,
        "use_adaptive_sampling": job["adaptive"] > 0,
        "denoise": True,
        "denoiser": "OPENIMAGEDENOISE",
        "denoising_use_gpu": True,
        "prefilter": "ACCURATE",
        "quality": "HIGH",
        "guides": "RGB_ALBEDO_NORMAL",
        "layer_denoise": True,
        "pixel_filter_type": "BOX",
        "dither_intensity": 0,
        "use_persistent_data": True,
        "bounces": BOUNCES,
        "view": "AgX",
        "look": LOOK,
        "camera": "Track",
        "format": {"tga": "TARGA_RAW", "png": "PNG"}[job["transport"]],
    }
    require(
        all(settings[k] == v for k, v in expected.items())
        and settings["devices"]
        and settings["blender"]
        and settings["sampling_pattern"]
        and settings["meshes"] > 0
        and math.isclose(settings["threshold"], job["adaptive"], rel_tol=1e-6),
        "Unexpected native Cycles settings",
    )
    rows = report["writes"]
    require(
        [r["frame"] for r in rows]
        == job["frames"]
        == list(window_plan.FRAMES if job["movie"] else window_plan.PILOT),
        "Unexpected timeline",
    )
    require(
        0 <= report["plan_s"]
        and all(0 < r["seconds"] for r in rows)
        and report["plan_s"] + sum(r["seconds"] for r in rows) <= elapsed < math.inf,
        "Inconsistent renderer timing",
    )
    for row in rows:
        f, pose = row["frame"], row["pose"]
        require(row["rect"] == plan["rects"][f - 1], f"Wrong border at {f}")
        require(
            len(pose["eye"]) == 3
            and len(pose["key"]) == 4
            and pose["key"][3] > 0
            and all(math.isfinite(v) for v in (*pose["eye"], *pose["key"], pose["angle"])),
            "Bad pose",
        )
    for key in ("eye", "key", "angle"):
        require(all(a["pose"][key] != b["pose"][key] for a, b in pairwise(rows)), f"Static {key}")
    require(len({r["pose"]["key"][3] for r in rows}) > 1, "Static lamp energy")


def _finish(frame, job, plan, scratch, dest):
    """Consume one closed still while Blender proceeds with the next pose."""
    begin = perf_counter()
    rect = plan["rects"][frame - 1]
    bound = None if plan["bounds"] is None else plan["bounds"][frame - 1]
    path = scratch / f"frame_{frame:04d}.{job['transport']}"
    crop = window_film.read_crop(path, rect)
    loaded = perf_counter()
    image, guard = window_film.assemble(crop, rect, job["size"], bound)
    pixels = image.tobytes()
    rgb_hash = hashlib.sha256(pixels).hexdigest()
    png_hash = None
    if job["save_png"]:
        png = dest / f"frame_{frame:04d}.png"
        if image is crop and job["transport"] == "png":
            os.link(path, png)
        else:
            with png.open("xb") as stream:
                image.save(stream, format="PNG", compress_level=1)
        png_hash = digest(png)
    path.unlink()  # Only the just-consumed scratch frame, owned by this invocation.
    return pixels, {
        "frame": frame,
        "guard": guard,
        "rgb_sha256": rgb_hash,
        "sha256": png_hash,
        "read_s": loaded - begin,
        "finish_s": perf_counter() - loaded,
    }


def produce(cmd, dest, scratch, job, result):
    """One producer. Closing the generator on encoder failure also reaps Blender."""
    start = perf_counter()
    plan = None
    completed = []
    with (
        (dest / "cycles.log").open("xb") as log,
        subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        ) as child,
    ):
        try:
            for frame in dispatch_control.events(child.stdout, log, job["frames"]):
                if plan is None:
                    plan = read(dest / "plan.json")
                    require(plan == window_plan.schedule(job, plan["bounds"]), "Bad window plan")
                pixels, row = _finish(frame, job, plan, scratch, dest)
                completed.append(row)
                yield pixels
                del pixels
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            if child.returncode:
                raise subprocess.CalledProcessError(child.returncode, cmd)
        finally:
            if child.returncode is None:
                child.stdout.close()
                child.kill()
    elapsed = perf_counter() - start
    worker = read(dest / "worker.json")
    check_worker(job, plan, worker, elapsed)
    require(
        worker["plan_sha256"] == digest(dest / "plan.json") and read(dest / "plan.json") == plan,
        "Plan changed during rendering",
    )
    writes = []
    first = {}
    for row, finish in zip(worker["writes"], completed, strict=True):
        f = row["frame"]
        require(f == finish["frame"], "Mismatched frame")
        previous = first.setdefault(finish["rgb_sha256"], f)
        writes.append({**row, **finish, "duplicate_of": None if previous == f else previous})
    w, h = job["size"]
    result.update(
        **worker,
        worker_sha256=digest(dest / "worker.json"),
        worker={
            "wall_s": elapsed,
            "cpu_s": usage.ru_utime + usage.ru_stime,
            "peak_rss_bytes": usage.ru_maxrss * (1024 if sys.platform == "linux" else 1),
        },
        unique_rgb=len(first),
        size_runs=plan["size_runs"],
        rect_runs=plan["rect_runs"],
        planned_fraction=plan["fraction"],
        fraction=sum(window_plan.area(r["rect"]) for r in writes) / (w * h * len(writes)),
    )
    result["writes"] = writes


def render(args):
    start, cpu = perf_counter(), process_time()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    project, source = inputs(args.stage)
    job = make_job(source, args)
    dest = args.dest.absolute()
    dest.mkdir(parents=True)
    result = {}
    with TemporaryDirectory(prefix=".window-", dir=dest) as temp:
        scratch = Path(temp)
        request = {**job, "dest": str(dest), "scratch": str(scratch)}
        path = dest / "job.json"
        write(path, request)
        cmd = [
            args.blender,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            project,
            "--python-exit-code",
            "1",
            "-P",
            Path(window_cycles.__file__).resolve(),
            "--",
            path,
        ]

        def validate():
            require(
                result
                and inputs(project) == (project, source)
                and read(path) == request
                and digest(dest / "plan.json") == result["plan_sha256"]
                and digest(dest / "worker.json") == result["worker_sha256"],
                "Changed delivery inputs",
            )

        prep_s = perf_counter() - start
        sink = None
        with closing(produce(cmd, dest, scratch, job, result)) as frames:
            if job["movie"]:
                sink = stream_sink.encode(
                    frames, dest / "movie.mp4", tuple(job["size"]), validate=validate
                )
                require(
                    sink["decoded_rgb_sha256"]
                    == sink["rgb_sha256"]
                    == [r["rgb_sha256"] for r in result["writes"]],
                    "Movie does not match the assembled take",
                )
            else:
                for _ in frames:
                    pass
                validate()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    result.update(
        job_sha256=digest(path),
        sink=sink,
        prep_s=prep_s,
        sky_rgb=list(window_film.SKY),
        trim=window_film.TRIM,
        driver_cpu_s=process_time() - cpu,
        children_cpu_s=(after.ru_utime + after.ru_stime) - (before.ru_utime + before.ru_stime),
        wall_s=perf_counter() - start,
    )
    write(dest / "result.json", result)
    return result


def checked(stage, dest, *, redecode=False):
    """Offline receipt and artifact check. Request a new movie decode explicitly."""
    _, source = inputs(stage)
    data = read(dest / "result.json")
    for name in ("job", "plan", "worker"):
        require(digest(dest / f"{name}.json") == data[f"{name}_sha256"], f"Changed {name}")
    job = read(dest / "job.json")
    job.pop("dest")
    job.pop("scratch")
    require(
        job == data["job"] and all(job[k] == v for k, v in source.items()),
        "Wrong saved project",
    )
    plan, worker = read(dest / "plan.json"), read(dest / "worker.json")
    elapsed = data["worker"]["wall_s"]
    check_worker(job, plan, worker, elapsed)
    require(
        all(data[k] == v for k, v in worker.items() if k != "writes")
        and data["sky_rgb"] == list(window_film.SKY)
        and data["trim"] == window_film.TRIM
        and data["size_runs"] == plan["size_runs"]
        and data["rect_runs"] == plan["rect_runs"]
        and data["planned_fraction"] == plan["fraction"]
        and 0 <= data["prep_s"] <= data["wall_s"] - elapsed < math.inf,
        "Inconsistent window receipt",
    )
    size = tuple(job["size"])
    w, h = size
    area = sum(window_plan.area(r["rect"]) for r in worker["writes"])
    require(data["fraction"] == area / (w * h * len(job["frames"])), "Wrong film fraction")
    first, hashes, pngs = {}, [], set()
    for row, original in zip(data["writes"], worker["writes"], strict=True):
        require(all(row[k] == v for k, v in original.items()), "Changed exposure")
        f, sha = row["frame"], row["rgb_sha256"]
        hashes.append(sha)
        prior = first.setdefault(sha, f)
        require(row["duplicate_of"] == (prior if prior != f else None), "Wrong duplicate link")
        x, y, r, b = row["rect"]
        cuts = {"left": x, "right": w - r, "top": y, "bottom": h - b}
        require(set(row["guard"]) == {k for k, v in cuts.items() if v}, "Missing cut guard")
        for band in row["guard"].values():
            require(
                0 <= band["retained"] <= band["edge"] <= band["max"] <= window_film.MAX_CORNER
                and band["edge"] <= window_film.MAX_EDGE
                and band["retained"] <= window_film.MAX_INNER,
                "Failed crop guard",
            )
        if job["save_png"]:
            png = dest / f"frame_{f:04d}.png"
            pngs.add(png)
            image = window_film.read_crop(png, (0, 0, w, h))
            require(
                digest(png) == row["sha256"] and hashlib.sha256(image.tobytes()).hexdigest() == sha,
                "Changed saved frame",
            )
    require(set(dest.glob("*.png")) == pngs and data["unique_rgb"] == len(first), "Bad timeline")
    durations([row[k] for row in data["writes"] for k in ("read_s", "finish_s")], elapsed)
    sink, movie = data["sink"], dest / "movie.mp4"
    if job["movie"]:
        durations([sink["encode_s"], sink["verify_s"]], sink["wall_s"])
        durations([data["prep_s"], sink["wall_s"]], data["wall_s"])
        require(
            sink["verify_s"] > 0
            and sink["rgb_sha256"] == sink["decoded_rgb_sha256"] == hashes
            and not movie.is_symlink()
            and movie.stat().st_size == sink["movie_bytes"]
            and digest(movie) == sink["movie_sha256"]
            and elapsed <= sink["encode_s"] <= sink["wall_s"] <= data["wall_s"],
            "Inconsistent movie receipt",
        )
        if redecode:
            fresh = stream_sink._verify(movie, size, hashes)
            require(all(sink[k] == v for k, v in fresh.items()), "Changed movie verification")
    else:
        require(sink is None and not os.path.lexists(movie), "Pilot has an unexpected movie")
    return data


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", type=Path, help="Interval build directory or its interval.blend")
    p.add_argument("dest", type=Path, help="Fresh output directory")
    p.add_argument("mode", choices=window_plan.MODES)
    p.add_argument("--frames", choices=("pilot", "1,48,96", "full"), default="pilot")
    p.add_argument("--keep-frames", action="store_true", help="Also save PNGs in a movie run")
    p.add_argument("--height", type=int, choices=(360, 720, 1080), default=1080)
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--adaptive", type=float, help="0 disables, default .05 or .02 at 64+ samples")
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--grid", type=int, choices=(32, 64), default=32)
    p.add_argument("--margin", type=int, default=32, help="Extra pixels beyond Interval support")
    p.add_argument("--runs", type=int, default=4, help="Maximum size runs for interval mode")
    p.add_argument("--transport", choices=("png", "tga"), default="png")
    p.add_argument("--blender", default=os.getenv("BLENDER", "blender"))
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if args.frames == "full" and args.height == 720:
        raise ValueError("stream_sink supports 360p and 1080p movies")
    result = render(args)
    print(
        json.dumps(
            {
                "mode": args.mode,
                "frames": len(result["writes"]),
                **{
                    k: result[k]
                    for k in (
                        "wall_s",
                        "fraction",
                        "planned_fraction",
                        "size_runs",
                        "rect_runs",
                        "unique_rgb",
                    )
                },
            },
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
