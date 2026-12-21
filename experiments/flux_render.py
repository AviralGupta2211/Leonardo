"""Cross-check native and Metal angular responses and render the dynamic sculpture."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
from PIL import Image

from .flux_cases import cases
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require

HERE = Path(__file__).parent.resolve()
MODES = (0, 2, 4, 8, 16, 1)
FILES = (
    "flux.mm",
    "flux_kernel.metal",
    "flux_eval.metal",
    "flux_focus.metal",
    "flux_native.h",
    "flux_scene.h",
)


def distribution(truth, value):
    err = np.abs(np.subtract(truth, value, dtype=np.float64))
    require(err.size > 0 and bool(np.isfinite(err).all()), "Invalid response")
    return {
        "count": err.size,
        "mae": float(err.mean()),
        "p99": float(np.percentile(err, 99)),
        "worst": float(err.max()),
        "above_1e-4": int((err > 0.0001).sum()),
        "above_1e-3": int((err > 0.001).sum()),
        "index": int(err.argmax()),
    }


def unpack(data, n, stride):
    require(len(data) == 48 * n, "Wrong byte count")
    color = np.frombuffer(data, "<f4", 4 * n).reshape(n, 4)
    ref = np.frombuffer(data, "<f8", n, 16 * n)
    arms = np.frombuffer(data, "<f4", 6 * n, 24 * n).reshape(6, n)
    require(
        bool(
            np.isfinite(color).all() and (color >= 0).all() and np.isin(color[:, 3], [0, 1]).all()
        ),
        "Invalid surface",
    )
    require(bool(((arms >= 0) & (arms <= 1)).all()), "Unbounded lobe")
    require(bool((arms[:, color[:, 3] == 0] == 0).all()), "Background leak")
    tested = np.arange(n) % stride == 0
    require(
        bool((ref[~tested] == -1).all() and ((ref[tested] >= 0) & (ref[tested] <= 1.000001)).all()),
        "Invalid reference",
    )
    return color, ref, dict(zip(MODES, arms, strict=True))


def display(color, value, h):
    w = h * 16 // 9
    lit = (color[:, :3] * (0.006 + value[:, None])).reshape(h, w, 3)
    # Constant low-level fill and a cool radial backdrop for inspection only.
    u, v = np.linspace(-1, 1, w), np.linspace(-1, 1, h)
    bg = (0.25 + 0.75 * np.exp(-1.5 * (u[None, :] ** 2 + v[:, None] ** 2)))[:, :, None] * [
        0.024,
        0.032,
        0.056,
    ]
    rgb = np.where(color[:, 3].reshape(h, w, 1) > 0, lit, bg)
    return np.rint(255 * (rgb / (1 + rgb)) ** (1 / 2.2)).astype(np.uint8)


def save(folder, stem, rgb):
    path = folder / (stem + ".png")
    with path.open("xb") as stream:
        Image.fromarray(rgb).save(stream, "PNG", compress_level=3)
    return digest(path)


def run(root, binary, method, h, frame, data=b"", reference=None):
    start = perf_counter()
    out = subprocess.run(
        [binary, HERE, str(h), str(frame), method], input=data, capture_output=True, check=True
    )
    wall = perf_counter() - start
    meta = json.loads(out.stderr)
    stride = 257 if h == 1080 else 1
    matches(meta, {"stride": stride, "method": method})
    require([a["mode"] for a in meta["arms"]] == list(MODES), "Unexpected arms")
    color, native, arms = unpack(out.stdout, h * (h * 16 // 9) if h else 240, stride)
    rec = {
        "height": h,
        "frame": frame,
        "wall_s": wall,
        "timing": meta,
        "data": hashlib.sha256(out.stdout).hexdigest(),
        "checks": {},
    }
    mask = (native >= 0) & (color[:, 3] > 0)
    if h:
        rec["hits"] = int((color[:, 3] > 0).sum())
        if stride == 1:
            exact = display(color, native, h)
            rec["reference_png"] = save(root, f"native_{h}_{frame}", exact)
    else:
        rec["native_vs_angular"] = distribution(reference, native)
        rec["native"] = native.tolist()
    for row in meta["arms"]:
        times = row["seconds"]
        require(len(times) == 5 and all(0 <= g <= w <= wall for w, g in times), "Bad timing")
        mode = row["mode"]
        values = arms[mode]
        item = {
            "median_s": median(t[0] for t in times),
            "median_gpu_s": median(t[1] for t in times),
        }
        if h:
            item["vs_native"] = distribution(native[mask], values[mask])
            item["vs_order16"] = distribution(arms[16][color[:, 3] > 0], values[color[:, 3] > 0])
            rgb = display(color, values, h)
            if stride == 1:
                item["display_vs_native"] = distribution(exact, rgb)
            item["png"] = save(root, f"arm{mode}_{h}_{frame}", rgb)
        else:
            item["vs_angular"] = distribution(reference, values)
            item["values"] = values.tolist()
            item["groups"] = {
                k: distribution(reference[i : i + 120], values[i : i + 120])
                for k, i in (("tune", 0), ("transfer", 120))
            }
        rec["checks"][str(mode)] = item
    return rec


def probe_cases(scalar):
    controls = read(scalar)
    payload = []
    ref = []
    for key in ("tune", "transfer"):
        matches(controls[key], {"cases": cases(key)})
        for row, value in zip(cases(key), controls[key]["reference"], strict=True):
            # Near a hemispherical cap distinct radii round to the same float.
            # Check the double value before packing the Metal inputs.
            payload.append(metal_input(row))
            ref.append(value)
    return np.array(payload, dtype="<f8").tobytes(), np.asarray(ref)


def metal_input(row):
    require(0 < row["radius"] <= 0.99, "Cap radius outside measured Metal range")
    return [*row["v"], *row["axis"], row["radius"], row["rough"]]


def collect(folder, binary, scalar, method):
    start = perf_counter()
    folder.mkdir()
    result = {
        "binary": digest(binary),
        "sources": {k: digest(HERE / k) for k in FILES},
        "scalar": digest(scalar),
        "qualified": False,
        "stress": run(folder, binary, method, 0, 0, *probe_cases(scalar)),
        "probes": [],
    }
    for h in (360, 1080):
        for f in (1, 48, 96, 17, 37, 68):
            record = run(folder, binary, method, h, f)
            result["probes"].append(record)
            print(h, f, record["checks"]["1"]["vs_native"], flush=True)
    result["collector_s"] = perf_counter() - start
    write(folder / "study.json", result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("scalar", type=Path)
    a = p.parse_args()
    a.folder.mkdir()
    for method in ("original", "focus"):
        collect(a.folder / method, a.binary.resolve(), a.scalar, method)
