"""Independent image-space score of the reopened numerical ribbon only.

Run outside Blender with OpenCV. Use only the caller's own fresh pipeline
output with the separately recorded RESULT digest. Do not load other data.
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from . import exposure, kinetic, owner, samples
from .samples import need

GATES = {"adaptive", "lean", "fixed", "native_blender", "exact_undo", "stale_camera_rejected"}


def reopened(folder, pin):
    path = folder / "Result.json"
    need(owner.digest(path) == pin, "changed result")
    result = json.loads(path.read_bytes())
    need(
        result["case"] == "ribbon"
        and result["source"] is None
        and result["frames"] == len(samples.CENTRES)
        and result["shutter"] == [-samples.OPEN, samples.OPEN],
        "expected the public ribbon",
    )
    need(
        set(result["gates"]) == GATES and all(ok is True for ok in result["gates"].values()),
        "failed transfer",
    )
    table = folder / "Adaptive" / "Returned.npz"
    need(owner.digest(table) == result["host"]["returned"], "changed samples")
    with np.load(table, allow_pickle=False) as data:
        need(sorted(data.files) == ["lenses", "points", "poses", "times"], "unexpected arrays")
        times = data["times"]
        need(np.array_equal(times, samples.grid()[1]), "different sample clock")
        observed = tuple(data[k] for k in ("points", "poses", "lenses"))
    need(
        owner.digest(table) == result["host"]["returned"] and owner.digest(path) == pin,
        "result changed during read",
    )
    return times, observed, result["host"]["base"]["withheld"]


def report(folder, pin):
    times, observed, recorded = reopened(folder, pin)
    truth = kinetic.sample(times)
    row = samples.score(times, truth, observed)
    for key in ("pixel", "world_um", "camera_m", "basis", "lens_mm", "shutter_pixel"):
        need(np.isclose(row[key], recorded[key], rtol=1e-4, atol=1e-7), "observation mismatch")
    need(samples.passes(row), "failed sampling test")
    start = perf_counter()
    quality = exposure.measure(
        times, truth, observed, kinetic.faces(), kinetic.sample(samples.CENTRES)
    )
    seconds = perf_counter() - start
    # Return only diagnostics of the public fixture. No project identity or paths.
    return {"seconds": seconds, "peak_px": row["pixel"], **quality}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("pin")
    args = parser.parse_args()
    print(json.dumps(report(args.folder.absolute(), args.pin), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
