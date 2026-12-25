"""Blender-side builder. Runs one guarded scene program and saves the project."""

import json
import math
import sys
import time
import traceback
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent


def build(folder, spec):
    sys.path.insert(0, str(HERE))
    from kit import Kit

    start = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    kit = Kit(spec["seconds"], spec["fps"], spec["seed"], spec["palette"])
    source = (folder / "program.py").read_text(encoding="utf-8")
    scope = {"__name__": "scene_program"}
    exec(compile(source, "program.py", "exec"), scope)  # noqa: S102 - guarded source
    scope["build"](kit)
    kit.finish()
    scene = bpy.context.scene
    if not scene.camera:
        raise ValueError("The program made no camera")
    if not any(o.type in {"MESH", "CURVE", "FONT"} for o in scene.objects):
        raise ValueError("The program made no geometry")
    # The engine owns the timeline and output, so a program cannot change them.
    scene.frame_start, scene.frame_end = 1, kit.frames
    render = scene.render
    render.fps, render.fps_base = spec["fps"], 1
    render.engine = "CYCLES"
    render.resolution_percentage = 100
    render.use_persistent_data = True
    render.use_motion_blur, render.motion_blur_shutter = True, 0.5
    render.use_border = render.use_compositing = render.use_sequencer = False
    render.film_transparent = False
    render.image_settings.file_format = "PNG"
    scene.cycles.seed = spec["seed"]
    scene.cycles.max_bounces = 8
    scene.cycles.use_adaptive_sampling, scene.cycles.adaptive_threshold = True, 0.05
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = "AgX"
    if not math.isfinite(scene.view_settings.exposure):
        raise ValueError("Exposure is not a number")
    scene["leonardo_program_sha256"] = spec["program_sha256"]
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "scene.blend"), compress=True)
    return {"ok": True, "seconds": round(time.perf_counter() - start, 3)}


def main():
    folder = Path(sys.argv[-1])
    spec = json.loads((folder / "job.json").read_text())
    try:
        result = build(folder, spec)
    except BaseException as err:  # noqa: BLE001 - reported to the loop
        frames = traceback.extract_tb(err.__traceback__)
        line = next((f.lineno for f in reversed(frames) if f.filename == "program.py"), None)
        result = {"ok": False, "error": f"{type(err).__name__}: {err}", "line": line}
    result["blender"] = bpy.app.version_string
    (folder / "build.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
