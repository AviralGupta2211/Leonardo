"""Seven stationary light responses for the locked, four-second product shot.

The caller saves the keyed project first. Only the disposable worker removes
the strip keys. All other transport, including the base fill, must stay fixed.
"""

import hashlib
import math
import time
from pathlib import Path

_STRIPS = 7
_FRAMES = 96
_SIGMA = 0.82
_LINEAR = "Linear Rec.709"


def weights(frame: int) -> tuple[float, ...]:
    """Normalized strip powers in left-to-right order, inclusive frames 1..96."""
    if type(frame) is not int or not 1 <= frame <= _FRAMES:
        raise ValueError("Expected an integer frame in 1..96")
    center = (_STRIPS - 1) * (frame - 1) / (_FRAMES - 1)
    powers = tuple(math.exp(-0.5 * ((j - center) / _SIGMA) ** 2) for j in range(_STRIPS))
    total = math.fsum(powers)
    return tuple(power / total for power in powers)


def _validate(scene, strips, energy):
    if type(energy) not in (float, int) or not 0 < energy < math.inf:
        raise ValueError("Expected positive finite strip energy")
    lights = tuple(getattr(strip, "data", strip) for strip in strips)
    if (
        len(lights) != _STRIPS
        or any(getattr(light, "type", None) != "AREA" for light in lights)
        or len(set(lights)) != _STRIPS
    ):
        raise ValueError("Expected seven independent area lights")

    render = scene.render
    if (scene.frame_start, scene.frame_end, scene.frame_step) != (1, _FRAMES, 1) or (
        render.fps != 24 * render.fps_base
    ):
        raise ValueError("Expected frames 1..96 at 24 fps")
    width = render.resolution_x * render.resolution_percentage // 100
    height = render.resolution_y * render.resolution_percentage // 100
    if (width, height) not in {(640, 360), (1280, 720)} or render.use_border:
        raise ValueError("Expected a full 640x360 or 1280x720 frame")
    if render.engine != "CYCLES" or scene.view_settings.view_transform != "AgX":
        raise ValueError("Expected Cycles with AgX")
    if not scene.camera or scene.camera.data.type != "ORTHO":
        raise ValueError("Expected a locked orthographic camera")
    if render.use_motion_blur or scene.use_nodes:
        raise ValueError("Motion blur and compositing preclude strip reuse")

    fixed = {scene, scene.world}
    bound = []
    for obj in scene.objects:
        fixed.add(obj)
        if obj.data in lights:
            bound.append(obj.data)
            fixed.add(getattr(obj.data, "node_tree", None))
        else:
            fixed.add(obj.data)
            fixed.add(getattr(obj.data, "shape_keys", None))
        fixed.update(slot.material for slot in obj.material_slots)
    if len(bound) != _STRIPS or set(bound) != set(lights):
        raise ValueError("Each strip must belong to exactly one scene object")
    for block in fixed:
        tree = getattr(block, "node_tree", None)
        if (block and block.animation_data) or (tree and tree.animation_data):
            raise ValueError("Only strip energy may be animated")
    for light in lights:
        track = light.animation_data
        if track and (
            track.drivers
            or track.nla_tracks
            or (track.action and any(f.data_path != "energy" for f in track.action.fcurves))
        ):
            raise ValueError("Only strip energy may be animated")
    return lights, width, height


def _read_response(images, path, size, buffer):
    image = images.load(str(path), check_existing=False)
    try:
        if not image.is_float or image.colorspace_settings.name != _LINEAR:
            raise ValueError(f"Expected float {_LINEAR} EXR at {path}")
        if tuple(image.size) != size or image.channels != 4:
            raise ValueError(f"Unexpected EXR dimensions or channels at {path}")
        image.pixels.foreach_get(buffer)
    finally:
        images.remove(image)


def synthesize(scene, strips, energy, root: Path) -> dict:
    """Render one full-power EXR per strip and save 96 scene-managed RGB PNGs.

    Supply seven area objects or light datablocks in increasing reflection x.
    The scene stays at frame one throughout. Never save this session again.
    """
    started = time.perf_counter()
    lights, width, height = _validate(scene, strips, energy)
    root = root.resolve()
    frames, basis = root / "frames", root / "basis"
    if frames.is_symlink() or any(frames.iterdir()):
        raise FileExistsError("Expected an empty frames directory")
    if basis.is_symlink() or (basis.exists() and any(basis.iterdir())):
        raise FileExistsError("Expected a fresh basis directory")

    import bpy
    import numpy as np

    basis.mkdir(exist_ok=True)
    for light in lights:
        light.animation_data_clear()
    scene.frame_set(1)
    render = scene.render
    settings = render.image_settings
    settings.file_format = "OPEN_EXR"
    settings.color_mode = "RGBA"
    settings.color_depth = "32"
    settings.exr_codec = "ZIP"
    settings.color_management = "OVERRIDE"
    settings.linear_colorspace_settings.name = _LINEAR

    images = bpy.data.images
    samples = width * height * 4
    responses = np.empty((_STRIPS, samples), dtype=np.float32)
    finite = np.empty(samples, dtype=np.bool_)
    hashes = {}
    basis_bytes = 0
    render_s = 0.0
    for j, response in enumerate(responses):
        for k, light in enumerate(lights):
            light.energy = energy if j == k else 0.0
        path = basis / f"strip_{j:02d}.exr"
        render.filepath = str(path)
        before = time.perf_counter()
        result = bpy.ops.render.render(scene=scene.name, write_still=True)
        render_s += time.perf_counter() - before
        if "FINISHED" not in result:
            raise RuntimeError(f"Strip {j} render failed")
        _read_response(images, path, (width, height), response)
        if not np.isfinite(response, out=finite).all():
            raise ValueError(f"Nonfinite EXR pixels in strip {j}")
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        hashes[path.relative_to(root).as_posix()] = digest
        basis_bytes += path.stat().st_size

    ready = time.perf_counter()
    settings.file_format = "PNG"
    settings.color_mode = "RGB"
    settings.color_depth = "8"
    settings.color_management = "FOLLOW_SCENE"
    mixed = np.empty(samples, dtype=np.float32)
    frames_bytes = 0
    output = images.new("Strip mixture", width, height, alpha=True, float_buffer=True)
    try:
        output.colorspace_settings.name = _LINEAR
        for frame in range(1, _FRAMES + 1):
            # Each row includes the fill. Unit-sum weights reproduce it once.
            powers = np.asarray(weights(frame), dtype=np.float32)
            np.dot(powers, responses, out=mixed)
            if not np.isfinite(mixed, out=finite).all():
                raise ValueError(f"Nonfinite linear mixture at frame {frame}")
            output.pixels.foreach_set(mixed)
            output.update()
            path = frames / f"frame_{frame:04d}.png"
            output.save_render(filepath=str(path), scene=scene)
            frames_bytes += path.stat().st_size
    finally:
        images.remove(output)
    finished = time.perf_counter()
    return {
        "basis_count": len(hashes),
        "frame_count": _FRAMES,
        "width": width,
        "height": height,
        "energy": energy,
        "sigma": _SIGMA,
        "color_space": _LINEAR,
        "source_sha256": hashes,
        "basis_bytes": basis_bytes,
        "frames_bytes": frames_bytes,
        "basis_render_s": render_s,
        "basis_s": ready - started,
        "synthesis_s": finished - ready,
        "total_s": finished - started,
    }
