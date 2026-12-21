"""Independently reopen the new projects. Do not feed these measurements to the estimator."""

import argparse
import subprocess
from pathlib import Path
from time import perf_counter

from leonardo.gear_check import inspect

from .gear_clearance import certify
from .phase_batch import HERE, save, sha
from .phase_study import load, require


def check(gear, root, dest, blender):
    start = perf_counter()
    dest.mkdir()
    originals = load(gear / "trial.json")["projects"]
    cases = load(root / "cases" / "batch.json")["rows"]
    repairs = load(root / "repairs" / "repairs.json")["results"]
    by_hash = {originals[k]["audit"]["blend_sha256"]: k for k in ("repair", "variation", "edit")}
    results = {}
    for key, entry in repairs.items():
        if not entry["before"]["proposal"]:
            require("after" not in entry)
            continue
        clean = by_hash[cases[key]["source_sha256"]]
        source = gear / f"{clean}.json"
        scene = root / "repairs" / f"{key}.blend"
        audit = dest / f"{key}.json"
        measured = dest / f"{key}.measured.json"
        with (dest / f"{key}.log").open("x") as f:
            subprocess.run(
                [
                    blender,
                    "-b",
                    "--factory-startup",
                    "--disable-autoexec",
                    scene,
                    "--python-exit-code",
                    "1",
                    "--python",
                    HERE / "gear_reopen.py",
                    "--",
                    source,
                    audit,
                ],
                stdout=f,
                stderr=subprocess.STDOUT,
                check=True,
            )
        data = load(audit)
        require(
            data["passed"]
            and data["frames_checked"] == 96
            and data["blend_sha256"] == sha(scene) == entry["after"]["render"]["project_sha256"]
            and data["plan_sha256"] == sha(source) == originals[clean]["audit"]["plan_sha256"]
            and data["measured_sha256"] == sha(measured)
        )
        current = load(measured)
        geometry = inspect(current)
        clearance = certify(current)
        results[key] = {
            "audit": data,
            "nominal": clean,
            "geometry": geometry,
            "clearance": clearance,
            "same_measured_plan": data["measured_sha256"]
            == originals[clean]["audit"]["measured_sha256"],
        }
    save(dest / "cross.json", {"wall_s": perf_counter() - start, "results": results})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gear", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    check(args.gear.resolve(), args.root.resolve(), args.dest.resolve(), args.blender)
