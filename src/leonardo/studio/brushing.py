"""Pixel proxy for visible concentric grain on the fixed overhead Tin lid.

Compare radial detail on neighbouring arcs, allowing the response to change
sign around the lid. Display-luma thresholds are heuristic. Agreement
and frame counts measure support without estimating probabilities. Painted
rings can pass. This cannot establish the material, physical machining, or
motion of the reflection.
"""

from math import cos, sin, sqrt, tau
from operator import itemgetter
from pathlib import Path
from statistics import median

from PIL import Image

_SECTORS = 8
_SAMPLES = 16  # Per half-sector at each radius.
_LIMITS = {
    "min_paired_rms": 1.5,
    "min_agreement": 0.55,
    "min_peak_luma": 1,
    "min_reversals": 16,
    "min_center_to_null": 1.8,
    "min_sectors": 4,
    "min_frames": 48,
}
_NAMES = [f"frame_{n:04d}.png" for n in range(1, 97)]


def _frames(folder):
    if (folder / "frames").is_dir():
        folder = folder / "frames"
    names = {p.name for p in folder.iterdir() if p.suffix.lower() == ".png"}
    if names != set(_NAMES):
        raise ValueError(f"Unexpected or missing PNGs {sorted(names ^ set(_NAMES))}")
    size = None
    for name in _NAMES:
        path = folder / name
        try:
            # As in glint, verify the final CRC as well as decoding every frame.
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
                if image.mode == "RGBA" and image.getextrema()[3][0] < 255:
                    raise ValueError("Expected opaque pixels")
                yield image.convert("L")
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Invalid {name} ({exc})") from exc


def _arcs(width, height, dx, dy):
    # tin_film's horizontal field is 276 mm. The lid axis is at (+58, 0) mm.
    # Even with a 6 mm shift the 12..40 mm annulus clears the 47.5 mm bead.
    px = width / 276
    cx, cy = width / 2 + 58 * px + dx, height / 2 + dy
    radii = range(round(12 * px), round(40 * px) + 1)
    step = tau / (2 * _SECTORS * _SAMPLES)
    for half in range(2 * _SECTORS):
        angles = [(half * _SAMPLES + j + 0.5) * step for j in range(_SAMPLES)]
        # Cache nearest-pixel lookups for the entire take.
        yield [
            itemgetter(*(int(cy + r * sin(a)) * width + int(cx + r * cos(a)) for a in angles))
            for r in radii
        ]


def _samples(width, height):
    shift = round(6 * width / 276)
    offsets = [(0, 0), (shift, 0), (-shift, 0), (0, shift), (0, -shift)]
    return [list(_arcs(width, height, dx, dy)) for dx, dy in offsets]


def _profile(pixels, arc, scale):
    levels = [sum(sample(pixels)) / _SAMPLES for sample in arc]
    # Symmetric second differences remove linear gradients. Keep native
    # samples and average the one- and two-pixel responses at double size.
    if scale == 1:
        return [b - (a + c) / 2 for a, b, c in zip(levels, levels[1:], levels[2:])]
    return [
        levels[i] - (levels[i - 2] + levels[i - 1] + levels[i + 1] + levels[i + 2]) / 4
        for i in range(2, len(levels) - 2)
    ]


def _pair(a, b):
    # Shared power estimates detail at the same radius with the same sign.
    # Normalizing against both energies penalizes uncorrelated texture.
    power = energy = 0.0
    previous = reversals = 0
    threshold = _LIMITS["min_peak_luma"]
    for x, y in zip(a, b, strict=True):
        power += x * y
        energy += x * x + y * y
        # Require repeated visible peaks AND troughs, not a single bright ring.
        if x * y > 0 and min(abs(x), abs(y)) >= threshold:
            reversals += previous * x < 0
            previous = x
    return sqrt(max(0, power) / len(a)), 2 * power / energy if energy else 0, reversals


def _measure(image, samples):
    scale = image.width // 640
    pixels = image.tobytes()

    def sectors(arcs):
        profiles = (_profile(pixels, arc, scale) for arc in arcs)
        return [_pair(next(profiles), next(profiles)) for _ in range(_SECTORS)]

    center = sectors(samples[0])
    # Use the strongest of four miscentered controls on this same frame.
    null = max(median(r for r, _, _ in sectors(arcs)) for arcs in samples[1:])
    paired = median(r for r, _, _ in center)
    support = sum(
        rms >= _LIMITS["min_paired_rms"]
        and rms >= null * _LIMITS["min_center_to_null"]
        and agreement >= _LIMITS["min_agreement"]
        and reversals >= _LIMITS["min_reversals"]
        for rms, agreement, reversals in center
    )
    return {
        "paired_rms": paired,
        "excess_rms": paired - null,
        "shifted_rms": null,
        "agreement": median(a for _, a, _ in center),
        "reversals": median(n for _, _, n in center),
        "supporting_sectors": support,
    }


def inspect(folder: Path) -> dict:
    """Inspect a take or its frames directory. Incomplete evidence is inconclusive."""
    report = {
        "status": "inconclusive",
        "proxy": "Concentric luma detail on the fixed Tin lid. Painted rings can also pass.",
        "measurements": {},
        "limits": dict(_LIMITS),
        "reasons": [],
    }
    rows = []
    try:
        for image in _frames(folder):
            if not rows:
                size = image.size
                samples = _samples(*size)
            rows.append(_measure(image, samples))
    except (OSError, ValueError) as exc:
        report["reasons"].append(str(exc))
        return report

    support = [row["supporting_sectors"] for row in rows]
    count = sum(n >= _LIMITS["min_sectors"] for n in support)
    report["measurements"] = {
        "size": list(size),
        "frames": len(rows),
        "supporting_frames": count,
        "supporting_sectors_by_frame": support,
        **{f"median_{key}": median(row[key] for row in rows) for key in rows[0]},
    }
    if count < _LIMITS["min_frames"]:
        report["status"] = "fail"
        report["reasons"].append("Too few frames with repeated fine detail aligned to the lid")
    else:
        report["status"] = "pass"
    return report
