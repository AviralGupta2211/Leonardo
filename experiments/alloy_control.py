"""Time an independent Blender Cycles render of an audited Nocturne shot."""

import argparse
import hashlib
import json
import math
import subprocess
from io import BytesIO
from pathlib import Path
from time import perf_counter, process_time

from PIL import Image

from . import alloy_cycles, paper_series
from .alloy_cycles import BOUNCES, LOOK, digest, write
from .lathe_schema import unique
from .lumen_run import frames

SHOTS = ("original", "fault", "repair", "edit", "variation")


def inputs(design, shot):
    report = design / f"{shot}-report.json"
    payload = report.read_bytes()
    audit = json.loads(payload, object_pairs_hook=unique)
    project = digest(design / f"{shot}.blend")
    plan = digest(design / f"{shot}.json")
    measured = digest(report.with_suffix(".measured.json"))
    if (
        audit.get("passed") is not True
        or audit.get("frames_checked") != 96
        or audit.get("blend_sha256") != project
        or audit.get("plan_sha256") != plan
        or audit.get("measured_sha256") != measured
    ):
        raise ValueError("Nocturne audit does not match shot")
    return {
        "shot": shot,
        "project": project,
        "scene_sha256": plan,
        "audit_sha256": hashlib.sha256(payload).hexdigest(),
        "measured_sha256": measured,
    }


def frame_hash(path, size):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular frame file")
    data = path.read_bytes()
    with Image.open(BytesIO(data), formats=["PNG"]) as image:
        # Pillow presents 16-bit RGB as RGB too. Check the original IHDR.
        if (
            image.size != tuple(size)
            or data[24:26] != b"\x08\x02"
            or image.is_animated
            or "transparency" in image.info
        ):
            raise ValueError("Expected opaque RGB8 PNG at requested size")
        image.verify()
    return hashlib.sha256(data).hexdigest()


def verify(dest, job, timing):
    result = json.loads((dest / "worker.json").read_bytes(), object_pairs_hook=unique)
    expected = {
        **job,
        "device": "GPU",
        "compute_device_type": "METAL",
        "use_animated_seed": False,
        "use_adaptive_sampling": job["adaptive"] > 0,
        "denoiser": "OPENIMAGEDENOISE",
        "denoising_use_gpu": True,
        "pixel_filter_type": "BOX",
        "dither_intensity": 0,
        "use_persistent_data": True,
        "bounces": BOUNCES,
        "view": "AgX",
        "look": LOOK,
        "camera": "Track",
    }
    if any(result.get(k) != v for k, v in expected.items()):
        raise ValueError("Unexpected Cycles settings or inputs")
    if not result["blender"] or not result["devices"] or not all(result["devices"]):
        raise ValueError("Missing Blender or Metal device")
    writes = result["writes"]
    if [row["frame"] for row in writes] != job["frames"]:
        raise ValueError("Bad frame sequence")
    seconds = [row["seconds"] for row in writes]
    if (
        any(type(s) not in (int, float) or not math.isfinite(s) or s < 0 for s in seconds)
        or not 0 < timing["wall_s"] < math.inf
        or sum(seconds) > timing["wall_s"]
    ):
        raise ValueError("Invalid Cycles timing")
    paths = [dest / f"frame_{frame:04d}.png" for frame in job["frames"]]
    if set(dest.glob("*.png")) != set(paths):
        raise ValueError("Unexpected PNG timeline")
    for row, path in zip(writes, paths, strict=True):
        row["sha256"] = frame_hash(path, job["size"])
    return {**result, "worker": timing}


def run(a):
    start, cpu = perf_counter(), process_time()
    if not (0 < a.samples <= 65536 and 0 <= a.seed <= 2147483647 and 0 <= a.adaptive <= 1):
        raise ValueError("Invalid Cycles settings")
    selected = frames(a.frames)
    design = a.design.resolve(strict=True)
    source = inputs(design, a.shot)
    job = {
        **source,
        "backend": "cycles",
        "size": [a.height * 16 // 9, a.height],
        "frames": selected,
        "samples": a.samples,
        "seed": a.seed,
        "adaptive": a.adaptive,
        "denoise": True,
    }
    a.dest.mkdir(parents=True)
    dest = a.dest.resolve()
    write(dest / "job.json", {**job, "dest": str(dest)})
    command = [
        a.blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        str(design / f"{a.shot}.blend"),
        "--python-exit-code",
        "1",
        "-P",
        str(Path(alloy_cycles.__file__).resolve()),
        "--",
        str(dest / "job.json"),
    ]
    with (dest / "cycles.log").open("x+b") as log:
        timing = paper_series._timed(command, subprocess.DEVNULL, log, log)
    if inputs(design, a.shot) != source:
        raise ValueError("Nocturne inputs changed")
    result = verify(dest, job, timing)
    result.update(driver_cpu_s=process_time() - cpu, wall_s=perf_counter() - start)
    write(dest / "result.json", result)
    print(dest.name, round(result["wall_s"], 4), "seconds", flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("design", type=Path)
    p.add_argument("shot", choices=SHOTS)
    p.add_argument("dest", type=Path)
    p.add_argument("blender")
    p.add_argument("--height", type=int, choices=(360, 1080), default=360)
    p.add_argument("--frames", default="1,48,96")
    p.add_argument("--samples", type=int, default=32)
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--adaptive", type=float, default=0.0)
    run(p.parse_args(argv))


if __name__ == "__main__":
    main()
