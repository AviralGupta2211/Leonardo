"""Time one fresh Aster build, reopen, render and verified movie through child exit."""

import argparse
import resource
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from . import (
    dispatch_run,
    duet,
    iris_model,
    iris_run,
    iris_stage,
    paper_series,
    prism_crop,
    window_run,
)
from .alloy_cycles import digest, write
from .lathe_record import matches, read
from .lathe_schema import require

SHOTS = ("original", "edit")
ROUTES = ("native", "fixed", "prism")


def recipe():
    names = (
        "optical_run",
        "iris_run",
        "iris_stage",
        "iris_model",
        "interval_run",
        "interval_stage",
        "interval_plan",
        "alloy_cycles",
        "window_run",
        "window_cycles",
        "window_plan",
        "window_film",
        "prism_crop",
        "prism_cycles",
        "prism_support",
        "duet",
        "stream_sink",
        "cards_movie",
        "cards_metrics",
        "take_metrics",
        "rescue_cycles",
        "lathe_record",
        "lathe_schema",
        "halo_run",
        "dispatch_control",
        "dispatch_cycles",
        "paper_series",
    )
    return {name: digest(Path(__file__).with_name(name + ".py")) for name in names}


def options(root, route, blender):
    require(route in ROUTES, "Unknown optical route")
    paths = [str(root / "stage"), str(root / "movie")]
    common = ["--frames", "full", "--blender", str(blender)]
    if route == "prism":
        return prism_crop.arguments([*paths, *common])
    return window_run.parser().parse_args(
        [*paths, route, *common, "--transport", "tga", "--samples", "8"]
    )


def render(route, args):
    if route == "prism":
        return duet._bind(prism_crop.render, stream_sink=duet)(args)
    return window_run.render(args)


def checked(root, shot, route):
    """Replay both workers' receipts against the requested recipe and route."""
    args = options(root, route, "blender")
    stage = iris_run.check(args.stage, shot)
    matches(stage, {"poses_checked": 96, "job": iris_run.source(shot)})
    require(
        read(args.stage / "worker.json") == read(args.stage / "reopen.json"),
        "Different reopened stage",
    )
    for folder in (args.stage, args.dest):
        require(
            not folder.is_symlink()
            and Path(read(folder / "job.json")["dest"]).resolve() == folder.resolve(),
            "Unexpected worker destination",
        )
    project, source = window_run.inputs(args.stage)
    require(
        not (args.stage / "interval.blend").is_symlink() and project.parent == args.stage.resolve(),
        "External stage project",
    )
    engine = prism_crop if route == "prism" else window_run
    movie = engine.checked(args.stage, args.dest)
    matches(movie, {"job": engine.make_job(source, args), "unique_rgb": 96})
    matches(
        movie["settings"], {"blender": stage["blender"], "meshes": stage["inventory"]["meshes"]}
    )
    plan = iris_model.plan(shot)
    for frame, row in enumerate(movie["writes"], 1):
        iris_stage.witness(frame, iris_model.pose(plan, frame), row["pose"])
    return stage, movie


def bindings(root, shot, route):
    return {
        "shot": shot,
        "route": route,
        "kernels": recipe(),
        "request": iris_run.source(shot),
        "stage_receipt": digest(root / "stage/result.json"),
        "movie_receipt": digest(root / "movie/result.json"),
        "project": digest(root / "stage/interval.blend"),
        "movie": digest(root / "movie/movie.mp4"),
    }


def deliver(shot, route, blender, root):
    start = perf_counter()
    args = options(root, route, blender)
    kernels, request = recipe(), iris_run.source(shot)
    prepared = perf_counter()
    stage = iris_run.build(shot, args.stage, blender)
    matches(stage, {"job": request})
    saved = digest(args.stage / "result.json")
    staged = perf_counter()
    movie = render(route, args)
    rendered = perf_counter()
    require(checked(root, shot, route) == (stage, movie), "Changed delivery receipts")
    identity = bindings(root, shot, route)
    matches(
        identity,
        {
            "request": request,
            "kernels": kernels,
            "stage_receipt": saved,
            "project": stage["derived"],
            "movie": movie["sink"]["movie_sha256"],
        },
    )
    require(read(args.dest / "result.json") == movie, "Changed movie result")
    write(
        root / "delivery.json",
        {
            **identity,
            "prep_s": prepared - start,
            "stage_s": staged - prepared,
            "render_archive_s": rendered - staged,
            "readback_s": perf_counter() - rendered,
        },
    )


def timed(argv, root):
    before = dispatch_run.swap()
    with (root / "delivery.log").open("x+b") as log:
        clock = paper_series._timed(
            [sys.executable, "-m", "experiments.optical_run", *argv, "--inner"],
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shot", choices=SHOTS)
    parser.add_argument("route", choices=ROUTES)
    parser.add_argument("blender", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--inner", action="store_true", help=argparse.SUPPRESS)
    argv = sys.argv[1:] if argv is None else argv
    args = parser.parse_args(argv)
    if args.inner:
        deliver(args.shot, args.route, args.blender, args.root)
    else:
        args.root.mkdir(parents=True)
        timed(argv, args.root)


if __name__ == "__main__":
    main()
