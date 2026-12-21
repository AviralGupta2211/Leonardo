"""Overlap persistent Cycles Metal rendering with lossless archive construction."""

import hashlib
import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from time import perf_counter

from . import alloy_control, dispatch_cycles, stream_sink, take_metrics
from .halo_run import digest, write
from .lathe_schema import require
from .stream_relay import FRAMES, SIZE


def events(pipe, log, frames):
    next_frame = iter(frames)
    for line in pipe:
        log.write(line)
        if line.startswith(dispatch_cycles.READY):
            frame = next(next_frame, None)
            require(
                frame is not None
                and line.rstrip() == dispatch_cycles.READY + str(frame).encode("ascii"),
                "Unexpected Cycles frame announcement",
            )
            yield frame
    require(next(next_frame, None) is None, "Missing Cycles frames")


def produce(cmd, work, job, result):
    start = perf_counter()
    hashes = []
    with (
        (work / "cycles.log").open("xb") as log,
        subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child,
    ):
        try:
            for frame in events(child.stdout, log, job["frames"]):
                path = work / f"frame_{frame:04d}.png"
                rgb = take_metrics._read(path, SIZE).tobytes()
                hashes.append(digest(path))
                yield rgb
            _, status, cost = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            if child.returncode:
                raise subprocess.CalledProcessError(child.returncode, cmd)
        finally:
            if child.returncode is None:
                child.stdout.close()
                child.kill()
    timing = {
        "wall_s": perf_counter() - start,
        "cpu_s": cost.ru_utime + cost.ru_stime,
        "peak_rss_bytes": cost.ru_maxrss * (1024 if sys.platform == "linux" else 1),
    }
    record = alloy_control.verify(work, job, timing)
    require(hashes == [w["sha256"] for w in record["writes"]], "Cycles PNG changed")
    result.update(record)


def render(root, name, blender, dest, samples=8):
    start = perf_counter()
    require(type(samples) is int and samples in (4, 8, 16, 32, 64), "Invalid samples")
    design = root / "design"
    source = alloy_control.inputs(design, name)
    job = {
        **source,
        "backend": "cycles",
        "size": list(SIZE),
        "frames": FRAMES,
        "samples": samples,
        "seed": 37,
        "adaptive": 0.02 if samples >= 64 else 0.05,
        "denoise": True,
    }
    dest.mkdir()
    work = dest / "frames"
    work.mkdir()
    write(work / "job.json", {**job, "dest": str(work.resolve())})
    cmd = [
        blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        design / f"{name}.blend",
        "--python-exit-code",
        "1",
        "-P",
        Path(dispatch_cycles.__file__).resolve(),
        "--",
        (work / "job.json").resolve(),
    ]
    worker = {}

    def validate():
        require(worker and alloy_control.inputs(design, name) == source, "Changed Cycles input")

    prep = perf_counter() - start
    with closing(produce(cmd, work, job, worker)) as frames:
        sink = stream_sink.encode(frames, dest / "movie.mp4", SIZE, validate=validate)
    result = {
        "backend": "cycles-stream",
        "shot": name,
        "project": source["project"],
        "worker": worker,
        "sink": sink,
        "prep_s": prep,
        "wall_s": perf_counter() - start,
    }
    write(dest / "result.json", result)
    return result


def check_readback(folder, hashes):
    take_metrics._timeline(folder)
    for frame, expected in zip(FRAMES, hashes, strict=True):
        data = take_metrics._read(folder / f"frame_{frame:04d}.png", SIZE).tobytes()
        require(hashlib.sha256(data).hexdigest() == expected, "Unexpected control RGB")
