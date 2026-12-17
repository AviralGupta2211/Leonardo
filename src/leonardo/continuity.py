"""Cross-check isolated horizontal jumps with the actual rendered pixels."""

from pathlib import Path
from statistics import mean

from PIL import Image, ImageChops, ImageStat

THRESHOLD = 0.055
WIDTH = 192


def _strip(path: Path):
    with Image.open(path, formats=["PNG"]) as im:
        w, h = im.size
        # Restrict evidence to the middle of the shot. The pedestal can remain
        # static during subject motion and highlight changes can move its centroid.
        return (
            im.crop((0, h // 5, w, 2 * h // 3))
            .convert("L")
            .resize((WIDTH, 48), Image.Resampling.BOX)
        )


def _error(first, second, delta):
    pad = WIDTH // 4
    ref = first.crop((pad, 0, WIDTH - pad, 48))
    target = second.crop((pad + delta, 0, WIDTH - pad + delta, 48))
    return ImageStat.Stat(ImageChops.difference(ref, target)).mean[0]


def inspect_motion(folder: Path, frames: list[dict]) -> list[dict]:
    """Return suspected peaks, with independent image alignment evidence.

    An ordinary pan has large velocity but small second difference. Only a
    reversal with a matching one-frame displacement in both views is actionable.
    """
    center = [(f["bbox"][0] + f["bbox"][2]) / 2 for f in frames]
    peaks = []
    for i in range(1, len(center) - 1):
        left = center[i] - center[i - 1]
        right = center[i] - center[i + 1]
        if left * right <= 0 or min(abs(left), abs(right)) < THRESHOLD:
            continue
        jump = mean((left, right))
        if abs(left - right) > 0.03:
            continue
        a, b, c = (
            _strip(folder / f"frame_{frames[j]['frame']:04d}.png") for j in (i - 1, i, i + 1)
        )
        # Search both directions without using the projected offset as a hint.
        delta = min(
            range(-WIDTH // 4, WIDTH // 4 + 1), key=lambda x: _error(a, b, x) + _error(c, b, x)
        )
        aligned = _error(a, b, delta) + _error(c, b, delta)
        original = _error(a, b, 0) + _error(c, b, 0)
        ratio = aligned / max(original, 1e-9)
        peaks.append(
            {
                "frame": frames[i]["frame"],
                "projected_shift": jump,
                "pixel_shift": delta / WIDTH,
                "relative_error": ratio,
                "confirmed": abs(delta / WIDTH - jump) < 0.02 and ratio < 0.55 and original > 4.0,
            }
        )
    return peaks
