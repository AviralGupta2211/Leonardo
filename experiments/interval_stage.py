"""Blender 4.5 worker. Run through experiments.interval_run on a fresh directory."""

import hashlib
import json
import math
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

if __package__:
    from . import (
        alloy_cycles,
        gear_studio,
        interval_film,
        interval_plan,
        lumen_bounds,
        rescue_cycles,
    )
    from .lathe_oidn import Denoiser
    from .lathe_schema import require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import alloy_cycles
    import gear_studio
    import interval_film
    import interval_plan
    import lumen_bounds
    import rescue_cycles
    from lathe_oidn import Denoiser
    from lathe_schema import require


# Dyadic radiance keeps accumulation of constant miss paths exact at the
# development sample counts. The pass perimeter still has to agree bitwise.
SKY = (3 / 64, 4 / 64, 6 / 64)
STAGE = "Interval | Demonstrator"


def camera_pose(frame, width):
    """A physical arc and push-in plus a shift from left to right in the film."""
    t = (frame - 1) / 95
    u = t * t * (3 - 2 * t)
    az, el = 0.52 - 0.68 * u, 0.52 + 0.24 * u
    target = (0, 0, -0.18)
    radius = (3.75 - 0.62 * u) * max(width, 4.22)
    xy = radius * math.cos(el)
    eye = xy * math.sin(az), -xy * math.cos(az), radius * math.sin(el) + target[2]
    return eye, target, 0.166 - 0.313 * u


def build(bpy, job, dest):
    scene = bpy.context.scene
    require(
        scene.get("forge_preset") == "hero"
        and scene.get("leo_source_hash") == job["scene_sha256"]
        and scene.camera.name == "Track"
        and scene.render.engine == "CYCLES"
        and scene.world
        and not scene.world.use_nodes,
        "Expected an audited Forge hero",
    )
    # All the gears, materials, poses, studio light animation and bounce
    # settings survive. The former 80-unit receiver must not be clipped.
    plan = json.loads(scene["leo_source"])
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"] + 0.86
    scene.name = STAGE
    scene["interval_source"] = job["project"]
    scene.world.color = SKY
    for obj in scene.objects:
        if obj.type == "LIGHT":
            obj.visible_camera = False
    table = scene.objects["Studio tabletop"]
    slate = table.data.materials[0]
    bpy.data.objects.remove(table, do_unlink=True)
    gold = gear_studio.metal("Satin copper", (0.66, 0.32, 0.115), 0.88, 0.27)
    navy = gear_studio.metal("Ink enamel", (0.012, 0.029, 0.053), 0.4, 0.26)
    gear_studio.slab("Slate stage", (0, 0, -0.4932), (width, 2.55, 0.146), 0.054, slate)
    gear_studio.slab("Copper reveal", (0, 0, -0.581), (width - 0.12, 2.43, 0.029), 0.009, gold)
    gear_studio.slab("Recessed foot", (0, 0, -0.663), (width - 0.18, 2.37, 0.134), 0.04, navy)
    camera = scene.camera
    camera.animation_data_clear()
    for frame in range(1, 97):
        eye, focus, shift = camera_pose(frame, width)
        camera.location = eye
        gear_studio.look_at(camera, focus)
        camera.data.shift_x = shift
        for prop in ("location", "rotation_euler"):
            camera.keyframe_insert(data_path=prop, frame=frame)
        camera.data.keyframe_insert(data_path="shift_x", frame=frame)
    scene.frame_set(1)
    path = dest / "interval.blend"
    require(not os.path.lexists(path), "Project exists")
    status = bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
    require("FINISHED" in status, "Could not save demonstrator")
    return {"derived": alloy_cycles.digest(path), "blender": bpy.app.version_string}


def support(scene, graph, size):
    """Bound projected evaluated local boxes, including every single receiver.

    For positive clip w, projective interpolation is convex after reweighting
    by w. A box's eight corners therefore suffice. Fall back on uncertain
    depth or missing bounds. Reject changes to the closed scene contract.
    """
    w, h = size
    full = 0, 0, w, h
    r = scene.render
    camera = scene.camera.evaluated_get(graph)
    require(
        graph.scene == scene
        and graph.mode == "VIEWPORT"
        and not scene.background_set
        and not scene.use_nodes
        and (scene.sequence_editor is None or not scene.sequence_editor.strips)
        and not r.use_motion_blur
        and not r.use_multiview
        and not r.use_freestyle
        and not r.film_transparent
        and scene.cycles.pixel_filter_type == "BOX"
        and camera.is_evaluated
        and camera.data.type == "PERSP"
        and not camera.data.dof.use_dof
        and tuple(scene.world.color) == SKY
        and not scene.world.use_nodes
        and not graph.view_layer.material_override
        and not any(item.is_instance for item in graph.object_instances),
        "Unsupported studio, camera or post effect",
    )
    projection = camera.calc_matrix_camera(
        graph, x=w, y=h, scale_x=r.pixel_aspect_x, scale_y=r.pixel_aspect_y
    )
    clip = projection @ camera.matrix_world.normalized().inverted()
    boxes = []
    for source in scene.objects:
        obj = source.evaluated_get(graph)
        require(
            obj.is_evaluated
            and source.visible_get(view_layer=graph.view_layer)
            and not source.hide_render
            and not obj.hide_render
            and not obj.is_instancer
            and obj.instance_type == "NONE"
            and not obj.particle_systems,
            "Expected visible non-instanced objects",
        )
        if obj.type == "CAMERA":
            continue
        if obj.type == "LIGHT":
            require(not obj.visible_camera and obj.data.type == "AREA", "Unexpected emitter")
            continue
        require(
            obj.type == "MESH"
            and obj.mode == "OBJECT"
            and all(
                m.type in {"BEVEL", "WEIGHTED_NORMAL"} and m.show_viewport and m.show_render
                for m in obj.modifiers
            ),
            "Unsupported geometry",
        )
        for slot in obj.material_slots:
            lumen_bounds._check_shader(slot.material)
        corners = [tuple(v) for v in obj.bound_box]
        if len(set(corners)) <= 1:
            return full
        matrix = clip @ obj.matrix_world
        a, b, c, d = matrix[3]
        if not all(a * x + b * y + c * z + d > camera.data.clip_start for x, y, z in corners):
            return full
        boxes.append((matrix, corners))
    left, bottom, right, top = lumen_bounds._bounds(
        boxes, camera.data.clip_start, w, h, interval_plan.PAD
    )
    if left == 0 or bottom == 0 or right == w or top == h:
        return full
    return left, h - top, right, h - bottom


def set_border(render, rect, size):
    render.use_border = render.use_crop_to_border = tuple(rect) != (0, 0, *size)
    if render.use_border:
        x0, y0, x1, y1 = rescue_cycles.border(rect, *size)
        # Setting the new minimum first can clamp against the old maximum.
        render.border_min_x = render.border_min_y = 0.0
        render.border_max_x, render.border_max_y = x1, y1
        render.border_min_x, render.border_min_y = x0, y0


def state(scene):
    """Independent motion witnesses on the actual rendered frames."""
    key = scene.objects["Key"]
    return {
        "eye": list(scene.camera.matrix_world.translation),
        "key": [*key.matrix_world.translation, key.data.energy],
        "angle": scene.objects["driver"].rotation_euler.z,
    }


def render(bpy, job, dest):
    scene = bpy.context.scene
    require(scene.name == STAGE and scene.get("interval_source") == job["parent"], "Wrong stage")
    settings = alloy_cycles.configure(bpy, job)
    r, c = scene.render, scene.cycles
    size, mode, frames = job["size"], job["mode"], job["frames"]
    require([r.resolution_x, r.resolution_y] == size, "Unexpected film dimensions")
    native = mode == "native"
    layer = bpy.context.view_layer
    if not native:
        c.use_denoising = False
        layer.cycles.denoising_store_passes = True
    settings.update(
        denoise=c.use_denoising,
        auxiliary=layer.cycles.denoising_store_passes,
        sampling_pattern=c.sampling_pattern,
        prefilter=c.denoising_prefilter if native else None,
        threshold=c.adaptive_threshold if c.use_adaptive_sampling else 0,
    )
    start = perf_counter()
    bounds = []
    if mode in {"full", "native"}:
        bounds = [(0, 0, *size)] * len(frames)
    else:
        for frame in frames:
            scene.frame_set(frame)
            bounds.append(support(scene, bpy.context.evaluated_depsgraph_get(), size))
    windows = interval_plan.plan(mode, size, bounds, job["penalty"])
    plan_s = perf_counter() - start
    writes, sky = [], {}
    with TemporaryDirectory(dir=dest) as folder, ExitStack() as stack:
        if not native:
            library = Path(job["oidn"])
            require(alloy_cycles.digest(library) == job["oidn_sha256"], "OIDN changed")
            denoiser = stack.enter_context(Denoiser(library, *size, guides=True))
            image = bpy.data.images.new("Interval", *size, float_buffer=True)
            stack.callback(bpy.data.images.remove, image)
        for frame, bound, rect in zip(frames, bounds, windows, strict=True):
            tick = perf_counter()
            scene.frame_set(frame)
            set_border(r, rect, size)
            png = Path(folder) / f"frame_{frame:04d}.png"
            exr = png.with_suffix(".exr")
            fmt = r.image_settings
            if not native:
                fmt.file_format = "OPEN_EXR_MULTILAYER"
                fmt.color_mode, fmt.color_depth, fmt.exr_codec = "RGBA", "32", "NONE"
            r.filepath = str(png if native else exr)
            require("FINISHED" in bpy.ops.render.render(write_still=True), "Cycles failed")
            traced = perf_counter()
            row = {
                "frame": frame,
                "bound": bound,
                "rect": rect,
                "pose": state(scene),
                "render_write_s": traced - tick,
            }
            if not native:
                raw = interval_film.read_passes(exr, interval_plan.dimensions(rect), layer.name)
                exr.unlink()  # Private, single-use scratch in this invocation's temporary directory.
                passes, row["linear"], sky = interval_film.assemble(raw, rect, size, sky)
                del raw
                assembled = perf_counter()
                filtered = denoiser.filter(*passes)
                del passes
                row["filtered"] = hashlib.sha256(filtered).hexdigest()
                row["assemble_s"] = assembled - traced
                row["oidn_s"] = perf_counter() - assembled
                fmt.file_format, fmt.color_depth, fmt.color_mode = "PNG", "8", "RGB"
                fmt.compression = 10
                interval_film.save_display(image, scene, filtered, png)
                del filtered
            rescue_cycles.check_png(png, (0, 0, *size))
            os.link(png, dest / png.name)
            row["seconds"] = perf_counter() - tick
            writes.append(row)
    return {
        "settings": settings,
        "plan_s": plan_s,
        "writes": writes,
        "sky": {name: value.hex() for name, value in sky.items()},
    }


def main():
    import bpy

    job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_bytes())
    dest = Path(job.pop("dest"))
    require(bpy.app.version[:2] == (4, 5), "Requires Blender 4.5")
    require(alloy_cycles.digest(Path(bpy.data.filepath)) == job["project"], "Changed blend")
    run = build if job["mode"] == "build" else render
    result = run(bpy, job, dest)
    alloy_cycles.write(dest / "worker.json", {"job": job, **result})


if __name__ == "__main__":
    main()
