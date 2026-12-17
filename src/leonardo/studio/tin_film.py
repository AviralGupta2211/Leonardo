"""A stationary product shoot lit by a programmable bank of strip lights."""

import itertools
import json
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def strip_name(index):
    return f"Sweep.{index:02}"


def shoot(bpy, root, settings):
    sys.path.insert(0, str(HERE))
    import film
    import strip_basis
    import tabletop
    import tin
    from mathutils import Vector

    started = time.perf_counter()
    scene = bpy.context.scene
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    device = film.configure(scene, settings)
    scene["brief"] = settings["brief"]
    scene["peak_watts"] = settings["watts"]
    scene["materials"] = settings["assets"]
    scene.world.use_nodes = True
    sky = scene.world.node_tree.nodes.get("Background")
    sky.inputs[0].default_value = (0.69, 0.81, 1, 1)
    sky.inputs[1].default_value = 0.44
    scan = None
    if settings["assets"] == "hybrid":
        scan = bpy.data.images.load(str(HERE / "resources/wood.jpg"))
        scan.pack()
    bpy.ops.mesh.primitive_plane_add(size=1)
    table = bpy.context.object
    table.name = "Walnut"
    table.data.materials.append(tabletop._surface("dark_wood", scan))
    table.scale = (0.48, 0.48, 1)
    tin.build(scene, turned=settings.get("turned", False))
    bpy.ops.object.camera_add(location=(0, 0, 0.56), rotation=(0, 0, 0))
    cam = scene.camera = bpy.context.object
    cam.name = "Overhead"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 0.276
    cam.data.clip_start = 0.001
    cam.data.clip_end = 10
    cam.data.sensor_fit = "HORIZONTAL"

    def box(name, xyz, dimensions, watts):
        bpy.ops.object.light_add(type="AREA", location=xyz)
        o = bpy.context.object
        o.name = name
        o.rotation_euler = (0, 0, 0)
        o.data.shape = "RECTANGLE"
        o.data.size, o.data.size_y = dimensions
        o.data.energy = watts
        return o

    for name, pos, xy, power, tint in [
        ("Cool key", (-0.17, 0.13, 0.20), (0.17, 0.23), 2.6, (0.84, 0.93, 1)),
        ("Return", (0.17, -0.095, 0.105), (0.055, 0.16), 0.64, (1, 0.94, 0.87)),
    ]:
        obj = box(name, pos, xy, power)
        obj.rotation_euler = (
            (Vector((0, 0, 0.02)) - obj.location).to_track_quat("-Z", "Y").to_euler()
        )
        obj.data.color = tint
    strips = []
    for j in range(7):
        strip = box(strip_name(j), (0.058 + 0.015 * (j - 3), 0, 0.11), (0.014, 0.16), 0)
        # A flagged bank. Restrict the sweep to reflective light paths.
        strip.visible_diffuse = False
        strips.append(strip)
    for n in range(1, 97):
        for lamp, weight in zip(strips, strip_basis.weights(n), strict=True):
            lamp.data.energy = settings["watts"] * weight
            lamp.data.keyframe_insert("energy", frame=n)
    scene.frame_set(1)
    scene.render.filepath = "//frames/frame_"
    (root / "frames").mkdir()
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "shot.blend"), relative_remap=False)
    scene.render.filepath = str(root / "frames/frame_")
    ready = time.perf_counter()
    if settings["basis"]:
        synthesis = strip_basis.synthesize(scene, strips, settings["watts"], root)
    else:
        bpy.ops.render.render(animation=True)
        synthesis = None
    return {
        "version": bpy.app.version_string,
        "device": device,
        "samples": scene.cycles.samples,
        "build_s": ready - started,
        "render_s": time.perf_counter() - ready,
        "basis": synthesis,
    }


def inspect(bpy, root, settings):
    """Measure the saved project, with no dependency on the weight generator."""
    scene = bpy.context.scene
    camera = scene.camera
    if (
        scene.frame_start,
        scene.frame_end,
        scene.frame_step,
        scene.render.fps,
        scene.render.fps_base,
    ) != (1, 96, 1, 24, 1):
        raise ValueError("Wrong timing")
    if (
        scene["brief"] != settings["brief"]
        or scene["materials"] != settings["assets"]
        or scene.render.engine != "CYCLES"
        or scene.cycles.samples != settings["samples"]
        or scene.render.resolution_percentage != 100
        or scene.render.resolution_x != settings["width"]
        or scene.render.resolution_y != settings["width"] * 9 // 16
    ):
        raise ValueError("Wrong render settings")
    if settings["assets"] == "hybrid" and not any(
        i.packed_file and i.name.startswith("wood.jpg") for i in bpy.data.images
    ):
        raise ValueError("Walnut is not packed")
    bounds = {}
    for name in ("Hero.Tin", "Hero.Soap", "Hero.Lid"):
        obj = scene.objects[name]
        if obj.type != "MESH" or not obj.data.materials or obj.hide_render or not obj.data.vertices:
            raise ValueError("Missing surface")
        xyz = list(zip(*(obj.matrix_world @ v.co for v in obj.data.vertices)))
        bounds[name] = [[min(axis), max(axis)] for axis in xyz]
    tin, soap, lid = (bounds[k] for k in ("Hero.Tin", "Hero.Soap", "Hero.Lid"))
    gap = lid[0][0] - tin[0][1]
    if (
        not 0.003 < gap < 0.02
        or not -0.002 < tin[2][0] < 0.002
        or not -0.002 < lid[2][0] < 0.002
        or soap[2][1] <= 0
        or any(soap[i][0] < tin[i][0] or soap[i][1] > tin[i][1] for i in (0, 1))
    ):
        raise ValueError("Layout out of tolerance")
    static = set()
    lights = [scene.objects[strip_name(j)] for j in range(7)]
    centroids = []
    for n in range(1, 97):
        scene.frame_set(n)
        if (
            camera != scene.camera
            or camera.data.type != "ORTHO"
            or abs(camera.data.ortho_scale - 0.276) > 1e-6
            or any(abs(v) > 1e-6 for v in camera.rotation_euler)
            or abs(camera.location.x) + abs(camera.location.y) > 1e-6
        ):
            raise ValueError("Camera moved")
        static.add(
            tuple(
                (o.name, o.hide_render, tuple(tuple(row) for row in o.matrix_world))
                for o in scene.objects
            )
        )
        energy = [o.data.energy for o in lights]
        # Recompute the target distribution with unnormalized intensities.
        expected = [math.exp(-0.5 * ((j - 6 * (n - 1) / 95) / 0.82) ** 2) for j in range(7)]
        if any(
            not math.isclose(e, settings["watts"] * w / sum(expected), abs_tol=1e-7, rel_tol=1e-6)
            for e, w in zip(energy, expected, strict=True)
        ):
            raise ValueError("Incorrect light sweep")
        centroids.append(
            sum(o.location.x * e for o, e in zip(lights, energy, strict=True)) / sum(energy)
        )
    if len(static) != 1 or min(b - a for a, b in itertools.pairwise(centroids)) <= 0:
        raise ValueError("Movement outside the light bank")
    return {
        "status": "pass",
        "bounds": bounds,
        "gap_m": gap,
        "frames": 96,
        "light_centroids": centroids,
    }


if __name__ == "__main__":
    import bpy

    task, folder = sys.argv[sys.argv.index("--") + 1 :]
    base = Path(folder)
    row = {"render": shoot, "check": inspect}[task](
        bpy, base, json.loads((base / "settings.json").read_text())
    )
    with (base / f"{task}.json").open("x") as f:
        json.dump(row, f, allow_nan=False, indent=2)
