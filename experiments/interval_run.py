"""Build a derivative, run one arm, or check finished arms. See interval.md."""

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
from io import BytesIO
from itertools import pairwise
from pathlib import Path
from time import perf_counter, process_time

from PIL import Image

from . import alloy_control, interval_film, interval_plan, interval_stage, paper_series
from .alloy_cycles import BOUNCES, LOOK, digest, write
from .lathe_record import durations
from .lathe_schema import require, unique
from .lumen_run import frames


def _load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def _launch(blender, project, job, dest):
    dest.mkdir(parents=True)
    write(dest / "job.json", {**job, "dest": str(dest)})
    cmd = [
        blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        str(project),
        "--python-exit-code",
        "1",
        "-P",
        str(Path(interval_stage.__file__).resolve()),
        "--",
        str(dest / "job.json"),
    ]
    with (dest / "cycles.log").open("x+b") as log:
        timing = paper_series._timed(cmd, subprocess.DEVNULL, log, log)
    data = _load(dest / "worker.json")
    require(
        data["job"] == job and digest(project) == job["project"],
        "Project or worker job changed",
    )
    return {
        **data,
        "worker": timing,
        "worker_sha256": digest(dest / "worker.json"),
        "job_sha256": digest(dest / "job.json"),
    }


def _save(dest, result, start, cpu):
    result.update(driver_cpu_s=process_time() - cpu, wall_s=perf_counter() - start)
    write(dest / "result.json", result)
    return result


def build(a):
    start, cpu = perf_counter(), process_time()
    design, dest = a.design.resolve(strict=True), a.dest.absolute()
    source = alloy_control.inputs(design, a.shot)
    project = design / f"{a.shot}.blend"
    job = {**source, "mode": "build"}
    result = _launch(a.blender, project, job, dest)
    require(
        alloy_control.inputs(design, a.shot) == source
        and result["derived"] == digest(dest / "interval.blend"),
        "Changed project",
    )
    return _save(dest, result, start, cpu)


def _read_worker(root):
    result = _load(root / "result.json")
    require(
        digest(root / "worker.json") == result["worker_sha256"]
        and digest(root / "job.json") == result["job_sha256"],
        "Changed worker receipt",
    )
    job = _load(root / "job.json")
    job.pop("dest")
    worker = _load(root / "worker.json")
    require(
        result["job"] == job == worker["job"]
        and 0 < result["worker"]["wall_s"] <= result["wall_s"] < math.inf,
        "Inconsistent worker job or time",
    )
    return result, worker


def _build_job(a, root):
    build, source = _read_worker(root)
    require(
        source["job"]["mode"] == "build"
        and build["derived"] == source["derived"] == digest(root / "interval.blend"),
        "Expected an unchanged Interval project",
    )
    require(
        1 <= a.samples <= 65536 and 0 <= a.seed <= 2147483647 and 0 <= a.adaptive <= 1,
        "Invalid sampling settings",
    )
    size = [a.height * 16 // 9, a.height]
    penalty = size[0] * size[1] // 4 if a.penalty is None else a.penalty
    require(penalty >= 0, "Expected a nonnegative allocation penalty")
    job = {
        "shot": source["job"]["shot"],
        "parent": source["job"]["project"],
        "scene_sha256": source["job"]["scene_sha256"],
        "project": build["derived"],
        "build_sha256": digest(root / "result.json"),
        "mode": a.mode,
        "size": size,
        "frames": frames(a.frames),
        "seed": a.seed,
        "samples": a.samples,
        "adaptive": a.adaptive,
        "penalty": penalty,
    }
    if a.mode != "native":
        library = a.oidn
        if library is None:
            app = Path(shutil.which(a.blender) or a.blender).resolve(strict=True).parent.parent
            library = app / "Resources/lib/libOpenImageDenoise.dylib"
        library = Path(library).expanduser().resolve(strict=True)
        job.update(oidn=str(library), oidn_sha256=digest(library))
    return job


def _pixels(path, size):
    require(path.is_file() and not path.is_symlink(), "Missing or linked PNG")
    payload = path.read_bytes()
    with Image.open(BytesIO(payload), formats=["PNG"]) as im:
        require(
            im.size == tuple(size)
            and im.mode == "RGB"
            and payload[24:26] == b"\x08\x02"
            and not im.is_animated
            and "transparency" not in im.info,
            "Expected a full opaque RGB8 PNG",
        )
        pixels = im.tobytes()
    return {
        "sha256": hashlib.sha256(payload).hexdigest(),
        "rgb_sha256": hashlib.sha256(pixels).hexdigest(),
    }


def _sha(value):
    return isinstance(value, str) and len(value) == 64 and len(bytes.fromhex(value)) == 32


def verify(root, worker):
    """Replay window selection, settings, motion and output checks without Blender."""
    job, settings, rows = worker["job"], worker["settings"], worker["writes"]
    size, mode, ids = job["size"], job["mode"], job["frames"]
    native = mode == "native"
    require(
        ids
        and all(type(f) is int and 1 <= f <= 96 for f in ids)
        and sorted(set(ids)) == ids == [r["frame"] for r in rows],
        "Invalid timeline",
    )
    expected = {
        "device": "GPU",
        "compute_device_type": "METAL",
        "samples": job["samples"],
        "seed": job["seed"],
        "use_animated_seed": False,
        "use_adaptive_sampling": bool(job["adaptive"]),
        "denoise": native,
        "denoiser": "OPENIMAGEDENOISE",
        "denoising_use_gpu": True,
        "auxiliary": not native,
        "pixel_filter_type": "BOX",
        "dither_intensity": 0,
        "use_persistent_data": True,
        "bounces": BOUNCES,
        "view": "AgX",
        "look": LOOK,
        "camera": "Track",
    }
    require(
        all(settings[k] == v for k, v in expected.items())
        and settings["devices"]
        and settings["blender"]
        and settings["sampling_pattern"]
        and math.isclose(settings["threshold"], job["adaptive"], rel_tol=1e-6),
        "Unexpected Cycles settings",
    )
    if not native:
        require(
            worker["sky"].keys() == interval_film.PASSES.keys()
            and all(len(bytes.fromhex(v)) == 12 for v in worker["sky"].values()),
            "Missing sky witness",
        )
    bounds = [r["bound"] for r in rows]
    rects = interval_plan.plan(mode, size, bounds, job["penalty"])
    require(
        {p.name for p in root.glob("*.png")} == {f"frame_{f:04d}.png" for f in ids},
        "Unexpected PNG timeline",
    )
    writes, poses, seen = [], [], {}
    for row, rect in zip(rows, rects, strict=True):
        f = row["frame"]
        require(tuple(row["rect"]) == rect, "Window does not match plan")
        require(0 < row["render_write_s"] <= row["seconds"] < math.inf, "Invalid time")
        if not native:
            require(
                row["linear"].keys() == interval_film.PASSES.keys()
                and all(_sha(v) for v in row["linear"].values())
                and _sha(row["filtered"]),
                "Missing linear evidence",
            )
        pose = row["pose"]
        require(
            len(pose["eye"]) == 3
            and len(pose["key"]) == 4
            and pose["key"][3] > 0
            and all(math.isfinite(v) for v in (*pose["eye"], *pose["key"], pose["angle"])),
            "Bad motion witness",
        )
        poses.append(pose)
        hashes = _pixels(root / f"frame_{f:04d}.png", size)
        prior = seen.setdefault(hashes["rgb_sha256"], f)
        writes.append({**row, **hashes, "duplicate_of": prior if prior != f else None})
    if len(poses) > 1:
        for key in ("eye", "key", "angle"):
            require(all(a[key] != b[key] for a, b in pairwise(poses)), f"Static {key}")
        require(len({p["key"][3] for p in poses}) > 1, "Unchanged lamp energy")
    dims = [interval_plan.dimensions(r) for r in rects]
    return {
        **worker,
        "writes": writes,
        "unique_rgb": len(seen),
        "fraction": sum(map(interval_plan.area, rects)) / (len(rows) * size[0] * size[1]),
        "size_runs": 1 + sum(a != b for a, b in pairwise(dims)),
        "uncropped": [f for f, r in zip(ids, rects, strict=True) if r == (0, 0, *size)],
    }


def render(a):
    start, cpu = perf_counter(), process_time()
    root, dest = a.build.resolve(strict=True), a.dest.absolute()
    job = _build_job(a, root)
    data = _launch(a.blender, root / "interval.blend", job, dest)
    require(_build_job(a, root) == job, "Changed input")
    result = verify(dest, data)
    check_timing(result)
    return _save(dest, result, start, cpu)


def check_timing(result):
    durations(
        [result["plan_s"], *(r["seconds"] for r in result["writes"])],
        result["worker"]["wall_s"],
    )


def checked(root):
    saved, worker = _read_worker(root)
    replay = verify(root, worker)
    require(all(saved[k] == v for k, v in replay.items()), "Changed pixels or receipt")
    check_timing(saved)
    return saved


def compare(reference, arm):
    """No speed claims. Repeat qualification needs all poses and independent review."""
    control, test = reference["job"], arm["job"]
    require(control["mode"] == "full", "First arm must be the full linear control")
    native = test["mode"] == "native"
    ignore = {"mode", "penalty", "oidn"}
    if native:
        ignore.add("oidn_sha256")
    require(
        {k: v for k, v in control.items() if k not in ignore}
        == {k: v for k, v in test.items() if k not in ignore},
        "Unmatched jobs",
    )
    for prop in ("blender", "devices", "sampling_pattern"):
        require(reference["settings"][prop] == arm["settings"][prop], f"Unmatched {prop}")
    different = {"rgb": []}
    if not native:
        different.update({k: [] for k in (*interval_film.PASSES, "filtered")})
    for a, b in zip(reference["writes"], arm["writes"], strict=True):
        require(a["frame"] == b["frame"] and a["pose"] == b["pose"], "Different poses")
        if a["rgb_sha256"] != b["rgb_sha256"]:
            different["rgb"].append(a["frame"])
        if not native:
            for label in interval_film.PASSES:
                if a["linear"][label] != b["linear"][label]:
                    different[label].append(a["frame"])
            if a["filtered"] != b["filtered"]:
                different["filtered"].append(a["frame"])
    return {
        "mode": test["mode"],
        "frames": len(test["frames"]),
        "different": different,
        "matched_linear_and_rgb": None if native else not any(different.values()),
        "distinct_96": arm["unique_rgb"] == reference["unique_rgb"] == 96,
        "fraction": arm["fraction"],
        "size_runs": arm["size_runs"],
        "wall_s": arm["wall_s"],
        "full_wall_s": reference["wall_s"],
    }


def compare_set(reference, others):
    """Check stock RGB separately. A matching external post stack cannot stand in for it."""
    reports = [compare(reference, arm) for arm in others]
    natives = [arm for arm in others if arm["job"]["mode"] == "native"]
    for arm, report in zip(others, reports, strict=True):
        if arm["job"]["mode"] == "native" or not natives:
            report["native_rgb_match"] = None
            continue
        # If there are native repeats, every repeat must match.
        failed = [
            row["frame"]
            for i, row in enumerate(arm["writes"])
            if any(row["rgb_sha256"] != n["writes"][i]["rgb_sha256"] for n in natives)
        ]
        report["native_rgb_match"] = not failed
        report["native_rgb_different"] = failed
    return reports


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    make = sub.add_parser("build")
    make.add_argument("design", type=Path)
    make.add_argument("shot", choices=("original", "edit"))
    make.add_argument("dest", type=Path)
    run = sub.add_parser("render")
    run.add_argument("build", type=Path)
    run.add_argument("dest", type=Path)
    run.add_argument("mode", choices=interval_plan.MODES)
    for command in (make, run):
        command.add_argument("--blender", default=os.getenv("BLENDER", "blender"))
    run.add_argument("--oidn", type=Path, default=os.getenv("OIDN"))
    run.add_argument("--height", type=int, choices=(360, 720, 1080), default=360)
    run.add_argument("--frames", default="1,48,96")
    run.add_argument("--samples", type=int, default=64)
    run.add_argument("--adaptive", type=float, default=0.02)
    run.add_argument("--seed", type=int, default=37)
    run.add_argument(
        "--penalty", type=int, help="Pixels per buffer resize, default one quarter film"
    )
    check = sub.add_parser("compare")
    check.add_argument("full", type=Path)
    check.add_argument("others", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if args.action == "compare":
        reference = checked(args.full)
        output = compare_set(reference, [checked(arm) for arm in args.others])
    else:
        data = build(args) if args.action == "build" else render(args)
        output = {
            k: data[k] for k in ("wall_s", "fraction", "size_runs", "unique_rgb") if k in data
        }
    print(json.dumps(output, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
