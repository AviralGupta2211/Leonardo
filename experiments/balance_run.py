"""Time the first-bounce correction on the original driver and retain signed linear films."""

import argparse
import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import perf_counter

import numpy as np

from .finish_run import Display
from .halo_run import digest, write
from .lathe_bvh import _bounds
from .lathe_run import HERE, check, payload
from .lathe_schema import load, require
from .lumen_run import frames
from .paper_series import _timed

COMMON = ("lathe_geometry.metal", "lathe_shade.metal", "lathe_pixel.metal", "finish_trace.metal")


def cap_bound(doc, selected):
    # Conservative for a first bounce on these opaque surfaces. Include a
    # world-space margin for the ray origin offset and intersection roundoff.
    peak = 0.0
    for frame in selected:
        for obj in doc["objects"]:
            box = _bounds(obj, frame)
            for light in doc["lights"]:
                center = light["poses"][frame - 1][:3]
                d = (
                    math.hypot(*(max(0, box[i] - x, x - box[i + 3]) for i, x in enumerate(center)))
                    - 0.001
                )
                require(d > 0 and light["radius"] <= 0.99 * d, "Unsupported cap near a hemisphere")
                peak = max(peak, light["radius"] / d)
    return peak


def files(mode, order):
    require(mode in (-1, 0, 1, 2, 3) and order in (4, 8, 16), "Bad mode")
    result = {name: (HERE / name).read_bytes() for name in COMMON}
    path = "lathe_path.metal"
    if mode == -1:
        result[path] = (HERE / path).read_bytes()
    else:
        directives = f"#define BALANCE_MODE {mode}\n#define BALANCE_ORDER {order}\n"
        result[path] = b"\n".join(
            [
                directives.encode(),
                (HERE / "flux_focus.metal").read_bytes(),
                (HERE / "balance_path.metal").read_bytes(),
            ]
        )
    return result


def config(source, name, mode, order, h, spp, seed, selected):
    return {
        "code": {k: hashlib.sha256(v).hexdigest() for k, v in files(mode, order).items()},
        "inputs": {
            k: digest(source / k) for k in ("finish", "agx.png", "display.dylib", name + ".json")
        },
        "mode": mode,
        "order": order,
        "size": [h * 16 // 9, h],
        "samples": spp,
        "seed": seed,
        "frames": selected,
    }


def run(source, dest, name, mode, order, h, spp, seed, selected):
    start = perf_counter()
    dest.mkdir()
    setup = config(source, name, mode, order, h, spp, seed, selected)
    w = setup["size"][0]
    doc = load(source / (name + ".json"))
    cap_bound(doc, selected)
    display = Display(source / "display.dylib", source / "agx.png", w, h)
    with TemporaryDirectory() as path, TemporaryFile() as inp, TemporaryFile() as log:
        for k, data in files(mode, order).items():
            (Path(path) / k).write_bytes(data)
        inp.write(payload(doc, selected, source / "agx.png", True))
        inp.seek(0)
        cmd = [source / "finish", path, *map(str, [w, h, spp, len(selected), 1, 4, seed])]
        raw = dest / "film.bin"
        with raw.open("xb") as stream:
            worker = _timed(cmd, inp, stream, log)
        log.seek(0)
        rows = [json.loads(line) for line in log]
        check(rows, selected)
    require(raw.stat().st_size == len(selected) * w * h * 36, "Incomplete output")
    results = []
    with raw.open("rb") as stream:
        for frame, row in zip(selected, rows, strict=True):
            buf = stream.read(w * h * 12)
            stream.seek(2 * w * h * 12, 1)
            color = np.frombuffer(buf, "<f4")
            require(bool(np.isfinite(color).all()), "Non-finite radiance")
            path = dest / f"frame_{frame:04d}.png"
            display(buf).save(path, compress_level=1)
            results.append(
                {
                    "frame": frame,
                    "render": row,
                    "png": digest(path),
                    "negative": int((color < 0).sum()),
                    "minimum": float(color.min()),
                    "signed": hashlib.sha256(buf).hexdigest(),
                }
            )
    report = {**setup, "worker": worker, "writes": results, "wall_s": perf_counter() - start}
    write(dest / "result.json", report)
    print(
        dest.name,
        round(worker["wall_s"], 3),
        round(sum(r["gpu_s"] for r in rows), 3),
        sum(v["negative"] for v in results),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("name")
    p.add_argument("mode", type=int)
    p.add_argument("--height", type=int, default=360, choices=(360, 1080))
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--order", type=int, default=8)
    p.add_argument("--frames", default="1,48,96")
    a = p.parse_args()
    run(
        a.source.resolve(),
        a.dest,
        a.name,
        a.mode,
        a.order,
        a.height,
        a.samples,
        a.seed,
        frames(a.frames),
    )
