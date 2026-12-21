"""Cross-check local failures with independent Cycles seeds at two quality settings."""

import argparse
import subprocess
from pathlib import Path
from statistics import fmean

from . import alloy_record, forge_record, relay_record, witness_runs
from .halo_run import write
from .lathe_record import matches, read
from .lathe_schema import require
from .take_metrics import _read
from .witness_math import measure


def aggregate(rows):
    return {
        "mean_signed_mse": fmean(row["signed_mse"] for row in rows),
        "noise_floor": fmean(row["noise_floor"] for row in rows),
        "total_blocks": sum(row["blocks"] for row in rows),
        "control_failures": sum(row["failures_ab"] for row in rows),
        "persistent": sum(row["failures_both"] for row in rows),
        "agreed": sum(row["failures_both_with_agreement"] for row in rows),
        "rows": rows,
    }


def compare(root, name, controls, label, record, prefix):
    sources = [prefix + str(seed) + name for seed in (101, 211)]
    require(record["seed"] == 37, "Wrong candidate seed")
    for tag, seed in zip(sources, (101, 211), strict=True):
        matches(controls[tag], {"seed": seed, "project": record["project"], "size": [1920, 1080]})
    rows = []
    for f in witness_runs.FRAMES:
        images = [
            _read(root / d / f"frame_{f:04d}.png", (1920, 1080)) for d in [label + name, *sources]
        ]
        rows.append({"frame": f, **measure(*images)})
    return aggregate(rows)


def collect(assembly, finish, oidn, blender=None):
    root = assembly / "hero"
    if blender:
        for cmd in witness_runs.commands(root, blender):
            subprocess.run(cmd, check=True)
    controls = witness_runs.verify(root)
    forge = read(assembly / "study.json")
    relay = read(assembly / "relay.json")
    results = {}
    for name in witness_runs.SHOTS:
        cases = {}
        for spec in forge_record.matrix("hero"):
            if not spec[2]:
                record = alloy_record.verify(root, name, finish, oidn, spec)
                matches(forge["shots"][name]["hero"]["runs"][spec[0]], record)
                cases[spec[0]] = record
        for spec in relay_record.GRID:
            if spec[0] in ("trace2", "trace8", "joint4", "joint5", "joint8"):
                record = relay_record.verify(root, finish, name, spec)
                matches(relay[name]["runs"][spec[0]], record)
                cases[spec[0]] = record
        result = results[name] = {}
        for label, candidate in cases.items():
            result[label] = {
                "candidate": candidate,
                "vs64": compare(root, name, controls, label, candidate, "seed"),
            }
            if label in ("hd", "quick", "largepair", "joint4", "joint5", "precise"):
                result[label]["vs8"] = compare(root, name, controls, label, candidate, "low")
        print(name, len(cases), flush=True)
    return {"controls": controls, "shots": results}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("assembly", "finish", "oidn", "output"):
        p.add_argument(k, type=Path)
    p.add_argument("--render", metavar="BLENDER")
    a = p.parse_args()
    write(a.output, collect(a.assembly, a.finish, a.oidn, a.render))
