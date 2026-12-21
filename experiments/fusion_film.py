"""Audit both full guided takes from archived Forge inputs to lossless RGB movies."""

import argparse
from pathlib import Path
from types import SimpleNamespace

from . import dispatch_record, fusion_record, quota_record, relay_run, stream_relay
from .alloy_record import positive
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require


def timeline(movie):
    worker, sink = movie["worker"], movie["sink"]
    positive(movie["prep_s"], sink["encode_s"], sink["verify_s"], worker["wall_s"])
    stream_relay.validate_worker(worker["rows"], worker["wall_s"])
    durations([worker["wall_s"]], sink["encode_s"])
    durations([sink["encode_s"], sink["verify_s"]], sink["wall_s"])
    durations([movie["prep_s"], sink["wall_s"]], movie["wall_s"])


MOVIE_FIELDS = (
    "backend",
    "code",
    "shot",
    "project",
    "triangles",
    "size",
    "samples",
    "mode",
    "iterations",
    "seed",
    "prep_s",
    "sink",
    "wall_s",
)


def check(base, root, finish, shot, folder, controls, reference):
    receipt = folder / "result.json"
    sha = digest(receipt)
    movie = read(receipt)
    require(set(movie) == {*MOVIE_FIELDS, "worker", "frames"}, "Unexpected movie fields")
    shader = root / "kernels/fusion.metal"
    scene, code = relay_run.inputs(root, shot, finish, shader)
    args = SimpleNamespace(control_root=base, name=shot)
    quota_record.aligned(args, scene, code)
    matches(
        movie,
        {
            "backend": "relay-stream",
            "code": code,
            "shot": shot,
            "project": scene["project"],
            "triangles": scene["triangles"],
            "frames": stream_relay.FRAMES,
            "size": list(stream_relay.SIZE),
            "samples": 8,
            "seed": 37,
            "mode": 2,
            "iterations": 2,
        },
    )
    timeline(movie)
    quality, probes = dispatch_record.score(
        folder / "movie.mp4", movie["sink"], reference, shot, controls
    )
    require(
        sha == digest(receipt) and relay_run.inputs(root, shot, finish, shader) == (scene, code),
        "Changed receipt or inputs",
    )
    return {
        "receipt_sha256": sha,
        "worker_s": movie["worker"]["wall_s"],
        "gpu_s": sum(r["gpu_s"] for r in movie["worker"]["rows"]),
        "device": movie["worker"]["rows"][0]["device"],
        "quality": quality,
        "probes": probes,
        "cycles8_png_sha256": reference[1],
        **{k: movie[k] for k in MOVIE_FIELDS},
    }


def study(base, alloy, finish, oidn, dest):
    root = dest / "build"
    info = fusion_record.verify_build(root, base, alloy, oidn)
    controls, hashes = quota_record.references(base)
    results = []
    for shot in ("original", "edit"):
        ref = dispatch_record.frozen_control(base, shot)
        row = check(base, root, finish, shot, dest / f"film-{shot}", controls, ref)
        results.append(row)
        print(shot, row["wall_s"], row["quality"]["defects"], flush=True)
    require(info == fusion_record.verify_build(root, base, alloy, oidn), "Changed build")
    return {
        "scope": "prebuilt export through verified archive, before external review",
        "profile": "guided",
        "build": info,
        "controls": hashes,
        "results": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "alloy", "finish", "oidn", "dest", "output"):
        parser.add_argument(key, type=Path)
    options = vars(parser.parse_args())
    output = options.pop("output")
    write(output, study(**options))
