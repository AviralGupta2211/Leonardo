"""Recheck the Window pilot and all full movies against native Cycles."""

import argparse
import hashlib
from pathlib import Path

from PIL import Image, ImageChops

from . import alloy_control, interval_run, stream_record, take_metrics, window_plan, window_run
from .alloy_record import positive
from .halo_run import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require
from .stream_relay import SIZE


def rgb_frames(folder, data):
    if data["job"]["movie"]:
        movie = folder / "movie.mp4"
        yield from stream_record.decode(movie, data["sink"])
        require(digest(movie) == data["sink"]["movie_sha256"], "Changed movie")
    else:
        for i in window_plan.PILOT:
            yield take_metrics._read(folder / f"frame_{i:04d}.png", SIZE).tobytes()


def verified(folder, data):
    for row, rgb in zip(data["writes"], rgb_frames(folder, data), strict=True):
        require(hashlib.sha256(rgb).hexdigest() == row["rgb_sha256"], "Changed decoded image")
        yield row, Image.frombytes("RGB", SIZE, rgb)


def costs(data):
    worker = data["worker"]["wall_s"]
    positive(data["prep_s"], data["driver_cpu_s"], data["children_cpu_s"], worker)
    for row in data["writes"]:
        durations([row["read_s"], row["finish_s"]], data["wall_s"])
    if data["job"]["movie"]:
        sink = data["sink"]
        positive(sink["encode_s"], sink["verify_s"])
        durations([worker], sink["encode_s"])
        durations([sink["encode_s"], sink["verify_s"]], sink["wall_s"])
        durations([data["prep_s"], sink["wall_s"]], data["wall_s"])
    else:
        durations([data["prep_s"], worker], data["wall_s"])


def compare(native, candidate, movie):
    previous, metrics, peak, identical, changes = None, [], 0, [], []
    prior_rect = None
    for (a, ref), (b, image) in zip(native, candidate, strict=True):
        frame = a["frame"]
        require((frame, a["pose"]) == (b["frame"], b["pose"]), "Changed pose")
        if prior_rect is not None and prior_rect != b["rect"]:
            changes.append(frame)
        prior_rect = b["rect"]
        if a["rgb_sha256"] == b["rgb_sha256"]:
            identical.append(frame)
        row, residual = take_metrics._measure(frame, ref, image, previous)
        previous = residual if movie else None
        metrics.append(row)
        peak = max(peak, *(hi for lo, hi in ImageChops.difference(ref, image).getextrema()))
    expected = window_plan.FRAMES if movie else window_plan.PILOT
    require(tuple(r["frame"] for r in metrics) == expected, "Invalid frame sequence")
    evidence = {"pixel_identical_frames": identical, "max_rgb_code_error": peak}
    if not movie:
        return {**evidence, "probes": metrics}
    summary = take_metrics._summary(metrics, SIZE)
    summary.pop("frame_metrics")
    return {
        **evidence,
        "quality": summary,
        "border_changes": changes,
        "max_temporal_at_change": max(
            (metrics[i - 1]["temporal_mae"] for i in changes), default=None
        ),
    }


def audit(stage, folder, name, mode, movie):
    receipt = folder / "result.json"
    sha = digest(receipt)
    data = window_run.checked(stage, folder)
    args = window_run.parser().parse_args(
        [
            str(stage),
            str(folder),
            mode,
            "--transport",
            "tga",
            "--frames",
            "full" if movie else "pilot",
        ]
    )
    _, source = window_run.inputs(stage)
    require(source["shot"] == name, "Wrong shot")
    matches(data, {"job": window_run.make_job(source, args), "unique_rgb": 96 if movie else 3})
    costs(data)
    require(digest(receipt) == sha, "Changed receipt")
    witnesses = [v for r in data["writes"] for v in r["guard"].values()]
    row = {k: v for k, v in data.items() if k not in ("writes", "sink", "settings")}
    row.update(
        receipt_sha256=sha,
        guard_max={
            k: max((g[k] for g in witnesses), default=None) for k in ("max", "edge", "retained")
        },
        render_write_s=sum(r["seconds"] for r in data["writes"]),
        rects=[r["rect"] for r in data["writes"]],
        rgb_sha256=[r["rgb_sha256"] for r in data["writes"]],
    )
    if movie:
        row["archive"] = {k: v for k, v in data["sink"].items() if not k.endswith("rgb_sha256")}
    return data, row


def shot(design, stage, root, name, movie):
    _, build = interval_run._read_worker(stage)
    matches(build["job"], {"mode": "build", **alloy_control.inputs(design, name)})
    native = root / f"{name}-native"
    control, native_row = audit(stage, native, name, "native", movie)
    rows = [native_row]
    bounds = None
    for mode in window_plan.MODES[1:]:
        dest = root / f"{name}-{mode}"
        data, row = audit(stage, dest, name, mode, movie)
        matches(data, {"settings": control["settings"]})
        plan = read(dest / "plan.json")
        if bounds is None:
            bounds = plan["bounds"]
        require(bounds == plan["bounds"], "Different projected support")
        result = compare(verified(native, control), verified(dest, data), movie)
        for folder, record in ((native, native_row), (dest, row)):
            require(record["receipt_sha256"] == digest(folder / "result.json"), "Changed receipt")
        row.update(result)
        rows.append(row)
        print(name, mode, row["wall_s"], row.get("quality", {}).get("defects"), flush=True)
    return {
        "settings": control["settings"],
        "poses": [r["pose"] for r in control["writes"]],
        "bounds": bounds,
        "arms": rows,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("design", "stages", "root", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--full", action="store_true")
    a = p.parse_args()
    scores = {
        name: shot(a.design, a.stages / name / "stage", a.root, name, a.full)
        for name in ("original", "edit")
    }
    write(a.output, scores)
