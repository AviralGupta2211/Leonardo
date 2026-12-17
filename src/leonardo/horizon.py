"""Detect a near-horizontal seam from PNG pixels alone."""

from itertools import pairwise
from math import ceil
from pathlib import Path
from statistics import median

from PIL import Image


def _peaks(band: Image.Image) -> list[list[int]]:
    """Keep signed row jumps that stand out from the local vertical gradient."""
    pixels = band.tobytes()
    w = band.width
    rows = [pixels[i : i + w] for i in range(0, len(pixels), w)]
    changes = [[b - a for a, b in zip(top, bottom)] for top, bottom in pairwise(rows)]
    peaks = []
    for y, row in enumerate(changes):
        before = changes[y - 1] if y else changes[1]
        after = changes[y + 1] if y + 1 < len(changes) else changes[-2]
        # One code of variation can come from rounding a smooth gradient.
        jumps = [
            d if d >= max(0, a, b) + 2 or d <= min(0, a, b) - 2 else 0
            for a, d, b in zip(before, row, after)
        ]
        # Count a one-pixel stripe only at its leading edge.
        if y:
            jumps = [0 if d == -a else d for a, d in zip(before, jumps)]
        peaks.append(jumps)
    return peaks


def _score(bands: list[list[int]], sign: int) -> float:
    w = len(bands[0])
    side = max(1, w // 8)
    max_tilt = ceil(w / 100)

    def anchors(region: slice) -> list[int]:
        return [
            y for y, row in enumerate(bands) if sum(sign * v > 0 for v in row[region]) >= 0.6 * side
        ]

    left = anchors(slice(None, side))
    right = anchors(slice(-side, None))
    best = 0.0
    for start in left:
        for end in right:
            if abs(end - start) > max_tilt:
                continue
            slope = (end - start) / (w - 1)
            line = [sign * bands[round(start + slope * x)][x] for x in range(w)]
            if sum(v > 0 for v in line) >= 0.75 * w:
                best = max(best, float(median(line)))
    return best


def seam(path: Path) -> float:
    """Return the largest median jump in the top 9% in 8-bit luma codes, or zero.

    Require matching polarity on both sides and along at least 75% of the width.
    """
    with Image.open(path, formats=["PNG"]) as image:
        w, h = image.size
        height = h * 9 // 100
        if w < 4 or height < 3:
            return 0.0
        band = image.crop((0, 0, w, height))
        if band.mode in ("I", "I;16"):
            band = band.convert("I").point(lambda v: v * (1 / 257) + 0.5)
        peaks = _peaks(band.convert("L"))
    # Allow one row of rounding along a tilted line, keeping the stronger edge.
    bands = [
        [a if abs(a) >= abs(b) else b for a, b in zip(top, bottom)]
        for top, bottom in pairwise(peaks)
    ]
    return max(_score(bands, 1), _score(bands, -1))
