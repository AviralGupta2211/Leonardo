"""Redistribute rotary motion across a locked shot without changing its start or contact.

Use the observed displacement of repeated features to estimate a local speed
budget. Reproject the actual new mesh before making any claims from this fit.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

START, END, RIDGES = 71, 108, 156
LIMIT = 0.47
PITCH = 360 / RIDGES


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bounds(maps, prior):
    """At the old positions approximate the phase change from an additional turn."""
    require(maps.shape == (65, 12, 1248, 6) and np.isfinite(maps).all(), "wrong projections")
    low, high = [], []
    for frame, turn in zip(range(START + 1, END + 1), prior, strict=True):
        first, second = maps[frame - 66 : frame - 64]
        shared = (first[..., 5] == 1) & (second[..., 5] == 1)
        require(shared.sum() >= 500, "not enough shared surface samples")
        direction = second[shared, 2:4]
        spacing = second[shared, 4]
        require(np.abs(spacing).min() > 8, "invalid physical spacing")
        step = second[shared, :2] - first[shared, :2]
        old = (direction * step).sum(axis=1) / spacing
        low.append(max(0.001, float(turn) - LIMIT - float(old.min())))
        high.append(float(turn) + LIMIT - float(old.max()))
    return np.array(low), np.array(high)


def project(guess, low, high, total):
    """Euclidean projection to a box with a fixed sum by a common Lagrange multiplier."""
    a, b = (low - guess).min(), (high - guess).max()
    for _ in range(56):
        mid = (a + b) / 2
        if np.clip(guess + mid, low, high).sum() < total:
            a = mid
        else:
            b = mid
    return np.clip(guess + (a + b) / 2, low, high)


def solve(original, low, high, penalty=9):
    """Minimize squared speed change plus a weighted sum of squared accelerations.

    The discrete difference operator has squared norm at most four. Project each
    step back into the interval budget and the exact original travel constraint.
    """
    original, low, high = (np.asarray(v, dtype=float) for v in (original, low, high))
    require(
        original.ndim == 1
        and len(original) > 1
        and original.shape == low.shape == high.shape
        and all(np.isfinite(x).all() for x in (original, low, high))
        and (original > 0).all()
        and (low >= 0).all()
        and np.isfinite(penalty)
        and penalty >= 0,
        "invalid motion bounds",
    )
    total = original.sum()
    require(
        (high >= low).all() and low.sum() <= total <= high.sum(),
        "timing infeasible. Change the shot or sampling rate.",
    )
    speed = project(original, low, high, total)
    for _ in range(2000):
        gradient = speed - original - penalty * np.diff(speed, n=2, prepend=0.0, append=0.0)
        trial = project(speed - gradient / (1 + 4 * penalty), low, high, total)
        if np.abs(trial - speed).max() < 1e-11:
            require(abs(trial.sum() - total) < 1e-9, "travel drift")
            return trial
        speed = trial
    raise ValueError("motion did not converge")


def digest(path):
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1,
        "expected owned file",
    )
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write(path, row):
    with path.open("x") as file:
        json.dump(row, file, indent=2, allow_nan=False)
        file.write("\n")


def build(bpy, src, projections, identity, dest):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.iris import inspect_rig

    require(
        src.is_dir()
        and not src.is_symlink()
        and not os.path.lexists(dest)
        and not dest.resolve().is_relative_to(src.resolve()),
        "use an unused sibling",
    )
    require(digest(projections) == identity, "different map")
    maps = np.load(projections, allow_pickle=False, mmap_mode="r")
    info = {}
    src = src.absolute()
    scene, _ = inspect_rig.reopen(bpy, src, info)
    original = json.loads((src / "scene.json").read_text())
    require("owner" not in original, "expected initial build")
    focus = scene.objects["Focus scale"].parent
    require(focus == scene.objects["Focus rails   /   156"].parent, "wrong motion link")
    (curve,) = list(focus.animation_data.action.fcurves)
    require(
        curve.data_path == "rotation_euler"
        and curve.array_index == 2
        and [p.co.x for p in curve.keyframe_points] == [1, 71, 108, 310],
        "unexpected focus curve",
    )
    angles = [math.degrees(curve.evaluate(f)) for f in range(START, END + 1)]
    require(abs(angles[0] + 39) < 1e-4 and abs(angles[-1]) < 1e-4, "wrong travel")
    prior = np.diff(angles) / PITCH
    low, high = bounds(maps, prior)
    speed = solve(prior, low, high)
    planned = angles[0] + np.cumsum(speed) * PITCH
    for i, angle in enumerate(planned[:-1], START + 1):
        curve.keyframe_points.insert(i, math.radians(angle), options={"FAST"})
    for key in curve.keyframe_points:
        key.interpolation = "BEZIER"
        key.handle_left_type = "AUTO_CLAMPED"
        key.handle_right_type = "AUTO_CLAMPED"
    curve.update()
    scene.frame_set(START)
    bpy.context.preferences.filepaths.save_version = 0
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        work = Path(temp).resolve() / "Alternative"
        work.mkdir(mode=0o700)
        path = work / "Scene.blend"
        require(
            "FINISHED"
            in bpy.ops.wm.save_as_mainfile(
                filepath=str(path), copy=True, relative_remap=False, check_existing=False
            ),
            "could not save",
        )
        child = {
            **original,
            "owner": info["sha256"],
            "sha256": digest(path),
            "map": identity,
            "planner": digest(Path(__file__)),
        }
        write(work / "scene.json", child)
        check = {}
        new, _ = inspect_rig.reopen(bpy, work, check)
        obj = new.objects["Focus scale"].parent
        (control,) = list(obj.animation_data.action.fcurves)
        actual = np.array([math.degrees(control.evaluate(i)) for i in range(1, 361)])
        require(
            np.max(abs(actual[:START] + 39)) < 1e-4 and np.max(abs(actual[END - 1 :])) < 1e-4,
            "hold drift",
        )
        require(np.max(abs(actual[START:END] - planned)) < 1e-4, "saved plan changed")
        quarter = np.array(
            [math.degrees(control.evaluate(i / 4)) for i in range(START * 4, END * 4 + 1)]
        )
        require(np.min(np.diff(quarter)) > 0, "non-monotone subframe movement")
        write(
            work / "ramp.json",
            {
                "old": prior.tolist(),
                "new": speed.tolist(),
                "degrees": planned.tolist(),
                "bounds": [low.tolist(), high.tolist()],
                "limit": LIMIT,
                "penalty": 9,
                "owner": info["sha256"],
                "scene": child["sha256"],
                "map": identity,
            },
        )
        require(
            digest(src / "Scene.blend") == info["sha256"] and digest(projections) == identity,
            "source changed",
        )
        require(not os.path.lexists(dest), "destination taken")
        work.rename(dest)
    print(child["sha256"], "peak movement in periods", float(prior.max()), float(speed.max()))


if __name__ == "__main__":
    import bpy

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("coordinates", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("dest", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    build(bpy, args.source, args.coordinates, args.sha256, args.dest)
