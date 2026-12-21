"""Summarize runs and comparisons bound to files in a single development directory."""

import argparse
import json
from pathlib import Path
from statistics import fmean

from .halo_run import digest, write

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


def record(root, name, scenes):
    folder = root / name
    path = folder / "result.json"
    data = json.loads(path.read_text())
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


def collect(root, pairs):
    scenes = {digest(p): p for p in [root / "silver.json", root / "chain.json"]}
    runs, scores = {}, {}
    for a, b in pairs:
        for name in (a, b):
            if name not in runs:
                runs[name] = record(root, name, scenes)
        label = a + "-" + b
        score = json.loads((root / (label + ".json")).read_text())
        if (
            score["reference"] != runs[a]["result_sha256"]
            or score["candidate"] != runs[b]["result_sha256"]
            or [r["frame"] for r in score["rows"]] != runs[a]["frames"]
            or any(runs[a][key] != runs[b][key] for key in ("frames", "size", "scene_sha256"))
        ):
            raise ValueError("Comparison binding mismatch")
        if score["summary"] is not None:
            rows = score.pop("rows")
            score["below_block_floor"] = [
                row["frame"] for row in rows if row["min_block_ssim"] < 0.92
            ]
        scores[label] = score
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
