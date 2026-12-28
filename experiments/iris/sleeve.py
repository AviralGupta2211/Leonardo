"""A local approximation of twice the exposure time inside a projected sleeve.

A uniform integral over twice the interval is the mean of two consecutive integrals.
For local translation, sample the short exposure at offsets of ±0.21 frame. This
approximation works on graded RGB, where light addition is only approximate. It
cannot reveal a hidden surface or reproduce a moving reflection exactly.
"""

import argparse
import json
import os
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from . import ramp
from .finish import require, sha
from .rail_map import COUNT, HEIGHTS
from .temporal import _read

ROWS = 300
PULL = range(71, 109)


def terms(x, y):
    x, y = x / 960 - 1, y / 540 - 1
    return [np.ones_like(x), x, y, x * x, x * y, y * y]


def field(poses):
    """Fit a local 2D velocity to the same visible facets at three shutter centers."""
    a, b, c = poses
    visible = a[..., 5] * b[..., 5] * c[..., 5] == 1
    points = np.ascontiguousarray(b[visible, :2], dtype=np.float32)
    require(len(points) >= 500, "insufficient visible geometry")
    design = np.stack(terms(*points.T), axis=-1)
    speed = (c[visible, :2] - a[visible, :2]) * 0.5
    coef, _, rank, _ = np.linalg.lstsq(design, speed, rcond=None)
    residual = np.linalg.norm(design @ coef - speed, axis=1)
    rms = float(np.sqrt(np.mean(residual**2)))
    require(rank == design.shape[1] and rms < 1.5, "unreliable motion field")
    mask = np.zeros((1080, 1920), np.uint8)
    hull = np.rint(cv2.convexHull(points)).astype(np.int32)
    cv2.fillConvexPoly(mask, hull, 1)
    mask[ROWS:] = 0
    distance = cv2.distanceTransform(mask, cv2.DIST_L2, 5)[:ROWS]
    yy, xx = np.indices((ROWS, 1920), dtype=np.float32)
    positions = np.stack((xx, yy), axis=-1)
    delta = np.stack(terms(xx, yy), axis=-1) @ coef
    shift = 0.21 * delta
    clearance = distance - np.linalg.norm(shift, axis=-1) - 2
    u = np.clip(clearance / 32, 0, 1)
    weight = u**2 * (3 - 2 * u)
    require(float(weight.sum()) > 0.25 * weight.size, "insufficient supported area")
    return positions, shift, weight, rms


def combine(plate, poses, frame):
    require(
        plate.shape == (1080, 1920, 3) and plate.dtype == np.uint16 and frame in PULL,
        "expected IRIS pull plate",
    )
    positions, shift, weight, rms = field(poses)
    edge = min((frame - 71) / 5, (108 - frame) / 3, 1)
    weight *= edge**2 * (3 - 2 * edge)
    out = plate.copy()
    if weight.any():

        def sample(sign):
            uv = (positions + sign * shift).astype(np.float32)
            return cv2.remap(
                plate, uv, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
            ).astype("f")

        original = plate[:ROWS].astype("f")
        average = 0.5 * (sample(-1) + sample(1))
        out[:ROWS] = np.rint(original + (average - original) * weight[..., None])
    return out, {"rms_px": rms, "weighted_area_px": int(np.rint(weight.sum()))}


def generate(root, identity, mapping, signature, dest):
    cv2.setNumThreads(1)
    require(
        not os.path.lexists(dest)
        and not root.is_symlink()
        and not dest.resolve().is_relative_to(root.resolve()),
        "use a new external folder",
    )
    info = json.loads((root / "scene.json").read_bytes())
    require(
        identity == info["sha256"] == sha(root / "Scene.blend")
        and info["planner"] == sha(Path(ramp.__file__))
        and info["map"] != signature
        and sha(mapping) == signature,
        "wrong scene or map",
    )
    frames = np.load(mapping, mmap_mode="r", allow_pickle=False)
    require(
        frames.shape == (65, HEIGHTS, COUNT, 6)
        and frames.dtype == "<f4"
        and np.isfinite(frames).all(),
        "wrong projection",
    )
    timings = {}
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        job = Path(tmp) / "New"
        folder = job / "Pictures"
        folder.mkdir(parents=True)
        for f in PULL:
            path = root / "Plates/02" / f"{f:04}.png"
            rec = json.loads(path.with_suffix(".json").read_bytes())
            sig = sha(path)
            require(
                (rec["shot"], rec["frame"], rec["scene"], rec["sha256"]) == (2, f, identity, sig),
                "wrong plate",
            )
            plate = _read(path)
            start = time.perf_counter()
            data, row = combine(plate, frames[f - 66 : f - 63], f)
            row["compute_s"] = time.perf_counter() - start
            file = folder / path.name
            require(cv2.imwrite(str(file), data, [cv2.IMWRITE_PNG_COMPRESSION, 2]), "write failed")
            require(
                sha(path) == sig
                and np.array_equal(_read(file), data)
                and np.array_equal(data[ROWS:], plate[ROWS:]),
                "changed source or outside band",
            )
            timings[str(f)] = {**row, "input": sig, "output": sha(file)}
        require(
            sha(mapping) == signature and sha(root / "Scene.blend") == identity, "changed original"
        )
        result = {
            "scene": identity,
            "projection": signature,
            "frames": timings,
            "seconds": time.perf_counter() - t0,
        }
        ramp.write(job / "proof.json", result)
        require(not os.path.lexists(dest), "destination occupied")
        job.rename(dest)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("scene_sha256")
    p.add_argument("map", type=Path)
    p.add_argument("map_sha256")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    record = generate(args.root, args.scene_sha256, args.map, args.map_sha256, args.out)
    print(sha(args.out / "proof.json"), record["seconds"])
