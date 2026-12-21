"""Export a shared solid-color scene to Blender, then audit the saved project."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from time import perf_counter

HERE = Path(__file__).resolve().parent


def prepare(source, out, blender, legacy_fill=False):
    start = perf_counter()
    out.mkdir()
    project = out / "shot.blend"
    report = out / "inspection.json"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    times = {}
    for script, path, args in [
        ("cards_blender", [], [source, project] + (["--legacy-fill"] if legacy_fill else [])),
        ("cards_audit", [project], [source, report]),
    ]:
        cmd = [
            blender,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            *path,
            "--python-exit-code",
            "1",
            "--python",
            HERE / (script + ".py"),
            "--",
            *args,
        ]
        with (out / (script + ".log")).open("xb") as stream:
            tick = perf_counter()
            subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, check=True)
            times[script] = perf_counter() - tick
    audit = json.loads(report.read_text())
    if (
        not audit["passed"]
        or audit["camera_only_fill"] == legacy_fill
        or not audit["unit_box_filter"]
        or audit["source_sha256"] != digest
        or audit["blend_sha256"] != hashlib.sha256(project.read_bytes()).hexdigest()
    ):
        raise ValueError("inconsistent project or input")
    with (out / "prepared.json").open("x") as stream:
        json.dump(
            {"audit": audit, "wall_s": perf_counter() - start, "per_process_s": times},
            stream,
            indent=2,
            allow_nan=False,
        )
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--legacy-fill", action="store_true")
    args = parser.parse_args()
    prepare(args.source.resolve(), args.out.resolve(), args.blender, args.legacy_fill)
