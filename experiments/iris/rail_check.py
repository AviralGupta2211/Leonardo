"""Test whether moving ribs, sampled in their own coordinates, keep their appearance."""

import argparse
import hashlib
import json
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from .finish import require, sha
from .rail_map import COUNT, HEIGHTS
from .temporal import _read


def cues(a, b, c):
    """Take identical, unobstructed material points at three shutter centers."""
    common = (a[..., 5] * b[..., 5] * c[..., 5]) == 1
    require(common.sum() >= 500, "not enough shared points")
    xy = b[common, :2]
    axis = b[common, 2:4]
    pitch = b[common, 4]
    require(
        (np.abs(pitch) > 8).all() and np.max(abs(np.linalg.norm(axis, axis=1) - 1)) < 1e-4,
        "bad pitch or direction",
    )
    delta = xy - a[common, :2]
    speed = (axis * delta).sum(axis=1)
    cycles = speed / pitch
    return common, xy, speed, cycles


def error(left, middle, right):
    return np.abs(middle - 0.5 * (left + right))


def look(image, xy):
    return cv2.remap(
        image, np.ascontiguousarray(xy.reshape(-1, 1, 2), dtype=np.float32), None, cv2.INTER_LINEAR
    ).ravel()


def measure(images, poses):
    a, b, c = poses
    visible, xy, velocity, cycles = cues(a, b, c)
    left, center, right = images
    v = look(center, xy)
    fixed = error(look(left, xy), v, look(right, xy))
    tracked = error(look(left, a[visible, :2]), v, look(right, c[visible, :2]))
    nr = int((np.abs(cycles) > 0.5).sum())
    return {
        "samples": len(v),
        "above_half_pitch": nr,
        "fraction": nr / len(v),
        "mean_px": float(np.abs(velocity).mean()),
        "max_cycles": float(np.abs(cycles).max()),
        "screen_mae": float(fixed.mean()),
        "surface_mae": float(tracked.mean()),
        "surface_p95": float(np.percentile(tracked, 95)),
    }


def run(pictures, coordinates):
    cv2.setNumThreads(1)
    identity = sha(coordinates)
    data = np.load(coordinates, allow_pickle=False, mmap_mode="r")
    require(
        data.shape == (65, HEIGHTS, COUNT, 6) and data.dtype == "<f4" and np.isfinite(data).all(),
        "unexpected map",
    )
    require(not pictures.is_symlink(), "use local frames")
    frames = deque(maxlen=3)
    digest = hashlib.sha256()
    measurements = {}
    for i, f in enumerate(range(65, 130)):
        image = _read(pictures / f"{f:04}.png")
        digest.update(memoryview(image.astype("<u2", copy=False)))
        gray = cv2.transform(
            image.astype("f") / 257, np.array([[0.0722, 0.7152, 0.2126]], np.float32)
        )
        frames.append(gray)
        if i >= 2:
            measurements[f - 1] = measure(frames, data[i - 2 : i + 1])
    require(identity == sha(coordinates), "map changed")
    total = sum(m["samples"] for m in measurements.values())

    def average(key):
        return sum(m[key] * m["samples"] for m in measurements.values()) / total

    return {
        "frames_bgr16_le_sha256": digest.hexdigest(),
        "map": identity,
        "total": total,
        "screen_mae": average("screen_mae"),
        "surface_mae": average("surface_mae"),
        "above_half_pitch": sum(m["above_half_pitch"] for m in measurements.values()),
        "peak_cycles": max(m["max_cycles"] for m in measurements.values()),
        "worst_surface_frame": max(measurements, key=lambda f: measurements[f]["surface_mae"]),
        "observations": measurements,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pictures", type=Path)
    parser.add_argument("map", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    value = run(args.pictures, args.map)
    with args.report.open("x") as output:
        json.dump(value, output, indent=2, allow_nan=False)
        output.write("\n")
    print(json.dumps({k: v for k, v in value.items() if k != "observations"}))
