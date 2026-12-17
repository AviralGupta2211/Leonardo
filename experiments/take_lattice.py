"""Resample physical sensor shifts from a fixed, denser Cycles film gate."""

import math
from pathlib import Path

from PIL import Image


def axis(offset):
    # Reference pixel j maps to 2*j+128.5 at zero shift (top-left pixel index is zero).
    if not math.isfinite(offset) or abs(offset) > 58:
        raise ValueError("Sensor outside support")
    index = round((128.5 + 2 * offset) * 256)
    return divmod(index, 256)


def reconstruct(pixels, offsets, weights):
    import numpy as np

    if pixels.shape != (976, 1536, 3):
        raise ValueError("Invalid lattice")
    x, p = axis(offsets[0])
    y, q = axis(offsets[1])
    area = pixels[y - 3 : y + 725, x - 3 : x + 1285]
    if weights is None:
        # A two-tap unlearned baseline using the identical gate render.
        a, b = p / 256, q / 256
        cols = area[3:724, 3:1283:2] * (1 - a) + area[3:724, 4:1284:2] * a
        out = cols[:720:2] * (1 - b) + cols[1:721:2] * b
    else:
        hx, vy = weights[p], weights[q]
        if any(
            len(w) != 8
            or not all(math.isfinite(v) and abs(v) < 2 for v in w)
            or abs(sum(w) - 1) > 1e-5
            for w in (hx, vy)
        ):
            raise ValueError("Invalid filter")
        cols = sum(w * area[:, i : i + 1280 : 2] for i, w in enumerate(hx))
        out = sum(w * cols[i : i + 720 : 2] for i, w in enumerate(vy))
    return Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8))


def develop(source: Path, dest: Path, offsets, weights):
    import numpy as np

    if len(offsets) != 96 or (weights is not None and len(weights) != 256):
        raise ValueError("Expected complete timeline and phase table")
    with Image.open(source, formats=["PNG"]) as image:
        if image.mode != "RGB" or image.size != (1536, 976):
            raise ValueError("Unexpected plate")
        pixels = np.asarray(image, dtype=np.float32)
    for f, xy in enumerate(offsets, 1):
        with (dest / f"frame_{f:04d}.png").open("xb") as target:
            reconstruct(pixels, xy, weights).save(target, format="PNG", compress_level=1)
