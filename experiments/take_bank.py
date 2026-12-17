"""One-axis film shift interpolation with phase carry across adjacent pixel centers."""

import math

from PIL import Image


def taps(shift, weights):
    if not math.isfinite(shift) or abs(shift) > 58:
        raise ValueError("Insufficient support")
    # Shift in output pixels. Each pixel contains four pre-integrated phase samples.
    origin, phase = divmod(math.floor(shift * 1024 + 0.5), 256)
    if weights is None:
        row = [1 - phase / 256, phase / 256]
    else:
        row = weights[phase]
        if (
            len(row) not in (4, 6)
            or any(not math.isfinite(v) or abs(v) > 2 for v in row)
            or abs(sum(row) - 1) > 1e-6
        ):
            raise ValueError("Invalid phase weights")
    for index, value in enumerate(row):
        delta, exposure = divmod(origin + index + 1 - len(row) // 2, 4)
        if value:
            yield exposure, delta, value


def gather(images, axis, shift, weights):
    import numpy as np

    if axis not in (0, 1):
        raise ValueError("Unknown axis")
    total = None
    for phase, step, weight in taps(shift, weights):
        left, top = (64 + step, 64) if not axis else (64, 64 + step)
        part = images[phase][top : top + 360, left : left + 640]
        if part.shape != (360, 640, 3):
            raise ValueError("Frame outside exposures")
        term = part * weight
        if total is None:
            total = term
        else:
            total += term
    return Image.fromarray(np.clip(total + 0.5, 0, 255).astype(np.uint8))


def develop(source, dest, meta, weights):
    import numpy as np

    axis = meta["axis"]
    if axis not in (0, 1) or meta["phase_count"] != 4 or len(meta["offsets"]) != 96:
        raise ValueError("Incomplete bank")
    if weights is not None and len(weights) != 256:
        raise ValueError("Invalid phase table")
    inputs = []
    for n in range(4):
        with Image.open(source / f"phase_{n}.png", formats=["PNG"]) as im:
            if im.mode != "RGB" or im.size != (768, 488):
                raise ValueError("Unexpected phase image")
            inputs.append(np.asarray(im, dtype=np.float32))
    for f, motion in enumerate(meta["offsets"], 1):
        if len(motion) != 2 or not abs(motion[1 - axis]) < 1e-5:
            raise ValueError("Cross-axis displacement")
        img = gather(inputs, axis, motion[axis], weights)
        with (dest / f"frame_{f:04d}.png").open("xb") as target:
            img.save(target, format="PNG", compress_level=1)
