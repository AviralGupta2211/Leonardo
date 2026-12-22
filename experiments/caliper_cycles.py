"""One persistent Blender process per Direct design. No scene saves."""

import json
import sys
from pathlib import Path
from time import perf_counter

if __package__:
    from . import direct3_cycles
    from .alloy_cycles import digest, write
    from .lathe_schema import require, unique
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import direct3_cycles
    from alloy_cycles import digest, write
    from lathe_schema import require, unique

FRAMES = (1, 48, 96)
CHANGES = {
    "baseline": {},
    "raw8": {"denoise": False},
    "exact8": {"use_adaptive_sampling": False},
    "fast": {"prefilter": "FAST"},
    "balanced": {"quality": "BALANCED"},
    "raw1": {"denoise": False, "samples": 1},
}
# Names on the left match the published Direct settings.
KNOBS = {
    "samples": "samples",
    "use_adaptive_sampling": "use_adaptive_sampling",
    "denoise": "use_denoising",
    "prefilter": "denoising_prefilter",
    "quality": "denoising_quality",
}


def schedule(shot):
    require(shot in ("original", "edit"), "Unknown design")
    routes = tuple(CHANGES)
    if shot == "edit":
        routes = routes[::-1]
    yield "warmup", 48
    for route in routes:
        for frame in FRAMES:
            yield route, frame


def request(direct):
    return {
        "source": {key: direct[key] for key in ("shot", "project", "scene_sha256")},
        "frames": list(FRAMES),
        "order": [list(pair) for pair in schedule(direct["shot"])],
        "changes": CHANGES,
    }


def apply(cycles, baseline, route):
    # Restore every varying field, including those inactive on the last route.
    target = baseline | CHANGES["baseline" if route == "warmup" else route]
    for key, prop in KNOBS.items():
        if getattr(cycles, prop) != target[key]:
            setattr(cycles, prop, target[key])


def observe(bpy):
    scene, layer = bpy.context.scene, bpy.context.view_layer
    c, r = scene.cycles, scene.render
    prefs = bpy.context.preferences.addons["cycles"].preferences
    return {
        **{key: getattr(c, prop) for key, prop in KNOBS.items()},
        "blender": bpy.app.version_string,
        "preset": scene["forge_preset"],
        "meshes": sum(obj.type == "MESH" for obj in scene.objects),
        "bounces": {key: getattr(c, key) for key in direct3_cycles.alloy_cycles.BOUNCES},
        "camera": scene.camera.name,
        "fps": r.fps,
        "fps_base": r.fps_base,
        "device": c.device,
        "compute_device_type": prefs.compute_device_type,
        "devices": [d.name for d in prefs.devices if d.use],
        "seed": c.seed,
        "use_animated_seed": c.use_animated_seed,
        "sampling_pattern": c.sampling_pattern,
        "threshold": c.adaptive_threshold,
        "adaptive_min_samples": c.adaptive_min_samples,
        "time_limit": c.time_limit,
        "use_sample_subset": c.use_sample_subset,
        "use_layer_samples": c.use_layer_samples,
        "layer_samples": layer.samples,
        "layer_denoise": layer.cycles.use_denoising,
        "store_passes": layer.cycles.denoising_store_passes,
        "denoiser": c.denoiser,
        "denoising_use_gpu": c.denoising_use_gpu,
        "guides": c.denoising_input_passes,
        "pixel_filter_type": c.pixel_filter_type,
        "engine": r.engine,
        "use_persistent_data": r.use_persistent_data,
        "size": [r.resolution_x, r.resolution_y],
        "resolution_percentage": r.resolution_percentage,
        "use_border": r.use_border,
        "dither_intensity": r.dither_intensity,
        "format": r.image_settings.file_format,
        "color_depth": r.image_settings.color_depth,
        "color_mode": r.image_settings.color_mode,
        "view": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
    }


def hardware(bpy):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    # Same capability bits as CyclesPreferences.draw_impl and has_oidn_gpu_devices.
    return {
        "build": bpy.app.build_hash.decode(),
        "metalrt": getattr(prefs, "metalrt", None),
        "kernel_optimization_level": getattr(prefs, "kernel_optimization_level", None),
        "metal_devices": [
            {"name": d[0], "hardware_rt_supported": bool(d[4]), "oidn_supported": bool(d[5])}
            for d in prefs.get_device_list("METAL")
            if d[1] == "METAL" and prefs.find_existing_device_entry(d).use
        ],
    }


def render(bpy, folder):
    job = json.loads((folder / "job.json").read_bytes(), object_pairs_hook=unique)
    require(job == request(job["source"]), "Unexpected Caliper job")
    baseline = direct3_cycles.configure(bpy, direct3_cycles.native_job(job["source"]))
    scene = bpy.context.scene
    writes = []
    report = {"job": job, "direct_settings": baseline, "hardware": hardware(bpy), "writes": writes}
    for route, frame in job["order"]:
        path = folder / f"{route}-{frame}.tga"
        require(not path.exists() and not path.is_symlink(), "Existing exposure")
        apply(scene.cycles, baseline, route)
        print(f"\nCALIPER {path.name}", flush=True)
        start = perf_counter()
        scene.frame_set(frame)
        scene.render.filepath = str(path)
        submit = perf_counter()
        status = bpy.ops.render.render(write_still=True)
        end = perf_counter()
        require("FINISHED" in status and scene.frame_current == frame, "Render failed")
        writes.append(
            {
                "route": route,
                "frame": frame,
                "settings": observe(bpy),
                "pose": direct3_cycles.interval_stage.state(scene),
                "seconds": end - start,
                "render_write_s": end - submit,
                "sha256": digest(path),
            }
        )
    write(folder / "worker.json", report)


if __name__ == "__main__":
    import bpy

    render(bpy, Path(sys.argv[sys.argv.index("--") + 1]))
