"""Prism worker for the saved Interval stages. Uses the Window event protocol."""

import json
import os
import sys
from pathlib import Path
from time import perf_counter

if __package__:
    from . import alloy_cycles, interval_stage, prism_support, window_cycles, window_plan
    from .lathe_schema import require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_cycles
    import interval_stage
    import prism_support
    import window_cycles
    import window_plan
    from lathe_schema import require


def _expand(lo, hi, limit, allocated, grid, margin, target):
    """Largest symmetric bonus on one axis that still fits this allocation."""
    low, high = 0, target - margin
    while low < high:
        bonus = (low + high + 1) // 2
        total = margin + bonus
        before = max(0, lo - total) // grid * grid
        after = max(0, limit - hi - total) // grid * grid
        if limit - before - after <= allocated:
            low = bonus
        else:
            high = bonus - 1
    return max(0, lo - low), min(limit, hi + low)


def schedule(job, geometry):
    """Keep raw geometry as a witness. Window guards the larger context bounds."""
    require(
        job["mode"] == "interval"
        and type(job["context"]) is int
        and job["margin"] <= job["context"] <= job["size"][1],
        "Invalid Prism context",
    )
    base = window_plan.schedule(job, geometry)
    width, height = job["size"]
    bounds = []
    args = job["grid"], job["margin"], job["context"]
    for (x, y, r, b), rect in zip(geometry, base["rects"], strict=True):
        w, h = window_plan.dimensions(rect)
        x, r = _expand(x, r, width, w, *args)
        y, b = _expand(y, b, height, h, *args)
        bounds.append([x, y, r, b])
    plan = window_plan.schedule(job, bounds)
    require(
        base["fraction"] == plan["fraction"] and base["size_runs"] == plan["size_runs"],
        "Context affected allocation",
    )
    return plan


def render(bpy, request):
    job = dict(request)
    dest = Path(job.pop("dest"))
    scratch = Path(job.pop("scratch"))
    settings = window_cycles.configure(bpy, job)
    scene = bpy.context.scene
    start = perf_counter()
    cache = prism_support.MeshCache()
    geometry = []
    for frame in window_plan.FRAMES:
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        geometry.append(list(prism_support.support(scene, graph, job["size"], cache)))
    plan = schedule(job, geometry)
    plan_path = dest / "plan.json"
    alloy_cycles.write(plan_path, plan)
    plan_hash = alloy_cycles.digest(plan_path)
    plan_s = perf_counter() - start
    writes = []
    last = None
    for frame in job["frames"]:
        tick = perf_counter()
        scene.frame_set(frame)
        rect = plan["rects"][frame - 1]
        if rect != last:
            interval_stage.set_border(scene.render, rect, job["size"])
            last = rect
        path = scratch / f"frame_{frame:04d}.{job['transport']}"
        if os.path.lexists(path):
            raise FileExistsError(path)
        scene.render.filepath = str(path)
        require("FINISHED" in bpy.ops.render.render(write_still=True), f"Render failed at {frame}")
        writes.append(
            {
                "frame": frame,
                "rect": rect,
                "pose": interval_stage.state(scene),
                "seconds": perf_counter() - tick,
            }
        )
        print("\n" + window_cycles.READY.decode("ascii") + str(frame), flush=True)
    alloy_cycles.write(
        dest / "worker.json",
        {
            "job": job,
            "settings": settings,
            "plan_s": plan_s,
            "plan_sha256": plan_hash,
            "geometry": geometry,
            "writes": writes,
        },
    )


if __name__ == "__main__":
    import bpy

    (job_file,) = sys.argv[sys.argv.index("--") + 1 :]
    render(bpy, json.loads(Path(job_file).read_bytes()))
