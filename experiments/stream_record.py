"""Compare the saved-frame and piped Relay routes under one continuous clock each.

Use a fresh output directory for --run. A replay without --run checks saved
artifacts again, including decoded frames. This is a transport experiment.
"""

import argparse
import hashlib
import resource
import sys
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter, process_time
from types import SimpleNamespace

from . import cards_movie, relay_record, relay_run, stream_relay, take_metrics
from .alloy_record import positive
from .alloy_transfer import build
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require
from .relay_shader import source
from .stream_relay import FRAMES, SIZE


def timed(fn, *args):
    key = resource.RUSAGE_CHILDREN
    before = resource.getrusage(key)
    start, cpu = perf_counter(), process_time()
    fn(*args)
    elapsed, host = perf_counter() - start, process_time() - cpu
    after = resource.getrusage(key)
    return {
        "wall_s": elapsed,
        "cpu_s": host + after.ru_utime - before.ru_utime + after.ru_stime - before.ru_stime,
        "max_child_rss_native_lifetime": after.ru_maxrss,
        "max_self_rss_native_lifetime": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "platform": sys.platform,
    }


def run(base, finish, shader, name, folder, route):
    if route == "stream":
        stream_relay.render(
            base, name, finish, shader, folder / "stream", samples=2, mode=1, iterations=4
        )
    else:
        relay_run.run(
            SimpleNamespace(
                root=base,
                name=name,
                finish=finish,
                shader=shader,
                dest=folder / "png",
                mode=1,
                samples=2,
                seed=37,
                iterations=4,
                height=1080,
                frames="full",
            )
        )
        cards_movie.encode(folder / "png", folder / "archive", height=1080, probe_threads=0)


def decode(path, receipt):
    probe, _ = cards_movie._probe(path, SIZE, threads=0)
    matches(receipt, {"probe": probe, "movie_bytes": path.stat().st_size})
    with TemporaryFile() as raw:
        cards_movie._decode(path, raw)
        raw.seek(0)
        yield from stream_relay.rgb_frames(raw, SIZE, len(FRAMES))


def binding(name, folder, route):
    bound = {"shot": name, "route": route, "result_sha256": digest(folder / route / "result.json")}
    if route == "png":
        bound["archive_sha256"] = digest(folder / "archive" / "receipt.json")
    return bound


def check_clock(costs, name, folder):
    require(set(costs) == {"stream", "png"}, "Missing route")
    for route, timing in costs.items():
        matches(timing, binding(name, folder, route))
        positive(
            timing["wall_s"],
            timing["cpu_s"],
            timing["max_child_rss_native_lifetime"],
            timing["max_self_rss_native_lifetime"],
        )


def check_archive(record):
    matches(
        record,
        {
            "width": SIZE[0],
            "height": SIZE[1],
            "frames": FRAMES,
            "fps": 24,
            "encoder": {"codec": "libx264rgb", "crf": 0, "preset": "ultrafast", "input": "rgb24"},
        },
    )
    t = record["timings"]
    elapsed = [t[k]["wall_s"] for k in ("encode", "probe", "decode")]
    elapsed.extend(
        t[k]
        for k in ("png_verify_decode_and_raw_write_s", "png_and_rgb24_sha256_s", "verification_s")
    )
    positive(*elapsed, t["wall_s"])
    durations(elapsed, t["wall_s"])


def compare_frames(saved, streamed, folder):
    hashes = []
    for i, a, b in zip(FRAMES, saved, streamed, strict=True):
        ref = take_metrics._read(folder / f"frame_{i:04d}.png", SIZE)
        require(a == ref.tobytes(), f"Archive differs from PNG {i}")
        require(a == b, f"Changed RGB pixels at frame {i}")
        hashes.append(hashlib.sha256(a).hexdigest())
    return hashes


def verify(base, finish, shader, name, folder, timings):
    check_clock(timings, name, folder)
    scene, code = relay_run.inputs(base, name, finish, shader)
    expected = {
        "project": scene["project"],
        "triangles": scene["triangles"],
        "code": code,
        "size": list(SIZE),
        "frames": FRAMES,
        "samples": 2,
        "seed": 37,
        "iterations": 4,
        "mode": 1,
    }
    records = {}
    for route, backend in (("png", "relay"), ("stream", "relay-stream")):
        record = read(folder / route / "result.json")
        records[route] = record
        matches(record, {"backend": backend, **expected})
        require(record["wall_s"] > 0, "Invalid render duration")
        durations([record["wall_s"]], timings[route]["wall_s"])
    saved = records["png"]
    streamed = records["stream"]
    matches(streamed, {"shot": name})
    worker, sink = streamed["worker"], streamed["sink"]
    durations([streamed["prep_s"], sink["wall_s"]], streamed["wall_s"])
    durations([worker["wall_s"]], sink["encode_s"])
    durations([sink["encode_s"], sink["verify_s"]], sink["wall_s"])
    positive(streamed["prep_s"], worker["wall_s"], sink["encode_s"], sink["verify_s"])
    relay_record.check_times(saved)
    stream_relay.validate_worker(worker["rows"], worker["wall_s"])
    stream_relay.validate_worker([r["worker"] for r in saved["writes"]], saved["worker"]["wall_s"])
    matches(worker["rows"][0], {"device": saved["device"]})
    png = folder / "png"
    take_metrics._timeline(png)
    movie = folder / "stream" / "movie.mp4"
    archive = folder / "archive" / "movie.mp4"
    original = read(folder / "archive" / "receipt.json")
    check_archive(original)
    hashes = compare_frames(decode(archive, original), decode(movie, sink), png)
    matches(
        sink, {"rgb_sha256": hashes, "decoded_rgb_sha256": hashes, "movie_sha256": digest(movie)}
    )
    durations([saved["wall_s"], original["timings"]["wall_s"]], timings["png"]["wall_s"])
    png_hashes = [digest(png / f"frame_{i:04d}.png") for i in FRAMES]
    matches(
        original,
        {
            "movie_sha256": digest(archive),
            "rgb24_sha256": hashes,
            "decoded_rgb24_sha256": hashes,
            "png_sha256": png_hashes,
        },
    )
    for row, frame, sha in zip(saved["writes"], FRAMES, png_hashes, strict=True):
        matches(row, {"frame": frame, "sha256": sha})
    check_clock(timings, name, folder)
    return {
        "shot": name,
        **expected,
        "device": saved["device"],
        "timings": timings,
        "rgb_sha256": hashes,
        "stream_movie_sha256": sink["movie_sha256"],
        "archive_movie_sha256": original["movie_sha256"],
        "stream_worker_s": worker["wall_s"],
        "stream_verify_s": sink["verify_s"],
        "png_driver_s": saved["wall_s"],
        "archive_s": original["timings"]["wall_s"],
        "saved_over_stream": timings["png"]["wall_s"] / timings["stream"]["wall_s"],
    }


def study(base, alloy, finish, dest, execute, reverse=False):
    shader = base / "kernels" / "joint.metal"
    require(shader.read_bytes() == source(build(alloy), "joint"), "Unexpected shader")
    if execute:
        dest.mkdir()
    rows = []
    for name, order in (("original", ("png", "stream")), ("edit", ("stream", "png"))):
        if reverse:
            order = order[::-1]
        folder = dest / name
        if execute:
            folder.mkdir()
            costs = {}
            for route in order:
                costs[route] = timed(run, base, finish, shader, name, folder, route)
                costs[route].update(binding(name, folder, route))
                print(name, route, costs[route], flush=True)
            write(folder / "clock.json", costs)
        timings = read(folder / "clock.json")
        require(list(timings) == list(order), "Unexpected order")
        row = verify(base, finish, shader, name, folder, timings)
        rows.append(row)
        print(name, "matched RGB", len(row["rgb_sha256"]), row["saved_over_stream"], flush=True)
    return {"scope": "export through verified lossless movie", "reverse": reverse, "shots": rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "alloy", "finish", "dest", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--run", action="store_true")
    p.add_argument("--reverse", action="store_true")
    a = p.parse_args()
    write(a.output, study(a.base, a.alloy, a.finish, a.dest, a.run, a.reverse))
