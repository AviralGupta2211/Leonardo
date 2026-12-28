"""Render independent Cycles controls with Blender 4.5.18, -P cards.py -- /fresh/directory.

Crop and marker coordinates are in pixels from the top left corner of the raster.
The two native seeds estimate sampling noise. The wide seed sees a centred lens.
Frame 3 repeats under the factory Blackman-Harris filter as a separate stress case.
"""

import hashlib
import json
import math
import sys
import time
from pathlib import Path

WIDTH, HEIGHT = 384, 216
WIDE_WIDTH, WIDE_HEIGHT = 480, 270
SENSOR = 36.0
SAMPLES = 1024
SEEDS = {"native": 101, "repeat": 307, "wide": 503}
COLOURS = ((0.125, 1.25, 2.625), (3.5, 0.375, 0.125), (0.375, 3.0, 0.625))


def shots():
    for frame, kernel in [(i, "BOX") for i in range(1, 6)] + [(3, "BLACKMAN_HARRIS")]:
        dx = 29.37 + (frame - 1) * 0.43
        dy = -13.58 + (frame - 1) * 0.23
        yield {
            "id": f"{frame:02d}_{kernel.lower()}",
            "frame": frame,
            "filter": kernel,
            "stress": kernel != "BOX",
            "width": WIDTH,
            "height": HEIGHT,
            "wide_width": WIDE_WIDTH,
            "wide_height": WIDE_HEIGHT,
            "left": (WIDE_WIDTH - WIDTH) / 2 + dx,
            "top": (WIDE_HEIGHT - HEIGHT) / 2 + dy,
            "shift": [dx / WIDTH, -dy / WIDTH],
        }


def orbit(x, y, radius, start=0, span=math.tau, steps=192):
    for i in range(steps + 1):
        angle = start + span * i / steps
        yield x + radius * math.cos(angle), y + radius * math.sin(angle), 0.0


def band(vertices, faces, x, y, r, thickness, *angles):
    base = len(vertices)
    outer = orbit(x, y, r + thickness, *angles)
    for a, b in zip(orbit(x, y, r, *angles), outer):
        vertices.extend((a, b))
    for j in range(base, len(vertices) - 2, 2):
        faces.append((j, j + 1, j + 3, j + 2))


def cutouts(bpy, scene):
    """A pierced blue dial, an orange needle and a green ring with fine swept arcs."""
    layers = []
    for name, colour, marker in zip(
        ("Dial", "Needle", "Ring"), COLOURS, ((4.3, 2.55), (-2.5, 1.87), (2.68, -1.13))
    ):
        vertices = list(orbit(*marker, 0.135, steps=64))[:-1]
        faces = [tuple(range(len(vertices)))]

        if name == "Dial":
            band(vertices, faces, -0.5, 0.28, 1.32, 0.44)
            band(vertices, faces, -0.5, 0.28, 1.87, 0.011, 0.22, 4.6)
            for i in range(21):
                band(
                    vertices,
                    faces,
                    -0.5,
                    0.28,
                    1.10,
                    0.16,
                    1.7 + 0.12 * i,
                    0.014 + 0.006 * (i % 3),
                    2,
                )
        elif name == "Needle":
            outline = [
                (-2.7, -0.8),
                (0.8, -0.27),
                (0.2, -0.92),
                (3.7, 0.54),
                (0.0, 1.14),
                (0.45, 0.59),
            ]
            faces.append(tuple(range(len(vertices), len(vertices) + len(outline))))
            vertices.extend((x, y, 0.0) for x, y in outline)
        else:
            band(vertices, faces, 1.4, 0.20, 0.74, 0.17)
            for i, width in enumerate((0.006, 0.012, 0.022, 0.041)):
                band(vertices, faces, 1.4, 0.20, 1.04 + i * 0.11, width, 0.24 * i, 3.9)

        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(vertices, [], faces)
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        nodes = material.node_tree.nodes
        nodes.clear()
        emission = nodes.new("ShaderNodeEmission")
        emission.inputs["Color"].default_value = (*colour, 1.0)
        surface = nodes.new("ShaderNodeOutputMaterial").inputs["Surface"]
        material.node_tree.links.new(emission.outputs[0], surface)
        mesh.materials.append(material)
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        layers.append((obj, marker))
    return layers


def configure(bpy):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 2
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    image = scene.render.image_settings
    image.file_format = "OPEN_EXR"
    image.color_mode = "RGBA"
    image.color_depth = "32"
    image.exr_codec = "ZIP"
    cycles = scene.cycles
    cycles.device = "CPU"
    cycles.samples = SAMPLES
    cycles.use_adaptive_sampling = False
    cycles.use_denoising = False
    cycles.max_bounces = 0
    camera = bpy.data.cameras.new("Lens")
    camera.lens = 45.0
    camera.sensor_fit = "HORIZONTAL"
    scene.camera = bpy.data.objects.new("Lens", camera)
    scene.collection.objects.link(scene.camera)
    return scene


def pose(scene, layers, frame):
    t = frame - 3
    scene.frame_set(frame)
    scene.camera.location = (0.03 * t, -0.026 * t, 11.0)
    scene.camera.rotation_euler = (0.005 * t, -0.006 * t, 0.023 * t)
    for (obj, _), z, speed in zip(layers, (-1.6, 0.0, 1.35), (0.04, -0.09, 0.066)):
        obj.location = (speed * t, 0.5 * speed * t, z + 0.05 * t)
        obj.rotation_euler.z = speed * t


def project(bpy, scene, layers, shot, wide):
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    w, h = (WIDE_WIDTH, WIDE_HEIGHT) if wide else (WIDTH, HEIGHT)
    scene.render.resolution_x, scene.render.resolution_y = w, h
    lens = scene.camera.data
    lens.sensor_width = SENSOR * w / WIDTH
    lens.shift_x, lens.shift_y = (0, 0) if wide else shot["shift"]
    bpy.context.view_layer.update()
    result = []
    for obj, marker in layers:
        point = obj.matrix_world @ Vector((*marker, 0))
        x, y, depth = world_to_camera_view(scene, scene.camera, point)
        result.append([w * x, h * (1 - y), depth])
    return result


def render(bpy, directory):
    started = time.monotonic()
    scene = configure(bpy)
    layers = cutouts(bpy, scene)
    frames = list(shots())
    for shot in frames:
        pose(scene, layers, shot["frame"])
        scene.cycles.pixel_filter_type = shot["filter"]
        shot["markers"] = project(bpy, scene, layers, shot, False)
        shot["sha256"] = {}
        for key, seed in SEEDS.items():
            if key == "wide":
                markers = project(bpy, scene, layers, shot, True)
                shot["projection_max_px"] = max(
                    math.hypot(u - x - shot["left"], v - y - shot["top"])
                    for (x, y, _), (u, v, _) in zip(shot["markers"], markers)
                )
                if shot["projection_max_px"] > 0.001:
                    raise ValueError("Wide lens disagrees with predicted crop")
            scene.cycles.seed = seed
            path = directory / f"{shot['id']}_{key}.exr"
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            shot[key] = path.name
            shot["sha256"][key] = hashlib.sha256(path.read_bytes()).hexdigest()

    manifest = {
        "blender": bpy.app.version_string,
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "device": scene.cycles.device,
        "threads": scene.render.threads,
        "samples": SAMPLES,
        "seeds": SEEDS,
        "lens_mm": scene.camera.data.lens,
        "sensor_width_mm": SENSOR,
        "wide_sensor_width_mm": scene.camera.data.sensor_width,
        "origin": "top-left raster corner",
        "frames": frames,
        "seconds": round(time.monotonic() - started, 3),
    }
    (directory / "manifest.json").write_text(json.dumps(manifest) + "\n")


if __name__ == "__main__":
    import bpy

    (output,) = sys.argv[sys.argv.index("--") + 1 :]
    destination = Path(output)
    if not destination.is_absolute():
        raise ValueError("Pass an absolute path to a fresh directory")
    destination.mkdir()
    render(bpy, destination)
