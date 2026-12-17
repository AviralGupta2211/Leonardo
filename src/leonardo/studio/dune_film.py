"""Build the disclosed dune study, or inspect a freshly reopened project."""

import json
import shutil
import sys
import time
from pathlib import Path

SUN = (1, -0.12, 0.52)


def sky(scene):
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    nodes = tree.nodes
    nodes.clear()
    path = nodes.new("ShaderNodeLightPath")
    path.location = (-650, 320)
    for_camera = nodes.new("ShaderNodeBackground")
    for_camera.location = (-360, -160)
    # A little warm haze on the horizon, colder at elevation.
    coords = nodes.new("ShaderNodeTexCoord")
    coords.location = (-1220, -180)
    split = nodes.new("ShaderNodeSeparateXYZ")
    split.location = (-1030, -180)
    tree.links.new(coords.outputs["Window"], split.inputs[0])
    tint = nodes.new("ShaderNodeValToRGB")
    tint.location = (-790, -180)
    low, high = tint.color_ramp.elements
    low.position, low.color = 0.12, (1.36, 1.63, 1.96, 1)
    high.position, high.color = 1, (0.28, 0.85, 1.92, 1)
    tree.links.new(split.outputs["Y"], tint.inputs[0])
    tree.links.new(tint.outputs[0], for_camera.inputs[0])
    indirect = nodes.new("ShaderNodeBackground")
    indirect.location = (-360, 30)
    indirect.inputs[0].default_value = (0.56, 0.72, 1, 1)
    indirect.inputs[1].default_value = 0.32
    mix = nodes.new("ShaderNodeMixShader")
    tree.links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
    tree.links.new(indirect.outputs[0], mix.inputs[1])
    tree.links.new(for_camera.outputs[0], mix.inputs[2])
    out = nodes.new("ShaderNodeOutputWorld")
    out.location = (240, 0)
    tree.links.new(mix.outputs[0], out.inputs["Surface"])


def schedule(visible, reuse):
    """This generator only animates gust layers. Sample the clear set once."""
    if (
        not visible
        or list(visible) != list(range(min(visible), max(visible) + 1))
        or not 1 < min(visible) <= max(visible) <= 96
    ):
        raise ValueError("Expected a single interval with an initial clear frame")
    return [1] + list(visible) if reuse else list(range(1, 97))


def render(bpy, scene, root, layers, reuse):
    if scene.render.use_motion_blur or scene.cycles.use_animated_seed:
        raise ValueError("Requires instantaneous shutter and constant seed")
    visible = []
    for frame in range(1, 97):
        scene.frame_set(frame)
        if any(not layer.hide_render for layer in layers):
            visible.append(frame)
    traced = schedule(visible, reuse)
    scene.frame_set(1)
    if reuse:
        # The full frame range remains in the saved .blend. Only the
        # temporary render process uses restricted ranges.
        scene.frame_end = 1
        bpy.ops.render.render(animation=True)
        scene.frame_end = visible[-1]
        scene.frame_start = visible[0]
    bpy.ops.render.render(animation=True)
    for frame in range(1, 97):
        if frame not in traced:
            with (
                (root / "frames/frame_0001.png").open("rb") as source,
                (root / f"frames/frame_{frame:04}.png").open("xb") as dst,
            ):
                shutil.copyfileobj(source, dst)
    return traced


def build(bpy, root, settings):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dunes
    import film
    import saltation
    from mathutils import Vector

    started = time.perf_counter()
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene = bpy.context.scene
    device = film.configure(scene, settings)
    scene.cycles.transparent_max_bounces = 12
    scene["brief"] = settings["brief"]
    if settings.get("particles"):
        from functools import partial

        import drift_grains

        dunes.build(scene, fine=True)
        layers = drift_grains.build(
            scene,
            dunes.ridge,
            partial(dunes.height, fine=True),
            fine=settings["particles"] == "fine",
        )
    else:
        dunes.build(scene)
        layers = saltation.build(scene, dunes.ridge, dunes.height)
    sky(scene)
    bpy.ops.object.light_add(type="SUN", location=SUN)
    sun = bpy.context.object
    sun.name = "Last light"
    sun.rotation_euler = (-sun.location).to_track_quat("-Z", "Y").to_euler()
    sun.data.color = (1, 0.76, 0.53)
    sun.data.energy = 8.0
    sun.data.angle = 0.016
    bpy.ops.object.camera_add(location=(0, -7, 2.75))
    camera = scene.camera = bpy.context.object
    camera.name = "Across the crest"
    camera.data.lens = 43
    camera.data.sensor_width = 36
    camera.data.sensor_fit = "HORIZONTAL"
    camera.rotation_euler = (
        (Vector((0, 0, 2.22)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    )
    scene.frame_set(1)
    scene.render.filepath = "//frames/frame_"
    (root / "frames").mkdir()
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "shot.blend"), relative_remap=False)
    scene.render.filepath = str(root / "frames/frame_")
    ready = time.perf_counter()
    traced = render(bpy, scene, root, layers, settings["reuse_clear"])
    return {
        "traced": traced,
        "version": bpy.app.version_string,
        "device": device,
        "samples": scene.cycles.samples,
        "build_s": ready - started,
        "render_s": time.perf_counter() - ready,
    }


def inspect(bpy, root, settings):
    scene = bpy.context.scene
    terrain = scene.objects["Hero.Dune"]
    veils = [o for o in scene.objects if o.name.startswith("Gust.")]
    if (
        scene.frame_start,
        scene.frame_end,
        scene.frame_step,
        scene.render.fps,
        scene.render.fps_base,
    ) != (1, 96, 1, 24, 1):
        raise ValueError("Invalid timing")
    if (
        scene["brief"] != settings["brief"]
        or scene.render.resolution_x != settings["width"]
        or scene.render.resolution_y != settings["width"] * 9 // 16
        or scene.render.resolution_percentage != 100
        or scene.render.use_motion_blur
        or scene.cycles.use_animated_seed
        or scene.render.engine != "CYCLES"
        or scene.cycles.samples != settings["samples"]
        or terrain.type != "MESH"
        or not terrain.data.materials
        or len(terrain.data.vertices) < 100000
        or len(veils) != 4
        or not all(o.type == "MESH" and o.data.shape_keys for o in veils)
    ):
        raise ValueError("Missing editable layers or settings")
    cameras = set()
    visible = []
    drift = {}
    for frame in range(1, 97):
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        cam = scene.camera.evaluated_get(deps)
        cameras.add(
            (
                cam.name,
                tuple(tuple(r) for r in cam.matrix_world),
                cam.data.lens,
                cam.data.shift_x,
                cam.data.shift_y,
                cam.data.sensor_width,
                cam.data.sensor_fit,
            )
        )
        if terrain.hide_render:
            raise ValueError("Missing terrain")
        if any(not o.hide_render for o in veils):
            visible.append(frame)
        if frame in (55, 70):
            sheet = scene.objects["Gust.Veil"].evaluated_get(deps)
            points = sheet.data.vertices
            drift[frame] = sum((sheet.matrix_world @ v.co).x for v in points) / len(points)
    if (
        len(cameras) != 1
        or not visible
        or not 39 <= min(visible) < 60 < max(visible) <= 92
        or drift[70] >= drift[55]
    ):
        raise ValueError("Camera, timing or transport error")
    return {
        "status": "pass",
        "frames": 96,
        "cameras": len(cameras),
        "vertices": len(terrain.data.vertices),
        "layers": sorted(o.name for o in veils),
        "visible": visible,
        "veil_mean_x": drift,
    }


if __name__ == "__main__":
    import bpy

    task, folder = sys.argv[sys.argv.index("--") + 1 :]
    base = Path(folder)
    result = {"render": build, "check": inspect}[task](
        bpy, base, json.loads((base / "settings.json").read_text())
    )
    with (base / f"{task}.json").open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)
