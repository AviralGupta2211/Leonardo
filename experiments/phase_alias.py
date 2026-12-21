"""Exploratory two-frequency check on one 42-tooth bronze wheel with six spokes."""

import argparse
from cmath import phase, rect
from math import cos, remainder, sin, tau
from pathlib import Path
from time import perf_counter

from . import phase_observer as observer
from . import take_metrics
from .meridian_run import frame_digest
from .phase_batch import HERE, save, sha
from .phase_camera import project
from .phase_offsets import OFFSETS
from .phase_study import PROBE, load, require


def lift(fine, coarse):
    """Resolve the nearest integer tooth, retaining the seven-tooth alias."""
    return remainder(fine + round(coarse - fine), 7)


def spoke_phase(image, matrix, center):
    # Sample the top of the six wide bronze spokes against the graphite recess.
    x, y = center
    signal = 0j
    total = 0
    for j in range(360):
        angle = tau * j / 360
        for r in (0.34, 0.40, 0.46, 0.50):
            point = (x + r * cos(angle), y + r * sin(angle), 0.1905)
            color = observer._color(image, *project(matrix, point, *image.size))
            if color is None:
                continue
            value = max(0.0, color[0] - color[2])
            total += value
            signal += rect(value, 6 * angle)
    return phase(signal) / tau, abs(signal) / (total + 1)


def analyze(image, matrix, spec, frame):
    wheel = spec["wheels"][-1]
    require(wheel["id"] == "output" and wheel["teeth"] == 42)
    teeth = observer.observe(image, matrix, spec, frame)[-1]
    angle = wheel["phase"] + wheel["omega"] * (frame - 1) / 95
    measured, confidence = spoke_phase(image, matrix, wheel["center"])
    coarse = 7 * remainder(measured - 6 * angle / tau, 1)
    combined = None
    if teeth["decision"] != "unknown" and confidence >= 0.08:
        combined = lift(teeth["error"], coarse)
    return {
        "frame": frame,
        "fine": teeth["error"],
        "fine_verdict": teeth["decision"],
        "spoke_pitches": coarse,
        "strength": confidence,
        "combined": combined,
        "combined_verdict": "unknown"
        if combined is None
        else "slip"
        if abs(combined) > observer.TOLERANCE
        else "aligned",
    }


def run(gear, root):
    start = perf_counter()
    data = load(root / "repair.json")
    source = gear / "repair.json"
    require(sha(gear / "repair.blend") == data["blend_sha256"])
    require(sha(source) == load(gear / "trial.json")["projects"]["repair"]["audit"]["plan_sha256"])
    spec = observer.compact(load(source))
    cases = []
    for index, value in enumerate(OFFSETS):
        folder = root / "offsets" / str(index)
        receipt = load(folder / "receipt.json")
        require(
            receipt["project_sha256"] == sha(folder.with_suffix(".blend"))
            and receipt["probe"]
            and receipt["samples"] == 16
            and receipt["frame_count"] == 3
            and receipt["seed"] == 37
            and receipt["frames_digest"] == frame_digest(folder, [(f, None) for f in PROBE])
        )
        readings = [
            analyze(
                take_metrics._read(folder / f"frame_{f:04d}.png", (640, 360)),
                data["matrices"][f - 1],
                spec,
                f,
            )
            for f in PROBE
        ]
        cases.append({"offset": value, "render": receipt, "frames": readings})
    return {
        "cases": cases,
        "wall_s": perf_counter() - start,
        "observer_sha256": sha(HERE / "phase_observer.py"),
        "camera_sha256": sha(root / "repair.json"),
        "source_sha256": sha(source),
        "render_s": sum(row["render"]["process_wall_s"] for row in cases),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gear", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    save(args.out, run(args.gear, args.root))
