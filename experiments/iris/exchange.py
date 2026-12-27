"""Blender 4.5.18 --python exchange.py -- NEW_ROOT. Self-authored USDA only."""

import hashlib
import json
import math
import re
import sys
from pathlib import Path

FRAMES = 24
FPS = 24
WIDTH, HEIGHT = 1920, 1080
TYPES = {"Gauge": "MESH", "Spindle": "EMPTY", "Barrel": "MESH", "Blade": "MESH", "Lens": "CAMERA"}
# Maximum absolute component errors, including the 3x3 world rotation/scale basis.
LIMITS = {
    "position_m": 1e-5,
    "basis": 2e-5,
    "vertices_m": 1e-6,
    "size_m": 1e-6,
    "focal_mm": 1e-3,
    "projection_px": 0.1,
}


def _fresh(bpy):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.render.resolution_x = WIDTH
    scene.render.resolution_y = HEIGHT
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    return scene


def _build(bpy, scene):
    def add(name, data=None):
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        return obj

    def plate(name, points_mm):
        mesh = bpy.data.meshes.new(name)
        vertices = [(x / 1000, y / 1000, 0) for x, y in points_mm]
        mesh.from_pydata(vertices, [], [tuple(range(len(vertices)))])
        mesh.update()
        return add(name, mesh)

    scene.frame_start, scene.frame_end = 1, FRAMES
    plate("Gauge", [(-50, -51), (45, -51), (50, -48), (45, -45), (-50, -45)])
    spindle = add("Spindle")
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.040, depth=0.020)
    barrel = bpy.context.object
    barrel.name = barrel.data.name = "Barrel"
    barrel.parent = spindle
    blade = plate("Blade", [(-33, 4), (-18, -8), (3, -2), (3, 3)])
    blade.parent = spindle
    blade.location = (0.028, 0, 0.012)

    camera = add("Lens", bpy.data.cameras.new("Lens"))
    scene.camera = camera
    camera.data.lens = 50
    camera.data.sensor_width = 36
    camera.data.sensor_height = 20.25
    camera.data.clip_start = 0.01
    keys = ((1, -8, 4, 0), (9, 22, 38, 4), (16, 33, 9, 2), (24, 57, -16, 6))
    for frame, turn, iris, slide in keys:
        spindle.rotation_euler.z = math.radians(turn)
        spindle.location.z = slide / 1000
        blade.rotation_euler.z = math.radians(iris)
        camera.location = ((frame - 12) * 0.004, -0.095, 0.34 + slide / 500)
        camera.rotation_euler = (-camera.location).to_track_quat("-Z", "Y").to_euler()
        for obj in (spindle, blade, camera):
            obj.keyframe_insert(data_path="rotation_euler", frame=frame)
        for obj in (spindle, camera):
            obj.keyframe_insert(data_path="location", frame=frame)


def _capture(bpy, scene):
    from bpy_extras.object_utils import world_to_camera_view

    # Blender may retain USD Xform wrappers and suffix a same-named mesh with .001.
    objects = {}
    for name, kind in TYPES.items():
        (objects[name],) = [
            o for o in scene.objects if o.type == kind and o.name.partition(".")[0] == name
        ]
    if sum(o.type != "EMPTY" for o in scene.objects) != 4:
        raise ValueError("unexpected scene contents")
    for name in ("Barrel", "Blade"):
        parent = objects[name].parent
        while parent and parent != objects["Spindle"]:
            parent = parent.parent
        if not parent:
            raise ValueError("lost spindle hierarchy")

    frames = []
    for frame in range(1, FRAMES + 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        evaluated = {name: obj.evaluated_get(graph) for name, obj in objects.items()}
        sample = {}
        for name, obj in evaluated.items():
            world = obj.matrix_world
            values = sample[name] = {
                "position_m": tuple(world.translation),
                "basis": tuple(x for row in world.to_3x3() for x in row),
            }
            if obj.type == "MESH":
                values["vertices_m"] = tuple(x for v in obj.data.vertices for x in v.co)
                values["size_m"] = tuple(obj.dimensions)
                values["faces"] = tuple(tuple(p.vertices) for p in obj.data.polygons)
        lens, blade = evaluated["Lens"], evaluated["Blade"]
        tip = blade.matrix_world @ blade.data.vertices[0].co
        x, y, depth = world_to_camera_view(scene, lens, tip)
        if not (depth > 0 and 0 < x < 1 and 0 < y < 1):
            raise ValueError("blade tip outside view")
        sample["Lens"]["focal_mm"] = (lens.data.lens,)
        sample["Lens"]["projection_px"] = (WIDTH * x, HEIGHT * (1 - y))
        frames.append(sample)
    return frames


def _guard(path, digest):
    # This is a check on our own exporter, never a validator for supplied stages.
    if path.is_symlink() or not path.is_file() or list(path.parent.iterdir()) != [path]:
        raise ValueError("expected a single local file")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("changed export")
    text = data.decode("ascii")
    if not text.startswith("#usda 1.0\n") or re.search(
        r"[@<>\\]|\b(asset|references|payload|subLayers|clips|script|python|Shader|Material)\b",
        text,
        re.IGNORECASE,
    ):
        raise ValueError("outside self-contained USDA subset")
    if set(re.findall(r'\bdef\s+(\w+)\s+"', text)) != {"Xform", "Mesh", "Camera"}:
        raise ValueError("unexpected USD prim types")
    if not re.search(r'(?m)^\s*upAxis\s*=\s*"Z"\s*$', text) or ".timeSamples" not in text:
        raise ValueError("missing Z-up animation")
    for key, expected in (("metersPerUnit", 1), ("startTimeCode", 1), ("endTimeCode", FRAMES)):
        field = re.search(rf"(?m)^\s*{key}\s*=\s*(\S+)", text)
        if not field or float(field[1]) != expected:
            raise ValueError("invalid stage units or range")
    # Both rates default to 24 in USD when omitted.
    for rate in re.findall(r"(?m)^\s*(?:timeCodesPerSecond|framesPerSecond)\s*=\s*(\S+)", text):
        if float(rate) != FPS:
            raise ValueError("invalid stage rate")


def _compare(source, restored):
    maxima = {name: {} for name in TYPES}
    for before, after in zip(source, restored, strict=True):
        for name, metrics in maxima.items():
            for key, values in before[name].items():
                actual = after[name][key]
                if key == "faces":
                    if actual != values:
                        raise ValueError("changed mesh topology")
                    continue
                for a, b in zip(values, actual, strict=True):
                    delta = abs(a - b)
                    if not math.isfinite(delta):
                        raise ValueError("nonfinite measurement")
                    metrics[key] = max(metrics.get(key, 0.0), delta)
    return maxima


def main():
    import bpy

    (folder,) = sys.argv[sys.argv.index("--") + 1 :]
    root = Path(folder).absolute()
    root.mkdir(mode=0o700)
    path = root / "iris.usda"
    report = {
        "scope": "Blender to USDA to Blender only",
        "blender": bpy.app.version_string,
        "frames": FRAMES,
        "fps": FPS,
        "resolution": [WIDTH, HEIGHT],
        "limits": LIMITS,
        "passed": False,
    }
    try:
        report["stage"] = "author"
        report["usd"] = bpy.app.usd.version_string
        if bpy.app.version != (4, 5, 18):
            raise ValueError("unexpected Blender version")
        scene = _fresh(bpy)
        _build(bpy, scene)
        source = _capture(bpy, scene)
        report["gauge_width_m"] = source[0]["Gauge"]["size_m"][0]
        report["focal_mm"] = source[0]["Lens"]["focal_mm"][0]
        scene.frame_set(1)
        report["stage"] = "export"
        result = bpy.ops.wm.usd_export(
            filepath=str(path),
            export_animation=True,
            export_materials=False,
            export_custom_properties=False,
        )
        if result != {"FINISHED"}:
            raise RuntimeError("USD export failed")
        report["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        scene = _fresh(bpy)
        report["stage"] = "guard"
        _guard(path, report["sha256"])
        report["usda_format"] = "1.0"
        report["stage"] = "import"
        result = bpy.ops.wm.usd_import(
            filepath=str(path), import_materials=False, set_frame_range=True
        )
        if result != {"FINISHED"}:
            raise RuntimeError("USD import failed")
        report["stage"] = "compare"
        restored = _capture(bpy, scene)
        maxima = report["max_abs_delta"] = _compare(source, restored)
        report["range"] = [scene.frame_start, scene.frame_end]
        report["moving"] = {
            name: all(
                math.dist(f[0][name]["basis"], f[-1][name]["basis"]) > 0.01
                for f in (source, restored)
            )
            for name in ("Spindle", "Barrel", "Blade", "Lens")
        }
        report["passed"] = (
            report["range"] == [1, FRAMES]
            and scene.render.fps / scene.render.fps_base == FPS
            and all(report["moving"].values())
            and all(v <= LIMITS[k] for obj in maxima.values() for k, v in obj.items())
        )
    except Exception as error:
        report["error"] = type(error).__name__
        raise
    finally:
        with (root / "exchange.json").open("x", encoding="ascii") as stream:
            json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    if not report["passed"]:
        raise RuntimeError("Blender USDA roundtrip drift")


if __name__ == "__main__":
    main()
