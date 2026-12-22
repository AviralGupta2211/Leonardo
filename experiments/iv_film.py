"""Run the four-second Leonardo IV pilot locally in a fresh output directory."""

import argparse
import json
import subprocess
from pathlib import Path
from time import perf_counter

import cv2

from experiments.iv_composite import assemble
from experiments.iv_delivery import dump, encode, first_cut, prepare, verify, verify_reopen
from experiments.iv_inspect import controls, inspect, revision
from experiments.iv_track import digest, extract, track

SCRIPTS = Path(__file__).resolve().parent


def blender(root, app, script, label, *args):
    with (root / f"{label}.log").open("xb") as log:
        subprocess.run(
            [
                app,
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                "-t",
                "4",
                "--python-exit-code",
                "1",
                "-P",
                SCRIPTS / f"iv_{script}.py",
                "--",
                *map(str, args),
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )


def shoot(root, app, metal, shot, first, last, samples, alternate=False):
    # Keep GPU residency bounded. Each batch rebuilds deterministic geometry;
    # no prior frame participates in the newly sampled Cycles result.
    folder = root / "alternate" if alternate else root
    flags = (["--metal"] if metal else []) + (["--revision"] if alternate else [])
    block = 4 if shot == "insert" else 6
    for start in range(first, last + 1, block):
        label = ("alternate-" if alternate else "") + f"{shot}-{start}"
        blender(
            root,
            app,
            "calibre",
            label,
            folder,
            shot,
            start,
            min(last, start + block - 1),
            "--samples",
            samples,
            *flags,
            *(["--resume"] if start > first else []),
        )


def finish(root, app):
    version = root / "alternate"
    outcome = {"revision": revision(root, version)}
    blender(root, app, "edit", "timeline", root)
    blender(root, app, "reopen", "reopened", root)
    outcome["reopened"] = verify_reopen(root)
    with (root / "clearance.log").open("xb") as log:
        subprocess.run(
            [
                app,
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                "-t",
                "2",
                root / "insert.blend",
                "--python-exit-code",
                "1",
                "-P",
                SCRIPTS / "iv_clearance.py",
                "--",
                root / "clearance.json",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    outcome["rim_check"] = json.loads((root / "clearance.json").read_text())["frames_45_74"]
    outcome["track"] = inspect(root)
    outcome["controls"] = controls(root)
    outcome["transfer_controls"] = controls(root, transfer=True)
    outcome["projects"] = {
        str(p.relative_to(root)): digest(p) for p in sorted(root.rglob("*.blend"))
    }
    dump(root / "inspection.json", outcome)
    return outcome


def deliver(root):
    results = [verify(encode(root, "continuous", "continuous"))]
    for k in ("cut", "continuous"):
        results.append(verify(encode(root, k, k, master=True)))
    dump(root / "delivery.json", results)
    return results


def run(args):
    root = args.output.resolve()
    root.mkdir(parents=True)
    cv2.setNumThreads(2)
    timings = {}

    def stage(name, func, *values):
        start = perf_counter()
        try:
            return func(*values)
        finally:
            timings[name] = perf_counter() - start
            dump(root / "elapsed.json", timings)

    original = stage("decode", extract, args.plate, root)
    stage("track", track, root, original)
    stage("edit and sound", prepare, root)
    stage("macro", shoot, root, args.blender, args.metal, "insert", 45, 74, 32)
    stage("cut and restoration", first_cut, root)
    stage("wrist", shoot, root, args.blender, args.metal, "dial", 0, 95, 20)
    stage("composite", assemble, root)
    stage("exports", deliver, root)
    stage("new part", shoot, root, args.blender, args.metal, "dial", 75, 75, 20, True)
    inspected = stage("check", finish, root, args.blender)
    if args.switch:
        from experiments.iv_crossing import run as crossing

        stage("crossing", crossing, args.switch, root, root / "crossing")
    if digest(args.plate) != original["source_sha256"]:
        raise ValueError("Source changed")
    print(
        json.dumps(
            {
                "warnings": inspected["track"]["warnings"],
                "controls_correct": inspected["controls"]["correct"],
                "failed_repairs": inspected["controls"]["failed_repair"],
            }
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plate", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--blender", default="blender")
    cli.add_argument("--metal", action="store_true")
    cli.add_argument("--switch", type=Path)
    run(cli.parse_args())
