"""Shot-specific, stateless holdout for a thumb entering from camera right.

The bracket must stay in the crop and the thumb must show its nail and span
the right edge. The rounded outline is a stronger depth cue than skin colour
alone when another finger is immediately behind the mechanism.
"""

import cv2
import numpy as np


def _outline(tissue: np.ndarray) -> np.ndarray:
    # Each scanline has one cut. Moving it right over a skin pixel adds a
    # classification error, moving over a background pixel removes one.
    votes = np.where(tissue, 1, -1)
    cuts = np.argmin(votes.cumsum(axis=1, dtype=np.int32), axis=1) + 1

    # Bridge reflections on the metal and rows with skin on both sides.
    # Robustly fit the visible arc, limiting the influence of outlying cuts.
    y = np.arange(len(cuts))
    weights = np.ones_like(y, dtype=float)
    for _ in range(4):
        x = np.polyval(np.polyfit(y, cuts, 2, w=weights), y)
        weights = 12 / np.maximum(np.abs(x - cuts), 12)
    return x.astype(np.float32)


def _feather(crop: np.ndarray, edge: np.ndarray) -> np.ndarray:
    # Sample the original exposure across the fitted edge, before any
    # chroma smoothing. The dark metal brightens towards the thumb.
    y = np.arange(len(edge))[:, None]
    radius = 40
    x = np.rint(edge[y]).astype(int) + np.arange(-radius, radius + 1)
    lines = crop[y, x.clip(0, crop.shape[1] - 1)].mean(axis=2)
    left = lines[:, :10].mean(axis=1, keepdims=True)
    rise = lines[:, -10:].mean(axis=1, keepdims=True) - left

    # Nudge the arc towards the last half-light crossing. Cap the correction
    # at ten pixels and taper it away where both fingers look alike.
    below = lines[:, ::-1] < left + 0.5 * rise
    shift = radius - np.argmax(below, axis=1)
    confidence = ((rise[:, 0] - 25) / 50).clip(0, 1)
    correction = cv2.GaussianBlur(shift.clip(-10, 10) * confidence, (1, 0), 28)
    edge = edge + correction.ravel().astype(np.float32)

    # The 30–70% interval spans 40% of a uniform motion ramp. Measure it
    # over high-contrast rows of the base, avoiding the stud's highlights.
    middle = (lines >= left + 0.3 * rise) & (lines < left + 0.7 * rise)
    widths = middle.sum(axis=1)[(y[:, 0] >= 270) & (rise[:, 0] > 30)]
    spread = float(np.median(widths)) if widths.size else 6.0

    # Finish the ramp early at about 70% coverage, with two extra pixels
    # of protection. Exact plateaus keep all effect layers off the interior.
    start, stop = -1.25 * max(4, spread) - 2, 0.5 * spread - 2
    distance = np.arange(crop.shape[1], dtype=np.float32) - edge[:, None]
    t = ((distance - start) / (stop - start)).clip(0, 1)
    return t * t * (3 - 2 * t)


def foreground(rgb: np.ndarray) -> np.ndarray:
    """Return float32 coverage at [352:768, 1120:1760]. One protects the plate."""
    if rgb.shape != (1080, 1920, 3) or rgb.dtype != np.uint8:
        raise ValueError("Expected a native 1920 x 1080 uint8 RGB frame")
    crop = rgb[352:768, 1120:1760]
    r, g, b = cv2.blur(crop, (7, 9)).astype(np.int16).transpose(2, 0, 1)
    # Require a broad pale nail and a warm, vertically unbroken strip over the
    # bracket tip. The upper press and the rear finger can each mimic one.
    nail = (r > 205) & (g > 180) & (b > 160) & (r - g > 5) & (r - g < 52) & (g - b < 26)
    warm = (r >= 140) & (b >= 55) & (r - g >= 45) & (g - b < 25)
    through_tip = (nail | warm)[300:344, 460:540].mean(axis=0)
    if nail[:300, 480:].mean() < 0.05 or np.count_nonzero(through_tip > 0.85) < 16:
        return np.zeros(crop.shape[:2], dtype=np.float32)

    # Less blue than the rear finger, more blue than the brass.
    edge = _outline(nail | (warm & (g - b >= 8)))
    # A uniformly pale backdrop gives no identifiable left boundary.
    if np.median(edge) < 80:
        return np.zeros(crop.shape[:2], dtype=np.float32)
    return _feather(crop, edge)
