"""Compare the same physical surface across exposures using native pixel crops.

Choose the surface before fitting. Measure a moving neighbour and a stationary
control separately. A centre displacement between frames is not a shutter path.
The box length below is *additional* to the reference optics, unsigned, and
projected onto the sampled axis. Changing focus, reflections, foreshortening
and transverse texture motion can all masquerade as blur. Inspect the spread
and residuals and repeat on a second reference before changing a composite.
"""

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Estimate:
    strips: int
    accepted: int
    shift_px: float
    trail_px: float
    quartiles_px: tuple[float, float]
    # Median strip RMSE in input levels, re-registering for each trial length.
    errors: dict[float, float]


def _luma(image):
    if (
        not isinstance(image, np.ndarray)
        or image.ndim != 2
        or image.dtype.kind not in "uif"
        or min(image.shape) < 3
        or not np.isfinite(image).all()
        or image.min() < 0
        or image.max() > 255
    ):
        raise ValueError("expected a finite luma crop in 0..255")


def _kernels(shifts, lengths, margin):
    """Integrate a piecewise-linear reference over each centred exposure."""

    # Integral of the linear interpolation basis max(1 - abs(x), 0).
    def integral(x):
        return np.where(x < 0, 0.5 * np.clip(x + 1, 0, 1) ** 2, 1 - 0.5 * np.clip(1 - x, 0, 1) ** 2)

    offset = np.arange(-margin, margin + 1) + shifts[:, None]
    half = lengths[1:, None, None] / 2
    boxes = (integral(offset + half) - integral(offset - half)) / (2 * half)
    sharp = np.maximum(1 - abs(offset), 0)
    return np.concatenate((sharp[None], boxes))


def _strip(reference, target, bank, shifts, lengths):
    """Remove a constant black level and fit positive contrast for each trial."""
    target = target - target.mean()
    contrast = target.std()
    if contrast < 3:
        return None
    windows = np.lib.stride_tricks.sliding_window_view(reference, bank.shape[-1])
    predicted = bank @ windows.T
    predicted -= predicted.mean(axis=-1, keepdims=True)
    scale = np.maximum(predicted.std(axis=-1), 1e-9)
    correlation = (predicted @ target) / (len(target) * contrast * scale)
    i, j = np.unravel_index(correlation.argmax(), correlation.shape)
    peak = correlation[i, j]
    gain = peak * contrast / scale[i, j]
    if peak < 0.90 or not 0.45 <= gain <= 2.2:
        return None
    # The best fit may be beyond a search boundary. Repeated features and
    # linear ramps can also match at multiple translations or trail lengths.
    if i == len(lengths) - 1 or j in (0, len(shifts) - 1):
        return None
    distant = (abs(shifts - shifts[j]) >= 1.5) | (abs(lengths[:, None] - lengths[i]) >= 3)
    if np.any(correlation[distant] >= peak - 1e-5):
        return None
    best = np.clip(correlation.max(axis=1), 0, 1)
    return shifts[j], lengths[i], contrast * np.sqrt(1 - best**2)


def estimate(
    reference: np.ndarray,
    exposure: np.ndarray,
    *,
    clean: np.ndarray | None = None,
    strip_width: int = 7,
    search_px: int = 4,
    max_trail_px: int = 12,
) -> Estimate | None:
    """Fit vertical translation and a uniform trail on two roughly aligned luma crops.

    Use 0..255 levels and equal shapes. Transpose both crops and mask for X.
    The caller supplies coarse integer alignment by cropping. Add the exposure
    crop origin minus the reference origin to shift_px, positive down. Leave
    search_px + ceil(max_trail_px / 2) extra rows on both ends of each crop.
    No padding or data from outside the supplied region enters any trial.

    clean marks pixels known to be on the chosen surface in BOTH crops. Any
    invalid pixel removes its entire strip. Independent strip fits use quarter
    pixel translation and half pixel trail steps. Require at least three fits,
    a strict majority of complete strips and a sample within one trial step
    of the median. Otherwise return None. Quartiles describe spatial variation.
    A zero winner means no resolved additional blur.
    """
    if any(type(n) is not int or n < 1 for n in (strip_width, search_px, max_trail_px)):
        raise ValueError("positive integer strip width and search limits required")
    margin = search_px + (max_trail_px + 1) // 2
    for image in (reference, exposure):
        _luma(image)
    height, width = reference.shape
    if exposure.shape != reference.shape or height < 2 * margin + 12 or width < 3 * strip_width:
        raise ValueError("expected equal crops with room for the search")
    if clean is not None and (
        not isinstance(clean, np.ndarray) or clean.dtype != bool or clean.shape != reference.shape
    ):
        raise ValueError("expected a matching boolean support mask")

    shifts = np.arange(-4 * search_px, 4 * search_px + 1) / 4
    lengths = np.arange(2 * max_trail_px + 1) / 2
    bank = _kernels(shifts, lengths, margin)
    strips = reference.shape[1] // strip_width
    fits = []
    for index in range(strips):
        cols = slice(index * strip_width, (index + 1) * strip_width)
        if clean is not None and not clean[:, cols].all():
            continue
        ref = reference[:, cols].mean(axis=1, dtype=float)
        target = exposure[margin:-margin, cols].mean(axis=1, dtype=float)
        fit = _strip(ref, target, bank, shifts, lengths)
        if fit is not None:
            fits.append(fit)
    if len(fits) < 3 or 2 * len(fits) <= strips:
        return None
    positions, trails, errors = zip(*fits, strict=True)
    low, median, high = np.quantile(trails, (0.25, 0.5, 0.75))
    # Equally sized groups can put the median between two different surfaces.
    position = float(np.median(positions))
    if not any(abs(x - position) <= 0.25 and abs(t - median) <= 0.5 for x, t, _ in fits):
        return None
    return Estimate(
        strips,
        len(fits),
        position,
        float(median),
        (float(low), float(high)),
        dict(zip(lengths.tolist(), np.median(errors, axis=0).tolist(), strict=True)),
    )


def trial_rmse(reference, exposure, trail, *, search_px=3) -> float | None:
    """Compare a proposed 2D trail against a small, textured, clean exposure crop.

    Both crops use 0..255 luma. Centre the larger reference on the corresponding
    feature. Include a clean border on all sides for the registration search and
    half the largest proposed travel on each axis. Use identical crops for every
    trial. A centred shutter cannot distinguish (dx, dy) from (-dx, -dy).

    Refit translation, offset and contrast. Lower RMSE favours the proposed
    shape. Discard the comparison if any trial lacks support (None).
    """
    _luma(reference)
    _luma(exposure)
    vector = np.asarray(trail)
    if vector.shape != (2,) or vector.dtype.kind not in "uif" or not np.isfinite(vector).all():
        raise ValueError("expected a finite (dx, dy) trail")
    if type(search_px) is not int or search_px < 1:
        raise ValueError("expected a positive integer search radius")
    dx, dy = map(float, vector)
    h, w = exposure.shape
    height, width = h + 2 * search_px, w + 2 * search_px
    if reference.shape[0] - height < abs(dy) or reference.shape[1] - width < abs(dx):
        raise ValueError("insufficient clean reference border")
    ref = reference.astype(np.float32)
    observed = exposure.astype(np.float32)
    if observed.std() < 3:
        return None
    cy, cx = (np.array(ref.shape) - 1) / 2
    count = 1 + int(np.ceil(4 * np.hypot(dx, dy)))
    blurred = np.zeros((height, width), np.float64)
    for t in (np.arange(count) + 0.5) / count - 0.5:
        blurred += cv2.getRectSubPix(ref, (width, height), (cx + t * dx, cy + t * dy))
    blurred = (blurred / count).astype(np.float32)
    scores = cv2.matchTemplate(blurred, observed, cv2.TM_CCOEFF_NORMED)
    _, best, _, (x, y) = cv2.minMaxLoc(scores)
    if best < 0.8 or min(x, y) == 0 or max(x, y) == 2 * search_px:
        return None

    def peak(a, b, c):
        return 0.5 * (c - a) / max(2 * b - a - c, 1e-8)

    u = x + peak(*scores[y, x - 1 : x + 2])
    v = y + peak(*scores[y - 1 : y + 2, x])
    fitted = cv2.getRectSubPix(blurred, (w, h), (u + (w - 1) / 2, v + (h - 1) / 2))
    fitted -= fitted.mean()
    observed -= observed.mean()
    gain = (observed * fitted).mean() / max(fitted.var(), 1e-8)
    return float(np.sqrt(np.mean((observed - gain * fitted) ** 2)))


def edge_sigma(alpha: np.ndarray) -> float:
    """Median vertical RMS width of a complete isolated coverage edge in pixels.

    Supply one rising or falling edge per column of a normalized coverage crop.
    Measure each column before pooling so edge tilt does not inflate the width.
    Includes pixel sampling and all softening already present in the matte.
    """
    if (
        not isinstance(alpha, np.ndarray)
        or alpha.ndim != 2
        or alpha.dtype.kind not in "uif"
        or min(alpha.shape) < 3
        or not np.isfinite(alpha).all()
        or alpha.min() < 0
        or alpha.max() > 1
    ):
        raise ValueError("expected finite normalized coverage")
    delta = np.diff(alpha.astype(float), axis=0)
    mass = abs(delta).sum(axis=0)
    span = abs(delta.sum(axis=0))
    if np.any(span < 0.99) or np.any(mass - span > 1e-6):
        raise ValueError("expected a complete monotone edge in every column")
    weights = abs(delta) / mass
    y = np.arange(len(delta))[:, None]
    centre = (weights * y).sum(axis=0)
    return float(np.median(np.sqrt((weights * (y - centre) ** 2).sum(axis=0))))
