"""Reopen both Fluxfilm deliveries and score every decoded pair against pinned Direct."""

import argparse
import json
from pathlib import Path

from . import (
    direct3_record,
    dispatch_record,
    dispatch_run,
    fusion_film,
    relay_run,
    take_metrics,
    window_record,
)
from . import fluxfilm_run as run
from .alloy_cycles import digest, write
from .alloy_record import positive
from .forge_design import read_hashed
from .lathe_record import durations, matches, read
from .lathe_schema import require, unique
from .stream_relay import FRAMES, SIZE

DIRECT = "dd29bb42d84d8bef92c994eeffefa6e62694a081ecd4d21c340744bdd6f4db26"


def controls(archive):
    study, sha = read_hashed(run.EVIDENCE / "66-direct/study.json")
    require(sha == DIRECT, "Changed Direct study")
    probes = read(run.EVIDENCE / "70-lumen4/study.json")["results"]
    base = archive / "forge/hero"
    for shot in run.SHOTS:
        row = study["shots"][shot]
        root = archive / f"delivery/direct3/direct3-{shot}"
        direct3_record.recheck(root, row)
        matches(row["quality"], {"thresholds": take_metrics._LIMITS, "passed": True})
        request, plan = dispatch_run.plan(shot)
        matches(row, {"request": request, "shot": shot, "builders": run.studio_run.builders()})
        require(plan == (base / f"design/{shot}.json").read_bytes(), "Use native Python for plans")
        require(plan == (root / f"design/{shot}.json").read_bytes(), "Different Direct plan")
        probe = next(p for p in probes if p["name"] == f"rapid-{shot}-net")
        require(
            digest(base / f"export{shot}/scene.json") == probe["code"]["scene.json"],
            "Changed reference trajectory",
        )
        require(digest(base / f"export{shot}/tri.bin") == probe["triangles"], "Changed mesh")
    return study["shots"]


def preflight(archive):
    run.program(archive)
    controls(archive)
    print("CPU checks passed for Net, Fusion, both hero plans and Direct archives.")


def timing(clocks, delivery, build, movie, direct_s):
    clock = clocks[-1]
    dispatch_record.check_time(clock, delivery, build, movie)
    fusion_film.timeline(movie)
    fields = ("solve_s", "build_s", "shader_s", "render_archive_s", "readback_s")
    phases = {k: delivery[k] for k in fields}
    positive(*phases.values())
    durations(list(phases.values()), clock["wall_s"])
    total = sum(c["wall_s"] for c in clocks)
    worker, sink = movie["worker"], movie["sink"]
    return {
        "end_to_end_s": total,
        "direct_s": direct_s,
        "direct_over_net": direct_s / total,
        "retry_cost_s": sum(c["wall_s"] for c in clocks[:-1]),
        "attempts": clocks,
        "diagnostics": {
            **phases,
            "forge": build["timing"],
            "prep_s": movie["prep_s"],
            "worker_s": worker["wall_s"],
            "setup_s": worker["rows"][0]["setup_s"],
            "gpu_s": sum(r["gpu_s"] for r in worker["rows"]),
            "encode_including_render_s": sink["encode_s"],
            "verify_s": sink["verify_s"],
        },
    }


def decoded(folder, sink):
    hashes = sink["rgb_sha256"]
    require(len(hashes) == len(set(hashes)) == len(FRAMES), "Missing or repeated frames")
    matches(sink, {"decoded_rgb_sha256": hashes, "movie_sha256": digest(folder / "movie.mp4")})
    writes = [{"frame": i, "rgb_sha256": h} for i, h in zip(FRAMES, hashes, strict=True)]
    return window_record.verified(folder, {"job": {"movie": True}, "writes": writes, "sink": sink})


def inspect(archive, folder, shot, direct, data, info):
    clocks = run.attempts(folder, shot)
    require(clocks and clocks[-1]["exit"] == 0, "Incomplete delivery")
    root = folder / str(len(clocks))
    base = archive / "forge/hero"
    d = read(root / "delivery.json")
    build, expected = dispatch_record.check_project(root, shot, "fluxfilm", base)
    matches(d, {**expected, "fusion": info, "builders": direct["builders"]})
    dispatch, sha = read_hashed(direct3_record.DISPATCH)
    require(sha == direct3_record.DISPATCH_SHA, "Changed Dispatch study")
    prior = {row["project"] for row in dispatch["results"]}
    prior.update((direct["project"], digest(base / f"design/{shot}.blend")))
    require(d["project"] not in prior, "Reused project")
    direct_root = archive / f"delivery/direct3/direct3-{shot}"
    report = f"design/{shot}-report.json"
    require(
        read(root / report) == {**read(direct_root / report), "blend_sha256": d["project"]},
        "Different geometry or audit",
    )
    shader = root / run.SHADER
    require(shader.read_bytes() == data, "Wrong Net program")
    scene, code = relay_run.inputs(root, shot, archive / "finish", shader)
    matches(code, {"relay": info["sha256"]["relay"]})
    movie = read(root / "movie/result.json")
    matches(
        movie,
        {
            "shot": shot,
            "backend": "relay-stream",
            "project": d["project"],
            "triangles": scene["triangles"],
            "code": code,
            "size": list(SIZE),
            "frames": FRAMES,
            **run.SETTINGS,
        },
    )
    rows = movie["worker"]["rows"]
    with (root / "movie/renderer.log").open() as stream:
        require(
            rows == [json.loads(line, object_pairs_hook=unique) for line in stream],
            "Different worker log",
        )
    clock = timing(clocks, d, build, movie, direct["clock"]["wall_s"])
    require(
        any(
            device.startswith(rows[0]["device"] + " (GPU")
            for device in direct["settings"]["devices"]
        ),
        "Different Direct device",
    )
    sink = movie["sink"]
    matches(sink, {"movie_sha256": d["movie"]})
    control = read(direct_root / "movie/result.json")
    matches(control["sink"], {"rgb_sha256": direct["rgb_sha256"], "movie_sha256": direct["movie"]})
    require(
        not (root / "movie/movie.mp4").samefile(direct_root / "movie/movie.mp4"), "Shared movie"
    )
    scored = direct3_record.score(
        decoded(direct_root / "movie", control["sink"]), decoded(root / "movie", sink)
    )
    require(run.attempts(folder, shot) == clocks, "Changed campaign")
    matches(
        d,
        {
            "movie_receipt": digest(root / "movie/result.json"),
            "build_receipt": digest(root / f"design/{shot}-receipt.json"),
        },
    )
    for name, sha in build["sha256"].items():
        require(digest(root / name) == sha, "Changed build during scoring")
    require(
        relay_run.inputs(root, shot, archive / "finish", shader) == (scene, code),
        "Changed render inputs during scoring",
    )
    return {
        **scored,
        **clock,
        "project": d["project"],
        "request": d["request"],
        "triangles": scene["triangles"],
        "movie": d["movie"],
        "direct_movie": direct["movie"],
        "code": code,
        "device": rows[0]["device"],
        "build_receipt": d["build_receipt"],
        "movie_receipt": d["movie_receipt"],
        "rgb_sha256": sink["rgb_sha256"],
    }


def study(archive, dest):
    require({p.name for p in dest.iterdir()} == set(run.SHOTS), "Wrong campaign")
    data, info = run.program(archive)
    direct = controls(archive)
    shots = {}
    for shot in run.SHOTS:
        folder = dest / shot
        require(not folder.is_symlink(), "Linked attempt folder")
        row = shots[shot] = inspect(archive, folder, shot, direct[shot], data, info)
        print(shot, row["end_to_end_s"], row["quality"]["defects"], flush=True)
    require(len({r["device"] for r in shots.values()}) == 1, "Mixed devices")
    require(len({r["project"] for r in shots.values()}) == 2, "Shared project")
    elapsed = sum(r["end_to_end_s"] for r in shots.values())
    baseline = sum(r["direct_s"] for r in shots.values())
    return {
        "pair": {
            "end_to_end_s": elapsed,
            "direct_s": baseline,
            "direct_over_net": baseline / elapsed,
        },
        "scope": "Development only. Fresh request through verified MP4, before external scoring.",
        "delivery_qualified": False,
        "numerical_pass": all(r["quality"]["passed"] for r in shots.values()),
        "direct_sha256": DIRECT,
        "lumen4_sha256": run.LUMEN,
        "fusion": info,
        "settings": run.SETTINGS,
        "shots": shots,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "dest", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args(argv)
    run.protect(a.archive, a.output)
    require(
        not a.output.exists() and not a.output.resolve().is_relative_to(a.dest.resolve()),
        "Expected fresh report outside capture",
    )
    result = study(a.archive, a.dest)
    write(a.output, result)
    return int(not result["numerical_pass"])


if __name__ == "__main__":
    raise SystemExit(main())
