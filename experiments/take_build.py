"""Blender bridge. A fixed renderer consumes one JSON plan from a supported family."""

import importlib
import json
import sys
from pathlib import Path

FAMILIES = ("product", "nature", "interaction")


def sweep(scene, facts, direction, brief):
    """Design a still-life scene for the independent, shift-only lens benchmark."""
    import bpy

    scene.frame_set(1)
    camera = scene.camera
    if camera.data.type != "PERSP" or direction not in ("left", "right", "up", "down"):
        raise ValueError("A shift requires a perspective camera and a direction")
    # For this workload the requested geometry and lighting are stationary.
    for collection in (
        bpy.data.objects,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.shape_keys,
        bpy.data.materials,
        bpy.data.worlds,
        bpy.data.meshes,
        bpy.data.curves,
    ):
        for block in collection:
            if block.animation_data:
                block.animation_data_clear()
            nt = getattr(block, "node_tree", None)
            if nt and nt.animation_data:
                nt.animation_data_clear()
    camera.data.sensor_fit = "HORIZONTAL"
    camera.data.dof.use_dof = False
    scene.render.use_motion_blur = False
    composition = importlib.import_module("take_compose")
    legs = composition.route(direction, brief)
    composition.fit(scene, facts, legs, composition.constraints(brief))
    dx, dy = composition.displacement(legs)
    cx, cy = camera.data.shift_x, camera.data.shift_y
    for frame in range(1, 97):
        u = (frame - 1) / 95
        x, y = composition.displacement(legs, u)
        camera.data.shift_x = cx + (x - dx / 2) / 640
        camera.data.shift_y = cy + (y - dy / 2) / 640
        for key in ("shift_x", "shift_y"):
            camera.data.keyframe_insert(data_path=key, frame=frame)
    facts.update(animated=[camera.name], optical_direction=direction, optical_path=list(legs))
    scene.frame_set(1)


def build(job):
    # Blender does not put the script directory on sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from take_format import job_size

    width, height = job_size(job)
    import bpy

    directory = Path(job["dest"])
    family = job["family"]
    if not directory.is_absolute() or directory.exists() or family not in FAMILIES:
        raise ValueError("Unexpected build job")
    directory.mkdir()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, 96
    r = scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = width, height, 100
    r.fps = 24
    r.fps_base = 1
    r.engine = "CYCLES"
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.image_settings.compression = 12
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    grammar = importlib.import_module("take_" + family)
    facts = grammar.build(job["spec"], job["asset"], job["resources"])
    scene = bpy.context.scene
    if not scene.camera or scene.camera.type != "CAMERA":
        raise ValueError("Missing camera")
    if job["sensor"]:
        sweep(scene, facts, job["sensor"], job["spec"]["text"])
    r = scene.render
    scene.view_settings.exposure += job.get("exposure_ev", 0.0)
    r.filepath = "//frame_"
    r.engine = "CYCLES"
    # Builders may reset the raster. Keep their normalized camera framing unchanged.
    r.resolution_x, r.resolution_y, r.resolution_percentage = width, height, 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.fps, r.fps_base = 24, 1
    scene.frame_start, scene.frame_end = 1, 96
    scene.cycles.samples = job["samples"]
    scene.cycles.max_bounces = 7
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 37
    scene.cycles.use_animated_seed = False
    scene.cycles.sample_clamp_indirect = 5
    if job["sensor"]:
        scene.cycles.pixel_filter_type = "BLACKMAN_HARRIS"
        scene.cycles.filter_width = 1.5
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
                area.spaces.active.overlay.show_overlays = False
    # Only the auditable, packed licensed textures may leave this process in a saved project.
    for image in bpy.data.images:
        if image.source == "FILE" and image.users:
            if not image.packed_file or Path(image.filepath).name not in ("wood.jpg", "sky.hdr"):
                raise ValueError("Unexpected texture dependency")
            image.filepath_raw = "//packed/" + Path(image.filepath).name
    facts["hero"] = list(dict.fromkeys(facts["hero"]))
    facts["animated"] = list(dict.fromkeys(facts["animated"]))
    facts["external"] = sorted(set(facts["external"]))
    bpy.ops.wm.save_as_mainfile(
        filepath=str(directory / "shot.blend"), relative_remap=False, check_existing=False
    )
    with (directory / "facts.json").open("x") as f:
        json.dump(facts, f, indent=2, allow_nan=False)


if __name__ == "__main__":
    build(json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text()))
