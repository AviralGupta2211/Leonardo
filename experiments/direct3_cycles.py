"""Render the audited Forge hero directly with Dispatch's Cycles8 configuration."""

import json
import os
import sys
from pathlib import Path
from time import perf_counter

if __package__:
    from . import alloy_cycles, interval_stage, window_plan
    from .dispatch_cycles import READY
    from .lathe_schema import require, unique
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_cycles
    import interval_stage
    import window_plan
    from dispatch_cycles import READY
    from lathe_schema import require, unique


def native_job(source):
    """The native schedule is a full-film witness only. No borders are set.

    >>> for shot in ("original", "edit"):
    ...     job = native_job({"shot": shot, "project": "hero-blend"})
    ...     assert job["parent"] == job["project"] == "hero-blend"
    ...     assert job["frames"] == list(range(1, 97))
    ...     assert (job["samples"], job["seed"], job["adaptive"]) == (8, 37, 0.05)
    ...     assert job["denoise"] and job["transport"] == "tga"
    ...     plan = window_plan.schedule(job, None)
    ...     assert plan["rects"] == [[0, 0, 1920, 1080]] * 96
    ...     assert plan["fraction"] == 1 and plan["bounds"] is None
    """
    require(source["shot"] in ("original", "edit"), "Unexpected hero shot")
    return {
        **source,
        "parent": source["project"],
        "preset": "hero",
        "backend": "cycles",
        "size": [1920, 1080],
        "frames": list(window_plan.FRAMES),
        "samples": 8,
        "seed": 37,
        "adaptive": 0.05,
        "denoise": True,
        "mode": "native",
        "transport": "tga",
        "movie": True,
        "save_png": False,
        # Required by window_plan.schedule even for its native no-crop branch.
        "grid": 32,
        "margin": 32,
        "runs": 4,
    }


def configure(bpy, job):
    scene = bpy.context.scene
    r, c = scene.render, scene.cycles
    require(
        job == native_job(job)
        and bpy.app.version[:2] == (4, 5)
        and scene.get("forge_preset") == "hero"
        and r.fps == 24
        and r.fps_base == 1
        and [r.resolution_x, r.resolution_y] == job["size"],
        "Expected the full Forge hero",
    )
    settings = alloy_cycles.configure(bpy, job)
    image = r.image_settings
    image.file_format, image.color_mode, image.color_depth = "TARGA_RAW", "RGB", "8"
    settings.update(
        preset=scene["forge_preset"],
        threshold=c.adaptive_threshold,
        sampling_pattern=c.sampling_pattern,
        prefilter=c.denoising_prefilter,
        quality=c.denoising_quality,
        guides=c.denoising_input_passes,
        layer_denoise=bpy.context.view_layer.cycles.use_denoising,
        format=image.file_format,
        color_mode=image.color_mode,
        color_depth=image.color_depth,
        use_border=r.use_border,
        size=[r.resolution_x, r.resolution_y],
        resolution_percentage=r.resolution_percentage,
        fps=r.fps,
        fps_base=r.fps_base,
        meshes=sum(obj.type == "MESH" for obj in scene.objects),
    )
    return settings


def render(bpy, request):
    job = dict(request)
    dest, scratch = Path(job.pop("dest")), Path(job.pop("scratch"))
    settings = configure(bpy, job)
    scene = bpy.context.scene
    start = perf_counter()
    plan = window_plan.schedule(job, None)
    path = dest / "plan.json"
    alloy_cycles.write(path, plan)
    plan_hash = alloy_cycles.digest(path)
    plan_s = perf_counter() - start
    writes = []
    for frame in job["frames"]:
        tick = perf_counter()
        scene.frame_set(frame)
        path = scratch / f"frame_{frame:04d}.tga"
        if os.path.lexists(path):
            raise FileExistsError(path)
        scene.render.filepath = str(path)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError(f"Render failed at frame {frame}")
        writes.append(
            {
                "frame": frame,
                "rect": plan["rects"][frame - 1],
                "pose": interval_stage.state(scene),
                "seconds": perf_counter() - tick,
            }
        )
        print("\n" + READY.decode("ascii") + str(frame), flush=True)
    alloy_cycles.write(
        dest / "worker.json",
        {
            "job": job,
            "settings": settings,
            "plan_s": plan_s,
            "plan_sha256": plan_hash,
            "writes": writes,
        },
    )


if __name__ == "__main__":
    import bpy

    (job_file,) = sys.argv[sys.argv.index("--") + 1 :]
    render(bpy, json.loads(Path(job_file).read_bytes(), object_pairs_hook=unique))
