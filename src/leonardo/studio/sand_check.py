"""Pixel-only check for a transient veil above a locked-off dune crest.

Fractions refer to the usable first-frame sky unless named otherwise. Frame
numbers are one-based. Positions use fractions of width or height from the
top left. Ridge heights are medians in the outer fifths. Centroid drift
describes visible change only and cannot establish grain trajectories.
"""

from copy import deepcopy
from pathlib import Path
from statistics import median

from PIL import Image, ImageChops, ImageFilter

_NAMES = tuple(f"frame_{i:04d}.png" for i in range(1, 97))
_LIMITS = {
    "min_supported_columns": 0.8,
    "sky_fraction": [0.25, 0.75],
    "min_left_y": 0.54,
    "max_right_y": 0.46,
    "min_rise": 0.18,
    "min_channel_delta": 10,
    "active_fraction": 0.018,
    "middle_frames": [40, 80],
    "min_active_middle": 12,
    "min_active_run": 8,
    "peak_frames": [44, 76],
    "peak_fraction": [0.035, 0.30],
    "quiet_through": 32,
    "quiet_from": 93,
    "max_quiet_fraction": 0.006,
    "max_foreground_change": 0.20,
    "near_crest_height": 0.20,
    "min_near_share": 0.60,
    "min_new_share": 0.10,
    "min_centroid_shift": 0.04,
}


def _read(path, expected_size):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular file")
    with path.open("rb") as stream:
        # Pillow can silently decode 16-bit RGB to 8-bit RGB. Check PNG IHDR first.
        header = stream.read(25)
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR" or header[24:] != b"\x08":
            raise ValueError("expected an 8-bit PNG")
        stream.seek(0)
        with Image.open(stream, formats=["PNG"]) as image:
            w, h = image.size
            if w * 9 != h * 16 or (expected_size and image.size != expected_size):
                raise ValueError("expected identical 16:9 dimensions")
            if image.is_animated:
                raise ValueError("expected a single PNG frame")
            has_alpha = "A" in image.getbands() or "transparency" in image.info
            if has_alpha and image.convert("RGBA").getchannel("A").getextrema()[0] != 255:
                raise ValueError("transparent pixels have no defined viewing background")
            rgb = image.convert("RGB")
            if w > 320:
                rgb = rgb.resize((320, 180), Image.Resampling.BOX)
            return image.size, rgb


def _regions(reference):
    """Estimate each column's skyline and verify both sides of the split."""
    w, h = reference.size
    sky = Image.new("L", reference.size)
    near = Image.new("L", reference.size)
    ground = Image.new("L", reference.size)
    heights = {}
    margin = max(1, round(0.015 * h))
    for x in range(w):
        cool = []
        warm = []
        for y in range(h):
            r, g, b = reference.getpixel((x, y))
            cool.append(b >= r + 6 and g >= r - 4 and b >= g - 8 and r + g + b >= 345)
            warm.append(r >= b + 18 and r >= g + 4)
        edge = sum(cool)
        if edge <= margin or edge >= h - margin:
            continue
        if sum(cool[:edge]) < 0.9 * edge or sum(warm[edge:]) < 0.70 * (h - edge):
            continue
        heights[x] = edge / h
        # Omit the antialiased edge and keep this mask fixed through the gust.
        for y in range(edge - margin):
            if cool[y]:
                sky.putpixel((x, y), 255)
                if edge - y <= h * _LIMITS["near_crest_height"]:
                    near.putpixel((x, y), 255)
        ground.paste(255, (x, edge + margin, x + 1, h))
    left = [v for x, v in heights.items() if x < w / 5]
    right = [v for x, v in heights.items() if x >= 4 * w / 5]
    metrics = {"supported_columns": len(heights) / w}
    if not left or not right or metrics["supported_columns"] < _LIMITS["min_supported_columns"]:
        return metrics, None
    metrics.update(
        sky_fraction=sum(heights.values()) / len(heights),
        left_y=median(left),
        right_y=median(right),
        rise=median(left) - median(right),
    )
    return metrics, (sky, near, ground)


def _changed(reference, frame):
    r, g, b = ImageChops.difference(reference, frame).split()
    delta = ImageChops.lighter(r, ImageChops.lighter(g, b))
    mask = delta.point(lambda v: 255 if v >= _LIMITS["min_channel_delta"] else 0)
    # Require local support (at least five of nine pixels) to discard speckle.
    return mask.filter(ImageFilter.BoxBlur(1)).point(lambda v: 255 if v >= 128 else 0)


def _count(mask):
    return mask.histogram()[255]


def _centroid(mask):
    w = mask.width
    return (sum(i % w for i, v in enumerate(mask.tobytes()) if v) / _count(mask) + 0.5) / w


def _between(value, bounds):
    return bounds[0] <= value <= bounds[1]


def _timing(masks, near, sky_pixels, metrics):
    areas = {i: _count(mask) / sky_pixels for i, mask in masks.items()}
    peak = max(areas.values())
    # A flat-topped gust can reach maximum area before its midpoint.
    peak_frame = min(areas, key=lambda i: (-areas[i], abs(i - 60)))
    active = [
        i
        for i, a in areas.items()
        if _between(i, _LIMITS["middle_frames"]) and a >= _LIMITS["active_fraction"]
    ]
    longest = run = 0
    previous = None
    for i in active:
        run = run + 1 if previous == i - 1 else 1
        longest = max(longest, run)
        previous = i
    metrics.update(
        peak_frame=peak_frame if peak else None,
        longest_active_run=longest,
        peak_fraction=peak,
        active_middle=len(active),
        early_max=max(a for i, a in areas.items() if i <= _LIMITS["quiet_through"]),
        late_max=max(a for i, a in areas.items() if i >= _LIMITS["quiet_from"]),
        final_fraction=areas[96],
        centroid_direction="unknown",
    )
    if active:
        metrics["active_span_middle"] = [active[0], active[-1]]
        metrics["near_share"] = sum(
            _count(ImageChops.darker(masks[i], near)) for i in active
        ) / sum(_count(masks[i]) for i in active)
    if len(active) >= _LIMITS["min_active_middle"]:
        third = len(active) // 3
        start = median(_centroid(masks[i]) for i in active[:third])
        end = median(_centroid(masks[i]) for i in active[-third:])
        shift = end - start
        metrics.update(centroid_start_x=start, centroid_end_x=end, centroid_shift=shift)
        if abs(shift) >= _LIMITS["min_centroid_shift"]:
            metrics["centroid_direction"] = "left" if shift < 0 else "right"
        # A fixed patch pulsing in brightness may simply grow into the peak mask.
        metrics["new_share"] = sum(
            _count(ImageChops.subtract(masks[i], masks[peak_frame])) / _count(masks[i])
            for i in active
        ) / len(active)

    failures = []
    if not _between(peak, _LIMITS["peak_fraction"]):
        failures.append("peak sky change outside veil range")
    if metrics["max_foreground_change"] > _LIMITS["max_foreground_change"]:
        failures.append("widespread foreground change")
    if max(metrics["early_max"], metrics["late_max"]) > _LIMITS["max_quiet_fraction"]:
        failures.append("early or closing sky is not quiet")
    if len(active) < _LIMITS["min_active_middle"]:
        failures.append("insufficient sustained middle change")
    elif longest < _LIMITS["min_active_run"]:
        failures.append("intermittent flashes without sustained change")
    elif not _between(peak_frame, _LIMITS["peak_frames"]):
        failures.append("peak outside middle window")
    elif metrics["near_share"] < _LIMITS["min_near_share"]:
        failures.append("change too far from crest")
    elif metrics["new_share"] < _LIMITS["min_new_share"]:
        failures.append("change stays within a fixed patch")
    return failures


def inspect(folder: Path) -> dict:
    """Inspect a directory containing exactly frame_0001.png through frame_0096.png."""
    metrics = {}

    def report(status, *reasons):
        return {
            "status": status,
            "reasons": list(reasons),
            "measurements": {
                k: round(v, 5) if isinstance(v, float) else v for k, v in metrics.items()
            },
            "limits": deepcopy(_LIMITS),
        }

    name = "frame directory"
    try:
        if {p.name for p in folder.iterdir()} != set(_NAMES):
            return report("inconclusive", "expected exactly frame_0001.png through frame_0096.png")
        name = _NAMES[0]
        size, reference = _read(folder / name, None)
        metrics.update(size=list(size), analysis_size=list(reference.size))
        composition, regions = _regions(reference)
        metrics.update(composition)
        if regions is None:
            return report("inconclusive", "cannot separate cool sky and warm dune reliably")
        sky, near, ground = regions
        masks = {1: Image.new("L", reference.size)}
        foreground_max = 0.0
        ground_pixels = _count(ground)
        for i, name in enumerate(_NAMES[1:], 2):
            _, frame = _read(folder / name, size)
            changed = _changed(reference, frame)
            masks[i] = ImageChops.darker(changed, sky)
            foreground_max = max(
                foreground_max, _count(ImageChops.darker(changed, ground)) / ground_pixels
            )
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        return report("inconclusive", f"{name}: {exc}")

    metrics["max_foreground_change"] = foreground_max
    failures = _timing(masks, near, _count(sky), metrics)
    if (
        not _between(metrics["sky_fraction"], _LIMITS["sky_fraction"])
        or metrics["left_y"] < _LIMITS["min_left_y"]
        or metrics["right_y"] > _LIMITS["max_right_y"]
        or metrics["rise"] < _LIMITS["min_rise"]
    ):
        failures.append("expected a lower-left to upper-right ridge across the middle")
    if failures:
        return report("fail", *failures)
    if metrics["centroid_direction"] == "right":
        return report("inconclusive", "visible change centroid moves right")
    return report("pass")
