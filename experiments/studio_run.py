"""Time one fresh Forge request through a verified lossless Interval movie.

From the repository root, on a reserved machine with ffmpeg and ffprobe on PATH::

    export PYTHONPATH=src
    Y=${PYTHON:-python3}
    B="$HOME/Applications/Blender.app/Contents/MacOS/Blender"
    R=output/delivery/studio1
    mkdir -p "$R"
    for shot in original edit; do
        for route in native fixed moving interval; do
            "$Y" -m experiments.studio_run "$shot" "$route" "$B" "$R/$route-$shot" || exit 1
        done
    done
    "$Y" -m experiments.studio_audit "$R" "$R-audits" --blender "$B"
    "$Y" -m experiments.studio_record "$R" "$R-reviewed.json" --audits "$R-audits"

Each destination must be new. Keep failed attempts and account for retries.
The parent measures interpreter startup through exit, including the solve,
independent Forge reopen, editable derivative, Window and full RGB readback.
Offline comparison and creative review are outside this development clock.
"""

import argparse
import resource
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from . import dispatch_run
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require

SHOTS = ("original", "edit")
ROUTES = ("native", "fixed", "moving", "interval")


def builders():
    """Bind the scene recipe as well as the independently saved projects."""
    names = (
        "forge_stage",
        "forge_housing",
        "forge_wheels",
        "gear_finish",
        "gear_studio",
        "interval_stage",
    )
    return {name: digest(Path(__file__).with_name(name + ".py")) for name in names}


def window_args(root, route, blender):
    from . import window_run

    require(route in ROUTES, "Unexpected Studio route")
    return window_run.parser().parse_args(
        [
            str(root / "stage"),
            str(root / "movie"),
            route,
            "--frames",
            "full",
            "--transport",
            "tga",
            "--height",
            "1080",
            "--samples",
            "8",
            "--adaptive",
            "0.05",
            "--seed",
            "37",
            "--grid",
            "32",
            "--margin",
            "32",
            "--runs",
            "4",
            "--blender",
            str(blender),
        ]
    )


def bindings(root, shot):
    return {
        "build_receipt": digest(root / "design" / f"{shot}-receipt.json"),
        "stage_receipt": digest(root / "stage/result.json"),
        "movie_receipt": digest(root / "movie/result.json"),
        "builders": builders(),
    }


def deliver(shot, route, blender, root):
    from . import interval_run, rapidbuild, window_run

    args = window_args(root, route, blender)
    recipe = builders()
    start = perf_counter()
    request, payload = dispatch_run.plan(shot)
    solved = perf_counter()
    build = rapidbuild.build(root, shot, payload, "hero", blender, export=False)
    built = perf_counter()
    stage = interval_run.build(
        argparse.Namespace(design=root / "design", shot=shot, dest=args.stage, blender=blender)
    )
    staged = perf_counter()
    movie = window_run.render(args)
    rendered = perf_counter()

    # The sink already decoded every frame inside render. Pin the full chain
    # again before the child can announce a completed delivery.
    hashes = bindings(root, shot)
    require(hashes["builders"] == recipe, "Changed scene recipe")
    for name, sha in build["sha256"].items():
        require(digest(root / name) == sha, "Changed Forge product")
    require(read(root / "design" / f"{shot}-receipt.json") == build, "Changed build receipt")
    require(read(args.stage / "result.json") == stage, "Changed stage receipt")
    require(read(args.dest / "result.json") == movie, "Changed movie receipt")
    parent = build["sha256"][f"design/{shot}.blend"]
    matches(stage["job"], {"shot": shot, "project": parent, "mode": "build"})
    _, source = window_run.inputs(args.stage)
    matches(movie, {"job": window_run.make_job(source, args), "unique_rgb": 96})
    rgb = [row["rgb_sha256"] for row in movie["writes"]]
    require(len(rgb) == len(set(rgb)) == 96, "Incomplete or repeated movie")
    archive = window_run.digest(args.dest / "movie.mp4")
    matches(movie["sink"], {"movie_sha256": archive, "rgb_sha256": rgb, "decoded_rgb_sha256": rgb})
    write(
        root / "delivery.json",
        {
            **hashes,
            "shot": shot,
            "route": route,
            "request": request,
            "parent": parent,
            "project": stage["derived"],
            "movie": archive,
            "solve_s": solved - start,
            "build_s": built - solved,
            "stage_s": staged - built,
            "render_archive_s": rendered - staged,
            "readback_s": perf_counter() - rendered,
        },
    )


def timed(argv, root):
    from .paper_series import _timed

    before = dispatch_run.swap()
    with (root / "delivery.log").open("x+b") as log:
        clock = _timed(
            [sys.executable, "-m", "experiments.studio_run", *argv, "--inner"],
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
