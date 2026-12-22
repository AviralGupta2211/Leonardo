"""Fresh Forge hero deliveries with the Lumen4 Net shader and guided Fusion."""

import argparse
import os
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from . import dispatch_run, duet, fusion_build, fusion_record, lumen4_shader, rapidbuild, studio_run
from .alloy_cycles import digest, write
from .alloy_record import positive
from .alloy_transfer import build
from .forge_design import read_hashed
from .lathe_record import matches, read
from .lathe_schema import require

SHOTS = ("original", "edit")
SETTINGS = {"samples": 2, "mode": 1, "iterations": 2, "seed": 37}
SHADER = "fusion-net.metal"
WORKER = "delivery/fusion1/build"
EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
LUMEN = "86bfbe856f4f1ae06aa46cc7c4788a289b2607031b524c95511b56779aeef297"
BLENDER = Path.home() / "Applications/Blender.app/Contents/MacOS/Blender"


def protect(archive, path):
    for source in ("forge", "alloy", "finish", "delivery"):
        require(not path.resolve().is_relative_to((archive / source).resolve()), "Inside input")
    require(not path.is_symlink(), "Symlink destination")


def program(archive):
    """Regenerate uninstrumented Net and check against the published rapid probes."""
    study, sha = read_hashed(EVIDENCE / "70-lumen4/study.json")
    require(sha == LUMEN, "Changed Lumen4 study")
    matches(study, {"seed": SETTINGS["seed"], "size": [1920, 1080]})
    matches(study["settings"], {"rapid": [SETTINGS["samples"], SETTINGS["mode"]]})
    alloy = archive / "alloy"
    info = fusion_record.verify_build(
        archive / WORKER, archive / "forge/hero", alloy, fusion_build.OIDN
    )
    require(info == study["build"], "Different Fusion installation")
    data = lumen4_shader.source(build(alloy), "net")
    code = {
        SHADER: sha256(data).hexdigest(),
        "agx.png": digest(archive / "finish/agx.png"),
        "relay": info["sha256"]["relay"],
    }
    for shot in SHOTS:
        row = next(r for r in study["results"] if r["name"] == f"rapid-{shot}-net")
        matches(row, {"profile_index": SETTINGS["iterations"]})
        matches(row["code"], code)
    return data, info


def deliver(archive, root, shot, blender):
    start = perf_counter()
    request, payload = dispatch_run.plan(shot)
    solved = perf_counter()
    built = rapidbuild.build(root, shot, payload, "hero", blender, export=True)
    prepared = perf_counter()
    data, info = program(archive)
    shader = root / SHADER
    with shader.open("xb") as output:
        output.write(data)
    shutil.copy2(archive / WORKER / "relay", root / "relay")
    require(digest(root / "relay") == info["sha256"]["relay"], "Changed native worker")
    ready = perf_counter()
    movie = duet.render(root, shot, archive / "finish", shader, root / "movie", **SETTINGS)
    rendered = perf_counter()
    for name, sha in built["sha256"].items():
        require(digest(root / name) == sha, "Changed Forge output")
    project = built["sha256"][f"design/{shot}.blend"]
    matches(movie, {"project": project, **SETTINGS})
    hashes = movie["sink"]["rgb_sha256"]
    require(len(hashes) == len(set(hashes)) == 96, "Missing or repeated frames")
    matches(movie["sink"], {"decoded_rgb_sha256": hashes})
    receipt = root / "design" / f"{shot}-receipt.json"
    result = root / "movie/result.json"
    require(read(receipt) == built and read(result) == movie, "Changed receipt")
    mp4 = digest(root / "movie/movie.mp4")
    matches(movie["sink"], {"movie_sha256": mp4})
    write(
        root / "delivery.json",
        {
            "shot": shot,
            "route": "fluxfilm",
            "request": request,
            "project": project,
            "builders": studio_run.builders(),
            "fusion": info,
            "movie": mp4,
            "build_receipt": digest(receipt),
            "movie_receipt": digest(result),
            "solve_s": solved - start,
            "build_s": prepared - solved,
            "shader_s": ready - prepared,
            "render_archive_s": rendered - ready,
            "readback_s": perf_counter() - rendered,
        },
    )


def attempts(folder, shot):
    """Only failed attempts can precede a success. Never choose a best take."""
    clocks = []
    for i in range(1, len(list(folder.iterdir())) + 1):
        path = folder / str(i)
        require(path.is_dir() and not path.is_symlink(), "Noncontiguous attempts")
        clock = read(path / "clock.json")
        matches(clock, {"shot": shot, "attempt": i, "log": digest(path / "delivery.log")})
        positive(clock["wall_s"], clock["cpu_s"], clock["peak_rss_bytes"])
        require(type(clock["exit"]) is int, "Invalid exit status")
        require(not clocks or clocks[-1]["exit"] != 0, "Retried successful delivery")
        if clock["exit"] == 0:
            matches(clock, {"receipt": digest(path / "delivery.json")})
        else:
            require(clock["receipt"] is None, "Failed attempt with receipt")
        clocks.append(clock)
    return clocks


def timed(archive, dest, shot, blender, index):
    root = dest / shot / str(index)
    root.mkdir()
    cmd = [
        sys.executable,
        "-m",
        "experiments.fluxfilm_run",
        archive,
        root,
        "--blender",
        blender,
        "--inner",
        shot,
    ]
    before = dispatch_run.swap()
    log = root / "delivery.log"
    with log.open("xb") as stream:
        start = perf_counter()
        with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=stream, stderr=stream) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = perf_counter() - start
    clock = {
        "shot": shot,
        "attempt": index,
        "exit": child.returncode,
        "wall_s": elapsed,
        "cpu_s": usage.ru_utime + usage.ru_stime,
        "peak_rss_bytes": usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        "swap_before": before,
        "swap_after": dispatch_run.swap(),
        "log": digest(log),
        "receipt": None if child.returncode else digest(root / "delivery.json"),
    }
    write(root / "clock.json", clock)
    print(shot, index, elapsed, "exit", child.returncode, flush=True)
    require(child.returncode == 0, f"See {log}. Use --retry to retain failed time.")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--blender", type=Path, default=BLENDER)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--capture", action="store_true")
    action.add_argument("--retry", action="store_true")
    action.add_argument("--inner", choices=SHOTS, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    protect(a.archive, a.dest)
    if a.inner:
        return deliver(a.archive, a.dest, a.inner, a.blender)
    if a.check:
        from .fluxfilm_record import preflight

        require(not a.dest.exists(), "Expected fresh destination")
        require(os.access(a.blender, os.X_OK), "Missing Blender")
        require(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Missing FFmpeg tools")
        return preflight(a.archive)
    if a.capture:
        a.dest.mkdir(parents=True)
        for shot in SHOTS:
            (a.dest / shot).mkdir()
    require({p.name for p in a.dest.iterdir()} == set(SHOTS), "Wrong campaign")
    for shot in SHOTS:
        folder = a.dest / shot
        require(not folder.is_symlink(), "Linked attempt folder")
        prior = attempts(folder, shot)
        if not prior or prior[-1]["exit"]:
            timed(a.archive, a.dest, shot, a.blender, len(prior) + 1)


if __name__ == "__main__":
    main()
