"""Pixel witness for the locked overhead soap shot, independent of scene data.

Positions and widths are in lid radii, positive right. Brightness is display
luma in 8-bit codes. A pass cannot establish the material or resolve its grain.
"""

from itertools import pairwise
from pathlib import Path
from statistics import fmean, median
from typing import NamedTuple

from PIL import Image

_SIZE = (160, 90)  # Average 4x4 or 8x8 pixels before measuring temporal changes.
_NAMES = [f"frame_{i:04d}.png" for i in range(1, 97)]
_LIMITS = {
    "min_contrast": 8,
    "min_highlight_luma": 100,
    "min_channel_lift_fraction": 0.35,
    "min_area_fraction": 0.07,
    "min_width_radii": 0.14,
    "max_saturation": 0.32,
    "min_local_to_control": 1.25,
    "min_relative_gain_ratio": 1.1,
    "min_broad_frames": 40,
    "max_gap_frames": 12,
    "min_side_reach_radii": 0.2,
    "min_travel_radii": 0.7,
    "max_step_radii": 0.45,
    "max_backtrack_radii": 0.25,
}


def _regions():
    # Square pixels, 276 mm horizontal field. Omit the lip and its fixed glints.
    width, height = _SIZE
    radius = width * 53 / 276
    center = width * (0.5 + 58 / 276)
    lid, soap, wood, xs = [], [], [], []
    for col in range(width):
        x = (col + 0.5 - center) / radius
        for row in range(height):
            y = (row + 0.5 - height / 2) / radius
            if x * x + y * y <= 0.86**2:
                lid.append(row * width + col)
                soap.append(row * width + width - 1 - col)
                xs.append(x)
            elif abs(x) <= 0.86 and abs(y) >= 1.15:
                wood.append(row * width + col)
    return lid, soap, wood, xs


def _read(folder):
    actual = {p.name for p in folder.iterdir() if p.suffix.lower() == ".png"}
    if actual != set(_NAMES):
        raise ValueError(f"Unexpected or missing PNGs {sorted(actual ^ set(_NAMES))}")
    frames = []
    size = None
    for name in _NAMES:
        path = folder / name
        try:
            # Pillow's verify() stops before checking the final chunk's CRC.
            with path.open("rb") as source:
                source.seek(-12, 2)
                if source.read() != bytes.fromhex("0000000049454e44ae426082"):
                    raise ValueError("Invalid PNG end chunk")
            with Image.open(path, formats=["PNG"]) as image:
                size = size or image.size
                if size not in ((640, 360), (1280, 720)) or image.size != size:
                    raise ValueError(f"Unexpected dimensions {image.size}")
                if image.mode not in ("RGB", "RGBA") or image.is_animated:
                    raise ValueError("Expected a single RGB or RGBA frame")
                image.verify()
            with Image.open(path, formats=["PNG"]) as image:
                frames.append(image.convert("RGB").resize(_SIZE, Image.Resampling.BOX))
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Invalid {name} ({exc})") from exc
    return size, frames


def _swing(lumas, region):
    # Typical large temporal swing (5th to 95th percentile), even when a
    # traveling light leaves the region's *average* brightness unchanged.
    spans, gains = [], []
    for i in region:
        series = sorted(frame[i] for frame in lumas)
        span = series[-2] - series[1]
        spans.append(span)
        # Limit amplification of noise in deep shadows.
        gains.append(span / max(24, series[1]))
    rank = 9 * len(spans) // 10
    return sorted(spans)[rank], sorted(gains)[rank]


class _Spot(NamedTuple):
    contrast: float
    area: float
    width: float
    brightness: float
    saturation: float
    channel_lift: float
    x: float | None


def _spot(rgb, luma, lid, xs, floor, rgb_floor):
    # Remove stationary texture per cell, then remove common lid illumination.
    change = [luma[i] - low for i, low in zip(lid, floor)]
    ordered = sorted(change)
    base = ordered[len(change) // 4]
    contrast = ordered[98 * len(change) // 100] - base
    cutoff = base + max(contrast, _LIMITS["min_contrast"]) / 2
    bright = [j for j, value in enumerate(change) if value >= cutoff]
    if not bright:
        return _Spot(contrast, 0, 0, 0, 0, 0, None)

    # The cells are already sorted by x. Trim the outer 10% at each end.
    n = len(bright)
    width = xs[bright[9 * n // 10]] - xs[bright[n // 10]]
    color = [fmean(rgb[3 * lid[j] + c] for j in bright) for c in range(3)]
    saturation = 1 - min(color) / max(1, max(color))
    # Even a single-channel flash can look neutral on a silver base.
    lift = min(color[c] - fmean(rgb_floor[j][c] for j in bright) for c in range(3))
    brightness = fmean(luma[lid[j]] for j in bright)
    x = fmean(xs[j] for j in bright)
    return _Spot(contrast, n / len(lid), width, brightness, saturation, lift, x)


def inspect(folder: Path) -> dict:
    """Measure a complete take. Unreadable or mismatched inputs are inconclusive."""
    reasons = []
    report = {
        "status": "inconclusive",
        "measurements": {},
        "limits": dict(_LIMITS),
        "reasons": reasons,
    }
    try:
        size, frames = _read(folder)
    except (OSError, ValueError) as exc:
        reasons.append(str(exc))
        return report

    lid, soap, wood, xs = _regions()
    lumas = [frame.convert("L").tobytes() for frame in frames]
    colors = [frame.tobytes() for frame in frames]
    # Take the RGB baseline from the same observation as the 10th percentile luma.
    low = [sorted(range(len(lumas)), key=lambda t: lumas[t][i])[9] for i in lid]
    floor = [lumas[t][i] for t, i in zip(low, lid)]
    rgb_floor = [colors[t][3 * i : 3 * i + 3] for t, i in zip(low, lid)]
    spots = [_spot(rgb, luma, lid, xs, floor, rgb_floor) for rgb, luma in zip(colors, lumas)]
    broad = [
        (i, s.x)
        for i, s in enumerate(spots)
        if s.contrast >= _LIMITS["min_contrast"]
        and s.area >= _LIMITS["min_area_fraction"]
        and s.width >= _LIMITS["min_width_radii"]
        and s.brightness >= _LIMITS["min_highlight_luma"]
        and s.saturation <= _LIMITS["max_saturation"]
        and s.channel_lift >= s.contrast * _LIMITS["min_channel_lift_fraction"]
    ]
    # Quarter-second medians tolerate noisy frames and a highlight entering
    # or leaving the lid. Keep gaps visible in the reported trajectory.
    track = []
    for start in range(0, 96, 6):
        positions = [x for i, x in broad if start <= i < start + 6]
        track.append(median(positions) if len(positions) >= 3 else None)
    path = [x for x in track if x is not None]
    steps = [b - a for a, b in pairwise(path)]
    travel = path[-1] - path[0] if path else 0
    gap = max((b - a - 1 for (a, _), (b, _) in pairwise(broad)), default=0)
    m = report["measurements"]
    # Average over an eighth of a second so noise on dark wood doesn't
    # dominate the comparison of proportional changes.
    averaged = [
        bytes((a + b + c + 1) // 3 for a, b, c in zip(*lumas[i : i + 3]))
        for i in range(0, len(lumas), 3)
    ]
    for name, region in (("lid", lid), ("soap", soap), ("wood", wood)):
        m[f"{name}_swing"], m[f"{name}_gain"] = _swing(averaged, region)
    m.update(
        size=list(size),
        median_contrast=median(s.contrast for s in spots),
        median_area_fraction=median(s.area for s in spots),
        median_width_radii=median(s.width for s in spots),
        median_highlight_luma=median(s.brightness for s in spots),
        median_saturation=median(s.saturation for s in spots),
        median_min_channel_lift=median(s.channel_lift for s in spots),
        broad_frames=len(broad),
        max_gap_frames=gap,
        x_radii_per_6_frames=track,
        travel_radii=travel,
        max_step_radii=max(map(abs, steps), default=0),
        backtrack_radii=sum(-d for d in steps if d < 0),
    )
    if len(broad) < _LIMITS["min_broad_frames"]:
        reasons.append("Too few frames with a broad, bright, near-white patch on the lid")
    if gap > _LIMITS["max_gap_frames"]:
        reasons.append("Highlight disappears during the sweep")
    control = max(m["soap_swing"], m["wood_swing"])
    if m["lid_swing"] < control * _LIMITS["min_local_to_control"] or (
        control >= _LIMITS["min_contrast"]
        and m["lid_gain"] < max(m["wood_gain"], m["soap_gain"]) * _LIMITS["min_relative_gain_ratio"]
    ):
        reasons.append("Light change on the lid is not distinct from the soap or wood")
    reach = _LIMITS["min_side_reach_radii"]
    if not path or travel < _LIMITS["min_travel_radii"] or path[0] > -reach or path[-1] < reach:
        reasons.append("Insufficient left-to-right travel across the lid")
    if m["max_step_radii"] > _LIMITS["max_step_radii"]:
        reasons.append("Highlight jumps across the lid")
    if m["backtrack_radii"] > _LIMITS["max_backtrack_radii"]:
        reasons.append("Highlight reverses direction")
    report["status"] = "fail" if reasons else "pass"
    return report
