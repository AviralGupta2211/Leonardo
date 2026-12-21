"""Make and render the four preassigned physical wheel challenges."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from .phase_challenge import CASES

HERE = Path(__file__).resolve().parent


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path, obj):
    with path.open("x") as f:
        json.dump(obj, f, indent=2, allow_nan=False)
        f.write("\n")


def build(gear, out, blender):
    out.mkdir()
    rows = {}
    start = perf_counter()
    for letter, (project, _, _) in CASES.items():
        source = gear / f"{project}.blend"
        target = out / f"{letter}.blend"
        before = sha(source)
        begin = perf_counter()
        with (out / f"{letter}-build.log").open("x") as f:
            subprocess.run(
                [
                    blender,
                    "-b",
                    "--factory-startup",
                    "--disable-autoexec",
                    source,
                    "--python-exit-code",
                    "1",
                    "--python",
                    HERE / "phase_challenge.py",
                    "--",
                    letter,
                    target,
                ],
                stdout=f,
                stderr=subprocess.STDOUT,
                check=True,
            )
        build_s = perf_counter() - begin
        if before != sha(source):
            raise ValueError("source changed")
        with (out / f"{letter}.stats").open("x") as f:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "experiments.meridian_run",
                    target,
                    out / letter,
                    "--blender",
                    blender,
                    "--samples",
                    "16",
                    "--gpu-denoise",
                    "--probe",
                ],
                stdout=f,
                stderr=subprocess.STDOUT,
                check=True,
            )
        rows[letter] = {"source_sha256": before, "copy_sha256": sha(target), "build_s": build_s}
    save(
        out / "batch.json",
        {
            "rows": rows,
            "cases": CASES,
            "total_s": perf_counter() - start,
            "worker_sha256": sha(HERE / "phase_challenge.py"),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gear", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    build(args.gear.absolute(), args.out.absolute(), args.blender)
