"""Regenerate the model, all selections and all labels, then replay the saved repairs."""

import argparse
from pathlib import Path
from time import perf_counter

from . import rescue_controls as controls
from . import rescue_predict as prediction
from . import rescue_repair as repair
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require


def check(saved, replayed):
    # Only the actual measured run supplies durations.
    def strip(obj):
        if isinstance(obj, list):
            return [strip(value) for value in obj]
        if isinstance(obj, dict):
            return {k: strip(v) for k, v in obj.items() if k not in {"wall_s", "seconds"}}
        return obj

    durations([saved["wall_s"]], saved["wall_s"])
    matches({"result": strip(saved)}, {"result": strip(replayed)})


def selection(root, original, name, count):
    plan = root / (name + "-plan.json")
    candidate = original / ("movie" + name)
    control = original / ("conventional" + name)
    choice = read(plan)
    check(choice, prediction.plan(candidate, root / "model.json", count))
    quality = read(root / (name + "-quality.json"))
    check(quality, prediction.evaluate(candidate, control, plan))
    return {"choice": choice, "quality": quality}


def summarize(run, baseline):
    rows = run["rows"]
    size = prediction.SIZE[0] * prediction.SIZE[1] * len(rows)
    total = run["totals"]
    matches(
        baseline["control"],
        {"scene_sha256": run["hashes"]["scene"], "project": run["hashes"]["project"]},
    )
    matches(baseline["native"], {"scene_sha256": run["hashes"]["scene"]})
    return {
        "mean_area": sum(r["fraction"] for r in rows) / len(rows),
        "mean_padded_area": sum(r["padded_pixels"] for r in rows) / size,
        "full_frame_s": baseline["control"]["wall_s"],
        "native_s": baseline["native"]["wall_s"],
        "increment_s": total["plan_s"] + run["worker"]["wall_s"] + total["paste_s"],
        "native_file_matches": sum(
            r["native_sha256"] == h for r, h in zip(rows, baseline["native"]["sha256"], strict=True)
        ),
        "frame_passes": sum(r["failed_after"] == 0 for r in rows),
        "min_block_before": min(r["before"]["min_block_ssim"] for r in rows),
        "min_block_after": min(r["after"]["min_block_ssim"] for r in rows),
    }


def collect(root, original, oidn):
    start = perf_counter()
    baseline = controls.collect(root, original.resolve(), oidn)
    matches(read(root / "controls.json"), baseline)
    model = read(root / "model.json")
    check(
        model,
        prediction.calibrate(original / "movieNightshift", original / "conventionalNightshift"),
    )
    result = {"qualified": False, "baselines": baseline, "training": model, "arms": {}}
    for count, folder in ((3, root), (1, root / "one")):
        require(digest(root / "model.json") == digest(folder / "model.json"), "Different model")
        results = {n: selection(folder, original, n, count) for n in repair.NAMES}
        fixes = repair.collect(folder, original)
        for name, run in fixes["runs"].items():
            results[name]["summary"] = summarize(run, baseline[name])
            print(count, name, results[name]["summary"], flush=True)
        result["arms"][str(count)] = {"selection": results, "repairs": fixes}
    result["replay_checks_s"] = perf_counter() - start
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("oidn", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    write(a.output, collect(a.root, a.original, a.oidn))
