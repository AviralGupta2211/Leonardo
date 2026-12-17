"""Experimental fixed-pupil 2:1 reconstruction with bounded edge diffusion."""

from pathlib import Path

from PIL import Image

from experiments import take_lattice

_BEND = (2 / 3) / 255


def _diffuse(values, scale, strength):
    """One simultaneous four-neighbour step. No flux across the image border."""
    out = values.copy()
    for axis in (0, 1):
        a = values.swapaxes(0, axis)
        b = out.swapaxes(0, axis)
        d = a[1:] - a[:-1]
        flux = (strength / 4) * d / (1 + (d / scale) ** 2)
        b[:-1] += flux
        b[1:] -= flux
    return out


def _prepare(codes):
    # Expand compressed highlights before mixing. The pole lies above white.
    return _diffuse(codes / (1 - _BEND * codes), 32, 1)


def _finish(light):
    return _diffuse(light / (1 + _BEND * light), 4, 0.75)


def _sample(rows, position, table, length):
    """Filter the leading dimension and retain every second sample."""
    start, phase = position
    out = None
    for k, weight in enumerate(table[phase]):
        if weight:
            first = start - 3 + k
            term = rows[first : first + length : 2] * weight
            if out is None:
                out = term
            else:
                out += term
    return out


def _frames(pixels, offsets, weights):
    import numpy as np

    if pixels.shape != (976, 1536, 3):
        raise ValueError("Invalid lattice")
    positions = [(take_lattice.axis(x), take_lattice.axis(y)) for x, y in offsets]
    if weights is None:
        for xy in offsets:
            yield take_lattice.reconstruct(pixels, xy, None)
        return

    table = np.asarray(weights, dtype=np.float64)
    if (
        table.shape != (256, 8)
        or not np.isfinite(table).all()
        or table.min() < 0
        or np.max(np.abs(table.sum(axis=1) - 1)) > 1e-5
    ):
        raise ValueError("Expected nonnegative unit-mass phase table")
    # Accumulate both separable passes in double before rounding to float32.
    # This keeps swapping pass order for vertical travel numerically stable.
    plate = _prepare(np.asarray(pixels, dtype=np.float32)).astype(np.float64)
    vertical = len({x for x, _ in positions}) == 1 and len({y for _, y in positions}) > 1
    if vertical:
        rows = _sample(plate.swapaxes(0, 1), positions[0][0], table, 1280)
        rows = rows.swapaxes(0, 1).copy()
    last_y = None
    for x, y in positions:
        if vertical:
            light = _sample(rows, y, table, 720)
        else:
            if y != last_y:
                columns = _sample(plate, y, table, 720).swapaxes(0, 1).copy()
                last_y = y
            light = _sample(columns, x, table, 1280).swapaxes(0, 1)
        # Keep the two neighbour updates contiguous even after a transpose.
        result = _finish(light.astype(np.float32, order="C"))
        yield Image.fromarray(np.clip(result + 0.5, 0, 255).astype(np.uint8))


def reconstruct(pixels, offsets, weights):
    """Develop one RGB frame from an 8-bit gate or its float32 code values."""
    return next(_frames(pixels, [offsets], weights))


def develop(source: Path, dest: Path, offsets, weights):
    """Write a 96-frame take into an existing directory, never overwriting files."""
    import numpy as np

    if len(offsets) != 96:
        raise ValueError("Expected complete timeline")
    with Image.open(source, formats=["PNG"]) as image:
        if image.mode != "RGB" or image.size != (1536, 976):
            raise ValueError("Unexpected plate")
        pixels = np.asarray(image, dtype=np.float32)
    for i, frame in enumerate(_frames(pixels, offsets, weights), 1):
        with (dest / f"frame_{i:04d}.png").open("xb") as target:
            frame.save(target, format="PNG", compress_level=1)
