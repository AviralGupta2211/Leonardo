"""Fresh Blender worker for the constrained cloth experiment."""

import json
import sys
import time
from pathlib import Path


def build(bpy, root):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import film
    import weave
    from mathutils import Vector

    started = time.perf_counter()
    settings = json.loads((root / "settings.json").read_text())
    trajectory = json.loads((root / "solution.json").read_text())
    plan = json.loads((root / "plan.json").read_text())
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene = bpy.context.scene
    device = film.configure(scene, settings)
    scene["brief"] = plan["brief"]
    scene["mass_ratio"] = trajectory["settings"]["mass_ratio"]
    scene["stiffness_s2"] = trajectory["settings"]["stiffness_s2"]
    scene["damping_s"] = trajectory["settings"]["damping_s"]
    weave.build(scene, trajectory["samples"])
    aim = Vector((0, 0, 0.19))
    distance = 3.95 * settings["framing"]
    bpy.ops.object.camera_add(location=(0.30, -distance, 1.32))
    camera = scene.camera = bpy.context.object
    camera.name = "Locked front view"
    camera.data.lens = 41
    camera.rotation_euler = (aim - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.world.use_nodes = True
    sky = scene.world.node_tree.nodes.get("Background")
    sky.inputs[0].default_value = (0.84, 0.90, 1, 1)
    sky.inputs[1].default_value = 0.23
    direction = 1 if plan["light_from"] == "right" else -1
    for name, position, size, power, tint in [
        ("Raking softbox", (2.05, -0.6, 1.5), 1.13, 99, (1, 0.89, 0.73)),
        ("Rim", (-0.85, 1.05, 1.9), 1.2, 65, (0.75, 0.86, 1)),
        ("Bounce", (-1.4, -1.1, 0.8), 1.6, 24, (0.82, 0.89, 1)),
    ]:
        x, y, z = position
        bpy.ops.object.light_add(type="AREA", location=(x * direction, y, z))
        obj = bpy.context.object
        obj.name = name
        obj.rotation_euler = (aim - obj.location).to_track_quat("-Z", "Y").to_euler()
        obj.data.energy = power
        obj.data.shape = "DISK"
        obj.data.size = size
        obj.data.color = tint
    scene.frame_set(1)
    scene.render.filepath = "//frames/frame_"
    (root / "frames").mkdir()
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "shot.blend"), relative_remap=False)
    scene.render.filepath = str(root / "frames/frame_")
    ready = time.perf_counter()
    bpy.ops.render.render(animation=True)
    elapsed = time.perf_counter() - ready
    with (root / "render.json").open("x") as handle:
        json.dump(
            {
                "engine": scene.render.engine,
                "samples": scene.cycles.samples,
                "version": bpy.app.version_string,
                "device": device,
                "build_s": ready - started,
                "render_s": elapsed,
                "objects": len(scene.objects),
            },
            handle,
            indent=2,
            allow_nan=False,
        )


if __name__ == "__main__":
    import bpy

    build(bpy, Path(sys.argv[sys.argv.index("--") + 1]))
