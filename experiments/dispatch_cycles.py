"""Blender worker. Announce each finished PNG only after the render returns."""

import json
import os
import sys
from pathlib import Path
from time import perf_counter

READY = b"LEONARDO-FRAME "


def render(bpy, job):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_cycles

    dest = Path(job["dest"])
    settings = alloy_cycles.configure(bpy, job)
    scene = bpy.context.scene
    writes = []
    for frame in job["frames"]:
        start = perf_counter()
        scene.frame_set(frame)
        path = dest / f"frame_{frame:04d}.png"
        if os.path.lexists(path):
            raise FileExistsError(path)
        scene.render.filepath = str(path)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError(f"Render failed at frame {frame}")
        writes.append({"frame": frame, "seconds": perf_counter() - start})
        # Leading newline separates an announcement from Blender progress text.
        print("\n" + READY.decode("ascii") + str(frame), flush=True)
    result = {**job, **settings, "writes": writes}
    del result["dest"]
    alloy_cycles.write(dest / "worker.json", result)


if __name__ == "__main__":
    import bpy

    render(bpy, json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_bytes()))
