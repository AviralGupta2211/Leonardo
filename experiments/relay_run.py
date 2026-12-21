"""Stream Relay RGB24 frames from an audited rigid scene to hashed PNGs."""

import argparse
import json
import os
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter

from PIL import Image

from .alloy_run import pack
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_run import check
from .lathe_schema import require, unique
from .lumen_run import frames

SHOTS = ("original", "edit", "variation")


def inputs(root, name, finish, shader):
    require(name in SHOTS, "Invalid shot")
    export = root / ("export" + name)
    design = root / "design"
    report = design / (name + "-report.json")
    project = digest(design / (name + ".blend"))
    scene = read(export / "scene.json")
    matches(scene, {"project": project, "triangles": digest(export / "tri.bin")})
    audit = read(report)
    matches(audit, {"blend_sha256": project, "passed": True, "frames_checked": 96})
    for key, path in (
        ("plan_sha256", design / (name + ".json")),
        ("measured_sha256", report.with_suffix(".measured.json")),
    ):
        if key in audit or path.exists():
            matches(audit, {key: digest(path)})
    paths = [finish / "agx.png", root / "relay", shader, report, export / "scene.json"]
    require(len({p.name for p in paths}) == len(paths), "Ambiguous input filename")
    return scene, {p.name: digest(p) for p in paths}


def append_lut(stream, path):
    # Alloy's pack rewinds the file for its reader.
    stream.seek(0, os.SEEK_END)
    with Image.open(path, formats=["PNG"]) as table:
        require(
            table.size == (65 * 65, 65) and table.mode in ("RGB", "RGBA") and not table.is_animated,
            "Invalid AgX display table",
        )
        stream.write(table.convert("RGBA").tobytes())
    stream.seek(0)


def save_frame(dest, frame, size, rgb):
    start = perf_counter()
    path = dest / f"frame_{frame:04d}.png"
    Image.frombytes("RGB", size, rgb).save(path, compress_level=1)
    sha = digest(path)
    # Filtering and display are included in the native GPU time.
    return {"frame": frame, "sha256": sha, "filter_s": 0.0, "display_png_s": perf_counter() - start}


def render(command, inp, log, dest, size, selected):
    stride = size[0] * size[1] * 3
    outputs = []
    pending = deque()
    with ThreadPoolExecutor(max_workers=2) as pool:
        begin = perf_counter()
        with subprocess.Popen(command, stdin=inp, stderr=log, stdout=subprocess.PIPE) as child:
            for frame in selected:
                # Bound outstanding RGB buffers and collect in timeline order.
                if len(pending) == 2:
                    outputs.append(pending.popleft().result())
                rgb = child.stdout.read(stride)
                if len(rgb) != stride:
                    log.seek(-min(log.tell(), 3500), os.SEEK_END)
                    detail = log.read().decode(errors="replace")
                    raise RuntimeError(f"Short RGB24 frame {frame}: {detail}")
                pending.append(pool.submit(save_frame, dest, frame, size, rgb))
            require(not child.stdout.read(1), "Extra RGB24 output")
            _, status, cost = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            require(child.returncode == 0, "Relay renderer failed")
        elapsed = perf_counter() - begin
        outputs.extend(job.result() for job in pending)

    log.seek(0)
    rows = [json.loads(line, object_pairs_hook=unique) for line in log]
    check(rows, selected)
    setup = rows[0]["setup_s"]
    durations([setup, *(row["wall_s"] for row in rows)], elapsed)
    for index, (record, row) in enumerate(zip(outputs, rows, strict=True), 1):
        matches(row, {"index": index, "setup_s": setup})
        require(isinstance(row["device"], str) and setup > 0, "Invalid worker receipt")
        durations([row["pose_s"], row["gpu_s"]], row["wall_s"])
        record["worker"] = row
    return outputs, {
        "wall_s": elapsed,
        "cpu_s": cost.ru_utime + cost.ru_stime,
        "peak_rss_bytes": cost.ru_maxrss,
    }


def run(args):
    start = perf_counter()
    for key, low, high in (
        ("iterations", 0, 5),
        ("samples", 1, 256),
        ("mode", 0, 3),
        ("seed", 0, 2147483647),
    ):
        value = getattr(args, key)
        require(type(value) is int and low <= value <= high, f"Invalid {key}")
    h = args.height
    require(type(h) is int and h in (360, 1080), "Invalid height")
    w = h * 16 // 9
    selected = frames(args.frames)
    scene, code = inputs(args.root, args.name, args.finish, args.shader)
    data = args.root / ("export" + args.name) / "tri.bin"
    command = [(args.root / "relay").absolute(), args.shader, str(args.iterations)]
    with TemporaryFile() as inp, TemporaryFile() as log:
        pack(inp, scene, data, w, h, selected, args.samples, args.mode, args.seed)
        append_lut(inp, args.finish / "agx.png")
        args.dest.mkdir()
        setup = perf_counter() - start
        outputs, worker = render(command, inp, log, args.dest, (w, h), selected)
    # Includes the PNG tail. Individual PNG durations can overlap each other and the worker.
    wall = perf_counter() - start
    require(
        inputs(args.root, args.name, args.finish, args.shader) == (scene, code), "Input changed"
    )
    result = {
        "backend": "relay",
        "code": code,
        "triangles": scene["triangles"],
        "project": scene["project"],
        "device": outputs[0]["worker"]["device"],
        "frames": selected,
        "size": [w, h],
        "mode": args.mode,
        "samples": args.samples,
        "seed": args.seed,
        "iterations": args.iterations,
        "setup_s": setup,
        "wall_s": wall,
        "worker": worker,
        "writes": outputs,
    }
    write(args.dest / "result.json", result)
    gpu = sum(r["worker"]["gpu_s"] for r in outputs)
    print(args.dest.name, round(wall, 4), round(gpu, 4), flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("name", choices=SHOTS)
    p.add_argument("dest", type=Path)
    p.add_argument("finish", type=Path)
    p.add_argument("shader", type=Path)
    p.add_argument("--iterations", type=int, choices=range(6), required=True)
    p.add_argument("--height", type=int, choices=(360, 1080), default=1080)
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--mode", type=int, choices=range(4), default=2)
    p.add_argument("--frames", default="1,48,96")
    p.add_argument("--seed", type=int, default=37)
    run(p.parse_args(argv))


if __name__ == "__main__":
    main()
