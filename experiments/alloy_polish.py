"""Sample the saved gear shader in Blender 4.5, without saving a project.

blender -b --factory-startup --disable-autoexec original.blend --python-exit-code 1 \
    -P experiments/alloy_polish.py -- /absolute/new_folder
"""

import hashlib
import json
import math
import os
import re
import struct
import sys
from array import array
from contextlib import ExitStack
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

if __package__:
    from . import alloy_extract as extract
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_extract as extract

require = extract.require
WIDTH, HEIGHT, SAMPLES = 16384, 8, 4
SPAN = 1.25
STEP = SPAN / WIDTH
TOLERANCE = 2e-6


def grain(material):
    """Trace the active roughness input, including the specific Fac output."""
    require(extract.material(material)[-1] == 1, "expected concentric gear finish")
    output = next(
        n for n in material.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output
    )
    shader = extract.source(output.inputs["Surface"], "ShaderNodeBsdfPrincipled")
    adjust = extract.source(shader.inputs["Roughness"], "ShaderNodeMath")
    require(not adjust.use_clamp, "clamped polish")
    noise = extract.source(adjust.inputs[0], "ShaderNodeTexNoise", "Fac")
    require(noise.noise_type == "FBM" and noise.normalize, "expected normalized fBM")
    return output, noise


def production(scene):
    """All wheel and relief slots must share the same scalar noise function."""
    materials = {}
    for index, obj in enumerate(scene.objects):
        if obj.get("leo_wheel") or (obj.parent and obj.parent.get("leo_wheel")):
            for slot_index, slot in enumerate(obj.material_slots):
                mat = slot.material
                require(mat is not None, "empty gear material slot")
                materials.setdefault(mat.name, (mat, index, slot_index))
    require(materials, "no gear materials")
    first, index, slot_index = next(iter(materials.values()))
    settings = None
    for mat, _, _ in materials.values():
        _, noise = grain(mat)
        inputs = {
            key: noise.inputs[key].default_value
            for key in ("Scale", "Detail", "Roughness", "Lacunarity", "Distortion")
        }
        require(settings is None or settings == inputs, "gear noise settings differ")
        settings = inputs
    return first, {
        "scene_object_index": index,
        "material_slot_index": slot_index,
        "materials_checked": len(materials),
        "coordinates": "Object * (1,1,0) -> Length -> W",
        "noise": "1D normalized fBM Fac",
        "inputs": settings,
    }


def emitter(material):
    """On the copy only, lock BOX jitter to the exact center before evaluating W."""
    output, noise = grain(material)
    tree = material.node_tree
    link = tree.links.new
    radius = extract.source(noise.inputs["W"], "ShaderNodeVectorMath", "Value")
    # SNAP is floor(radius / STEP) * STEP. Both STEP and all centers are
    # exactly representable in float32. Keep the loaded Noise node untouched.
    snap = tree.nodes.new("ShaderNodeMath")
    snap.operation = "SNAP"
    snap.inputs[1].default_value = STEP
    link(radius.outputs["Value"], snap.inputs[0])
    center = tree.nodes.new("ShaderNodeMath")
    center.operation = "ADD"
    center.inputs[1].default_value = STEP / 2
    link(snap.outputs[0], center.inputs[0])
    link(center.outputs[0], noise.inputs["W"])

    # Carry the actual W and a unit reference through the same linear EXR.
    channels = tree.nodes.new("ShaderNodeCombineXYZ")
    link(noise.outputs["Fac"], channels.inputs[0])
    link(center.outputs[0], channels.inputs[1])
    channels.inputs[2].default_value = 1
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Strength"].default_value = 1
    link(channels.outputs[0], emission.inputs["Color"])
    link(emission.outputs[0], output.inputs["Surface"])


def setup(data, stack, original):
    def temporary(collection, item):
        stack.callback(collection.remove, item, do_unlink=True)
        return item

    scene = temporary(data.scenes, data.scenes.new("Polish"))
    render = scene.render
    render.engine = "CYCLES"
    render.threads_mode, render.threads = "FIXED", 3
    render.resolution_x, render.resolution_y, render.resolution_percentage = WIDTH, HEIGHT, 100
    render.pixel_aspect_x = render.pixel_aspect_y = 1
    render.dither_intensity = 0
    image = render.image_settings
    image.file_format, image.color_mode, image.color_depth = "OPEN_EXR", "RGBA", "32"
    image.exr_codec = "ZIP"
    cycles = scene.cycles
    cycles.device = "CPU"
    cycles.samples = SAMPLES
    cycles.use_animated_seed = cycles.use_adaptive_sampling = cycles.use_denoising = False
    cycles.pixel_filter_type, cycles.filter_width = "BOX", 1
    cycles.max_bounces = 0

    material = temporary(data.materials, original.copy())
    emitter(material)
    # XZ plane at local Y=0. Vertical jitter moves only along Z, which the
    # production shader already masks out. Overscan avoids edge coverage loss.
    mesh = temporary(data.meshes, data.meshes.new("Strip"))
    corners = [(-1, 0, -1), (2, 0, -1), (2, 0, 1), (-1, 0, 1)]
    mesh.from_pydata(corners, [], [(0, 1, 2, 3)])
    mesh.update()
    mesh.materials.append(material)
    plane = temporary(data.objects, data.objects.new("Strip", mesh))
    scene.collection.objects.link(plane)
    lens = temporary(data.cameras, data.cameras.new("Radial"))
    lens.type, lens.sensor_fit, lens.ortho_scale = "ORTHO", "HORIZONTAL", SPAN
    camera = temporary(data.objects, data.objects.new("Radial", lens))
    scene.collection.objects.link(camera)
    scene.camera = camera
    return scene


def decode(pixels, reverse):
    """Reject bad coverage and exclude rays rounded across a bin boundary."""
    require(len(pixels) == WIDTH * HEIGHT * 4, "wrong RGBA length")
    table = []
    excluded = 0
    for i in range(WIDTH):
        x = WIDTH - 1 - i if reverse else i
        column = []
        for y in range(HEIGHT):
            start = (y * WIDTH + x) * 4
            fac, w, unit, alpha = pixels[start : start + 4]
            require(
                0 <= fac <= 1 and abs(unit - 1) <= TOLERANCE and abs(alpha - 1) <= TOLERANCE,
                "invalid linear Fac or emission coverage",
            )
            error = abs(w - (i + 0.5) * STEP)
            require(error <= STEP, "unexpected radius mapping")
            if error <= TOLERANCE:
                column.append(fac)
            else:
                excluded += 1
        require(len(column) >= HEIGHT // 2, "too few center samples")
        table.append(median(column))
    require(max(table) - min(table) > 0.1, "flat noise signal")
    return table, excluded


def render_strip(bpy, scene, path, reverse):
    # View from opposite sides of the strip for an independent reversed pass.
    scene.cycles.seed = 1 if reverse else 0
    scene.camera.location = (SPAN / 2, 1 if reverse else -1, 0)
    scene.camera.rotation_euler = (math.pi / 2, 0, math.pi if reverse else 0)
    scene.render.filepath = str(path)
    result = bpy.ops.render.render(scene=scene.name, write_still=True)
    require("FINISHED" in result, "strip render failed")
    images = bpy.data.images
    image = images.load(str(path), check_existing=False)
    try:
        image.colorspace_settings.name = "Non-Color"
        require(
            image.is_float and tuple(image.size) == (WIDTH, HEIGHT) and image.channels == 4,
            "expected float RGBA strip",
        )
        pixels = array("f", [0]) * (WIDTH * HEIGHT * 4)
        image.pixels.foreach_get(pixels)
    finally:
        images.remove(image)
    return decode(pixels, reverse)


def run(bpy, dest):
    start = perf_counter()
    require(dest.is_absolute(), "expected absolute destination")
    if os.path.lexists(dest):
        raise FileExistsError(dest)
    path = Path(bpy.data.filepath)
    require(
        bpy.app.version[:2] == (4, 5)
        and bpy.app.background
        and not bpy.app.autoexec_fail
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute
        and bpy.data.is_saved
        and path.suffix.lower() == ".blend",
        "expected saved Blender 4.5 project in background with autoexec disabled",
    )
    source = extract.digest(path)
    scene = bpy.context.scene
    plan = scene.get("leo_source_hash", "")
    require(re.fullmatch("[0-9a-f]{64}", plan), "expected gear plan hash")
    original, shader = production(scene)
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        strip = setup(bpy.data, stack, original)
        ready = perf_counter()
        table, skipped = render_strip(bpy, strip, Path(tmp) / "forward.exr", False)
        midpoint = perf_counter()
        reverse, skipped_reverse = render_strip(bpy, strip, Path(tmp) / "reverse.exr", True)
        done = perf_counter()
    error = max(abs(a - b) for a, b in zip(table, reverse, strict=True))
    require(error <= TOLERANCE, "reverse-axis Fac mismatch")
    require(extract.digest(path) == source, "project changed during bake")
    binary = struct.pack(f"<{WIDTH}f", *table)
    receipt = {
        "source_sha256": source,
        "scene_sha256": plan,
        "script_sha256": extract.digest(Path(__file__)),
        "extract_sha256": extract.digest(Path(extract.__file__)),
        "blender": bpy.app.version_string,
        "shader": shader,
        "table_sha256": hashlib.sha256(binary).hexdigest(),
        "format": "little-endian float32 linear Fac",
        "bins": WIDTH,
        "radius": [0, SPAN],
        "step": STEP,
        "assumptions": [
            "Local X at Y=0, W=(i+0.5)*step in Blender units, no extra scaling",
            "Linear interpolation at radius/step-0.5 with clamped end bins",
            "rough = base + 0.12*(table.sample(radius)-0.5)",
        ],
        "bake": {
            "engine": "Cycles CPU",
            "threads": 3,
            "samples": SAMPLES,
            "seeds": [0, 1],
            "filter": "BOX",
            "rows": HEIGHT,
            "readback": "32-bit ZIP EXR Non-Color, median of center-matched rows",
        },
        "checks": {
            "fac_range": [min(table), max(table)],
            "reverse_max_abs": error,
            "tolerance": TOLERANCE,
            "excluded_pixels": [skipped, skipped_reverse],
        },
        "seconds": {
            "setup": ready - start,
            "forward": midpoint - ready,
            "reverse": done - midpoint,
            "total_before_write": perf_counter() - start,
        },
    }
    payload = json.dumps(receipt, indent=2, allow_nan=False) + "\n"
    dest.mkdir()
    with (dest / "table.bin").open("xb") as stream:
        stream.write(binary)
    with (dest / "receipt.json").open("x", encoding="utf-8") as stream:
        stream.write(payload)


if __name__ == "__main__":
    import bpy

    flags = sys.argv[: sys.argv.index("--")]
    require("--factory-startup" in flags and "--disable-autoexec" in flags, "startup flags")
    (destination,) = sys.argv[len(flags) + 1 :]
    run(bpy, Path(destination))
