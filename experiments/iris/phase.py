"""Wrapped horizontal motion of the repeated grip pattern in IRIS 02.

For trusted 1920x1080 RGB16 PNGs, including RGB16 extracts of a decode.
Projection, camera motion, reflections and harmonic changes can all move
the peak. This measures neither physical rotation nor perceived quality.
"""

import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from .temporal import _read

FRAMES = range(65, 130)
# Four side-by-side tiles on the upper front of the grip, clear of trim
# and lettering throughout this framing. Treat each row independently so
# the slant of the ridges need not be known or fixed.
X, Y, WIDTH, HEIGHT = 416, 160, 768, 96
TILE = 192
WINDOW = np.hanning(TILE)
WINDOW /= WINDOW.sum()
PADDING = 8
FFT_SIZE = PADDING * TILE
# Search 5 to 16 repetitions per tile, plus a guard bin at each edge
# to distinguish an actual peak from the spectral tail of a broad glint.
BINS = np.arange(5 * PADDING - 1, 16 * PADDING + 2)


def spectrum(image):
    """Return horizontal complex amplitudes and row variance in 0..255 display codes."""
    if image.shape != (1080, 1920, 3) or image.dtype != np.uint16:
        raise ValueError("Expected a 1920x1080 BGR16 picture")
    crop = image[Y : Y + HEIGHT, X : X + WIDTH]
    rows = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).reshape(-1, TILE) / 257
    rows -= (rows * WINDOW).sum(axis=1, keepdims=True)
    variance = (rows**2 * WINDOW).sum(axis=1)
    coeff = np.fft.rfft(rows * WINDOW, n=FFT_SIZE)[:, BINS]
    return 2 * coeff, variance


def _peak(before, after):
    """Select a common frequency symmetrically and check for competing patterns."""
    a, va = before
    b, vb = after
    shared = np.minimum(abs(a), abs(b))
    strength = np.median(shared, axis=0)
    k = 1 + strength[1:-1].argmax()
    peak = strength[k] >= max(strength[k - 1], strength[k + 1])

    # A sinusoid of amplitude A contributes roughly A²/2 variance.
    def fraction(coeff, variance):
        return abs(coeff[:, k]) ** 2 / (2 * variance + 1e-12)

    power = np.minimum(fraction(a, va), fraction(b, vb))
    supported = (shared[:, k] >= 4) & (power >= 0.15)
    # Exclude the Hann main lobe (two unpadded bins on either side).
    rival = strength[abs(BINS - BINS[k]) >= 2 * PADDING].max()
    stats = {
        "strength_codes": float(strength[k]),
        "secondary_ratio": float(rival / strength[k]) if strength[k] else None,
        "coverage": float(supported.mean()),
    }
    cross = a[supported, k] * b[supported, k].conj()
    return stats, cross, float(FFT_SIZE / BINS[k]) if peak else None


def measure(before, after):
    """Measure signed motion between spectra. Swapping the frames conjugates the cross-power."""
    stats, cross, period = _peak(before, after)
    result = {
        **stats,
        "period_px": None,
        "coherence": None,
        "spread_cycles": None,
        "wrap_margin_cycles": None,
        "cycles": None,
        "dx_px": None,
        "inconclusive": None,
    }
    if stats["coverage"] < 0.6:
        result["inconclusive"] = "weak pattern"
        return result
    if period is None:
        result["inconclusive"] = "no in-band peak"
        return result
    if stats["secondary_ratio"] >= 0.9:
        result["inconclusive"] = "competing patterns"
        return result

    # A rightward shift gives the later Fourier coefficient negative phase.
    # Unit phasors give each supported row equal weight across the wrap seam.
    votes = cross / abs(cross)
    mean = votes.mean()
    result.update(period_px=period, coherence=min(1.0, float(abs(mean))))
    if abs(mean) < 0.9:
        result["inconclusive"] = "phase disagreement"
        return result

    cycles = np.angle(mean) / (2 * np.pi)
    residual = np.angle(votes * mean.conjugate()) / (2 * np.pi)
    spread = np.percentile(abs(residual), 90)
    margin = 0.5 - abs(cycles)
    result.update(spread_cycles=float(spread), wrap_margin_cycles=float(margin))
    if margin <= max(spread, 1e-6):
        result["inconclusive"] = "ambiguous at half a period"
    else:
        result.update(cycles=float(cycles), dx_px=float(cycles * period))
    return result


def run(pictures: Path) -> dict:
    """Stream adjacent pairs in order. Invalid or missing pictures abort the scan."""
    digest = hashlib.sha256()
    previous = None
    pairs = []
    for frame in FRAMES:
        image = _read(pictures / f"{frame:04}.png")
        digest.update(memoryview(image.astype("<u2", copy=False)))
        current = spectrum(image)
        if previous is not None:
            pairs.append({"frame": frame, **measure(previous, current)})
        previous = current
    return {
        "frames_bgr16_le_sha256": digest.hexdigest(),
        "roi_xywh": [X, Y, WIDTH, HEIGHT],
        "tile_width_px": TILE,
        "period_band_px": [FFT_SIZE / int(BINS[-2]), FFT_SIZE / int(BINS[1])],
        "motion": "Later frame of each pair. Positive right, wrapped to half a period. "
        "Camera, projection, reflections and harmonic changes can confound apparent motion.",
        "strength": "Peak median of the weaker row amplitude across both frames (0..255 scale).",
        "secondary": "Strongest amplitude outside the peak's Hann main lobe relative to "
        "the peak. Ratios >=0.9 leave the choice of pattern ambiguous.",
        "coverage": "Fraction of tile rows with amplitude >=4 and estimated variance share "
        ">=15% in both pictures. Require 60% support and circular coherence >=0.9.",
        "spread": "90th percentile circular deviation. Direction is ambiguous if this "
        "reaches the half-period boundary. Inconclusive pairs have null motion.",
        "pairs": pairs,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pictures", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args(argv)
    if args.report.exists() or args.report.is_symlink():
        raise FileExistsError(args.report)
    if args.report.resolve().is_relative_to(args.pictures.resolve()):
        parser.error("Keep the report outside the picture folder")
    report = run(args.pictures)
    with args.report.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
