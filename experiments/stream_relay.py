"""Stream an audited Relay shot into a bounded, lossless encoder.

The outer timer includes input validation, film preparation, worker startup, GPU
work, encoder drain, decode verification and final input validation. It starts
at the exported scene, not at the brief or editable project.
"""

import argparse
import json
import os
import subprocess
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter

from . import relay_run, stream_sink
from .halo_run import write
from .lathe_record import durations, matches
from .lathe_run import check
from .lathe_schema import require, unique

SIZE = (1920, 1080)
FRAMES = list(range(1, 97))


def rgb_frames(pipe, size, count):
    """Read from a buffered pipe. Short reads at EOF and trailing data are fatal."""
    stride = size[0] * size[1] * 3
    for frame in range(1, count + 1):
        rgb = pipe.read(stride)
        if len(rgb) != stride:
            raise ValueError(f"Short RGB24 frame {frame}")
        yield rgb
    require(not pipe.read(1), "Extra RGB24 output")


def validate_worker(rows, elapsed):
    check(rows, FRAMES)
    setup = rows[0]["setup_s"]
    require(isinstance(rows[0]["device"], str) and setup > 0, "Invalid setup")
    durations([setup, *(r["wall_s"] for r in rows)], elapsed)
    for index, row in enumerate(rows, 1):
        matches(row, {"index": index, "setup_s": setup})
        durations([row["pose_s"], row["gpu_s"]], row["wall_s"])


def produce(command, inp, log, size, worker):
    # Close the read end on encoder failure before waiting for the renderer.
    start = perf_counter()
    with subprocess.Popen(command, stdin=inp, stdout=subprocess.PIPE, stderr=log) as child:
        try:
            yield from rgb_frames(child.stdout, size, len(FRAMES))
            _, status, cost = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            require(child.returncode == 0, "Relay process failed")
        finally:
            if child.returncode is None:
                child.stdout.close()
                child.kill()
    elapsed = perf_counter() - start
    log.seek(0)
    rows = [json.loads(line, object_pairs_hook=unique) for line in log]
    validate_worker(rows, elapsed)
    worker.update(
        wall_s=elapsed,
        cpu_s=cost.ru_utime + cost.ru_stime,
        peak_rss_native=cost.ru_maxrss,
        rows=rows,
    )


def render(root, name, finish, shader, dest, *, samples, mode, iterations, seed=37, size=SIZE):
    start = perf_counter()
    require(size in (SIZE, (640, 360)), "Invalid size")
    for key, n, lo, hi in (
        ("samples", samples, 1, 256),
        ("mode", mode, 0, 3),
        ("iterations", iterations, 0, 5),
        ("seed", seed, 0, 2147483647),
    ):
        require(type(n) is int and lo <= n <= hi, f"Invalid {key}")
    dest.mkdir()
    scene, code = relay_run.inputs(root, name, finish, shader)
    require(
        all(abs(f["camera"][3] - 36 / (2 * 59)) < 1e-7 for f in scene["frames"]),
        "Unexpected camera",
    )
    worker = {}

    def validate():
        require(worker, "Incomplete stream")
        require(relay_run.inputs(root, name, finish, shader) == (scene, code), "Input changed")

    data = root / ("export" + name) / "tri.bin"
    cmd = [(root / "relay").absolute(), shader, str(iterations)]
    with TemporaryFile() as inp, (dest / "renderer.log").open("x+b") as log:
        relay_run.pack(inp, scene, data, *size, FRAMES, samples, mode, seed)
        relay_run.append_lut(inp, finish / "agx.png")
        prep = perf_counter() - start
        with closing(produce(cmd, inp, log, size, worker)) as frames:
            sink = stream_sink.encode(frames, dest / "movie.mp4", size, validate=validate)
    result = {
        "backend": "relay-stream",
        "code": code,
        "shot": name,
        "project": scene["project"],
        "triangles": scene["triangles"],
        "frames": FRAMES,
        "size": list(size),
        "samples": samples,
        "mode": mode,
        "iterations": iterations,
        "seed": seed,
        "prep_s": prep,
        "worker": worker,
        "sink": sink,
        "wall_s": perf_counter() - start,
    }
    write(dest / "result.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "finish", "shader", "dest"):
        p.add_argument(arg, type=Path)
    p.add_argument("name", choices=relay_run.SHOTS)
    p.add_argument("--samples", type=int, default=2)
    p.add_argument("--mode", type=int, default=1)
    p.add_argument("--iterations", type=int, default=4)
    a = p.parse_args()
    result = render(**vars(a))
    print(a.name, result["wall_s"])
