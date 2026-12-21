"""Time an unmodified Forge hero through a full-frame Cycles8 and Duet delivery.

PYTHONPATH=src python -m experiments.direct3_run original "$B" "$D/direct3/direct3-original"
Repeat with edit and a fresh destination.

Recorder contract
-----------------
clock.json as tandem_run. delivery.json as Tandem with route="direct3",
parent == project == design/SHOT.blend digest, stage_s=0.0, no stage_receipt.
Use bindings(root, shot) for builders, build_receipt, movie_receipt and
recipe() for kernels. make_job(design, shot) returns the portable movie job.
movie/{job,plan,worker,result}.json as window_run native mode, transport=tga,
project == parent, preset=hero, backend=cycles. job.json adds dest and scratch.
result has job, settings, worker (wall_s/cpu_s/peak_rss_bytes), writes (frame,
rect, pose from interval_stage.state, seconds, rgb_sha256, read_s, finish_s,
guard={}, sha256=None, duplicate_of=None), unique_rgb, fraction, sink, wall_s,
prep_s, driver_cpu_s, children_cpu_s and job_sha256/plan_sha256/worker_sha256.
Full RGB readback in sink.decoded_rgb_sha256. No retained temporary stills.
"""

import argparse
import resource
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from . import alloy_control, direct3_cycles, dispatch_run, duet, studio_run, window_run
from .alloy_cycles import digest, write
from .lathe_record import matches, read
from .lathe_schema import require


def recipe():
    """Pin the solver, measurement, render, archive and clock implementations."""
    from leonardo import gear_check, involute, transmission

    from .gear_trial import REQUESTS

    names = (
        "direct3_run",
        "direct3_cycles",
        "dispatch_run",
        "dispatch_control",
        "dispatch_cycles",
        "studio_run",
        "paper_series",
        "gear_trial",
        "rapidbuild",
        "rapidbuild_reopen",
        "forge_design",
        "forge_audit",
        "gear_reopen",
        "gear_clearance",
        "alloy_extract",
        "alloy_control",
        "alloy_cycles",
        "window_run",
        "window_plan",
        "window_film",
        "interval_plan",
        "lathe_record",
        "lathe_schema",
        "halo_run",
        "duet",
        "stream_sink",
        "cards_movie",
        "cards_metrics",
        "take_metrics",
    )
    hashes = {name: digest(Path(__file__).with_name(name + ".py")) for name in names}
    for module in (transmission, involute, gear_check):
        hashes[module.__name__] = digest(Path(module.__file__))
    hashes["requests"] = digest(REQUESTS)
    return hashes


def bindings(root, shot):
    return {
        "builders": studio_run.builders(),
        "build_receipt": digest(root / "design" / f"{shot}-receipt.json"),
        "movie_receipt": digest(root / "movie/result.json"),
    }


def make_job(design, shot):
    require(shot in studio_run.SHOTS, "Unexpected shot")
    source = alloy_control.inputs(design, shot)
    source["build_sha256"] = digest(design / f"{shot}-receipt.json")
    return direct3_cycles.native_job(source)


def check_take(dest, job, result):
    """Check the worker and every full-frame witness before archive publication."""
    matches(result, {"job": job, "fraction": 1.0, "unique_rgb": 96})
    matches(
        result["settings"],
        {
            "preset": "hero",
            "format": "TARGA_RAW",
            "color_mode": "RGB",
            "color_depth": "8",
            "use_border": False,
            "size": job["size"],
            "resolution_percentage": 100,
            "fps": 24,
            "fps_base": 1.0,
        },
    )
    for name in ("job", "plan", "worker"):
        require(digest(dest / f"{name}.json") == result[name + "_sha256"], f"Changed {name}")
    rows = result["writes"]
    require(
        [row["frame"] for row in rows] == job["frames"]
        and len({row["rgb_sha256"] for row in rows}) == 96
        and all(row["rect"] == [0, 0, *job["size"]] and not row["guard"] for row in rows),
        "Expected 96 distinct full frames",
    )


def render(root, shot, blender):
    start, cpu = perf_counter(), process_time()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    design, dest = root / "design", root / "movie"
    job = make_job(design, shot)
    dest.mkdir()
    result = {}
    with TemporaryDirectory(prefix=".direct3-", dir=dest) as tmp:
        scratch = Path(tmp)
        request = {**job, "dest": str(dest), "scratch": str(scratch)}
        path = dest / "job.json"
        write(path, request)
        job_hash = digest(path)
        cmd = [
            blender,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            design / f"{shot}.blend",
            "--python-exit-code",
            "1",
            "-P",
            Path(direct3_cycles.__file__).resolve(),
            "--",
            path,
        ]

        def validate():
            require(make_job(design, shot) == job and read(path) == request, "Changed hero inputs")
            result["job_sha256"] = job_hash
            check_take(dest, job, result)

        prep = perf_counter() - start
        # Native mode reads the entire TGA unchanged. The producer checks the
        # worker against the schedule, collects wait4 usage and reaps on failure.
        with closing(window_run.produce(cmd, dest, scratch, job, result)) as frames:
            sink = duet.encode(frames, dest / "movie.mp4", tuple(job["size"]), validate=validate)
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    rgb = [r["rgb_sha256"] for r in result["writes"]]
    matches(sink, {"decoded_rgb_sha256": rgb, "rgb_sha256": rgb})
    result.update(
        sink=sink,
        prep_s=prep,
        driver_cpu_s=process_time() - cpu,
        children_cpu_s=(after.ru_utime + after.ru_stime) - (before.ru_utime + before.ru_stime),
        wall_s=perf_counter() - start,
    )
    write(dest / "result.json", result)
    return result


def deliver(shot, blender, root):
    from . import rapidbuild

    root = root.resolve(strict=True)
    kernels, builders = recipe(), studio_run.builders()
    start = perf_counter()
    request, payload = dispatch_run.plan(shot)
    solved = perf_counter()
    build = rapidbuild.build(root, shot, payload, "hero", blender, export=False)
    built = perf_counter()
    movie = render(root, shot, blender)
    rendered = perf_counter()

    hashes = bindings(root, shot)
    require(hashes["builders"] == builders and kernels == recipe(), "Changed delivery sources")
    for name, sha in build["sha256"].items():
        require(digest(root / name) == sha, "Changed Forge product")
    require(read(root / "design" / f"{shot}-receipt.json") == build, "Changed build receipt")
    dest = root / "movie"
    require(read(dest / "result.json") == movie, "Changed movie receipt")
    project = build["sha256"][f"design/{shot}.blend"]
    job = movie["job"]
    matches(job, {"project": project, "parent": project, "build_sha256": hashes["build_receipt"]})
    check_take(dest, job, movie)
    archive = digest(dest / "movie.mp4")
    matches(movie["sink"], {"movie_sha256": archive})
    write(
        root / "delivery.json",
        {
            **hashes,
            "shot": shot,
            "route": "direct3",
            "kernels": kernels,
            "request": request,
            "parent": project,
            "project": project,
            "movie": archive,
            "solve_s": solved - start,
            "build_s": built - solved,
            "stage_s": 0.0,
            "render_archive_s": rendered - built,
            "readback_s": perf_counter() - rendered,
        },
    )


def timed(argv, root):
    from .paper_series import _timed

    before = dispatch_run.swap()
    with (root / "delivery.log").open("x+b") as log:
        clock = _timed(
            [sys.executable, "-m", "experiments.direct3_run", *argv, "--inner"],
            subprocess.DEVNULL,
            log,
            log,
        )
    clock.update(
        swap_before=before,
        swap_after=dispatch_run.swap(),
        driver_peak_rss_native=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        receipt=digest(root / "delivery.json"),
    )
    write(root / "clock.json", clock)
    print(root.name, clock, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("shot", choices=studio_run.SHOTS)
    parser.add_argument("blender", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--inner", action="store_true", help=argparse.SUPPRESS)
    argv = sys.argv[1:] if argv is None else argv
    args = parser.parse_args(argv)
    if args.inner:
        deliver(args.shot, args.blender, args.root)
    else:
        args.root.mkdir(parents=True)
        timed(argv, args.root)


if __name__ == "__main__":
    main()
