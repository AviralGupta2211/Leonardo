"""Measure a six-picture motion-blur trial without changing the legibility criterion."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from . import focus_check, shutter
from .finish import require, sha
from .temporal import _read

PILOT = (76, 83, 89, 96, 100, 105)


def bands(plate):
    """Local brightness amplitudes at the projected spacing and the finer highlights."""
    grip = cv2.cvtColor(plate[160:256, 416:1184], cv2.COLOR_BGR2GRAY)
    tiles = grip.reshape(-1, 384) / 257
    window = np.hanning(384)
    window /= window.sum()
    tiles -= (tiles * window).sum(axis=1, keepdims=True)
    fft = np.fft.rfft(tiles * window, n=3072)[:, 1:]
    levels = np.median(2 * abs(fft), axis=0)
    periods = 3072 / np.arange(1, len(levels) + 1)

    def strongest(low, high):
        return float(levels[(periods >= low) & (periods <= high)].max())

    return {"fine": strongest(17, 23), "broad": strongest(45, 82)}


def sample(root, scene, frame):
    path = root / "Plates/02" / f"{frame:04}.png"
    meta = json.loads(path.with_suffix(".json").read_bytes())
    signature = sha(path)
    require(
        meta["scene"] == scene
        and meta["shot"] == 2
        and meta["frame"] == frame
        and meta["sha256"] == signature,
        "wrong picture",
    )
    plate = _read(path)
    require(sha(path) == signature, "picture drift")
    try:
        index = focus_check.measure(plate)["offset_px"]
    except ValueError:
        index = None
    return {"sha256": signature, "index": index, **bands(plate)}


def score(short, long):
    require(len(short) == len(long) == len(PILOT), "incomplete pilot")

    def relative(key):
        before, after = [[m[key] for m in data] for data in (short, long)]
        require(min(before) > 1 and np.isfinite([before, after]).all(), "weak reference")
        return float(np.median(np.divide(after, before)))

    fine, broad = relative("fine"), relative("broad")
    legible = all(m["index"] is not None for rows in (short, long) for m in rows)
    return {
        "fine_ratio": fine,
        "broad_ratio": broad,
        "labels": legible,
        "met_target": legible and fine <= 0.6 and broad >= 0.75,
    }


def run(short, long):
    scenes = [sha(root / "Scene.blend") for root in (short, long)]
    spec, change = [json.loads((root / "scene.json").read_bytes()) for root in (short, long)]
    require(
        spec["sha256"] == scenes[0] != scenes[1]
        and change
        == dict(spec, sha256=scenes[1], shorter=scenes[0], shutter=sha(Path(shutter.__file__))),
        "unrelated scenes",
    )
    schedule = json.loads((long / "shutter.json").read_bytes())
    widths = schedule["widths"]
    require(
        schedule["scene"] == scenes[1]
        and len(widths) == 360
        and all(0.41999 <= w <= 0.88001 for w in widths)
        and all(abs(w - 0.42) < 1e-5 for w in widths[:71] + widths[107:])
        and all(abs(w - 0.88) < 1e-5 for w in widths[75:105]),
        "wrong shutter travel",
    )
    a, b = [
        [sample(root, scene, f) for f in PILOT]
        for root, scene in zip((short, long), scenes, strict=True)
    ]
    return {"frames": list(PILOT), "scenes": scenes, "short": a, "long": b, **score(a, b)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("short", "long", "report"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    for root in args.short, args.long:
        require(not args.report.resolve().is_relative_to(root.resolve()), "save outside shoot")
    record = run(args.short, args.long)
    with args.report.open("x") as out:
        json.dump(record, out, indent=2, allow_nan=False)
        out.write("\n")
    print("Long exposure met target", record["met_target"])
