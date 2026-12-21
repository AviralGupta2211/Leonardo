"""Compare staged RGB encoders in all orders, with full offline movie verification."""

import argparse
import hashlib
import subprocess
import sys
from itertools import permutations
from pathlib import Path
from time import perf_counter

from . import duet, paper_series, shard, stream_record, stream_sink
from .alloy_record import positive
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require
from .stream_relay import SIZE


def versions():
    return {
        key: digest(Path(__file__).with_name(key + ".py"))
        for key in ("shard", "shard_record", "stream_sink", "duet", "cards_movie", "paper_series")
    }


def frames(root):
    return [root / f"{i:03}.rgb" for i in range(1, 97)]


def sources(folder):
    path = folder / "result.json"
    info = read(path)["sink"]
    require(
        digest(folder / "movie.mp4") == info["movie_sha256"]
        and info["rgb_sha256"] == info["decoded_rgb_sha256"]
        and len(set(info["rgb_sha256"])) == len(info["rgb_sha256"]) == 96,
        "Changed source",
    )
    return info, {
        "receipt": digest(path),
        "movie": info["movie_sha256"],
        "rgb": info["rgb_sha256"],
        "probe": info["probe"],
        "versions": versions(),
    }


def prepare(folder, root, info, binding):
    start = perf_counter()
    (root / "input").mkdir(parents=True)
    decoded = stream_record.decode(folder / "movie.mp4", info)
    for frame, pixels, sha in zip(frames(root / "input"), decoded, binding["rgb"], strict=True):
        require(hashlib.sha256(pixels).hexdigest() == sha, "Wrong source pixels")
        with frame.open("xb") as f:
            f.write(pixels)
    write(root / "inputs.json", {"binding": binding, "stage_s": perf_counter() - start})


def schedule():
    for i, order in enumerate(permutations((1, 2, 4))):
        for index, count in enumerate(order):
            yield f"{i + 1}-{index + 1}-{count}", count


def execute(root, label, count):
    paths = frames(root / "input")
    out = root / label
    if count == 1:
        data = duet.encode((p.read_bytes() for p in paths), out / "movie.mp4", SIZE)
    else:
        data = shard.encode(paths, out / "movie.mp4", SIZE, parts=count)
    write(out / "result.json", {"parts": count, "arm": label, "sink": data, "versions": versions()})


def timed(root, label, count):
    out = root / label
    out.mkdir()
    with (out / "worker.log").open("x+b") as log:
        cost = paper_series._timed(
            [
                sys.executable,
                "-m",
                "experiments.shard_record",
                str(root),
                str(out),
                "--worker",
                label,
                str(count),
            ],
            subprocess.DEVNULL,
            log,
            log,
        )
    write(out / "clock.json", {**cost, "receipt": digest(out / "result.json")})
    print(label, cost["wall_s"], flush=True)


def audit(root, label, count, binding):
    out = root / label
    path = out / "result.json"
    clock = read(out / "clock.json")
    matches(clock, {"receipt": digest(path)})
    data = read(path)
    matches(data, {"parts": count, "arm": label, "versions": binding["versions"]})
    sink = data["sink"]
    matches(
        sink,
        {
            "rgb_sha256": binding["rgb"],
            "decoded_rgb_sha256": binding["rgb"],
            "probe": binding["probe"],
        },
    )
    positive(clock["cpu_s"], clock["peak_rss_bytes"], sink["encode_s"], sink["verify_s"])
    durations([sink["encode_s"], sink["verify_s"]], sink["wall_s"])
    durations([sink["wall_s"]], clock["wall_s"])
    matches(sink, stream_sink._verify(out / "movie.mp4", SIZE, binding["rgb"]))
    require(digest(path) == clock["receipt"] and read(out / "clock.json") == clock, "Changed trial")
    return {
        "parts": count,
        "arm": label,
        "clock": clock,
        **{k: sink[k] for k in ("wall_s", "encode_s", "verify_s", "movie_sha256", "movie_bytes")},
    }


def study(folder, root, run):
    info, binding = sources(folder)
    if run:
        prepare(folder, root, info, binding)
        for label, count in schedule():
            timed(root, label, count)
    manifest = read(root / "inputs.json")
    matches(manifest, {"binding": binding})
    positive(manifest["stage_s"])
    results = [audit(root, name, n, binding) for name, n in schedule()]
    require(len({r["clock"]["receipt"] for r in results}) == 18, "Reused trial")
    require(
        [digest(p) for p in frames(root / "input")] == binding["rgb"]
        and sources(folder)[1] == binding
        and read(root / "inputs.json") == manifest,
        "Changed inputs",
    )
    return {**manifest, "cases": results}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("output", type=Path, nargs="?")
    p.add_argument("--worker", nargs=2)
    p.add_argument("--run", action="store_true")
    args = p.parse_args()
    if args.worker:
        label, count = args.worker
        require(
            (label, int(count)) in schedule() and args.work == args.source / label, "Wrong worker"
        )
        execute(args.source, label, int(count))
    elif args.output is None:
        p.error("Expected a fresh report path")
    else:
        write(args.output, study(args.source, args.work, args.run))
