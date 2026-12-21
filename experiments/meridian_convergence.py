"""Probe independent seed agreement on three sparse frames of the saved Meridian dolly.

Run from the checkout with the original dolly/shot.blend and a new output directory.
Each sample count gets two Blender processes. The worst frame is ranked by local
SSIM. Changes in seed agreement do not establish accuracy against ground truth.
"""

import argparse
import json
import math
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from statistics import fmean
from time import perf_counter

FRAMES = (37, 62, 80)
SEEDS = (37, 193)
SIZE = (640, 360)
SCRIPT = Path(__file__).resolve()
PILOT = SCRIPT.parents[1] / "evidence/25-meridian/report.json"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    encoded = json.dumps(data, indent=2, allow_nan=False)
    with path.open("x") as stream:
        stream.write(encoded + "\n")
    return encoded


def frame_name(frame):
    return f"frame_{frame:04d}.png"


def worker(dest, samples, seed):
    """Blender entry point. Keep Pillow and the repository off Blender's import path."""
    import bpy

    start = perf_counter()
    scene = bpy.context.scene
    r, cycles = scene.render, scene.cycles
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == "METAL"
    names = [d.name for d in prefs.devices if d.use]
    if not names:
        raise RuntimeError("No Metal device")
    cycles.device = "GPU"
    cycles.samples, cycles.seed = samples, seed
    cycles.denoising_use_gpu = True
    r.use_persistent_data = True
    r.resolution_x, r.resolution_y = SIZE
    times = []

    def written(scene, *_):
        times.append([scene.frame_current, perf_counter() - start])

    bpy.app.handlers.render_write.append(written)
    try:
        for frame in FRAMES:
            scene.frame_set(frame)
            r.filepath = str(dest / frame_name(frame))
            if "FINISHED" not in bpy.ops.render.render(write_still=True):
                raise RuntimeError(f"Render cancelled at frame {frame}")
    finally:
        bpy.app.handlers.render_write.remove(written)

    write_json(
        dest / "render.json",
        {
            "times": times,
            "project_sha256": digest(Path(bpy.data.filepath)),
            "blender": bpy.app.version_string,
            "device": names,
            "backend": prefs.compute_device_type,
            "engine": r.engine,
            "compute": cycles.device,
            "samples": cycles.samples,
            "seed": cycles.seed,
            "animated_seed": cycles.use_animated_seed,
            "adaptive": cycles.use_adaptive_sampling,
            "denoiser": cycles.denoiser if cycles.use_denoising else None,
            "gpu_denoise_requested": cycles.denoising_use_gpu,
            "moving": bool(scene.camera.animation_data),
            "size": [r.resolution_x, r.resolution_y],
            "percentage": r.resolution_percentage,
            "view_transform": scene.view_settings.view_transform,
            "look": scene.view_settings.look,
        },
    )


def validate(meta, samples, seed, project_hash, wall, previous=None):
    expected = {
        "project_sha256": project_hash,
        "samples": samples,
        "seed": seed,
        "animated_seed": False,
        "adaptive": False,
        "backend": "METAL",
        "engine": "CYCLES",
        "compute": "GPU",
        "denoiser": "OPENIMAGEDENOISE",
        "gpu_denoise_requested": True,
        "moving": True,
        "size": list(SIZE),
        "percentage": 100,
        "view_transform": "AgX",
        "look": "AgX - Medium High Contrast",
    }
    for key, value in expected.items():
        if meta.get(key) != value:
            raise ValueError(f"Unexpected {key} in render receipt")
    if not meta.get("blender") or not meta.get("device"):
        raise ValueError("Missing Blender or device provenance")
    if previous and any(meta[k] != previous[k] for k in ("blender", "device")):
        raise ValueError("Blender or device changed between runs")
    times = meta["times"]
    if [frame for frame, _ in times] != list(FRAMES):
        raise ValueError("Missing, extra or out-of-order frame writes")
    stamps = [stamp for _, stamp in times]
    if not all(type(t) in (int, float) and math.isfinite(t) for t in [*stamps, wall]):
        raise ValueError("Expected finite numeric write times")
    if not 0 < stamps[0] < stamps[1] < stamps[2] <= wall:
        raise ValueError("Invalid write times")


def render(args, dest, samples, seed, project_hash, previous):
    dest.mkdir()
    cmd = [
        args.blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        str(args.project),
        "--python-exit-code",
        "1",
        "--python",
        str(SCRIPT),
        "--",
        str(dest),
        str(samples),
        str(seed),
    ]
    with (dest / "blender.log").open("x") as log:
        start = perf_counter()
        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)
        wall = perf_counter() - start
    meta = json.loads((dest / "render.json").read_text())
    validate(meta, samples, seed, project_hash, wall, previous)
    if {p.name for p in dest.iterdir() if p.suffix.lower() == ".png"} != {
        frame_name(f) for f in FRAMES
    }:
        raise ValueError("Unexpected PNG timeline")
    meta["process_wall_s"] = wall
    meta["frame_count"] = len(meta["times"])
    meta["frame_sha256"] = {frame_name(f): digest(dest / frame_name(f)) for f in FRAMES}
    write_json(dest / "receipt.json", meta)
    return meta


def summarize(rows, floor):
    if [r["frame"] for r in rows] != list(FRAMES) or any(
        r["temporal_mae"] is not None for r in rows
    ):
        raise ValueError("Expected independent spatial measurements in frame order")
    worst = min(rows, key=lambda r: r["min_block_ssim"])
    below = [r["frame"] for r in rows if r["min_block_ssim"] < floor]
    return {
        "worst_frame": worst["frame"],
        "min_block_ssim": worst["min_block_ssim"],
        "min_block_xyxy": worst["min_block_xyxy"],
        "block_floor": floor,
        "frames_below_block_floor": len(below),
        "below_floor_frames": below,
        "min_ssim": min(r["ssim"] for r in rows),
        "mean_ssim": fmean(r["ssim"] for r in rows),
        "max_luma_mae": max(r["luma_mae"] for r in rows),
        "max_rgb_mae": max(r["rgb_mae"] for r in rows),
        "max_tile_mae": max(r["max_tile_mae"] for r in rows),
        "max_temporal_mae": None,
        "frame_metrics": rows,
    }


def block_details(frame, a, b, box):
    """Describe brightness and texture at one fixed location in seed order."""
    from PIL import ImageStat

    from experiments import take_metrics

    crops = [image.crop(box) for image in (a, b)]
    local, _ = take_metrics._measure(frame, *crops, None)
    stats = [ImageStat.Stat(crop.convert("L")) for crop in crops]
    return {
        "xyxy": box,
        "ssim": local["min_block_ssim"],
        "luma_mae": local["luma_mae"],
        "luma_mean_8bit": [s.mean[0] for s in stats],
        "luma_stddev_8bit": [s.stddev[0] for s in stats],
    }


def compare(folders, boxes):
    from PIL import ImageFile

    from experiments import take_metrics

    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise ValueError("Disable truncated image loading")
    rows = []
    for frame in FRAMES:
        a, b = (take_metrics._read(folder / frame_name(frame), SIZE) for folder in folders)
        row, _ = take_metrics._measure(frame, a, b, None)
        row["worst_block"] = block_details(frame, a, b, row["min_block_xyxy"])
        # Follow the same pilot block even when the minimum moves elsewhere.
        if frame in boxes:
            box = boxes[frame]
            row["pilot_block"] = (
                row["worst_block"]
                if box == row["min_block_xyxy"]
                else block_details(frame, a, b, box)
            )
        rows.append(row)
    return summarize(rows, take_metrics._LIMITS["min_ssim"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--samples", type=int, nargs="+", default=[12, 48, 192])
    args = parser.parse_args(argv)
    args.project = args.project.resolve()
    if not args.project.is_file() or args.output.exists() or args.output.is_symlink():
        parser.error("Provide a saved project and a fresh output directory")
    if min(args.samples) < 1 or len(set(args.samples)) != len(args.samples):
        parser.error("Use distinct positive sample counts")
    pilot = json.loads(PILOT.read_text())
    boxes = {}
    for name in ("alt-12", "dolly-4"):
        result = pilot["comparisons"][name]
        boxes[result["min_block_frame"]] = result["min_block_xyxy"]
    project_hash = digest(args.project)
    root = args.output.resolve()
    root.mkdir()
    renders, comparisons = {}, {}
    previous = None
    for samples in args.samples:
        folders = []
        for seed in SEEDS:
            dest = root / f"samples-{samples}-seed-{seed}"
            previous = render(args, dest, samples, seed, project_hash, previous)
            renders[dest.name] = previous
            folders.append(dest)
        comparisons[str(samples)] = compare(folders, boxes)
    baseline = comparisons[str(min(args.samples))]
    for result in comparisons.values():
        result["min_block_ssim_change"] = result["min_block_ssim"] - baseline["min_block_ssim"]
    report = {
        "scope": "Sparse development diagnostic only. No full-take score.",
        "temporal_metric": "Not applicable to nonadjacent frames",
        "hard_frames": list(boxes),
        "control_frame": 80,
        "seed_order": list(SEEDS),
        "baseline_samples": min(args.samples),
        "matches_pilot_project": project_hash == pilot["renders"]["dolly-12"]["project_sha256"],
        "renders": renders,
        "comparisons": comparisons,
        "total_process_wall_s": sum(r["process_wall_s"] for r in renders.values()),
    }
    print(write_json(root / "report.json", report))


if __name__ == "__main__":
    if "--" in sys.argv and "--python" in sys.argv:
        folder, samples, seed = sys.argv[sys.argv.index("--") + 1 :]
        worker(Path(folder), int(samples), int(seed))
    else:
        main()
