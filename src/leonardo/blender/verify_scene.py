"""Read-only Blender-side check in a fresh process, independent of the builder."""

import hashlib
import json
import platform
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Vector


def verify(root):
    plan = root / "scene-plan.json"
    digest = hashlib.sha256(plan.read_bytes()).hexdigest()
    spec = json.loads(plan.read_text())
    scene = bpy.context.scene
    settings = spec["render"]
    end = max(2, round(settings["duration_seconds"] * settings["fps"]))
    samples = (
        scene.cycles.samples if scene.render.engine == "CYCLES" else scene.eevee.taa_render_samples
    )
    if scene.get("plan_sha256") != digest:
        raise ValueError("Project does not match plan")
    if not scene.camera or scene.camera.name != "Leonardo_Camera":
        raise ValueError("Missing active camera")
    if (scene.frame_start, scene.frame_end, scene.render.fps) != (1, end, settings["fps"]):
        raise ValueError("Timeline does not match plan")
    if (scene.render.engine, samples) != (settings["engine"], settings["samples"]):
        raise ValueError("Engine or sample count does not match plan")
    if (
        scene.render.resolution_x,
        scene.render.resolution_y,
        scene.render.resolution_percentage,
    ) != (settings["width"], settings["height"], 100):
        raise ValueError("Render size does not match plan")
    if (
        abs(scene.camera.data.lens - spec.get("lens_mm", 55.0)) > 1e-4
        or abs(scene.view_settings.exposure - spec.get("exposure_ev", 0.0)) > 1e-4
    ):
        raise ValueError("Lens/exposure do not match plan")
    for frame, value in enumerate(spec.get("shift_x", ()), 1):
        scene.frame_set(frame)
        if abs(scene.camera.data.shift_x - value) > 1e-5:
            raise ValueError(f"Wrong sensor offset at frame {frame}")
    poses = {}
    for frame in sorted({1, max(1, end // 2), end}):
        scene.frame_set(frame)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        positions = {}
        for part in spec["components"]:
            name = part["name"]
            obj = scene.objects[name].evaluated_get(depsgraph)
            if (obj.parent.name if obj.parent else None) != part["parent"]:
                raise ValueError(f"Wrong parent for {name}")
            kind = "EMPTY" if part["kind"] == "empty" else "MESH"
            if obj.type != kind or (kind == "MESH" and not len(obj.data.vertices)):
                raise ValueError(f"Missing geometry for {name}")
            matrix = obj.matrix_world
            positions[name] = list(matrix.translation)
            if frame == end:
                target = Euler(part["rotation"]).to_matrix()
                error = max(abs(matrix[i][j] - target[i][j]) for i in range(3) for j in range(3))
                if (matrix.translation - Vector(part["location"])).length > 1e-5 or error > 1e-5:
                    raise ValueError(f"World rest pose mismatch for {name}")
        poses[frame] = positions
    result = {
        "plan_sha256": digest,
        "version": bpy.app.version_string,
        "lens_mm": scene.camera.data.lens,
        "exposure_ev": scene.view_settings.exposure,
        "camera": scene.camera.name,
        "lights": sorted(obj.name for obj in scene.objects if obj.type == "LIGHT"),
        "engine": scene.render.engine,
        "samples": samples,
        "display_transform": scene.view_settings.view_transform,
        "blender_arch": platform.machine(),
        "cycles_device": scene.cycles.device if scene.render.engine == "CYCLES" else None,
        "world_centers": poses,
    }
    (root / "reopened.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    verify(Path(sys.argv[sys.argv.index("--") + 1]))
