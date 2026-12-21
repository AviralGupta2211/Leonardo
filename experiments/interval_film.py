"""Lossless linear film assembly for Interval's opaque, constant-world studio.

Only EXR I/O and display conversion need Blender's Python. The reconstruction
itself works on packed RGB float32 rows. No resampling, feathering or rounding.
"""

import hashlib
import math
import struct

PASSES = {"Combined": "RGB", "Denoising Albedo": "RGB", "Denoising Normal": "XYZ"}
PIXEL = struct.Struct("=3f")


def channels(names, layer, label):
    return [names.index(f"{layer}.{label}.{c}") for c in PASSES[label]]


def read_passes(path, size, layer):
    """Cycles multilayer EXR channels can be reordered by the EXR reader."""
    import numpy as np
    import OpenImageIO as oiio

    source = oiio.ImageInput.open(str(path))
    if source is None:
        raise ValueError(f"Cannot read {path}")
    try:
        spec = source.spec()
        if (
            (spec.width, spec.height) != tuple(size)
            or str(spec.format) != "float"
            or any(str(t) != "float" for t in spec.channelformats)
        ):
            raise ValueError("Expected a 32-bit float crop at the planned resolution")
        names = list(spec.channelnames)
        data = source.read_image()
    finally:
        source.close()
    if data is None or data.dtype != np.float32:
        raise ValueError("Invalid Cycles film")
    if not np.all(data[:, :, names.index(f"{layer}.Combined.A")] == 1):
        raise ValueError("Expected an opaque studio")
    passes = {}
    for label in PASSES:
        # Ignore unused passes, e.g. depth on a primary miss can be infinite.
        rgb = np.take(data, channels(names, layer, label), axis=2)
        if not np.isfinite(rgb).all():
            raise ValueError(f"Nonfinite {label} pass")
        passes[label] = rgb.tobytes()
    return passes


def rebuild(pixels, rect, size, miss=None):
    """Reconstruct from *this* exposure and one invariant sky sample.

    Require a clear perimeter even on the full control. The generated camera
    keeps all geometry inside the gate. An unsupported projection can still
    trace a full frame. Never copy foreground from a previous pose.
    """
    w, h = size
    x, y, right, bottom = rect
    stride = PIXEL.size
    row = stride * (right - x)
    if not (0 <= x < right <= w and 0 <= y < bottom <= h and len(pixels) == row * (bottom - y)):
        raise ValueError("Wrong film size")
    if miss is None:
        miss = pixels[:stride]
    if len(miss) != stride or not all(map(math.isfinite, PIXEL.unpack(miss))):
        raise ValueError("Invalid sky value")
    guard = miss * (right - x)
    if pixels[:row] != guard or pixels[-row:] != guard:
        raise ValueError("Nonuniform horizontal guard")
    for i in range(0, len(pixels), row):
        if pixels[i : i + stride] != miss or pixels[i + row - stride : i + row] != miss:
            raise ValueError("Nonuniform vertical guard")
    if (x, y, right, bottom) == (0, 0, w, h):
        return pixels, miss
    film = bytearray(miss) * (w * h)
    for j, start in enumerate(range(0, len(pixels), row), y):
        offset = stride * (w * j + x)
        film[offset : offset + row] = pixels[start : start + row]
    return bytes(film), miss


def assemble(passes, rect, size, sky):
    """Capture the sky once from a real guard sample, validate it at every pose."""
    if set(passes) != set(PASSES) or (sky and set(sky) != set(PASSES)):
        raise ValueError("Missing denoising inputs")
    packed, hashes, samples = [], {}, {}
    for label in PASSES:
        try:
            data, samples[label] = rebuild(passes[label], rect, size, sky.get(label))
        except ValueError as error:
            raise ValueError(f"{label} at {rect}: {error}") from error
        packed.append(data)
        hashes[label] = hashlib.sha256(data).hexdigest()
    return packed, hashes, samples


def save_display(image, scene, data, path):
    """Use the scene's actual AgX transform. OIIO and Blender number rows oppositely."""
    import numpy as np

    width, height = image.size
    rgb = np.frombuffer(data, dtype=np.float32).reshape(height, width, 3)
    if not np.isfinite(rgb).all():
        raise ValueError("Nonfinite OIDN output")
    rgba = np.empty((height, width, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb[::-1]
    rgba[:, :, 3] = 1
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.save_render(str(path), scene=scene)
