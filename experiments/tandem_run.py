"""Measure fresh mechanical solves with Prism support and Duet readback."""

import argparse
import resource
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from . import dispatch_run, duet, prism_crop, studio_run
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require


def recipe():
    """Pin solve, scene, lighting, Cycles settings, crop, transport and verification code."""
    from leonardo import gear_check, involute, transmission

    from .gear_trial import REQUESTS

    files = (
        "dispatch_run",
        "dispatch_control",
        "dispatch_cycles",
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
        "interval_run",
        "interval_stage",
        "interval_plan",
        "rescue_cycles",
        "lumen_bounds",
        "interval_film",
        "lathe_oidn",
        "window_cycles",
        "cards_movie",
        "cards_metrics",
        "take_metrics",
        "paper_series",
        "lathe_record",
        "lathe_schema",
        "halo_run",
        "tandem_run",
        "duet",
        "stream_sink",
        "prism_crop",
        "prism_support",
        "prism_cycles",
        "window_film",
        "window_plan",
        "window_run",
        "studio_run",
    )
    hashes = {f: digest(Path(__file__).with_name(f + ".py")) for f in files}
    for module in (transmission, involute, gear_check):
        hashes[module.__name__] = digest(Path(module.__file__))
    hashes["requests"] = digest(REQUESTS)
    return hashes


def options(root, blender):
    return prism_crop.arguments(
        [str(root / "stage"), str(root / "movie"), "--frames", "full", "--blender", str(blender)]
    )


def render(args):
    # Make the replacement local to this call. Keep the full Prism worker
    # and Stream publication contract including the final validation callback.
    return duet._bind(prism_crop.render, stream_sink=duet)(args)


def deliver(shot, blender, root):
    from . import interval_run, rapidbuild, window_run

    args = options(root, blender)
    kernels = recipe()
    builders = studio_run.builders()
    start = perf_counter()
    request, payload = dispatch_run.plan(shot)
    solved = perf_counter()
    build = rapidbuild.build(root, shot, payload, "hero", blender, export=False)
    built = perf_counter()
    stage = interval_run.build(
        argparse.Namespace(design=root / "design", shot=shot, dest=args.stage, blender=blender)
    )
    staged = perf_counter()
    movie = render(args)
    rendered = perf_counter()

    # The sink already decoded every frame inside render. Pin the full chain
    # again before the child can announce a completed delivery.
    hashes = studio_run.bindings(root, shot)
    require(hashes["builders"] == builders and kernels == recipe(), "Changed scene recipe")
    for name, sha in build["sha256"].items():
        require(digest(root / name) == sha, "Changed Forge product")
    require(read(root / "design" / f"{shot}-receipt.json") == build, "Changed build receipt")
    require(read(args.stage / "result.json") == stage, "Changed stage receipt")
    require(read(args.dest / "result.json") == movie, "Changed movie receipt")
    parent = build["sha256"][f"design/{shot}.blend"]
    matches(stage["job"], {"shot": shot, "project": parent, "mode": "build"})
    _, source = window_run.inputs(args.stage)
    matches(movie, {"job": prism_crop.make_job(source, args), "unique_rgb": 96})
    rgb = [row["rgb_sha256"] for row in movie["writes"]]
    require(len(rgb) == len(set(rgb)) == 96, "Incomplete or repeated movie")
    archive = window_run.digest(args.dest / "movie.mp4")
    matches(movie["sink"], {"movie_sha256": archive, "rgb_sha256": rgb, "decoded_rgb_sha256": rgb})
    write(
        root / "delivery.json",
        {
            **hashes,
            "shot": shot,
            "route": "tandem",
            "kernels": kernels,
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
            [sys.executable, "-m", "experiments.tandem_run", *argv, "--inner"],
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
