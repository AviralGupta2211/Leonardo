"""Reproduce the declared edge comparison. Optional digest-pinned local Cycles controls."""

import argparse
import json
import platform
import statistics
import subprocess
import tracemalloc
from pathlib import Path
from time import perf_counter

import numpy as np

from . import challenge, crop, measure, plate, rendered, targets

CLEAR = ("quad", "rectangles", "circle", "notch")


def footprint(engine, source, width, height, *, reps=10):
    def call(method):
        return engine.crop(source, 9.43, 9.61, width, height, method)

    modes = crop.METHODS
    records = {k: [] for k in modes}
    for k in modes:
        call(k)
    for i in range(reps):
        start = i % len(modes)
        for k in modes[start:] + modes[:start]:
            t = perf_counter()
            output = call(k)
            records[k].append(round((perf_counter() - t) * 1000, 5))
            del output
    memory = {}
    for k in modes:
        tracemalloc.start()
        try:
            result = call(k)
            peak = tracemalloc.get_traced_memory()[1]
            memory[k] = {"output_bytes": result.nbytes, "traced_peak": peak}
            del result
        finally:
            tracemalloc.stop()
    return {
        "input_bytes": source.nbytes,
        "output_size": [width, height],
        "ms": records,
        "median_ms": {k: round(statistics.median(q), 6) for k, q in records.items()},
        "memory": memory,
    }


def test_plate(fill):
    height, width = 1100, 1940
    if fill:
        return np.ones((height, width, 4), np.float32)
    # Occlusion and colour are tested separately in the analytic fixtures.
    y, x = np.ogrid[:height, :width]
    d = np.hypot(x - width / 2, y - height / 2)
    alpha = np.clip(460.5 - d, 0, 1) - np.clip(386.5 - d, 0, 1)
    return (alpha[..., None] * np.array([0.25, 0.55, 2.45, 1])).astype("f")


def experiment(cards=None, expected=None):
    names = [
        "crop.py",
        "translate.cc",
        "targets.py",
        "challenge.py",
        "measure.py",
        "cards.py",
        "plate.py",
        "rendered.py",
        "study.py",
    ]
    folder = Path(__file__).resolve().parent
    result = {
        "source": {n: plate.digest((folder / n).read_bytes()) for n in names},
        "platform": platform.system(),
        "machine": platform.machine(),
        "numpy": np.__version__,
        "compiler": subprocess.check_output(["c++", "--version"], text=True).splitlines()[0],
    }
    t = perf_counter()
    with crop.compiler() as engine:
        result["compile_s"] = round(perf_counter() - t, 5)
        result["development"] = measure.fixtures(engine, targets, CLEAR)
        eligible = [k for k, v in challenge.CASES.items() if v == "sharp"]
        result["independent"] = measure.fixtures(engine, challenge, eligible)
        if cards:
            result["ffmpeg"] = subprocess.check_output(["ffmpeg", "-version"], text=True).split()[2]
            result["cycles"] = rendered.run(engine, cards, expected)
        result["timing"] = {
            "fixture": footprint(engine, targets.frame("notch", 2, 192, 120), 172, 100),
            "hd_ring": footprint(engine, test_plate(False), 1920, 1080),
            "hd_solid": footprint(engine, test_plate(True), 1920, 1080),
        }
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cycles", nargs=2, metavar=("CARDS_DIRECTORY", "MANIFEST_SHA256"))
    args = p.parse_args(argv)
    x = experiment(*(args.cycles or []))
    print(json.dumps(x, sort_keys=True, indent=2, allow_nan=False))
    return int(not all(x[name]["resolved"]["pass"] for name in ("development", "independent")))


if __name__ == "__main__":
    raise SystemExit(main())
