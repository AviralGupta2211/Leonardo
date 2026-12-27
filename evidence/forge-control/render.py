"""Render the ninety-six visible frames plus three true handles. No retiming or interpolation."""
import hashlib
import json
import sys
import time
from pathlib import Path

import bpy

selection, backend = sys.argv[sys.argv.index("--") + 1 :]
assert selection in ("proof", "full")
assert backend in ("METAL", "CPU")
src = Path(bpy.data.filepath)
where = src.parent
manifest = json.loads((where / "stage.json").read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


assert digest(src) == manifest["project_sha256"]
scene = bpy.context.scene
assert scene.render.fps == 24 and scene.frame_end == 96
for marker in tuple(scene.timeline_markers):
    scene.timeline_markers.remove(marker)
c = scene.cycles
if backend == "METAL":
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == "METAL"
    assert any(device.use for device in prefs.devices), "Metal unavailable"
    c.device = "GPU"
    c.denoising_use_gpu = True
else:
    c.device = "CPU"
    c.denoising_use_gpu = False

assert c.samples == 96 and scene.render.use_motion_blur
shots = {"Survey": (1, 39), "Contact": (37, 72), "Drive": (73, 96)}
proof = {"Survey": [18], "Contact": [40, 56, 72], "Drive": [86]}
path = where / "frames.json"
rows = {"identity": manifest["project_sha256"], "backend": backend, "blender": bpy.app.version_string, "frames": {}}
if path.exists():
    previous = json.loads(path.read_text())
    for key in ("identity", "backend", "blender"):
        assert previous[key] == rows[key]
    rows = previous

for title, (first, last) in shots.items():
    (where / title).mkdir(exist_ok=True)
    camera = scene.objects[title]
    scene.camera = camera
    selected = proof[title] if selection == "proof" else range(first, last + 1)
    for number in selected:
        name = f"{title}/{number:04d}.png"
        target = where / name
        if name in rows["frames"]:
            assert digest(target) == rows["frames"][name]["sha256"]
            continue
        assert not target.exists(), "unidentified image at target"
        scene.frame_set(number)
        assert scene.camera == camera
        scene.render.filepath = str(target)
        tick = time.perf_counter()
        result = bpy.ops.render.render(write_still=True)
        seconds = time.perf_counter() - tick
        assert "FINISHED" in result and target.exists()
        rows["frames"][name] = {"sha256": digest(target), "seconds": round(seconds, 3)}
        update = path.with_suffix(".next")
        update.write_text(json.dumps(rows, indent=2) + "\n")
        update.replace(path)
        print("Leonardo rendered", name, round(seconds, 2), "s", flush=True)

if selection == "full":
    assert len(rows["frames"]) == 99
assert digest(src) == manifest["project_sha256"]
print("Verified", len(rows["frames"]), "frames")
