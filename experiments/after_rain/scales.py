"""Paint a continuous scale field in wing space. No photograph or external image.

The three packed maps hold two faces of the insect and a data pass for the
microrelief, orientation-dependent blue, and the supporting ribs.
"""

import hashlib
import json
import math
import struct
import zlib
from pathlib import Path

from .planform import VEINS, surface


def _mix(a, b, t):
    return a + t * (b - a)


def _s(t):
    import numpy as np

    a = np.clip(t, 0, 1)
    return a * a * (3 - 2 * a)


def _tone(field, a, b):
    import numpy as np

    a = np.array(a, dtype="f")
    return _mix(a, np.array(b, dtype="f"), field[..., None])


def _paint(base, color, alpha):
    import numpy as np

    return _mix(base, np.asarray(color, dtype="f"), alpha[..., None])


def _line(d, w, soft):
    return _s((w + soft - abs(d)) / (2 * soft))


def _hash(x, y):
    """Small, periodic lattice of random variables shared by every tile."""
    import numpy as np

    # Signed lattice coordinates wrap modulo 2**32, also on ARM NumPy.
    x = np.asarray(x, dtype=np.int64).astype(np.uint32)
    y = np.asarray(y, dtype=np.int64).astype(np.uint32)
    h = x * np.uint32(0x9E3779B1) + y * np.uint32(0xB5297A4D)
    h = (h ^ (h >> 13)) * np.uint32(0x68E31DA5)
    return ((h ^ (h >> 16)) & 65535).astype("f") * (2.0 / 65535) - 1


def _noise(x, y, f=1.0):
    import numpy as np

    a = x * f + 100
    b = y * f + 213
    p, q = np.floor(a), np.floor(b)
    r = _s(a - p)
    return _mix(
        _mix(_hash(p, q), _hash(p + 1, q), r),
        _mix(_hash(p, q + 1), _hash(p + 1, q + 1), r),
        _s(b - q),
    )


def _dust(x, y, u, v):
    """Offset rows of overlapping scales. Small ridges run with the wing."""
    import numpy as np

    theta = (0.5 - v) * 1.1 + 0.13 * _noise(x, y, 0.4)
    p = (np.hypot(x, y) + 0.08 * np.sin(x * 2 + y * 0.4)) / 0.129
    row = np.floor(p)
    t = p - row
    q = v * (180 + 770 * u) + 0.41 * (row % 2) + 0.78 * _noise(x, y, 1.12)
    cell = np.floor(q)
    s = q - cell
    phase = (t + 0.78 * (s - 0.5) ** 2) % 1
    scatter = _hash(cell, row + 7)
    fine = _hash(np.floor(22 * x + 3 * theta), np.floor(22 * y))
    shine = _s((phase - 0.70) / 0.27)
    h = (1 - phase) ** 0.6 - 0.32 * _line(s - 0.5, 0.045, 0.035) + 0.24 * scatter
    brightness = 1 + 0.17 * scatter + 0.09 * fine + 0.12 * (shine - 0.28)
    return h, brightness, scatter


def _veins(u, v):
    """One discal cell feeds a fan of terminal veins.

    Give the three leading branches a common stem and let the shorter
    spokes meet the curved cell rather than running across it.
    """
    import numpy as np

    a = v * VEINS
    a += 0.095 * np.sin(1.37 * a + u * 4) * np.sin(u * math.pi)
    # The cross veins bow within each cell like the margin.
    root = 0.493 + 0.094 * np.sin((a - 3.1) * 0.93) - 0.025 * np.sin(math.pi * a) ** 2
    root += 0.029 * np.cos(a * 3.11)
    rail = np.clip((u - 0.19) / 0.65, 0, 1)
    ax = a.copy()
    ax += 0.031 * np.sin(a * 1.7 + u * 11) * rail
    d = abs(ax - np.floor(ax + 0.5))
    between = (ax >= 3.5) & (ax < 7.5)
    branch = _s((u - root + 0.005) / 0.012)
    alive = np.where(between, branch, 1)
    # Secondary branches peel off one of the two adjacent main veins.
    for i, direction, split in ((2, 1, 0.55), (9, -1, 0.34), (10, 1, 0.41)):
        stem = i + direction
        curve = stem - direction * _s((u - split + 0.16) / 0.41)
        d = np.where(abs(ax - i) < 0.5, 1, d)
        d = np.minimum(d, abs(ax - curve))
    mm = d * (0.62 + 6 * u)
    rib = _line(mm, 0.060 + 0.084 * (1 - u), 0.051) * alive
    # High-contrast changes soften where the cross vein meets each branch.
    edge = _s((a - 3.0) / 0.14) * _s((8.0 - a) / 0.14)
    dist = (u - root) * 40
    cell = _line(dist, 0.096, 0.076) * edge
    border = _line(np.minimum(v, 1 - v), 0.008, 0.003)
    strong = np.maximum.reduce([rib, cell * 0.81, border])
    haze = np.maximum(
        _line(mm, 0.26 + 0.39 * (1 - u), 0.205) * alive, _line(dist, 0.25, 0.19) * edge * 0.47
    )
    return strong.astype("f"), haze.astype("f")


def _blue(u, v, fore, shiver, speck, vein, haze):
    import numpy as np

    a = v * VEINS
    arc = np.sin(a * np.pi) ** 2
    border = (0.845 if fore else 0.881) + 0.027 * arc - 0.042 * np.cos(2 * np.pi * v)
    border -= (0.064 if fore else 0.02) * np.exp(-(((v - 0.29) / 0.19) ** 2))
    border += 0.015 * np.cos(43 * v) + shiver * 0.017 + speck * 0.021
    field = _s((border - u) / 0.044) * _s((v - 0.026 + shiver * 0.002) / 0.064)
    field *= _s((1 - v) / 0.025) * _s((u - 0.05 + speck * 0.03) / 0.22)
    veins = np.clip(vein * 0.78 + haze * 0.32, 0, 1)
    grey = 0.38 + 0.26 * shiver + 0.085 * speck + 0.19 * arc
    base = _tone(grey, (10, 8, 14), (38, 34, 43))
    blue = _tone(
        np.clip(0.16 + 0.48 * (1 - u) + 0.16 * shiver + 0.22 * arc, 0, 1),
        (11, 31, 141),
        (12, 179, 218),
    )
    blue *= (0.75 + 0.20 * arc + 0.15 * shiver)[..., None]
    base = _paint(base, blue, field)
    base = _paint(base, (10, 17, 32), veins)
    # A broken series of ivory marginal windows, with smaller cool scales below.
    p = u - 0.932 + 0.016 * np.sin(9 * v) + 0.004 * shiver
    width = (
        0.009 + 0.015 * (np.sin(21 * v) ** 2) + (0.025 if fore else 0.004) * _s((0.55 - v) / 0.28)
    )
    d = np.hypot(p / width, (a % 1 - 0.50) / 0.25)
    pearl = (
        _s((1.08 - d + 0.16 * speck + 0.15 * shiver) / 0.24)
        * _s((v - 0.1) / 0.13)
        * _s((0.99 - v) / 0.12)
    )
    base = _paint(base, (225, 217, 186), pearl * (0.61 + 0.27 * np.cos(v * 28)))
    cold = _line(u - 0.965 + 0.006 * arc, 0.006, 0.003) * _s((arc - 0.33 + speck * 0.18) / 0.4)
    base = _paint(base, (148, 173, 182), 0.44 * cold)
    edge = _line(1 - u, 0.006 + 0.008 * arc, 0.002)
    edge *= np.clip(arc * 1.55 - 0.3 * speck, 0, 1)
    return _paint(base, (146, 122, 85), edge * 0.68), field * (1 - veins)


def _ocelli(base, x, y, grain, speck, fore):
    import numpy as np

    # Dark ocelli have irregular split gold rings and a small displaced pupil.
    specs = (
        ((46.4, 24.6, 3.16), (46.0, 16.5, 4.48), (42.9, 8.8, 2.18), (37.6, 1.28, 3.02))
        if fore
        else (
            (36.9, -7.8, 3.60),
            (36.2, -16.6, 5.05),
            (30.8, -25.4, 4.45),
            (22, -30.2, 5.42),
            (13, -29, 2.77),
        )
    )
    for i, (cx, cy, r) in enumerate(specs):
        if not ((abs(x - cx) < r * 1.7) & (abs(y - cy) < r * 1.7)).any():
            continue
        dx = (x - cx) / r
        dy = (y - cy) / r * (1 + 0.06 * np.cos(i * 2.1))
        theta = np.arctan2(dy, dx)
        d = np.hypot(dx, dy) + 0.044 * grain + 0.020 * speck + 0.017 * np.sin(5 * theta + i)
        side = np.sin(theta + i * 0.7)
        for edge, rgb, t in (
            (1.19, (67, 34, 23), 0.56),
            (1.08, (218, 174, 103), 0.93),
            (0.963, (42, 23, 20), 1.0),
            (0.828, (169, 103, 42), 1.0),
            (0.745, (224, 166, 65), 1.0),
            (0.636, (36, 19, 21), 1.0),
            (0.536, (12, 11, 16), 1.0),
        ):
            base = _paint(base, rgb, _s((edge - d) / 0.064 + 0.5) * t)
        base = _paint(
            base, (238, 208, 153), _line(d - 0.79, 0.031, 0.024) * _s((side + 0.27) / 0.54)
        )
        iris = np.hypot(dx - 0.10, dy + 0.065)
        base = _paint(base, (70, 93, 100), _line(iris - 0.31, 0.075, 0.045) * 0.75 * _s(-side))
        eye = np.hypot((dx + 0.11) * 1.1, dy - 0.058) + 0.047 * grain + 0.016 * speck
        base = _paint(base, (246, 233, 201), _s((0.204 - eye) / 0.068))
        base = _paint(base, (217, 216, 192), _s((0.102 - np.hypot(dx - 0.21, dy + 0.17)) / 0.047))
    return base


def _bark(u, v, x, y, fore, grain, shiver, speck, vein, haze):
    import numpy as np

    a = v * VEINS
    wave = np.sin(np.pi * a) ** 2
    bone = 0.39 + 0.16 * grain + 0.09 * speck + 0.20 * shiver + 0.12 * np.sin(22 * v)
    base = _tone(bone, (49, 25, 20), (146, 96, 61))
    r = u + 0.006 * shiver + 0.005 * grain + 0.007 * speck + 0.023 * wave + 0.023 * np.sin(v * 11)
    # Warm strata follow the outer edge on the inconspicuous side of the wing.
    base = _paint(base, (50, 26, 24), _s((r - 0.82) / 0.035) * 0.72)
    for t, size, k, a0 in (
        (0.869, 0.008, (182, 123, 70), 0.8),
        (0.892, 0.010, (50, 32, 24), 1),
        (0.928, 0.010, (221, 189, 144), 0.95),
        (0.946, 0.016, (167, 108, 46), 0.7),
        (0.972, 0.012, (44, 29, 26), 1.0),
        (0.997, 0.009, (215, 195, 151), 0.75),
    ):
        base = _paint(base, k, _line(r - t, size, 0.007) * a0)
    b = u + 0.04 * np.sin(21 * v) + 0.009 * grain + 0.005 * shiver + 0.005 * speck
    base = _paint(base, (188, 128, 73), _line(b - 0.39, 0.021, 0.010) * 0.74)
    base = _paint(base, (225, 184, 123), _line(b - 0.50, 0.022, 0.012) * 0.85)
    base = _paint(base, (58, 31, 23), _line(b - 0.536, 0.013, 0.009) * 0.91)
    base = _paint(base, (72, 41, 33), haze * 0.29)
    base = _paint(base, (160, 120, 80), vein * 0.55)
    base = _ocelli(base, x, y, grain, speck, fore)
    base = _paint(base, (205, 178, 139), _s((u - 0.989) / 0.01) * (0.7 + 0.15 * speck))
    return base


def tile(fore, u, v):
    import numpy as np

    x, y, _ = surface(fore, u, v)
    x, y = x.astype("f"), y.astype("f")
    speckle, light, dust = _dust(x, y, u, v)
    grain = 0.68 * _noise(x, y, 1.4) + 0.31 * _noise(x - y, x + y, 3.4)
    shiver = 0.72 * _noise(y, x, 0.27) + 0.52 * grain + 0.48 * _noise(y, x, 0.11)
    vein, haze = _veins(u, v)
    front, blue = _blue(u, v, fore, shiver, dust, vein, haze)
    back = _bark(u, v, x, y, fore, grain, shiver, dust, vein, haze)
    relief = np.stack((0.26 + 0.37 * speckle + 0.32 * vein + 0.07 * haze, blue, vein), axis=-1)
    m = light[..., None]
    return tuple(
        np.clip(np.rint(im), 0, 255).astype("u1") for im in (m * front, m * back, 255 * relief)
    )


def block(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def pack(image):
    """A minimal RGB PNG, with Blender texture origin at the hinge-side corner."""
    h, w, k = image.shape
    if k != 3 or image.dtype.name != "uint8":
        raise ValueError("RGB8 required")
    lines = b"".join(b"\0" + row.tobytes() for row in image[::-1])
    return (
        b"\x89PNG\r\n\x1a\n"
        + block(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + block(b"IDAT", zlib.compress(lines, 2))
        + block(b"IEND", b"")
    )


def atlas(root, size=2048):
    """Bake both fore and hind maps once, without a render process."""
    import numpy as np

    if size not in (256, 512, 1024, 2048, 3072, 4096):
        raise ValueError("atlas side")
    root = Path(root)
    root.mkdir(mode=0o700)
    manifest = {"size": size, "files": {}}
    t = (np.arange(size, dtype="f") + 0.5) / size
    for fore, kind in ((True, "Fore"), (False, "Hind")):
        images = [np.empty((size, size, 3), dtype="u1") for _ in range(3)]
        for a in range(0, size, 64):
            u, v = np.meshgrid(t, t[a : a + 64])
            for image, part in zip(images, tile(fore, u, v), strict=True):
                image[a : a + 64] = part
        for name, image in zip(("Blue", "Bark", "Height"), images, strict=True):
            data = pack(image)
            filename = f"{kind}-{name}.png"
            with (root / filename).open("xb") as f:
                f.write(data)
            manifest["files"][filename] = hashlib.sha256(data).hexdigest()
    with (root / "maps.json").open("x") as out:
        json.dump(manifest, out, sort_keys=True, indent=2)
        out.write("\n")
    return manifest
