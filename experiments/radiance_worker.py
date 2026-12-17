"""One exposure experiment per fresh Blender 4.5 process.

The host loads the trusted Studio shot with --disable-autoexec before running
this script with -- job.json. Only the host compares the resulting sequences.
"""

import hashlib
import json
import math
import struct
import sys
import time
from pathlib import Path


def parse_job(job, count):
    if not isinstance(job, dict) or set(job) != {"mode", "device", "root", "cache", "exposures"}:
        raise ValueError("Expected mode, device, root, cache and exposures")
    mode, device = job["mode"], job["device"]
    if mode not in ("capture", "full", "replay") or device not in ("CPU", "METAL"):
        raise ValueError("Unknown mode or device")
    for field in ("root", "cache"):
        if not isinstance(job[field], str) or not Path(job[field]).is_absolute():
            raise ValueError(f"Expected an absolute {field} directory")
    values = job["exposures"]
    if not isinstance(values, list) or len(values) != count or count < 1:
        raise ValueError("Expected one exposure per frame")
    if any(type(ev) not in (int, float) or not -32 <= ev <= 32 for ev in values):
        raise ValueError("Expected finite Blender exposures in [-32, 32]")
    curve = [0.0] * count if mode == "capture" else [float(ev) for ev in values]
    return mode, device, Path(job["root"]), Path(job["cache"]), curve


def check_scene(scene):
    render = scene.render
    fmt = render.image_settings
    if scene.frame_start != 1 or scene.frame_step != 1 or scene.frame_end < 1:
        raise ValueError("Expected consecutive frames starting at 1")
    size = (render.resolution_x, render.resolution_y)
    if min(size) <= 0 or render.resolution_percentage != 100 or render.use_border:
        raise ValueError("Expected a positive full-frame resolution at 100%")
    if (
        render.engine != "CYCLES"
        or not scene.camera
        or scene.use_nodes
        or (scene.sequence_editor and len(scene.sequence_editor.strips))
        or render.use_multiview
    ):
        raise ValueError("Expected a single-view Cycles camera shot without compositing")
    output = (fmt.file_format, fmt.color_mode, fmt.color_depth)
    if render.film_transparent or output != ("PNG", "RGB", "8"):
        raise ValueError("Expected opaque 8-bit RGB PNG output")
    if scene.view_settings.view_transform != "AgX" or fmt.color_management != "FOLLOW_SCENE":
        raise ValueError("Expected scene-managed AgX output")
    return size


def configure_device(bpy, scene, device):
    if device == "CPU":
        scene.cycles.device = "CPU"
        return "CPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    for entry in prefs.devices:
        entry.use = entry.type == "METAL"
    names = ", ".join(entry.name for entry in prefs.devices if entry.use)
    if not names:
        raise RuntimeError("Requested Metal device unavailable")
    scene.cycles.device = "GPU"
    return names


def set_frame(scene, number, expected):
    scene.frame_set(number)
    actual = scene.view_settings.exposure
    # Blender stores the keyed values as single-precision floats.
    if not math.isclose(actual, expected, rel_tol=1e-7, abs_tol=1e-6):
        raise ValueError(f"Frame {number} evaluated to {actual} EV, expected {expected}")
    return actual


def save_shot(bpy, scene, root, curve):
    for number, ev in enumerate(curve, 1):
        scene.view_settings.exposure = ev
        if not scene.keyframe_insert(data_path="view_settings.exposure", frame=number):
            raise RuntimeError(f"Could not key exposure at frame {number}")
    set_frame(scene, 1, curve[0])
    scene.render.filepath = "//frames/frame_"
    path = root / "shot.blend"
    status = bpy.ops.wm.save_as_mainfile(filepath=str(path), relative_remap=False)
    if "FINISHED" not in status or not path.stat().st_size:
        raise RuntimeError("Could not save the editable shot")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cache_digests(capture, source_sha256, size, count, version):
    if (
        not isinstance(capture, dict)
        or capture.get("mode") != "capture"
        or capture.get("source_sha256") != source_sha256
        or capture.get("version") != version
        or (capture.get("width"), capture.get("height")) != size
        or capture.get("frames") != count
        or capture.get("traced_frames") != count
        or capture.get("exposures") != [0.0] * count
    ):
        raise ValueError("Expected a completed capture of this source, version and raster")
    digests = capture.get("linear_sha256")
    if not isinstance(digests, list) or len(digests) != count:
        raise ValueError("Incomplete EXR sequence")
    return digests


def save_linear(scene, result, path):
    # Render Result belongs to this scene. Change its output format only after
    # the normal still and editable project have been saved.
    fmt = scene.render.image_settings
    codec = fmt.exr_codec
    try:
        fmt.file_format = "OPEN_EXR"
        fmt.color_mode = "RGB"
        fmt.color_depth = "32"
        fmt.exr_codec = "ZIP"
        result.save_render(filepath=str(path), scene=scene)
    finally:
        fmt.exr_codec = codec
        fmt.file_format = "PNG"
        fmt.color_mode = "RGB"
        fmt.color_depth = "8"
    if not path.stat().st_size:
        raise RuntimeError(f"Empty EXR {path}")
    return sha256(path)


def replay_frame(images, scene, path, digest, size, png):
    if sha256(path) != digest:
        raise ValueError(f"EXR differs from capture at {path}")
    image = images.load(str(path), check_existing=False)
    try:
        if (
            tuple(image.size) != size
            or not image.is_float
            or image.file_format != "OPEN_EXR"
            or image.colorspace_settings.name != "Linear Rec.709"
        ):
            raise ValueError(f"Expected a scene-linear float EXR of size {size} at {path}")
        image.save_render(filepath=str(png), scene=scene)
    finally:
        images.remove(image)


def check_png(path, size):
    with path.open("rb") as stream:
        header = stream.read(26)
    # PNG signature, IHDR length and type, width, height, bit depth and RGB color type.
    if header != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">IIBB", *size, 8, 2):
        raise ValueError(f"Unexpected PNG format or dimensions at {path}")


def render_sequence(bpy, mode, root, cache, curve, size, digests):
    scene = bpy.context.scene
    observed, linear = [], []
    traced = 0
    for number, ev in enumerate(curve, 1):
        observed.append(set_frame(scene, number, ev))
        stem = f"frame_{number:04d}"
        png = root / "frames" / f"{stem}.png"
        if mode == "replay":
            exr = cache / "linear" / f"{stem}.exr"
            replay_frame(bpy.data.images, scene, exr, digests[number - 1], size, png)
        else:
            scene.render.filepath = str(png)
            if "FINISHED" not in bpy.ops.render.render(write_still=True):
                raise RuntimeError(f"Render failed at frame {number}")
            traced += 1
            if mode == "capture":
                exr = root / "linear" / f"{stem}.exr"
                linear.append(save_linear(scene, bpy.data.images["Render Result"], exr))
        check_png(png, size)
    return observed, traced, linear


def run(bpy, job):
    start = time.perf_counter()
    source = Path(bpy.data.filepath)
    if bpy.app.version[:2] != (4, 5) or source.name != "shot.blend" or not source.is_file():
        raise ValueError("Load the original Studio shot.blend in Blender 4.5")
    scene = bpy.context.scene
    size = check_scene(scene)
    mode, device, root, cache, curve = parse_job(job, scene.frame_end)
    if not root.is_dir() or any(root.iterdir()):
        raise ValueError("Expected a fresh empty output directory")
    if (root.resolve() == cache.resolve()) != (mode == "capture"):
        raise ValueError("Only capture should use its output directory as the cache")
    source_hash = sha256(source)
    version = bpy.app.version_string
    digests = []
    if mode == "replay":
        capture = json.loads((cache / "worker.json").read_text())
        digests = cache_digests(capture, source_hash, size, len(curve), version)

    (root / "frames").mkdir()
    if mode == "capture":
        (root / "linear").mkdir()
    save_shot(bpy, scene, root, curve)
    # A runtime device override must not change the editable scene on disk.
    device_name = configure_device(bpy, scene, device)

    ready = time.perf_counter()
    observed, traced, linear = render_sequence(bpy, mode, root, cache, curve, size, digests)
    finish = time.perf_counter()
    report = {
        "mode": mode,
        "frames": len(observed),
        "exposures": observed,
        "render_s": finish - ready,
        "setup_s": ready - start,
        "traced_frames": traced,
        "version": version,
        "device": device,
        "device_name": device_name,
        "source_sha256": source_hash,
        "width": size[0],
        "height": size[1],
        "engine": scene.render.engine,
        "samples": scene.cycles.samples,
        "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "gamma": scene.view_settings.gamma,
        "display_device": scene.display_settings.display_device,
    }
    if mode == "capture":
        report["linear_sha256"] = linear
    with (root / "worker.json").open("x") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")


def main():
    import bpy

    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(args) != 1:
        raise ValueError("Expected -- job.json")
    run(bpy, json.loads(Path(args[0]).read_text()))


if __name__ == "__main__":
    main()
