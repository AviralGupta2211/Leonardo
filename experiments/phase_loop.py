"""Post-study experiment: request only one nominal track reset from RGB decisions."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from . import take_metrics
from .meridian_run import frame_digest
from .phase_batch import HERE, save, sha
from .phase_observer import compact, observe

PROBES = [1, 48, 96]


def propose(rows):
    if len(rows) != 3 or not rows[0]:
        raise ValueError("three probes required")
    if any(r != rows[0] or "unknown" in r.values() for r in rows):
        raise ValueError("uncertain visual diagnosis")
    conflicts = [key for key, value in rows[0].items() if value == "slip"]
    if len(conflicts) > 1 or not set(rows[0].values()) <= {"aligned", "slip"}:
        raise ValueError("ambiguous diagnosis")
    return conflicts[0] if conflicts else None


def load(path):
    return json.loads(path.read_text())


def inspect_frames(folder, cameras, nominal, project):
    receipt = load(folder / "receipt.json")
    if (
        receipt["project_sha256"] != sha(project)
        or receipt["frame_count"] != 3
        or not receipt["probe"]
        or receipt["samples"] != 16
        or receipt["seed"] != 37
        or not receipt["gpu_denoise_requested"]
        or frame_digest(folder, [(i, None) for i in PROBES]) != receipt["frames_digest"]
    ):
        raise ValueError("wrong frames")
    frames = []
    errors = []
    for i in PROBES:
        image = take_metrics._read(folder / f"frame_{i:04d}.png", (640, 360))
        result = observe(image, cameras[i - 1], nominal, i)
        frames.append({row["wheel"]: row["decision"] for row in result})
        errors.extend(abs(r["error"]) for r in result if r["error"] is not None)
    return {
        "decisions": frames,
        "max_abs": max(errors, default=None),
        "proposal": propose(frames),
        "render": receipt,
    }


def loop(gear, root, dest, blender):
    start = perf_counter()
    dest.mkdir()
    data = {}
    batch = load(root / "cases" / "batch.json")["rows"]
    # Resolve the nominal asset by its unchanged hash, without offset or wheel labels.
    lookup = {sha(gear / f"{key}.blend"): key for key in ("repair", "edit", "variation")}
    for letter in "abcd":
        entry = batch[letter]
        name = lookup[entry["source_sha256"]]
        original = root / "cases" / f"{letter}.blend"
        src = gear / f"{name}.json"
        calibration = load(root / f"{name}.json")
        if (
            sha(original) != entry["copy_sha256"]
            or calibration["blend_sha256"] != entry["source_sha256"]
            or sha(src) != load(gear / "trial.json")["projects"][name]["audit"]["plan_sha256"]
        ):
            raise ValueError("wrong input")
        nominal = compact(load(src))
        matrices = calibration["matrices"]
        before = inspect_frames(root / "cases" / letter, matrices, nominal, original)
        wheel = before["proposal"]
        data[letter] = {"before": before}
        if wheel is None:
            continue
        repaired = dest / f"{letter}.blend"
        tick = perf_counter()
        with (dest / f"{letter}.logfile").open("x") as file:
            subprocess.run(
                [
                    blender,
                    "-b",
                    "--factory-startup",
                    "--disable-autoexec",
                    original,
                    "--python-exit-code",
                    "1",
                    "--python",
                    HERE / "phase_restore.py",
                    "--",
                    src,
                    wheel,
                    repaired,
                ],
                stdout=file,
                stderr=subprocess.STDOUT,
                check=True,
            )
            data[letter]["change_s"] = perf_counter() - tick
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "experiments.meridian_run",
                    repaired,
                    dest / letter,
                    "--samples",
                    "16",
                    "--gpu-denoise",
                    "--probe",
                    "--blender",
                    blender,
                ],
                stdout=file,
                stderr=subprocess.STDOUT,
                check=True,
            )
        if sha(original) != entry["copy_sha256"]:
            raise ValueError("project changed")
        data[letter]["after"] = inspect_frames(dest / letter, matrices, nominal, repaired)
    save(dest / "repairs.json", {"results": data, "total_s": perf_counter() - start})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gear", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    loop(args.gear.resolve(), args.root.resolve(), args.dest.resolve(), args.blender)
