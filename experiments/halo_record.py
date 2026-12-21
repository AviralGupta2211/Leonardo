"""Summarize runs and comparisons bound to files in a single development directory."""

import argparse
import json
import math
from pathlib import Path
from statistics import fmean
from typing import NamedTuple

from .halo_run import digest, write
from .halo_scene import scene
from .halo_score import compare

# Named replay groups are kept here so the script and reported denominators agree.
PAIRS = [
    ("ref128", "sil"),
    ("ref512", "sil"),
    ("chain128", "links"),
    ("ref512", "ref512b"),
    ("denoise", "sil"),
    ("hd256", "hd256b"),
    ("hd256", "hd64"),
    ("ref512", "refc4"),
    ("hd256", "refhdc4"),
    ("refhdc4", "cpuHD"),
    ("hd256", "cpuHD"),
    ("grid96", "base96"),
    ("chain96", "other96"),
    ("silverHQ", "silverCheap"),
]


class Spec(NamedTuple):
    scene: str
    height: int
    backend: str
    budget: int
    seed: int = 37
    adaptive: bool = False
    full: bool = False


MATRIX = {
    "ref128": Spec("silver", 360, "cycles", 128),
    "ref512": Spec("silver", 360, "cycles", 512),
    "ref512b": Spec("silver", 360, "cycles", 512, 193),
    "chain128": Spec("chain", 360, "cycles", 128),
    "denoise": Spec("silver", 360, "cycles", 64, adaptive=True),
    "hd64": Spec("silver", 1080, "cycles", 64, adaptive=True),
    "hd256": Spec("silver", 1080, "cycles", 256),
    "hd256b": Spec("silver", 1080, "cycles", 256, 193),
    "sil": Spec("silver", 360, "native", 0),
    "links": Spec("chain", 360, "native", 0),
    "refc4": Spec("silver", 360, "native", 4),
    "refhdc4": Spec("silver", 1080, "native", 4),
    "cpuHD": Spec("silver", 1080, "native", 0),
    "base96": Spec("silver", 360, "native", 0, full=True),
    "grid96": Spec("silver", 360, "native", 4, full=True),
    "other96": Spec("chain", 360, "native", 0, full=True),
    "chain96": Spec("chain", 360, "native", 4, full=True),
    "silverHQ": Spec("silver", 1080, "native", 4, full=True),
    "silverCheap": Spec("silver", 1080, "native", 0, full=True),
}


def enforce(data, spec, scene_hash, binary):
    expected = {
        "scene_sha256": scene_hash,
        "size": [spec.height * 16 // 9, spec.height],
        "frames": list(range(1, 97)) if spec.full else [1, 48, 96],
        "backend": spec.backend,
    }
    if spec.backend == "native":
        expected.update(threads=8, grid=spec.budget, binary_sha256=binary)
    elif spec.backend == "cycles":
        expected.update(
            samples=spec.budget,
            seed=spec.seed,
            denoise=spec.adaptive,
            adaptive=0.03 if spec.adaptive else 0.0,
        )
    elif spec.backend == "METAL":
        expected.update(grid=spec.budget, code=binary)
    else:
        raise ValueError("Unknown backend")
    for key, value in expected.items():
        if json.dumps(data.get(key), sort_keys=True) != json.dumps(value, sort_keys=True):
            raise ValueError(f"Unexpected run configuration for {key}")
    if not math.isfinite(data["wall_s"]) or data["wall_s"] <= 0:
        raise ValueError("Bad render time")


def verify_comparison(score, remeasured):
    # Derive rows and all reductions again from the original image bytes.
    # Only the runtime is observational rather than a function of the PNGs.
    if (
        not math.isfinite(score["wall_s"])
        or score["wall_s"] <= 0
        or {**score, "wall_s": 0} != {**remeasured, "wall_s": 0}
    ):
        raise ValueError("Recorded comparison differs from pixel replay")


def record(root, name, scenes, spec, binary):
    folder = root / name
    path = folder / "result.json"
    data = json.loads(path.read_text())
    enforce(data, spec, digest(root / (spec.scene + ".json")), binary)
    if data["scene_sha256"] not in scenes:
        raise ValueError("Unknown scene")
    source = scenes[data["scene_sha256"]]
    if data["backend"] == "cycles" and (
        data["project"] != digest(source.with_suffix(".blend"))
        or data["audit_sha256"] != digest(source.with_name(source.stem + "-audit.json"))
    ):
        raise ValueError("Changed project or audit")
    rows = data.pop("writes")
    if not rows or [i["frame"] for i in rows] != data["frames"]:
        raise ValueError("Frame order mismatch")
    data["result_sha256"] = digest(path)
    data["sha256"] = []
    for row in rows:
        frame = folder / f"frame_{row['frame']:04d}.png"
        if digest(frame) != row["sha256"]:
            raise ValueError("Modified frame")
        data["sha256"].append(row["sha256"])
    if data["backend"] == "native":
        w, h = data["size"]
        data["mean_primary_per_pixel"] = fmean(row["native"]["primary"] / (w * h) for row in rows)
        data["native_s"] = sum(row["native"]["wall_s"] for row in rows)
        data["worker_cpu_s"] = sum(row["worker"]["cpu_s"] for row in rows)
        data["peak_rss_bytes"] = max(row["worker"]["peak_rss_bytes"] for row in rows)
    if data["backend"] == "METAL":
        w, h = data["size"]
        data["mean_primary_per_pixel"] = fmean(row["worker"]["primary"] / (w * h) for row in rows)
        devices = {row["worker"]["device"] for row in rows}
        if len(devices) != 1:
            raise ValueError("Mixed devices")
        data["device"] = devices.pop()
    return data


def collect(root, pairs, matrix=MATRIX, metal_code=None):
    for stem, variant in [("silver", "orbit"), ("chain", "arc")]:
        if json.loads((root / (stem + ".json")).read_text()) != scene(variant):
            raise ValueError("Scene differs from intended choreography")
    expected = digest(root / "renderer")
    scenes = {digest(p): p for p in [root / "silver.json", root / "chain.json"]}
    runs, scores = {}, {}
    for a, b in pairs:
        for name in (a, b):
            if name not in runs:
                spec = matrix[name]
                runs[name] = record(
                    root, name, scenes, spec, metal_code if spec.backend == "METAL" else expected
                )
        label = a + "-" + b
        score = json.loads((root / (label + ".json")).read_text())
        if (
            score["reference"] != runs[a]["result_sha256"]
            or score["candidate"] != runs[b]["result_sha256"]
            or [r["frame"] for r in score["rows"]] != runs[a]["frames"]
            or any(runs[a][key] != runs[b][key] for key in ("frames", "size", "scene_sha256"))
        ):
            raise ValueError("Comparison binding mismatch")
        verify_comparison(score, compare(root / a, root / b))
        if score["summary"] is not None:
            rows = score.pop("rows")
            score["below_block_floor"] = [
                row["frame"] for row in rows if row["min_block_ssim"] < 0.92
            ]
        scores[label] = score
    devices = {
        (tuple(r["devices"]), r["blender"]) for r in runs.values() if r["backend"] == "cycles"
    }
    if len(devices) > 1 or any(not names or not version for names, version in devices):
        raise ValueError("Changed Cycles setup")
    return {
        "runs": runs,
        "scores": scores,
        "saved_frames": sum(len(r["frames"]) for r in runs.values()),
        "render_sum_s": sum(r["wall_s"] for r in runs.values()),
        "compare_sum_s": sum(q["wall_s"] for q in scores.values()),
        "qualified": False,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    write(a.output, collect(a.root, PAIRS))
