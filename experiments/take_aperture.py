"""Bounded, separable plate reconstruction from a frozen, moment-balanced kernel."""

import math

from PIL import Image

from experiments import take_lattice

SIZE = (1536, 976)


def validate(table):
    import numpy as np

    if table.shape != (256, 8) or not np.isfinite(table).all() or table.min() < 0:
        raise ValueError("Invalid aperture")
    if np.max(np.abs(table.sum(axis=1) - 1)) > 1e-9:
        raise ValueError("Constant drift")
    if np.max(np.abs(table @ np.arange(-3, 5) - np.arange(256) / 256)) > 1e-9:
        raise ValueError("Centroid drift")
    if np.max(np.abs(table[1:] - table[:0:-1, ::-1])) > 1e-9:
        raise ValueError("Phase asymmetry")
    if table[0, -1] or np.max(np.abs(table[0, :7] - table[0, 6::-1])) > 1e-9:
        raise ValueError("Discontinuous join")


def linear():
    import numpy as np

    t = np.zeros((256, 8))
    t[:, 4] = np.arange(256) / 256
    t[:, 3] = 1 - t[:, 4]
    return t


def finish(codes, rate, *, transverse=None, scale=16, vertical=False):
    """Symmetric edge flux. All differences are taken before the update."""
    out = codes.copy()
    across = rate if transverse is None else transverse
    if not (0 <= rate <= 0.25 and 0 <= across <= 0.25 and 0 < scale <= 255):
        raise ValueError("Invalid diffusion")
    axes = (-3, -2) if vertical or transverse is None else (-2, -3)
    for i, amount in zip(axes, (rate, across), strict=True):
        view = codes.swapaxes(0, i)
        target = out.swapaxes(0, i)
        delta = view[1:] - view[:-1]
        flux = amount * delta / (1 + (delta / scale) ** 2)
        target[1:] -= flux
        target[:-1] += flux
    return out


def sample(rows, offset, table, n):
    start, phase = take_lattice.axis(offset)
    out = None
    for i, w in enumerate(table[phase], start - 3):
        if w:
            term = rows[i : i + 2 * n : 2] * w
            if out is None:
                out = term
            else:
                out += term
    return out


def frames(codes, offsets, config, *, control=False):
    """Precompute one projection only when the corresponding coordinate is constant."""
    import numpy as np

    if codes.dtype != np.uint8 or codes.shape != (976, 1536, 3):
        raise ValueError("Invalid plate")
    table = np.asarray(config["weights"], dtype=np.float64)
    validate(table)
    if control:
        table = linear()
    table = table.astype(np.float32)
    bend, rate = config["bend"], config["rate"]
    if not (0 <= bend <= 0.98 and 0 <= rate <= 0.24):
        raise ValueError("Invalid exposure or flux")
    if not offsets or any(
        len(row) != 2 or not all(math.isfinite(c) and abs(c) <= 58 for c in row) for row in offsets
    ):
        raise ValueError("Invalid offsets")
    extended = codes.astype(np.float32)
    extended /= 1 - (bend / 255) * extended
    # The diffusion tensor stays fixed for an entire take. A corner changes the
    # order of projections but must not switch the spatial frequency response.
    moving_x, moving_y = (len({row[k] for row in offsets}) > 1 for k in (0, 1))
    transverse = config.get("transverse")
    if moving_x and moving_y and transverse is not None:
        rate = (rate + transverse) * 0.5
        transverse = None
    last = None
    for i, (x, y) in enumerate(offsets):
        # Use the fixed coordinate of a run as the cache key.
        vertical = not moving_x or (
            moving_y and any(0 <= j < len(offsets) and offsets[j][0] == x for j in (i - 1, i + 1))
        )
        fixed, moving, size, length = (x, y, 640, 360) if vertical else (y, x, 360, 640)
        if (vertical, fixed) != last:
            rows = extended.swapaxes(0, 1) if vertical else extended
            columns = sample(rows, fixed, table, size).swapaxes(0, 1).copy()
            last = (vertical, fixed)
        raw = sample(columns, moving, table, length)
        if not vertical:
            raw = raw.swapaxes(0, 1)
        display = raw / (1 + (bend / 255) * raw)
        image = finish(
            display,
            rate,
            transverse=transverse,
            scale=config.get("scale", 16),
            vertical=vertical,
        )
        yield Image.fromarray(np.clip(image + 0.5, 0, 255).astype(np.uint8))


def develop(source, dest, offsets, config, *, control=False):
    import numpy as np

    if len(offsets) != 96:
        raise ValueError("Incomplete exposure timeline")
    with Image.open(source, formats=["PNG"]) as im:
        if im.size != SIZE or im.mode != "RGB" or im.is_animated or "transparency" in im.info:
            raise ValueError("Expected an opaque RGB plate")
        pixels = np.asarray(im)
    for n, frame in enumerate(frames(pixels, offsets, config, control=control), 1):
        with (dest / f"frame_{n:04d}.png").open("xb") as f:
            frame.save(f, format="PNG", compress_level=1)
