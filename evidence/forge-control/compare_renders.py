"""Measure raw 8-bit RGB differences between two completed Forge replays. No files are written."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def project(path, names):
    stage = json.loads((path / "stage.json").read_bytes())
    renders = json.loads((path / "frames.json").read_bytes())
    if not (digest(path / "Forge-Studio.blend") == stage["project_sha256"] == renders["identity"]):
        raise ValueError("project differs from the render manifest")
    if set(renders["frames"]) != set(names):
        raise ValueError("unexpected or missing frame")
    settings = {k: v for k, v in stage.items() if k not in ("source_sha256", "project_sha256")}
    return renders, settings


def rgb(path, record):
    if digest(path) != record["sha256"]:
        raise ValueError(f"changed PNG {path.name}")
    with Image.open(path) as image:
        if image.mode != "RGB" or image.size != (1920, 1080):
            raise ValueError(f"unexpected source format for {path.name}")
        return np.asarray(image, dtype=np.int16)


def compare(first, second):
    if first.samefile(second):
        raise ValueError("use two separate builds")
    names = [f"{shot}/{i:04d}.png" for shot, start, stop in
             (("Survey", 1, 40), ("Contact", 37, 73), ("Drive", 73, 97)) for i in range(start, stop)]
    left, a = project(first, names)
    right, b = project(second, names)
    if a != b:
        raise ValueError("camera or staging records differ")
    counts = np.zeros(256, dtype=np.int64)
    worst, identical = {}, 0
    for name in names:
        pixels = rgb(first / name, left["frames"][name])
        delta = np.abs(pixels - rgb(second / name, right["frames"][name]))
        counts += np.bincount(delta.ravel(), minlength=256)
        worst[name] = float(delta.mean())
        identical += int(worst[name] == 0)
    n = int(counts.sum())
    peak = max(worst, key=worst.get)
    mean = float(np.dot(counts, np.arange(256))) / n
    mse = float(np.dot(counts, np.arange(256) ** 2)) / n
    return {"projects": [{k: run[k] for k in ("identity", "backend", "blender")} for run in (left, right)],
            "frames": len(names), "pixel_identical_frames": identical, "channels_compared": n,
            "absolute_difference_counts": {int(i): int(counts[i]) for i in counts.nonzero()[0]},
            "mean_absolute_difference": round(mean, 8), "highest_mean_frame": peak,
            "highest_frame_mean": round(worst[peak], 8), "rgb_psnr_db": round(10 * math.log10(255 ** 2 / mse), 3) if mse else None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.first, args.second), indent=2))
