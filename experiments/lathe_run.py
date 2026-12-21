"""Time an editable studio shot from validated source to hashed RGB frames."""

import argparse
import json
import math
import struct
import tempfile
from pathlib import Path
from time import perf_counter, process_time

from PIL import Image

from .halo_run import digest, write
from .lathe_schema import load, require, segments
from .lumen_run import frames
from .paper_series import _timed

HERE = Path(__file__).resolve().parent


def geometry(d):
    start = 0
    edges = bytearray()
    records = []
    names = list(d["materials"])
    for ob in d["objects"]:
        p = ob["profile"]
        r, z = zip(*p, strict=True)
        records.append((max(r), min(z), max(z), 0, start, len(p), names.index(ob["material"]), 0))
        for a, b in segments(p):
            edges.extend(struct.pack("<4f", *a, *b))
        start += len(p)
    return edges, records


def payload(d, selected, lut, accel=False):
    if accel:
        from .lathe_bvh import pack_nodes
    with Image.open(lut) as table:
        require(table.mode == "RGB" and table.size == (65 * 65, 65), "Expected AgX display table")
        colors = table.convert("RGBA").tobytes()
    materials = d["materials"]
    lights = d["lights"]
    edges, mesh = geometry(d)
    out = bytearray(struct.pack("<4I", len(mesh), len(edges) // 16, len(materials), len(lights)))
    out.extend(edges)
    for m in materials.values():
        out.extend(struct.pack("<8f", *m["base"], m["metal"], m["rough"], m["finish"], 0, 0))
    out.extend(colors)
    for frame in selected:
        i = frame - 1
        camera = d["camera"][i]
        out.extend(struct.pack("<8f", *camera[:3], camera[6], *camera[3:6], 0))
        for o in lights:
            p = o["poses"][i]
            out.extend(struct.pack("<8f", *p[:3], o["radius"], *p[3:], 0))
        for ob, record in zip(d["objects"], mesh, strict=True):
            p = ob["poses"][i]
            out.extend(struct.pack("<12f4I", *p[:3], 0, *p[3:], *record))
        if accel:
            nodes = pack_nodes(d["objects"], frame)
            require(len(nodes) == 48 * (2 * len(mesh) - 1), "Bad acceleration structure")
            out.extend(nodes)
    return out


def sources(a):
    return {
        "binary": digest(a.binary),
        "lut": digest(a.lut),
        **{
            name: digest(HERE / name)
            for name in (
                "lathe_geometry.metal",
                "lathe_shade.metal",
                "lathe_path.metal",
                "lathe_pixel.metal",
            )
        },
    }


def check(rows, selected):
    require(len(rows) == len(selected), "Wrong worker record count")
    for i, row in enumerate(rows, 1):
        require(row["index"] == i and row["device"], "Invalid receipt")
        for k in ("wall_s", "gpu_s"):
            require(0 <= row[k] and math.isfinite(row[k]), "Invalid timing")
    require(len({r["device"] for r in rows}) == 1, "Mixed devices")


def run(a):
    start, cpu = perf_counter(), process_time()
    dest = a.dest.resolve()
    dest.mkdir(parents=True)
    code = sources(a)
    identity = digest(a.scene)
    d = load(a.scene)
    selected = frames(a.frames)
    h = a.height
    w = h * 16 // 9
    cmd = [str(a.binary.resolve(strict=True)), str(HERE)]
    cmd.extend(map(str, [w, h, a.samples, len(selected), int(a.bvh), a.mode, a.seed]))
    writes = []
    with (
        tempfile.TemporaryFile() as inp,
        tempfile.TemporaryFile(dir=dest) as rgb,
        tempfile.TemporaryFile() as log,
    ):
        inp.write(payload(d, selected, a.lut, a.bvh))
        inp.seek(0)
        prepare = perf_counter() - start
        worker = _timed(cmd, inp, rgb, log)
        stride = w * h * 3
        require(rgb.tell() == stride * len(selected), "Missing RGB frames")
        log.seek(0)
        rows = [json.loads(line) for line in log]
        check(rows, selected)
        rgb.seek(0)
        transfer = perf_counter()
        for f, row in zip(selected, rows, strict=True):
            file = dest / f"frame_{f:04d}.png"
            Image.frombytes("RGB", (w, h), rgb.read(stride)).save(file, compress_level=1)
            writes.append({"frame": f, "sha256": digest(file), "worker": row})
        transfer = perf_counter() - transfer
    require(sources(a) == code and digest(a.scene) == identity, "Input changed")
    data = {
        "scene_sha256": identity,
        "size": [w, h],
        "frames": selected,
        "backend": "lathe",
        "bvh": a.bvh,
        "samples": a.samples,
        "mode": a.mode,
        "seed": a.seed,
        "code": code,
        "writes": writes,
        "worker": worker,
        "prepare_s": prepare,
        "transfer_png_s": transfer,
        "gpu_s": sum(row["gpu_s"] for row in rows),
        "driver_cpu_s": process_time() - cpu,
        "wall_s": perf_counter() - start,
    }
    write(dest / "result.json", data)
    print(
        dest.name,
        {k: round(data[k], 4) for k in ("wall_s", "prepare_s", "gpu_s", "transfer_png_s")},
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scene", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("lut", type=Path)
    p.add_argument("--height", type=int, choices=[180, 360, 720, 1080], default=360)
    p.add_argument("--samples", type=int, default=4)
    p.add_argument("--mode", type=int, default=1)
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--frames", default="1,48,96")
    p.add_argument("--bvh", action="store_true")
    run(p.parse_args())
