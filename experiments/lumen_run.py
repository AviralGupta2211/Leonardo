"""Run one Lumen render, charging projection, Blender startup, compositing and hashing."""

import argparse
import json
import subprocess
from math import exp
from pathlib import Path
from time import perf_counter

from PIL import Image

from . import paper_series
from .lumen_stage import sha


def save(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, allow_nan=False, indent=2)
        stream.write("\n")


def plate(w, h):
    """Sample the analytic studio halo at a fixed lattice, then reconstruct bicubically."""
    nx, ny = 160, 90
    data = []
    for row in range(ny):
        v = (row + 0.5) / ny
        for col in range(nx):
            u = (col + 0.5) / nx
            back = exp(-(((u - 0.49) * 3.3) ** 2 + ((v - 0.52) * 1.7) ** 2))
            haze = exp(-(((u - 0.69 + 0.16 * v) * 2.1) ** 2 + ((v - 0.95) * 1.5) ** 2))
            data.append(
                tuple(
                    round(a + b * back + c * haze)
                    for a, b, c in [(6, 27, 8), (9, 40, 15), (15, 52, 18)]
                )
            )
    grid = Image.new("RGB", (nx, ny))
    grid.putdata(data)
    return grid.resize((w, h), Image.Resampling.BICUBIC)


def composite(base, layer, box):
    w, h = base.size
    x, y, right, top = box
    if not (0 <= x < right <= w and 0 <= y < top <= h):
        raise ValueError("Invalid crop")
    if layer.mode != "RGBA" or layer.size != (right - x, top - y):
        raise ValueError(f"Unexpected film {layer.mode} {layer.size} for {box}")
    # Reject any visible sample touching a synthetic cut. Outside the optical
    # silhouette the backdrop is exact by construction, with no receiver.
    bbox = layer.getchannel("A").getbbox()
    if not bbox:
        raise ValueError("Missing subject")
    a, b, c, d = bbox
    if (
        (x and a == 0)
        or (y and d == layer.height)
        or (right < w and c == layer.width)
        or (top < h and b == 0)
    ):
        raise ValueError("Unsafe crop touches subject")
    image = base.copy()
    image.paste(layer, (x, h - top), layer)
    return image


def frames(value):
    if value == "full":
        return list(range(1, 97))
    result = list(map(int, value.split(",")))
    if sorted(set(result)) != result or not (1 <= result[0] <= result[-1] <= 96):
        raise ValueError("Expected increasing frame ids 1..96")
    return result


def run(a):
    start = perf_counter()
    dest = a.dest.resolve()
    dest.mkdir(parents=True)
    project = a.project.resolve(strict=True)
    w, h = 16 * a.height // 9, a.height
    job = {
        "project": sha(project),
        "size": [w, h],
        "mode": a.mode,
        "samples": a.samples,
        "seed": a.seed,
        "frames": frames(a.frames),
        "adaptive": a.adaptive,
    }
    if a.samples <= 0 or not (0 <= a.adaptive <= 1 and 0 <= a.seed <= 2147483647):
        raise ValueError("Invalid sampling settings")
    save(dest / "job.json", {**job, "dest": str(dest)})
    cmd = [
        a.blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        str(project),
        "--python-exit-code",
        "1",
        "-P",
        str(Path(__file__).with_name("lumen_stage.py").resolve()),
        "--",
        str(dest / "job.json"),
    ]
    with (dest / "cycles.log").open("w+b") as log:
        worker = paper_series._timed(cmd, subprocess.DEVNULL, log, log)
    data = json.loads((dest / "worker.json").read_text())
    if (
        any(data[k] != v for k, v in job.items())
        or sha(project) != job["project"]
        or [r["frame"] for r in data["writes"]] != job["frames"]
    ):
        raise RuntimeError("Mismatched render")
    compositing = perf_counter()
    bg = plate(w, h)
    pixels = 0
    for record in data["writes"]:
        f = record["frame"]
        frame_path = dest / f"frame_{f:04d}.png"
        with Image.open(dest / f"layer_{f:04d}.png", formats=["PNG"]) as layer:
            pixels += layer.width * layer.height
            if a.mode == "full" and record["rect"] != [0, 0, w, h]:
                raise ValueError("Unexpected crop in control")
            image = composite(bg, layer, record["rect"])
            image.save(frame_path, compress_level=1)
        record["sha256"] = sha(frame_path)
    data.update(
        worker=worker,
        composite_s=perf_counter() - compositing,
        fraction=pixels / (w * h * len(job["frames"])),
        wall_s=perf_counter() - start,
    )
    save(dest / "result.json", data)
    print(
        dest.name, {k: round(data[k], 4) for k in ("wall_s", "plan_s", "fraction", "composite_s")}
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("blender")
    p.add_argument("project", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("mode", choices=("full", "fixed", "dynamic", "aligned", "locked"))
    p.add_argument("samples", type=int)
    p.add_argument("--height", type=int, choices=(360, 720, 1080), default=360)
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--frames", default="1,48,96")
    p.add_argument("--adaptive", type=float, default=0.0)
    run(p.parse_args())
