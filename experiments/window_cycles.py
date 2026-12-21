"""Blender 4.5 entry point for Interval projects. Only the film border moves."""

import json
import os
import sys
from pathlib import Path
from time import perf_counter

if __package__:
    from . import alloy_cycles, interval_stage, window_plan
    from .dispatch_cycles import READY
    from .lathe_schema import require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_cycles
    import interval_stage
    import window_plan
    from dispatch_cycles import READY
    from lathe_schema import require


def configure(bpy, job):
    scene = bpy.context.scene
    require(
        bpy.app.version[:2] == (4, 5)
        and scene.name == interval_stage.STAGE
        and scene.get("interval_source") == job["parent"]
        and scene.render.fps == 24
        and scene.render.fps_base == 1
        and tuple(scene.world.color) == interval_stage.SKY
        and not scene.world.use_nodes,
        "Expected the saved Interval studio",
    )
    settings = alloy_cycles.configure(bpy, job)
    r, c = scene.render, scene.cycles
    require([r.resolution_x, r.resolution_y] == job["size"], "Blender clamped film dimensions")
    image = r.image_settings
    image.file_format = {"png": "PNG", "tga": "TARGA_RAW"}[job["transport"]]
    image.color_mode, image.color_depth = "RGB", "8"
    image.compression = 0
    settings.update(
        threshold=c.adaptive_threshold if c.use_adaptive_sampling else 0,
        sampling_pattern=c.sampling_pattern,
        prefilter=c.denoising_prefilter,
        quality=c.denoising_quality,
        guides=c.denoising_input_passes,
        layer_denoise=bpy.context.view_layer.cycles.use_denoising,
        format=image.file_format,
        meshes=sum(obj.type == "MESH" for obj in scene.objects),
    )
    return settings


def render(bpy, request):
    job = dict(request)
    dest = Path(job.pop("dest"))
    scratch = Path(job.pop("scratch"))
    settings = configure(bpy, job)
    scene = bpy.context.scene
    start = perf_counter()
    bounds = None
    if job["mode"] != "native":
        bounds = []
        for frame in window_plan.FRAMES:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            bounds.append(list(interval_stage.support(scene, graph, job["size"])))
    schedule = window_plan.schedule(job, bounds)
    # Complete and close the schedule before announcing even the first crop.
    plan_path = dest / "plan.json"
    alloy_cycles.write(plan_path, schedule)
    plan_hash = alloy_cycles.digest(plan_path)
    plan_s = perf_counter() - start
    writes = []
    last = None
    for frame in job["frames"]:
        tick = perf_counter()
        scene.frame_set(frame)
        rect = schedule["rects"][frame - 1]
        if rect != last:
            interval_stage.set_border(scene.render, rect, job["size"])
            last = rect
        path = scratch / f"frame_{frame:04d}.{job['transport']}"
        if os.path.lexists(path):
            raise FileExistsError(path)
        scene.render.filepath = str(path)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError(f"Render failed at frame {frame}")
        writes.append(
            {
                "frame": frame,
                "rect": rect,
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
    render(bpy, json.loads(Path(job_file).read_bytes()))
