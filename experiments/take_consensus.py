"""Reference-free, one-axis reconstruction from quarter phases and/or a 2x plate."""

import math

import numpy as np
from PIL import Image


def _load(path, size):
    with Image.open(path, formats=["PNG"]) as im:
        if im.size != size or im.mode != "RGB" or im.is_animated or "transparency" in im.info:
            raise ValueError("Expected a single opaque RGB capture of the right size")
        return np.asarray(im, dtype=np.float32)


def _expand(codes, bend):
    return codes / (1 - (bend / 255) * codes)


def _compress(light, bend):
    return light / (1 + (bend / 255) * light)


def _kernel(position, sigma, radius):
    """Unit-mass Gaussian centered at a continuous lattice coordinate."""
    start = math.floor(position) - radius + 1
    taps = range(start, start + 2 * radius)
    weights = [math.exp(-0.5 * ((i - position) / sigma) ** 2) for i in taps]
    total = sum(weights)
    return [(i, w / total) for i, w in zip(taps, weights)]


def _average(terms):
    it = iter(terms)
    result = next(it)
    for term in it:
        result += term
    return result


def _bank(source, axis, fixed):
    # The moving dimension is first. Keep the four interlaced planes contiguous.
    planes = []
    for i in range(4):
        im = _load(source / f"phase_{i}.png", (768, 488))
        view = im.swapaxes(0, 1 - axis)[:, 64 : 64 + fixed]
        planes.append(_expand(np.ascontiguousarray(view), 0.95))
    return planes


def _phase_frame(planes, shift, length):
    def terms():
        for site, weight in _kernel(4 * shift, 4 * 0.30, 5):
            step, phase = divmod(site, 4)
            first = 64 + step
            yield planes[phase][first : first + length] * weight

    codes = _compress(_average(terms()), 0.95)
    # No phase diversity on the fixed axis. Suppress single-pixel noise
    # but restore some detail from the wider footprint.
    out = codes.copy()
    fixed = codes.swapaxes(0, 1)
    dest = out.swapaxes(0, 1)
    _flux(fixed, dest, 1, 16, 0.25)
    _flux(fixed, dest, 2, 16, -0.125)
    return np.clip(out, 0, 255)


def _flux(values, out, stride, scale, rate):
    """Accumulate symmetric bounded updates, with zero flux at the border."""
    delta = values[stride:] - values[:-stride]
    flow = rate * delta / (1 + (delta / scale) ** 2)
    out[:-stride] += flow
    out[stride:] -= flow


def _finish(codes):
    # Limit high-frequency variation along the moving dimension.
    out = codes.copy()
    _flux(codes, out, 1, 24, 0.125)
    return out


def _half(rows, shift, length):
    return _average(
        rows[i : i + 2 * length : 2] * w for i, w in _kernel(128.5 + 2 * shift, 2 * 0.40, 4)
    )


def _plate(source, axis, fixed):
    codes = _load(source, (1536, 976))
    rows = _expand(codes.swapaxes(0, axis), 0.95)
    return _half(rows, 0, fixed).swapaxes(0, 1).copy()


def _fuse(bank, plate):
    # The plate gets priority for small residuals. Where the two apertures
    # disagree strongly, limit either estimate's influence to near parity.
    delta = bank - plate
    variance = np.mean(delta * delta, axis=-1, keepdims=True)
    return plate + 0.5 * delta * (variance / (variance + 16**2))


def _timeline(meta):
    axis = meta["axis"]
    if axis not in (0, 1) or meta["phase_count"] != 4 or len(meta["offsets"]) != 96:
        raise ValueError("Expected a complete one-axis bank")
    shifts = []
    for pair in meta["offsets"]:
        if len(pair) != 2 or not abs(pair[1 - axis]) < 1e-5 or not abs(pair[axis]) <= 58:
            raise ValueError("Invalid displacement")
        shifts.append(pair[axis])
    return axis, shifts


def develop(source, dest, meta, plate=None, *, plate_only=False):
    """Write 96 RGB PNGs exclusively. Input paths never include direct frames."""
    axis, shifts = _timeline(meta)
    length, fixed = (640, 360) if axis == 0 else (360, 640)
    if plate_only and plate is None:
        raise ValueError("Missing plate")
    planes = None if plate_only else _bank(source, axis, fixed)
    rows = None if plate is None else _plate(plate, axis, fixed)
    for i, shift in enumerate(shifts, 1):
        if planes is not None:
            codes = _phase_frame(planes, shift, length)
        if rows is not None:
            high = _compress(_half(rows, shift, length), 0.95)
            codes = _finish(high if plate_only else _fuse(codes, high))
        pixels = np.clip(codes.swapaxes(0, 1 - axis) + 0.5, 0, 255).astype(np.uint8)
        with (dest / f"frame_{i:04d}.png").open("xb") as out:
            Image.fromarray(np.ascontiguousarray(pixels)).save(out, format="PNG", compress_level=1)
