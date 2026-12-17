"""Render the reopened press project using the requested local Cycles device."""

import json
import sys
from pathlib import Path


def render(folder, device):
    import bpy

    scene = bpy.context.scene
    if Path(bpy.data.filepath).resolve() != folder / "press.blend":
        raise ValueError("Expected the audited project")
    name = "CPU"
    if device == "METAL":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        for d in prefs.devices:
            d.use = d.type == "METAL"
        name = ", ".join(d.name for d in prefs.devices if d.use)
        if not name:
            raise RuntimeError("Metal unavailable")
        scene.cycles.device = "GPU"
    elif device != "CPU":
        raise ValueError("Unknown device")
    scene.render.filepath = str(folder / "frame_")
    scene.render.use_persistent_data = True
    header = {
        "device": device,
        "adapter": name,
        "samples": scene.cycles.samples,
        "blender": bpy.app.version_string,
    }
    with (folder / "runtime.json").open("x") as f:
        json.dump(header, f)
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    path, backend = sys.argv[sys.argv.index("--") + 1 :]
    render(Path(path).resolve(), backend)
