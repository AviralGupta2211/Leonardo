"""Run audited unmodified Lathe geometry through conventional Blender Cycles on Metal."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter, process_time

SCRIPT = Path(__file__).resolve()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    with path.open("x") as f:
        json.dump(data, f, allow_nan=False, indent=2)
        f.write("\n")


def worker(job):
    import bpy

    scene = bpy.context.scene
    c, r = scene.cycles, scene.render
    if (
        digest(Path(bpy.data.filepath)) != job["project"]
        or r.engine != "CYCLES"
        or scene.view_settings.view_transform != "AgX"
        or scene.view_settings.look != "AgX - Medium High Contrast"
        or c.pixel_filter_type != "BOX"
        or r.film_transparent
    ):
        raise ValueError("Unverified control")
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for dev in prefs.devices:
        dev.use = dev.type == "METAL"
    devices = [d.name for d in prefs.devices if d.use]
    if not devices:
        raise RuntimeError("Metal unavailable")
    c.device = "GPU"
    c.samples, c.seed = job["samples"], job["seed"]
    c.use_animated_seed = False
    c.use_adaptive_sampling = job["adaptive"] > 0
    if c.use_adaptive_sampling:
        c.adaptive_threshold = job["adaptive"]
    c.use_denoising = job["denoise"]
    if c.use_denoising:
        c.denoiser = "OPENIMAGEDENOISE"
        c.denoising_use_gpu = True
    r.use_persistent_data = True
    r.resolution_x, r.resolution_y = job["size"]
    r.image_settings.file_format = "PNG"
    r.image_settings.color_depth = "8"
    r.image_settings.color_mode = "RGB"
    r.image_settings.compression = 10
    r.dither_intensity = 0
    job["bounces"] = {
        k: getattr(c, k) for k in ("max_bounces", "diffuse_bounces", "glossy_bounces")
    }
    dest = Path(job["dest"])
    writes = []
    for frame in job["frames"]:
        start = perf_counter()
        scene.frame_set(frame)
        r.filepath = str(dest / f"frame_{frame:04d}.png")
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Failed render")
        writes.append({"frame": frame, "seconds": perf_counter() - start})
    del job["dest"]
    write(
        dest / "worker.json",
        {**job, "writes": writes, "devices": devices, "blender": bpy.app.version_string},
    )


def cycles(a, data):
    from .paper_series import _timed

    project = a.project.resolve(strict=True)
    audit = json.loads(a.audit.read_text())
    project_hash = digest(project)
    if (
        audit.get("passed") is not True
        or audit.get("frames_checked") != 96
        or audit.get("blend_sha256") != project_hash
        or audit.get("source_sha256") != data["scene_sha256"]
    ):
        raise ValueError("Audit does not match project or source")
    data.update(
        project=project_hash,
        audit_sha256=digest(a.audit),
        samples=a.samples,
        seed=a.seed,
        adaptive=a.adaptive,
        denoise=a.denoise,
    )
    dest = a.dest.resolve()
    write(dest / "job.json", {**data, "dest": str(dest)})
    command = [
        a.blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        str(project),
        "--python-exit-code",
        "1",
        "-P",
        str(SCRIPT),
        "--",
        str(dest / "job.json"),
    ]
    with (dest / "cycles.log").open("w+b") as stream:
        timing = _timed(command, subprocess.DEVNULL, stream, stream)
    result = json.loads((dest / "worker.json").read_text())
    if any(result[k] != v for k, v in data.items()) or digest(project) != project_hash:
        raise ValueError("Control changed")
    result["worker"] = timing
    return result


def run(a):
    from .lathe_schema import load
    from .lumen_run import frames

    start, cpu = perf_counter(), process_time()
    a.dest.mkdir(parents=True)
    key = digest(a.scene)
    load(a.scene)
    data = {
        "scene_sha256": key,
        "size": [a.height * 16 // 9, a.height],
        "frames": frames(a.frames),
        "backend": "cycles",
    }
    if not (0 < a.samples <= 65536 and 0 <= a.adaptive <= 1 and 0 <= a.seed <= 2147483647):
        raise ValueError("Invalid Cycles settings")
    result = cycles(a, data)
    if digest(a.scene) != key:
        raise ValueError("Scene changed")
    if [r["frame"] for r in result["writes"]] != data["frames"]:
        raise ValueError("Bad frame sequence")
    for record in result["writes"]:
        record["sha256"] = digest(a.dest / f"frame_{record['frame']:04d}.png")
    result.update(driver_cpu_s=process_time() - cpu, wall_s=perf_counter() - start)
    write(a.dest / "result.json", result)
    print(a.dest.name, round(result["wall_s"], 4), "seconds", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scene", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--frames", default="1,48,96")
    p.add_argument("--height", type=int, choices=[360, 720, 1080], default=360)
    p.add_argument("blender")
    p.add_argument("project", type=Path)
    p.add_argument("audit", type=Path)
    p.add_argument("--samples", type=int, default=128)
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--denoise", action="store_true")
    p.add_argument("--adaptive", type=float, default=0.0)
    run(p.parse_args())


if __name__ == "__main__":
    if "--" in sys.argv and "-P" in sys.argv:
        worker(json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text()))
    else:
        main()
