"""Single-shot Blender worker. The host requests borders and any live retries."""

import json
import sys
from pathlib import Path
from time import perf_counter, sleep

if __package__:
    from . import alloy_cycles, direct3_cycles, interval_stage
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_cycles
    import direct3_cycles
    import interval_stage


def publish(path, data):
    temp = path.with_suffix(".tmp")
    alloy_cycles.write(temp, data)
    temp.rename(path)


def wait_for(path, child=None):
    start = perf_counter()
    while not path.exists():
        if child is not None and child.poll() is not None:
            raise RuntimeError("Blender exited early, see shot log")
        if perf_counter() - start > 90:
            raise TimeoutError(path.name)
        sleep(0.01)
    return json.loads(path.read_bytes())


def worker(bpy, folder):
    job = json.loads((folder / "job.json").read_bytes())
    settings = direct3_cycles.configure(bpy, job)
    publish(folder / "settings.json", settings)
    scene = bpy.context.scene
    for index in range(7):
        request = wait_for(folder / f"request-{index}.json")
        if request is None:
            return
        frame, kind, rect = request
        start = perf_counter()
        scene.frame_set(frame)
        r = scene.render
        interval_stage.set_border(r, rect, job["size"])
        path = folder / f"{kind}-{frame}.tga"
        if (
            path.exists()
            or frame != scene.frame_current
            or not (r.use_border == r.use_crop_to_border == (kind == "crop"))
        ):
            raise ValueError("Invalid render request")
        r.filepath = str(path)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Cycles render failed")
        elapsed = perf_counter() - start
        publish(
            folder / f"result-{index}.json",
            {
                "frame": scene.frame_current,
                "kind": kind,
                "rect": rect,
                "border_enabled": r.use_border,
                "pose": interval_stage.state(scene),
                "render_s": elapsed,
            },
        )
    raise RuntimeError("Too many attempts")


if __name__ == "__main__":
    import bpy

    worker(bpy, Path(sys.argv[sys.argv.index("--") + 1]))
