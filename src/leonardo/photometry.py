"""Measure display luminance directly from rendered PNGs."""

from itertools import accumulate
from math import ceil, floor, isfinite
from pathlib import Path

from PIL import Image


def _percentile(histogram: list[int], percent: int) -> float:
    rank = ceil(sum(histogram) * percent / 100)
    return next(i for i, n in enumerate(accumulate(histogram)) if n >= rank) / 255


def _clip(frame: int, box: list[float]) -> tuple[float, float, float, float]:
    if (
        not isinstance(box, (list, tuple))
        or len(box) != 4
        or any(type(v) not in (int, float) or not isfinite(v) for v in box)
    ):
        raise ValueError(f"Frame {frame} requires four finite box coordinates")
    left, bottom, right, top = (min(1, max(0, v)) for v in box)
    if left >= right or bottom >= top:
        raise ValueError(f"Frame {frame} has no visible box area")
    return left, bottom, right, top


def measure_frames(folder: Path, boxes: dict[int, list[float]]) -> list[dict]:
    """Measure the requested frames in order, using normalized bottom-left boxes.

    Include every pixel overlapped by the visible box. Percentiles use nearest
    ranks on Pillow's 8-bit luma (alpha ignored). Only global_p95 uses all pixels.
    """
    if not isinstance(boxes, dict) or any(type(i) is not int or i < 1 for i in boxes):
        raise ValueError("Expected boxes keyed by positive integer frame numbers")

    rows = []
    for frame, box in sorted(boxes.items()):
        left, bottom, right, top = _clip(frame, box)
        with Image.open(folder / f"frame_{frame:04d}.png", formats=["PNG"]) as image:
            if image.mode in ("I", "I;16"):
                # Direct conversion clamps 16-bit grayscale samples above 255.
                gray = image.convert("I").point(lambda v: v * (1 / 257) + 0.5)
                luma = gray.convert("L")
            else:
                luma = image.convert("L")
        w, h = luma.size
        bounds = (floor(left * w), h - ceil(top * h), ceil(right * w), h - floor(bottom * h))
        histogram = luma.crop(bounds).histogram()
        rows.append(
            {
                "frame": frame,
                "p95": _percentile(histogram, 95),
                "clip_fraction": sum(histogram[250:]) / sum(histogram),
                "p50": _percentile(histogram, 50),
                "global_p95": _percentile(luma.histogram(), 95),
            }
        )
    return rows
