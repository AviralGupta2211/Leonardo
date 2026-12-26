"""Half-resolution Fusion kernels and a scalar oracle for small synthetic images.

Film is a flat sequence of RGB triples in four consecutive row-major planes:
smooth radiance, signed detail, averaged camera normal, linear material albedo.
The caller supplies the low-resolution OIDN result separately. The oracle uses
Python floats, not GPU rounding, and models neither OIDN nor the display pass.
"""

import math
from collections.abc import Sequence
from pathlib import Path

RGB = tuple[float, float, float]
Buffer = Sequence[RGB]
_ZERO = (0.0, 0.0, 0.0)
_MAX_FLOAT = float.fromhex("0x1.fffffep127")


def source() -> bytes:
    """Append these bytes to Fusion, which already imports the Metal standard library."""
    return Path(__file__).with_suffix(".metal").read_bytes()


def _check(data: Buffer, count: int) -> None:
    if len(data) != count:
        raise ValueError("Wrong packed buffer length")
    for v in data:
        if len(v) != 3 or not all(-_MAX_FLOAT <= x <= _MAX_FLOAT for x in v):
            raise ValueError("Expected finite float32 RGB triples")


def _film(data: Buffer, width: int, height: int) -> int:
    if any(type(d) is not int or d <= 0 for d in (width, height)):
        raise ValueError("Expected positive integer dimensions")
    n = width * height
    if n > 2**30:
        raise ValueError("Plane offsets exceed uint32")
    _check(data, 4 * n)
    for normal, albedo in zip(data[2 * n : 3 * n], data[3 * n :], strict=True):
        if sum(x * x for x in normal) > 1.001 or not all(0 <= x <= 1 for x in albedo):
            raise ValueError("Invalid normal or albedo guide")
    return n


def _full(data: Buffer, width: int, height: int) -> int:
    n = _film(data, width, height)
    if width % 2 or height % 2:
        raise ValueError("Expected even dimensions")
    return n


def _mean(samples: list[tuple[float, RGB]]) -> RGB:
    total = math.fsum(w for w, _ in samples)
    return tuple(math.fsum(w * rgb[i] for w, rgb in samples) / total for i in range(3))


def reduce_film(film: Buffer, width: int, height: int) -> list[RGB]:
    """Area-average each 2x2 cell. Clear the spare plane and retain normal coverage."""
    n = _full(film, width, height)
    m = n // 4
    small = [_ZERO] * (4 * m)
    for y in range(0, height, 2):
        for x in range(0, width, 2):
            q = (y // 2) * (width // 2) + x // 2
            for plane in (0, 2, 3):
                p = plane * n + y * width + x
                taps = [film[p + i] for i in (0, 1, width, width + 1)]
                small[plane * m + q] = tuple(math.fsum(c) * 0.25 for c in zip(*taps, strict=True))
    return small


def _gate(a: Buffer, p: int, b: Buffer, q: int) -> float:
    def distance2(plane):
        u, v = a[plane * (len(a) // 4) + p], b[plane * (len(b) // 4) + q]
        return sum((x - y) ** 2 for x, y in zip(u, v, strict=True))

    return max(0.0, 1 - 4 * distance2(2) - 12 * distance2(3)) ** 2


def _axis(pixel: int, cells: int):
    # Map full pixel centers to low sample centers and clamp at the image edge.
    u = (pixel + 0.5) / 2 - 0.5
    i = math.floor(u)
    return ((max(0, i), 1 - (u - i)), (min(i + 1, cells - 1), u - i))


def _smooth(t: float) -> float:
    t = max(0.0, min(t, 1.0))
    return t * t * (3 - 2 * t)


def _peak(rgb: RGB) -> float:
    return max(map(abs, rgb))


def _refine(film, width, height, p, spp, raw, base, mass):
    x, y = p % width, p // width
    samples = [(1.0, film[p])]
    peer_peaks = []
    for i, j in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
        if 0 <= i < width and 0 <= j < height:
            q = j * width + i
            scale = max(1e-4, _peak(film[p]), _peak(film[q]))
            d = max(abs(a - b) for a, b in zip(film[p], film[q], strict=True)) / scale
            guide = _gate(film, p, film, q)
            if guide >= 0.5:
                peer_peaks.append(_peak(film[q]))
            samples.append((guide * max(0.0, 1 - 4 * d * d) ** 2, film[q]))
    local = _mean(samples)
    if mass < 0.25 and len(peer_peaks) >= 2:
        ceiling = max(peer_peaks)
        if 0.5 * _peak(film[p]) > max(1e-4, ceiling):
            local = tuple(v / _peak(film[p]) * ceiling for v in local)
    if mass <= 1e-6:
        return local
    support = sum(w for w, _ in samples[1:])
    scale = max(1e-4, _peak(local), _peak(raw), _peak(base))
    a = tuple((x - y) / scale for x, y in zip(local, raw, strict=True))
    b = tuple((x - y) / scale for x, y in zip(local, base, strict=True))
    aligned = sum(x * y for x, y in zip(a, b, strict=True)) > 0
    contrast = min(_peak(a), _peak(b)) if aligned else 0.0
    noise = 0.12 + 0.18 / math.sqrt(spp)
    gain = min(1.0, support / 2) * _smooth((contrast - noise) / 0.30)
    blend = max(gain, 1 - _smooth(mass / 0.25))
    return _mean([(1 - blend, base), (blend, local)])


def resolve(
    film: Buffer,
    small_film: Buffer,
    low_filtered: Buffer,
    width: int,
    height: int,
    *,
    variant: int,
    spp: int = 1,
) -> list[RGB]:
    """Return only full-size smooth HDR. Modes are bilinear, guided, and guided recovery."""
    n = _full(film, width, height)
    w, h = width // 2, height // 2
    m = _film(small_film, w, h)
    _check(low_filtered, m)
    if type(variant) is not int or variant not in (1, 2, 3):
        raise ValueError("Unknown reconstruction variant")
    if type(spp) is not int or not 1 <= spp < 2**32:
        raise ValueError("Invalid sample count")
    out = []
    for p in range(n):
        taps = []
        for j, wy in _axis(p // width, h):
            for i, wx in _axis(p % width, w):
                k = w * j + i
                gate = 1.0 if variant == 1 else _gate(film, p, small_film, k)
                taps.append((wx * wy * gate, k))
        mass = sum(weight for weight, _ in taps)
        base = film[p]
        if mass > 1e-6:
            base = _mean([(weight, low_filtered[k]) for weight, k in taps])
        if variant == 3:
            raw = _mean([(weight, small_film[k]) for weight, k in taps]) if mass > 1e-6 else _ZERO
            base = _refine(film, width, height, p, spp, raw, base, mass)
        out.append(base)
    return out
