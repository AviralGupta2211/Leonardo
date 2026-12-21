"""Recheck both source arms and each comparison before publishing the Prism study."""

import argparse
import json
from pathlib import Path

from .halo_record import Spec, collect
from .halo_run import digest, write
from .prism_run import check, sources

CASES = [
    (
        "silver",
        360,
        "grid96",
        [("metalCenter", 0), ("metalCone", 9), ("metalCurved", 10), ("tight360", 12)],
    ),
    ("chain", 360, "chain96", [("metalOther", 9), ("tightChain", 12)]),
    (
        "silver",
        1080,
        "silverHQ",
        [("gpuGrid", 4), ("gpuCone", 9), ("gpuBroad", 11), ("tightHD", 12), ("gpuRepeat", 12)],
    ),
    ("chain", 1080, "chainHQ", [("orbitTransfer", 12), ("chainUniform", 4)]),
]
MATRIX = {}
PAIRS = []
for scene, height, reference, paths in CASES:
    MATRIX[reference] = Spec(scene, height, "native", 4, full=True)
    for name, mode in paths:
        MATRIX[name] = Spec(scene, height, "METAL", mode, full=True)
        PAIRS.append((reference, name))


def study(folder):
    code = sources(folder / "prism", Path(__file__).resolve().parent)
    result = collect(folder, PAIRS, MATRIX, code)
    result["sources_at_verification"] = {
        name: digest(Path(__file__).with_name(name))
        for name in ("prism.mm", "halo_cpu.h", "halo.cpp", "halo_integral.h")
    }
    devices = set()
    for name, record in result["runs"].items():
        if record["backend"] != "METAL":
            continue
        devices.add(record["device"])
        w, h = record["size"]
        data = json.loads((folder / name / "result.json").read_text())
        for i, row in enumerate(data["writes"], 1):
            check(row["worker"], i, w * h, record["grid"])
        record["total_cpu_pixels"] = sum(r["worker"]["repaired"] for r in data["writes"])
        record["scan_and_repair_s"] = sum(r["worker"]["repair_s"] for r in data["writes"])
    if len(devices) != 1:
        raise ValueError("Mixed GPU devices")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    write(args.dest, study(args.folder))
