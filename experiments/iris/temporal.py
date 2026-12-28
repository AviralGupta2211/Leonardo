"""Rank frames for human review of a locked IRIS conform. All comparisons stay inside shots."""

import argparse
import hashlib
import json
import statistics
import struct
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np

from .edit import boundaries, parse_cut

SCALE = 4
PATCH = 9
HEADER = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">IIBB", 1920, 1080, 16, 2)


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or linked input {path.name}")
    with path.open("rb") as stream:
        if stream.read(len(HEADER)) != HEADER:
            raise ValueError(f"Expected 1920x1080 RGB16 PNG at {path.name}")
    raw = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if raw is None or raw.shape != (1080, 1920, 3) or raw.dtype != np.uint16:
        raise ValueError(f"Bad decode at {path.name}")
    return raw


def _texture(image):
    # Suppress broad illumination changes for tracking only.
    y = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return np.clip(128 + 2 * (y - cv2.GaussianBlur(y, (0, 0), 3)), 0, 255).astype(np.uint8)


def _residual(left, middle, right, grid):
    """Predict the middle from its neighbours so a glitch cannot steer its own flow."""
    a, b = _texture(left), _texture(right)

    def warp(array, shift):
        return cv2.remap(array, grid + shift, None, cv2.INTER_LINEAR)

    def flow(src, dst):
        field = cv2.calcOpticalFlowFarneback(src, dst, None, 0.5, 4, 19, 3, 5, 1.2, 0)
        return warp(field, -field / 2)  # Approximate inverse map to the midpoint.

    forward, backward = flow(a, b), flow(b, a)
    step = (forward - backward) / 4
    before, after = warp(left, -step), warp(right, step)
    # Reject off-screen samples, inconsistent flow and disagreeing endpoints (occlusion).
    bounds = np.minimum(grid, grid[-1, -1] - grid)
    valid = (np.abs(step) <= bounds).all(axis=2)
    valid &= np.abs(forward + backward).max(axis=2) <= 1.5
    valid &= np.abs(before - after).mean(axis=2) <= 20
    support = float(valid.mean())
    if not valid.any():
        return {"support": 0.0}

    # Remove a shared colour shift. Monotone lighting changes inside the endpoint
    # envelope contribute zero. A transient outside it survives in either direction.
    offset = np.median((middle - (before + after) / 2)[valid], axis=0)
    center = middle - offset
    nearest = np.clip(center, np.minimum(before, after), np.maximum(before, after))
    impulse = np.abs(center - nearest).max(axis=2)
    impulse[~valid] = 0
    radius = PATCH // 2

    def windows(image):
        return cv2.blur(image, (PATCH, PATCH))[radius:-radius, radius:-radius]

    result = {
        "support": support,
        "residual": float(impulse.sum() / valid.sum()),
        "motion_p90_px": float(np.percentile(cv2.magnitude(*cv2.split(step))[valid], 90)) * SCALE,
    }
    weights = windows(valid.astype(np.float32))
    mask = (weights >= 0.5).astype(np.uint8)
    if mask.any():
        _, peak, _, (x, y) = cv2.minMaxLoc(windows(impulse), mask=mask)
        result.update(
            patch=peak,
            patch_support=float(weights[y, x]),
            xywh=[x * SCALE, y * SCALE, PATCH * SCALE, PATCH * SCALE],
        )
    return result


def _shot(first, last, load, digest):
    older = previous = prior_level = prior_hash = None
    pairs, triples = [], []
    for frame in range(first, last + 1):
        raw = load(frame)
        fingerprint = hashlib.sha256(memoryview(raw)).hexdigest()
        digest.update(fingerprint.encode("ascii"))  # Same decoded sequence ID as finish.py.
        small = cv2.resize(raw, None, fx=1 / SCALE, fy=1 / SCALE, interpolation=cv2.INTER_AREA)
        del raw
        current = small.astype(np.float32) / 257
        blue, green, red, _ = cv2.mean(current)
        level = 0.0722 * blue + 0.7152 * green + 0.2126 * red
        if previous is None:
            grid = np.indices(current.shape[:2], dtype=np.float32)[::-1].transpose(1, 2, 0)
        else:
            pairs.append(
                {
                    "frame": frame,
                    "step_y": level - prior_level,
                    "change": float(cv2.absdiff(current, previous).mean()),
                    "exact": fingerprint == prior_hash,
                }
            )
        if older is not None:
            incoming, outgoing = (p["step_y"] for p in pairs[-2:])
            triples.append(
                {
                    "frame": frame - 1,
                    "pop_y": (incoming - outgoing) / 2,
                    "in_y": incoming,
                    "out_y": outgoing,
                    **_residual(older, previous, current, grid),
                }
            )
        older, previous = previous, current
        prior_level, prior_hash = level, fingerprint

    for i, p in enumerate(pairs):
        nearby = pairs[max(0, i - 3) : i] + pairs[i + 1 : i + 4]
        usual = statistics.median(row["change"] for row in nearby)
        p["change_ratio"] = (p["change"] + 0.01) / (usual + 0.01)

    def top(rows, key):
        return sorted(rows, key=lambda row: abs(row[key]), reverse=True)[:5]

    tracked = [t for t in triples if t["support"] >= 0.5]
    patches = [t for t in triples if "patch" in t]
    return {
        "first": first,
        "last": last,
        "weak_tracking": [t["frame"] for t in triples if t["support"] < 0.5],
        "median_residual": statistics.median(t["residual"] for t in tracked) if tracked else None,
        "median_patch": statistics.median(t["patch"] for t in patches) if patches else None,
        "residual": top(tracked, "residual"),
        "local": top(patches, "patch"),
        "exposure_pop": top(triples, "pop_y"),
        "exposure_step": top(pairs, "step_y"),
        "freeze": sorted(pairs, key=lambda p: (not p["exact"], p["change_ratio"]))[:5],
        "exact_repeats": [p["frame"] for p in pairs if p["exact"]],
    }


def scan(pictures, cut=61):
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    names = [f"{f:04}.png" for f in range(1, 361)]
    spans = boundaries(cut)
    if pictures.is_symlink() or sorted(p.name for p in pictures.iterdir()) != names:
        raise ValueError("Expected only 0001.png through 0360.png")

    def load(frame):
        return _read(pictures / names[frame - 1])

    digest = hashlib.sha256()
    shots = [_shot(a, b - 1, load, digest) for a, b in pairwise(spans)]
    return {
        "lossless": digest.hexdigest(),
        "cut": cut,
        "fps": 24,
        "analysis_size": [480, 270],
        "units": "Display codes 0..255. xywh is a zero-based 1080p box from top left.",
        "pairs": "Later frame of each pair. Low change_ratio vs nearby activity suggests a hold.",
        "triples": "Interior frames only. pop_y is mean Y' minus the two-neighbour mean.",
        "residual": "Mean peak-channel excursion beyond the warped neighbours after a shared "
        "colour shift. Global scores use tracked pixels. Patches count untracked pixels as zero.",
        "tracking": "Require flow closure within 1.5 analysis pixels per axis and endpoint mean "
        "channel error <=20. Rank frames or patches with >=50% support. Weak tracking is <50%.",
        "review": "Inspect in motion. Fast rotation, reveals and highlights can defeat flow. "
        "Rankings include clean frames and intentional holds.",
        "shots": shots,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pictures", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--cut", type=parse_cut, default=61)
    args = parser.parse_args(argv)
    if args.report.resolve().is_relative_to(args.pictures.resolve()):
        parser.error("Report must be outside the picture folder")
    if args.report.exists() or args.report.is_symlink():
        raise FileExistsError(args.report)
    data = json.dumps(scan(args.pictures, args.cut), indent=2, allow_nan=False)
    with args.report.open("x", encoding="utf-8") as stream:
        stream.write(data + "\n")


if __name__ == "__main__":
    main()
