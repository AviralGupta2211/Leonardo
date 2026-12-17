"""Search, challenge, and bake programs for the Solstice point-light study."""

import argparse
import json
import math
import time
from dataclasses import replace
from pathlib import Path

from . import flux_trials, projection_trials
from .keyframes import compress, reconstruct, uniform
from .synthesis import MODES, Program, discover

LIGHT = (-2.6, 0.8, 4.5)
TOLERANCE = 0.0015
FRAMES = 96


def controls(i):
    """Travelling pulse. Alternating sectors are driven by distance or light gain."""
    for frame in range(FRAMES):
        x = frame / (FRAMES - 1)
        u = math.sin(math.pi * x) ** 2 * math.cos(math.tau * (x - i / 12))
        if frame in (0, FRAMES - 1):
            u = 0.0
        yield 1 + 0.21 * u if i % 2 else -0.43 * u


def track(i, programs):
    angle = math.tau * i / 12
    center = (0.955 * math.cos(angle), 0.955 * math.sin(angle), 0.94)
    mode = "flux" if i % 2 else "stroke"
    program = programs[mode]
    rest = math.dist(center, LIGHT)
    poses = [program(center, LIGHT, u) for u in controls(i)]
    # Compress in physical travel units. Raw gain is nonlinear in distance.
    values = [math.dist(pos, LIGHT) - rest for pos, _ in poses]
    for (pos, scale), travel in zip(poses, values, strict=True):
        if abs(scale - 1 - travel / rest) > 1e-10 or any(
            abs(p - lamp - scale * (c - lamp)) > 1e-10 for p, lamp, c in zip(pos, LIGHT, center)
        ):
            raise ValueError("Cannot interpolate a non-radial trajectory")
    return mode, poses, values


def _error(values, keys):
    return max(abs(a - b) for a, b in zip(values, reconstruct(values, keys), strict=True))


def bake(programs):
    tracks, errors, regular = [], [], []
    start = time.perf_counter()
    for i in range(12):
        mode, poses, values = track(i, programs)
        keys = compress(values, TOLERANCE)
        errors.append(_error(values, keys))
        regular.append(_error(values, uniform(FRAMES, len(keys))))
        tracks.append(
            {
                "mode": mode,
                "stroke_m": values,
                "keys": [[k + 1, *poses[k]] for k in keys],
            }
        )
    sparse = sum(len(t["keys"]) for t in tracks)
    result = {
        "dense_poses": FRAMES * len(tracks),
        "sparse_poses": sparse,
        "dense_transform_keys": FRAMES * len(tracks) * 6,
        "sparse_transform_keys": sparse * 6,
        "tolerance_mm": TOLERANCE * 1000,
        "max_sparse_error_mm": max(errors) * 1000,
        "max_uniform_error_mm": max(regular) * 1000,
        "uniform_failed_tracks": sum(error > TOLERANCE for error in regular),
        "bake_and_compare_s": time.perf_counter() - start,
    }
    if max(errors) > TOLERANCE or sparse >= FRAMES * len(tracks):
        raise ValueError("Key reduction failed")
    return {"lamp": LIGHT, "tracks": tracks}, result


def verify(programs):
    tests = {}
    for mode, evaluator in (("stroke", projection_trials), ("flux", flux_trials)):
        program = programs[mode]
        if program.mode != mode:
            raise ValueError("Incompatible recipe")
        trial = evaluator.evaluate(program)
        rigid = evaluator.evaluate(replace(program, scale="one"))
        static = evaluator.evaluate(lambda c, lamp, u: (c, 1.0))
        tests[mode] = {"held_out": trial, "rigid": rigid, "static": static}
        if not trial["passed"] or rigid["passed"] or static["passed"]:
            raise ValueError(f"Insufficient discrimination for {mode}")
    if tests["stroke"]["held_out"]["off_axis_max_mm"] < 1:
        raise ValueError("Off-design control failed")
    return tests


def load_recipe(recipe):
    if (
        not isinstance(recipe, dict)
        or set(recipe) != {"version", "programs"}
        or type(recipe["version"]) is not int
        or recipe["version"] != 1
        or not isinstance(recipe["programs"], dict)
        or set(recipe["programs"]) != set(MODES)
    ):
        raise ValueError("Unsupported recipe")
    for spec in recipe["programs"].values():
        if (
            not isinstance(spec, dict)
            or set(spec) != {"mode", "vector", "translation", "scale"}
            or not all(isinstance(value, str) for value in spec.values())
        ):
            raise ValueError("Malformed program")
    return {m: Program(**recipe["programs"][m]) for m in MODES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--replay", type=Path)
    opts = parser.parse_args()
    start = time.perf_counter()
    if opts.replay:
        recipe = json.loads(opts.replay.read_text())
        programs = load_recipe(recipe)
        search = None
    else:
        fits = {m: discover(m) for m in MODES}
        programs = {m: fit[0] for m, fit in fits.items()}
        search = {m: fit[1] for m, fit in fits.items()}
        recipe = {"version": 1, "programs": {m: record["program"] for m, record in search.items()}}
    elapsed = time.perf_counter() - start
    trials = verify(programs)
    animation, benchmark = bake(programs)
    report = {
        "search": search,
        "load_or_search_s": elapsed,
        "trials": trials,
        "animation": benchmark,
        "total_s": time.perf_counter() - start,
        "manual_edits_in_search": 0,
    }
    opts.out.mkdir(parents=True, exist_ok=False)
    for name, data in (("report", report), ("animation", animation), ("recipe", recipe)):
        with (opts.out / f"{name}.json").open("x") as f:
            json.dump(data, f, indent=2, allow_nan=False)
            f.write("\n")
    print(recipe, benchmark)


if __name__ == "__main__":
    main()
