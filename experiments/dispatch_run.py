"""Time one fresh, editable Forge delivery under a parent process clock.

The timed process reads the mechanical request, designs the wheels, builds
and reopens a Blender project, checks the geometry and produces a verified
lossless 1080p movie. The automated delivery clock stops before external
image comparison and creative review. It cannot award benchmark credit.
"""

import argparse
import json
import resource
import shutil
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from .halo_run import digest, write
from .lathe_record import read
from .lathe_schema import require

ROUTES = ("cycles4", "cycles8", "rapid", "quality")


def plan(shot):
    from leonardo.transmission import design

    from .gear_trial import REQUESTS

    require(shot in ("original", "edit"), "Unexpected development request")
    requested = read(REQUESTS)[shot]
    data = design(requested)
    payload = json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return requested, payload.encode() + b"\n"


def prepare(base, alloy, root, route):
    from .alloy_transfer import build
    from .relay_shader import source

    # The trained material lookup and AgX transform are installed assets.
    # Regenerate the shader from the validated table for each invocation.
    kernel = "joint" if route == "rapid" else "tangent"
    shader = root / f"{kernel}.metal"
    with shader.open("xb") as out:
        out.write(source(build(alloy), kernel))
    binary = base / "relay"
    shutil.copy2(binary, root / "relay")
    require(digest(binary) == digest(root / "relay"), "Changed renderer")
    return shader


def deliver(root, shot, route, blender, base, alloy, finish):
    from . import dispatch_control, rapidbuild, stream_relay

    start = perf_counter()
    request, payload = plan(shot)
    candidate = route in ("rapid", "quality")
    built = rapidbuild.build(root, shot, payload, "hero", blender, export=candidate)
    prepared = perf_counter()
    dest = root / "movie"
    if candidate:
        shader = prepare(base, alloy, root, route)
        settings = (2, 1, 4) if route == "rapid" else (8, 2, 3)
        result = stream_relay.render(
            root,
            shot,
            finish,
            shader,
            dest,
            samples=settings[0],
            mode=settings[1],
            iterations=settings[2],
        )
    else:
        result = dispatch_control.render(root, shot, blender, dest, int(route[6:]))
    require(result["project"] == built["sha256"][f"design/{shot}.blend"], "Project mismatch")
    require(len(result["sink"]["rgb_sha256"]) == 96, "Incomplete delivery")
    for name, sha in built["sha256"].items():
        require(digest(root / name) == sha, "Changed build product")
    write(
        root / "delivery.json",
        {
            "request": request,
            "shot": shot,
            "route": route,
            "project": result["project"],
            "build_s": prepared - start,
            "render_archive_s": perf_counter() - prepared,
            "build_receipt": digest(root / "design" / f"{shot}-receipt.json"),
            "movie_receipt": digest(dest / "result.json"),
            "movie": result["sink"]["movie_sha256"],
        },
    )


def swap():
    if sys.platform != "darwin":
        return None
    return subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True).strip()


def timed(argv, root):
    from .paper_series import _timed

    before = swap()
    with (root / "delivery.log").open("x+b") as log:
        timing = _timed(
            [sys.executable, "-m", "experiments.dispatch_run", *argv, "--inner"],
            subprocess.DEVNULL,
            log,
            log,
        )
    timing.update(
        swap_before=before,
        swap_after=swap(),
        driver_peak_rss_native=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        receipt=digest(root / "delivery.json"),
    )
    write(root / "clock.json", timing)
    print(root.name, timing, flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("shot", choices=("original", "edit"))
    p.add_argument("route", choices=ROUTES)
    for key in ("blender", "base", "alloy", "finish", "root"):
        p.add_argument(key, type=Path)
    p.add_argument("--inner", action="store_true", help=argparse.SUPPRESS)
    argv = sys.argv[1:] if argv is None else argv
    a = p.parse_args(argv)
    if a.inner:
        del a.inner
        deliver(**vars(a))
    else:
        a.root.mkdir()
        timed(argv, a.root)


if __name__ == "__main__":
    main()
