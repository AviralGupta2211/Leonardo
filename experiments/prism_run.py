"""Meter all Metal setup, transport, read-back, PNG encoding and hashing on one shot."""

import argparse
import json
import math
import struct
import tempfile
from pathlib import Path
from time import perf_counter, process_time

from PIL import Image

from .halo_run import digest, write
from .halo_scene import payload, validate
from .lumen_run import frames
from .paper_series import _timed


def pack(p):
    values = list(map(float, payload(p).split()))
    # The Metal camera normalizes both the original and the projected
    # forward vector. Check the float representation before dispatch.
    cam = struct.unpack("<6f", struct.pack("<6f", *values[:6]))
    delta = [cam[i] - cam[i + 3] for i in range(3)]
    if math.hypot(*delta[:2]) <= 1e-12 * max(1, math.hypot(*delta)):
        raise ValueError("Degenerate float camera")
    return struct.pack("<192d", *values, *([0.0] * (192 - len(values))))


def check(row, index, pixels, grid):
    repaired = row["repaired"]
    if type(repaired) is not int or not 0 <= repaired <= pixels or (grid < 11 and repaired):
        raise ValueError("Invalid CPU request")
    if not math.isfinite(row["repair_s"]) or row["repair_s"] < 0:
        raise ValueError("Missing recovery time")
    if (
        row["frame"] != index
        or not isinstance(row["device"], str)
        or not row["device"]
        or not all(math.isfinite(row[k]) and row[k] >= 0 for k in ("gpu_s", "wall_s"))
    ):
        raise ValueError("Invalid Metal receipt")
    count = row["primary"]
    if type(count) is not int:
        raise ValueError("Invalid ray count")
    if 1 <= grid <= 8 and count != pixels * grid**2:
        raise ValueError("Unexpected uniform ray count")
    count -= repaired * 16
    if grid in (0, 9, 10, 11, 12) and (
        count < pixels + 16 * repaired or count > pixels * 17 or (count - pixels) % 16
    ):
        raise ValueError("Unexpected adaptive ray count")


def sources(binary, folder):
    return {
        name: digest(path)
        for name, path in [
            ("binary", binary),
            ("prism_trace.metal", folder / "prism_trace.metal"),
            ("prism_cap.metal", folder / "prism_cap.metal"),
        ]
    }


def run(a):
    wall, cpu = perf_counter(), process_time()
    dest = a.dest.resolve()
    dest.mkdir(parents=True)
    identity = digest(a.scene)
    scene = json.loads(a.scene.read_text())
    if scene.get("version") != 1 or [p["frame"] for p in scene["frames"]] != list(range(1, 97)):
        raise ValueError("Bad scene")
    for p in scene["frames"]:
        validate(p)
    selected = frames(a.frames)
    h = a.height
    w = h * 16 // 9
    count = len(selected)
    cmd = [
        str(a.binary.resolve(strict=True)),
        str(a.shaders.resolve(strict=True)),
        str(w),
        str(h),
        str(a.grid),
        str(count),
    ]
    code = sources(a.binary, a.shaders)
    writes = []
    with (
        tempfile.TemporaryFile() as inp,
        tempfile.TemporaryFile(dir=dest) as rgb,
        tempfile.TemporaryFile() as log,
    ):
        for f in selected:
            inp.write(pack(scene["frames"][f - 1]))
        inp.seek(0)
        worker = _timed(cmd, inp, rgb, log)
        stride = w * h * 3
        if rgb.tell() != stride * count:
            raise ValueError("Bad Metal frame count")
        log.seek(0)
        rows = [json.loads(line) for line in log]
        if len({r["device"] for r in rows}) != 1:
            raise ValueError("Expected one adapter")
        rgb.seek(0)
        transfer = perf_counter()
        for i, (f, row) in enumerate(zip(selected, rows, strict=True), 1):
            check(row, i, w * h, a.grid)
            raw = rgb.read(stride)
            file = dest / f"frame_{f:04d}.png"
            Image.frombytes("RGB", (w, h), raw).save(file, compress_level=1)
            writes.append({"frame": f, "sha256": digest(file), "worker": row})
        transfer = perf_counter() - transfer
    if sources(a.binary, a.shaders) != code or digest(a.scene) != identity:
        raise ValueError("Input changed")
    data = {
        "scene_sha256": identity,
        "size": [w, h],
        "frames": selected,
        "backend": "METAL",
        "grid": a.grid,
        "code": code,
        "writes": writes,
        "worker": worker,
        "transfer_png_s": transfer,
        "gpu_s": sum(row["gpu_s"] for row in rows),
        "driver_cpu_s": process_time() - cpu,
        "wall_s": perf_counter() - wall,
    }
    write(dest / "result.json", data)
    print(
        dest.name, {k: round(data[k], 5) for k in ("wall_s", "gpu_s", "transfer_png_s")}, flush=True
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scene", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("--height", type=int, choices=[360, 720, 1080], default=360)
    p.add_argument("--shaders", type=Path, default=Path(__file__).resolve().parent)
    p.add_argument(
        "--grid",
        type=int,
        choices=range(13),
        default=0,
        help="0 center, 1..8 uniform grid, 9 cone, 10 curved, 11 broad precision, 12 grazing precision",
    )
    p.add_argument("--frames", default="1,48,96")
    run(p.parse_args())
