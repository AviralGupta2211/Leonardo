"""Render chosen frames of a saved project without changing it."""

import json
import sys
import time
from pathlib import Path

import bpy


def main():
    job = json.loads(Path(sys.argv[-1]).read_text())
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    bpy.ops.wm.open_mainfile(filepath=job["project"], load_ui=False)
    scene = bpy.context.scene
    render = scene.render
    render.resolution_x, render.resolution_y = job["width"], job["height"]
    scene.cycles.samples = job["samples"]
    scene.cycles.device = "CPU"
    if job["device"] != "CPU":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = job["device"]
        prefs.get_devices()
        for device in prefs.devices:
            device.use = device.type == job["device"]
        if not any(d.use for d in prefs.devices):
            raise RuntimeError(f"No {job['device']} device is available")
        scene.cycles.device = "GPU"
    out, times = Path(job["out"]), {}
    for frame in job["frames"]:
        start = time.perf_counter()
        scene.frame_set(frame)
        render.filepath = str(out / f"{frame:04d}.png")
        bpy.ops.render.render(write_still=True)
        times[frame] = round(time.perf_counter() - start, 3)
    (out / "times.json").write_text(json.dumps(times))


if __name__ == "__main__":
    main()
