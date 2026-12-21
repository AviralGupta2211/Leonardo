"""Plan and verify independent Cycles controls under the Forge hero directory."""

import json
import math
import sys
from pathlib import Path
from time import time_ns

from . import alloy_control
from .lathe_schema import require, unique

SHOTS = ("original", "edit")
FRAMES = (1, 48, 96)


def _runs():
    for prefix, samples, adaptive in (("seed", 64, 0.02), ("low", 8, 0.05)):
        for seed in (101, 211):
            for shot in SHOTS:
                yield f"{prefix}{seed}{shot}", shot, seed, samples, adaptive


def commands(root, blender):
    """Yield argv lists for subprocess.run(..., check=True). Only alloy_control creates directories."""
    root = Path(root)
    for name, shot, seed, samples, adaptive in _runs():
        yield [
            sys.executable,
            "-m",
            "experiments.alloy_control",
            str(root / "design"),
            shot,
            str(root / name),
            str(blender),
            "--height",
            "1080",
            "--frames",
            ",".join(map(str, FRAMES)),
            "--samples",
            str(samples),
            "--seed",
            str(seed),
            "--adaptive",
            str(adaptive),
        ]


def _read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def _match(actual, expected, path):
    # JSON comparison distinguishes booleans from integers, including frame 1.
    require(
        json.dumps(actual, sort_keys=True, allow_nan=False)
        == json.dumps(expected, sort_keys=True, allow_nan=False),
        f"{path} differs from expected record",
    )


def _check_files(dest, design, shot):
    # The driver writes the job before launching Blender and the result after it exits.
    paths = [
        dest / "job.json",
        *(dest / f"frame_{frame:04d}.png" for frame in FRAMES),
        dest / "worker.json",
        dest / "result.json",
    ]
    for path in paths:
        require(path.is_file() and not path.is_symlink(), f"Expected regular file: {path}")
    source_time = max(
        (design / f"{shot}{suffix}").stat().st_mtime_ns
        for suffix in (".blend", ".json", "-report.json", "-report.measured.json")
    )
    times = [source_time, *(p.stat().st_mtime_ns for p in paths), time_ns()]
    require(times == sorted(times), f"{dest}: inconsistent file timestamps")


def _check_times(dest, result):
    wall, worker, cpu = result["wall_s"], result["worker"]["wall_s"], result["driver_cpu_s"]
    require(
        all(type(t) in (int, float) and math.isfinite(t) for t in (wall, worker, cpu))
        and 0 < worker <= wall
        and cpu >= 0,
        f"{dest}: invalid driver or worker timing",
    )


def verify(root):
    """Recheck all eight in-place controls and return their complete result records."""
    root = Path(root).resolve(strict=True)
    design = root / "design"
    sources = {shot: alloy_control.inputs(design, shot) for shot in SHOTS}
    records = {}
    for name, shot, seed, samples, adaptive in _runs():
        dest = root / name
        require(dest.is_dir() and not dest.is_symlink(), f"Expected run directory: {dest}")
        _check_files(dest, design, shot)
        job = {
            **sources[shot],
            "backend": "cycles",
            "size": [1920, 1080],
            "frames": list(FRAMES),
            "samples": samples,
            "seed": seed,
            "adaptive": adaptive,
            "denoise": True,
        }
        _match(_read(dest / "job.json"), {**job, "dest": str(dest)}, dest / "job.json")
        result = _read(dest / "result.json")
        _check_times(dest, result)
        checked = alloy_control.verify(dest, job, result["worker"])
        _match({key: checked[key] for key in job}, job, dest / "worker.json")
        checked.update(driver_cpu_s=result["driver_cpu_s"], wall_s=result["wall_s"])
        _match(result, checked, dest / "result.json")
        records[name] = result
    return records
