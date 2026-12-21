"""Repair the two Finish probe sets with Cycles8. Omit BLENDER to verify a saved run."""

import argparse
import subprocess
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from . import finish_record, rescue_cycles, take_metrics
from . import rescue_predict as prediction
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require
from .paper_series import _timed
from .rescue_metric import scores
from .rescue_model import FEATURE_NAMES

NAMES = ("Nightshift", "Satsuma")
HALO = 32
CYCLES = {"samples": 8, "seed": 37, "adaptive": 0.05}
SCRIPT = Path(rescue_cycles.__file__).resolve()


def _regions(plan):
    """Validate the full held-out split before projecting it onto the fixed probes."""
    w, h = prediction.SIZE
    rows = plan["rows"]
    held_out = [f for f in range(1, 97) if f not in prediction.TRAIN]
    matches({"frames": [row["frame"] for row in rows]}, {"frames": held_out})
    durations([row["seconds"] for row in rows], plan["wall_s"])
    selected = []
    for row in rows:
        rects = row["rects"]
        require(isinstance(rects, list) and len(rects) <= 3, "Invalid rectangle count")
        for rect in rects:
            require(len(rect) == 4 and all(type(n) is int for n in rect), "Invalid rectangle")
            x, y, u, v = rect
            require(
                0 <= x < u <= w
                and 0 <= y < v <= h
                and x % 32 == y % 32 == 0
                and (u == w or u % 32 == 0)
                and (v == h or v % 32 == 0),
                "Invalid grid bounds",
            )
        for a, b in combinations(rects, 2):
            require(
                a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1],
                "Overlapping interiors",
            )
        fraction = prediction.area(rects) / (w * h)
        require(fraction == row["fraction"] <= prediction.BUDGET, "Invalid repair budget")
        if row["frame"] in prediction.PROBES:
            require(rects, "Empty probe selection")
            selected.append(row)
    require([r["frame"] for r in selected] == prediction.PROBES, "Missing probe")
    return selected


def _inputs(work, original, name, model):
    audit = finish_record.project(original, name)["audit"]
    movie, control = original / ("movie" + name), original / ("conventional" + name)
    native, cycles = prediction.receipt(movie), prediction.receipt(control)
    plan_file = work / f"{name}-plan.json"
    quality = work / f"{name}-quality.json"
    hashes = {
        "scene": audit["source_sha256"],
        "project": audit["blend_sha256"],
        "audit": digest(original / f"{name}-audit.json"),
        "source": digest(movie / "result.json"),
        "control": digest(control / "result.json"),
        "plan": digest(plan_file),
        "quality": digest(quality),
    }
    matches(
        native,
        {
            "scene_sha256": hashes["scene"],
            "samples": 8,
            "seed": 37,
            "backend": "finish",
            "mode": 4,
            "filter": "color",
        },
    )
    matches(
        cycles,
        {
            "scene_sha256": hashes["scene"],
            **CYCLES,
            "backend": "cycles",
            "denoise": True,
            "project": hashes["project"],
            "audit_sha256": hashes["audit"],
            "bounces": {"max_bounces": 12, "diffuse_bounces": 4, "glossy_bounces": 4},
        },
    )
    require(len(cycles["devices"]) == 1 and cycles["devices"][0], "Missing Cycles8 device")
    plan = read(plan_file)
    matches(plan, {"model": model, "source": hashes["source"], "budget": prediction.BUDGET})
    matches(read(quality), {"plan": hashes["plan"], "control": hashes["control"]})
    rows = _regions(plan)

    if name == "Nightshift":
        training = read(work / "model.json")
        w, h = prediction.SIZE
        matches(
            training,
            {
                "frames": prediction.TRAIN,
                "scene": hashes["scene"],
                "examples": len(prediction.TRAIN) * ((w + 15) // 16) * ((h + 15) // 16),
                "train_inputs": [
                    [r["writes"][f - 1]["sha256"] for r in (native, cycles)]
                    for f in prediction.TRAIN
                ],
            },
        )
        matches(training["model"], {"features": list(FEATURE_NAMES)})
    # Check the actual inputs for both subjects before launching either worker.
    for folder, receipt in ((movie, native), (control, cycles)):
        for f in prediction.PROBES + (prediction.TRAIN if name == "Nightshift" else []):
            path = folder / f"frame_{f:04d}.png"
            require(digest(path) == receipt["writes"][f - 1]["sha256"], "Changed input")
    return hashes, rows, native, cycles


def _render(blender, project, folder, job):
    rescue_cycles.validate(job)
    with TemporaryDirectory(dir=folder) as scratch:
        path = Path(scratch) / "job.json"
        write(path, job)
        command = [
            blender,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            str(project),
            "--python-exit-code",
            "1",
            "-P",
            str(SCRIPT),
            "--",
            str(path),
        ]
        with (folder / "cycles.log").open("x+b") as log:
            return _timed(command, subprocess.DEVNULL, log, log)


def _writes(crops, job, devices, wall):
    manifest = read(crops / "worker.json")
    matches(manifest, {"project": job["project"], "device": "METAL: " + ", ".join(devices)})
    expected = [
        {"frame": row["frame"], "index": i, "rect": rect}
        for row in job["plan"]
        for i, rect in enumerate(row["rects"])
    ]
    writes = manifest["writes"]
    require(len(writes) == len(expected), "Incorrect crop count")
    files = {"worker.json"}
    for actual, request in zip(writes, expected, strict=True):
        matches(actual, request)
        files.add(f"{request['frame']:04d}_{request['index']:02d}.png")
    entries = list(crops.iterdir())
    require(
        {p.name for p in entries} == files
        and all(p.is_file() and not p.is_symlink() for p in entries),
        "Unexpected crop files",
    )
    durations([r["seconds"] for r in writes], wall)
    return writes


def _paste(target, crop, interior, padded):
    x, y, u, v = interior
    left, top, right, bottom = padded
    require(
        left <= x < u <= right
        and top <= y < v <= bottom
        and crop.size == (right - left, bottom - top),
        "Invalid crop bounds",
    )
    target.paste(crop.crop((x - left, y - top, u - left, v - top)), (x, y))


def _compare(frame, reference, native, repaired):
    before, after = (scores(reference, image) for image in (native, repaired))
    bad = {i for i, score in enumerate(before) if score < prediction.FLOOR}
    remaining = {i for i, score in enumerate(after) if score < prediction.FLOOR}
    # Nonconsecutive probes have no adjacent-frame residual.
    return {
        "blocks": len(before),
        "failed_before": len(bad),
        "failed_after": len(remaining),
        "fixed": len(bad - remaining),
        "new": len(remaining - bad),
        "before": take_metrics._measure(frame, reference, native, None)[0],
        "after": take_metrics._measure(frame, reference, repaired, None)[0],
    }


def _frame(original, name, folder, native, cycles, row, writes, saved):
    f = row["frame"]
    start = perf_counter()
    source = prediction.pixels(original / ("movie" + name), native, f)
    repaired = source.copy()
    crops = []
    for interior, record in zip(row["rects"], writes, strict=True):
        path = folder / "crops" / f"{f:04d}_{record['index']:02d}.png"
        x, y, u, v = record["rect"]
        crop = take_metrics._read(path, (u - x, v - y))
        _paste(repaired, crop, interior, record["rect"])
        crops.append(
            {
                "interior": interior,
                "padded": record["rect"],
                "seconds": record["seconds"],
                "sha256": digest(path),
            }
        )
    output = folder / f"frame_{f:04d}.png"
    if saved is None:
        with output.open("xb") as stream:
            repaired.save(stream, "PNG", compress_level=1)
    stored = take_metrics._read(output, prediction.SIZE)
    require(stored.tobytes() == repaired.tobytes(), "Repaired pixels differ")
    output_hash = digest(output)
    paste_s = perf_counter() - start
    start = perf_counter()
    reference = prediction.pixels(original / ("conventional" + name), cycles, f)
    metrics = _compare(f, reference, source, stored)
    compare_s = perf_counter() - start
    if saved is not None:
        paste_s, compare_s = saved["paste_s"], saved["compare_s"]
    return {
        "frame": f,
        "native_sha256": native["writes"][f - 1]["sha256"],
        "control_sha256": cycles["writes"][f - 1]["sha256"],
        "repaired_sha256": output_hash,
        "crops": crops,
        "fraction": row["fraction"],
        "padded_pixels": prediction.area([c["padded"] for c in crops]),
        "plan_s": row["seconds"],
        "crop_s": sum(c["seconds"] for c in crops),
        "paste_s": paste_s,
        "compare_s": compare_s,
        **metrics,
    }


def _subject(original, name, folder, inputs, blender, saved):
    hashes, regions, native, cycles = inputs
    project = original / f"{name}.blend"
    crops = folder / "crops"
    job = {
        "project": hashes["project"],
        "dest": str(crops),
        "size": list(prediction.SIZE),
        **CYCLES,
        "plan": [
            {"frame": r["frame"], "rects": prediction.padded(r["rects"], HALO)} for r in regions
        ],
    }
    if blender is not None:
        folder.mkdir(mode=0o700)
        crops.mkdir(mode=0o700)
        timing = _render(blender, project, folder, job)
        require(digest(project) == hashes["project"], "Project changed")
        previous = [None] * len(regions)
    else:
        timing = saved["worker"]
        previous = saved["rows"]
        require(all(isinstance(row, dict) for row in previous), "Invalid saved rows")
    writes = _writes(crops, job, cycles["devices"], timing["wall_s"])
    rows = [
        _frame(
            original,
            name,
            folder,
            native,
            cycles,
            row,
            [w for w in writes if w["frame"] == row["frame"]],
            old,
        )
        for row, old in zip(regions, previous, strict=True)
    ]
    totals = {
        k: sum(row[k] for row in rows)
        for k in (
            "blocks",
            "failed_before",
            "failed_after",
            "fixed",
            "new",
            "plan_s",
            "crop_s",
            "paste_s",
            "compare_s",
        )
    }
    return {
        "hashes": {**hashes, "manifest": digest(crops / "worker.json")},
        "device": cycles["devices"][0],
        "worker": timing,
        "totals": totals,
        "rows": rows,
    }


def collect(work, original, blender=None):
    """Create an exclusive repair run, or recompute and verify it without writing."""
    start = perf_counter()
    work, original = work.resolve(strict=True), original.resolve(strict=True)
    report, root = work / "repair.json", work / "repair"
    if blender is None:
        saved = read(report)
        require(isinstance(saved, dict), "Invalid repair report")
    else:
        if report.exists() or report.is_symlink() or root.exists() or root.is_symlink():
            raise FileExistsError("Repair already exists. Omit BLENDER to verify it.")
        saved = None
    model = digest(work / "model.json")
    inputs = {name: _inputs(work, original, name, model) for name in NAMES}
    if blender is not None:
        root.mkdir(mode=0o700)
    runs = {}
    for name in NAMES:
        runs[name] = _subject(
            original,
            name,
            root / name,
            inputs[name],
            blender,
            None if saved is None else saved["runs"][name],
        )
    wall = perf_counter() - start if saved is None else saved["wall_s"]
    elapsed = [run["worker"]["wall_s"] for run in runs.values()]
    elapsed.extend(
        row[k] for run in runs.values() for row in run["rows"] for k in ("paste_s", "compare_s")
    )
    durations(elapsed, wall)
    result = {
        "model": model,
        "worker_sha256": digest(SCRIPT),
        "probes": prediction.PROBES,
        "size": list(prediction.SIZE),
        "halo": HALO,
        "floor": prediction.FLOOR,
        "cycles": CYCLES,
        "runs": runs,
        "wall_s": wall,
    }
    if saved is None:
        write(report, result)
    else:
        matches(saved, result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("blender", nargs="?", metavar="BLENDER")
    args = parser.parse_args()
    for subject, run in collect(args.work, args.original, args.blender)["runs"].items():
        print(subject, run["totals"], flush=True)
