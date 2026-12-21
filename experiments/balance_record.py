"""Recompute signed error, replicate variability and cost from each three-view batch."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path
from statistics import fmean
from time import perf_counter

import numpy as np

from .balance_run import cap_bound, config
from .finish_design import revised
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_run import check
from .lathe_schema import load, require
from .take_metrics import _measure, _read

SEEDS = [37, 193, 521, 1009, 2003, 3109, 4133, 5023]
FRAMES = [1, 48, 96]
NAMES = ("Nightshift", "Satsuma")


def rows(h):
    if h == 360:
        for m in (-1, 0, 1, 2, 3):
            yield f"m{m}_", m, 8, 37, 8
        yield "long", -1, 192, 6703, 8
        yield "repeat", -1, 192, 8089, 8
        for j, s in enumerate(SEEDS[1:]):
            for m in [3, 2, 1, -1] if j % 2 else [-1, 1, 2, 3]:
                yield f"s{s}m{m}_", m, 8, s, 8
        yield "ord4", 2, 8, 37, 4
        yield "ord16", 2, 8, 37, 16
        yield "extra", -1, 10, 37, 8
    else:
        yield "hdRef", -1, 128, 6703, 8
        yield "hdRep", -1, 128, 8089, 8
        for m in (-1, 1, 2, 3):
            yield f"hd{m}_", m, 8, 37, 8
        yield "hdExtra", -1, 10, 37, 8


def verify(folder, source, name, h, spec):
    _label, m, spp, seed, order = spec
    cfg = config(source, name, m, order, h, spp, seed, FRAMES)
    data = read(folder / "result.json")
    matches(data, cfg)
    w = cfg["size"][0]
    worker = data["worker"]
    results = data["writes"]
    require([v["frame"] for v in results] == FRAMES, "Mismatched frames")
    records = [v["render"] for v in results]
    check(records, FRAMES)
    durations([worker["wall_s"]], data["wall_s"])
    durations([v["wall_s"] for v in records], worker["wall_s"])
    require(all(v["wall_s"] >= v["gpu_s"] > 0 for v in records), "Inconsistent GPU times")
    raw = folder / "film.bin"
    require(raw.stat().st_size == w * h * 36 * len(FRAMES), "Wrong raw size")
    film = np.memmap(raw, mode="r", dtype="<f4", shape=(len(FRAMES), 3, h, w, 3))[:, 0]
    for v, px in zip(results, film, strict=True):
        f = v["frame"]
        require(bool(np.isfinite(px).all()), "Nonfinite transport")
        matches(
            v,
            {
                "png": digest(folder / f"frame_{f:04d}.png"),
                "minimum": float(px.min()),
                "negative": int((px < 0).sum()),
                "signed": hashlib.sha256(px).hexdigest(),
            },
        )
    data["gpu_s"] = sum(v["gpu_s"] for v in records)
    return data, film


def mse(a, b):
    diff = np.subtract(a, b, dtype=np.float64)
    return float(np.mean(diff * diff))


def stats(film, target):
    err = np.subtract(film, target, dtype=np.float64)
    return {
        "signed_mse": float(np.mean(err * err)),
        "signed_mae": float(np.mean(np.abs(err))),
        "mean_offset": float(np.mean(err)),
        "negative_fraction": float((film < 0).mean()),
        "nonnegative_mse": mse(np.maximum(0, film), target),
    }


def measure(root, source, name, h):
    groups = {}
    ref = second = original = None
    scene = source / (name + ".json")
    require(scene.read_bytes() == revised(name), "Design drift")
    for spec in rows(h):
        label, m, samples, seed, _ = spec
        path = root / (label + name)
        run, film = verify(path, source, name, h, spec)
        if samples >= 128:
            if ref is None:
                ref = film
            else:
                second = film
        if m == -1 and seed == 37 and samples == 8:
            original = film
        groups[label] = (run, film)
    if h == 360:
        require(np.array_equal(original, groups["m0_"][1]), "No-op differs")
    target = (np.asarray(ref, dtype=np.float64) + second) * 0.5
    report = {
        "size": [h * 16 // 9, h],
        "cap_bound": cap_bound(load(scene), FRAMES),
        "control_difference_mse": mse(ref, second),
        "runs": {},
        "modes": {},
    }
    for k, (run, film) in groups.items():
        result = {**run, "error": stats(film, target)}
        if run["seed"] == 37:
            comparison = []
            for f in FRAMES:
                control = source / (("hdReference" if h == 1080 else "reference") + name)
                control_file = control / f"frame_{f:04d}.png"
                candidate = root / (k + name) / f"frame_{f:04d}.png"
                receipt = read(control / "result.json")
                matches(
                    receipt,
                    {
                        "scene_sha256": digest(scene),
                        "samples": 64,
                        "seed": 37,
                        "frames": FRAMES,
                        "backend": "cycles",
                        "size": report["size"],
                        "project": digest(source / (name + ".blend")),
                    },
                )
                require(
                    digest(control_file) == receipt["writes"][FRAMES.index(f)]["sha256"],
                    "Control changed",
                )
                images = [_read(file, tuple(report["size"])) for file in (control_file, candidate)]
                metrics, _ = _measure(f, *images, None)
                comparison.append({"control": digest(control_file), **metrics})
            result["display_vs_cycles"] = comparison
        report["runs"][k] = result
    require(
        len({r["writes"][0]["render"]["device"] for r in report["runs"].values()}) == 1,
        "Mixed devices",
    )
    for mode in (-1, 1, 2, 3):
        selected = [
            k
            for k, (v, _) in groups.items()
            if v["mode"] == mode and v["samples"] == 8 and v["order"] == 8
        ]
        arms = [report["runs"][k] for k in selected]
        require([a["seed"] for a in arms] == (SEEDS if h == 360 else [37]), "Wrong replicates")
        values = {k: fmean(a["error"][k] for a in arms) for k in arms[0]["error"]}
        for key in ("gpu_s", "wall_s"):
            values[key] = fmean(a[key] for a in arms)
        if len(arms) > 1:
            # Average per-channel variance. The three frames share each draw's seed.
            mean = np.zeros_like(target)
            for k in selected:
                mean += groups[k][1] / float(len(arms))
            values["variance"] = sum(mse(groups[k][1], mean) for k in selected) / (len(arms) - 1)
            values["replicate_mean_mse"] = mse(mean, target)
        values["mse_times_gpu_s"] = values["signed_mse"] * values["gpu_s"]
        report["modes"][str(mode)] = values
    return report


def collect(root, source, render):
    data = {"qualified": False, "sets": {}}
    if render:
        root.mkdir()
        for h in (360, 1080):
            for name in NAMES:
                for k, m, spp, seed, order in rows(h):
                    subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "experiments.balance_run",
                            source,
                            root / (k + name),
                            name,
                            str(m),
                            "--height",
                            str(h),
                            "--samples",
                            str(spp),
                            "--seed",
                            str(seed),
                            "--order",
                            str(order),
                        ],
                        check=True,
                    )
    start = perf_counter()
    for h in (360, 1080):
        for name in NAMES:
            key = f"{name}_{h}"
            result = measure(root, source, name, h)
            data["sets"][key] = result
            print(
                key, {m: round(v["signed_mse"], 7) for m, v in result["modes"].items()}, flush=True
            )
    data["validation_s"] = perf_counter() - start
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--render", action="store_true")
    a = p.parse_args()
    write(a.output, collect(a.root, a.source, a.render))
