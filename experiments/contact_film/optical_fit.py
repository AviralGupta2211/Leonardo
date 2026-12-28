"""Local display-space optical references for a tracked brass fastener on silver metal.

All regions are fixed relative to the caller's observation. No frame history, tracking,
image corrections or compositing. Run on the original plate, before adding the insert.
"""

import math
from numbers import Real

import cv2
import numpy as np


def _step_bank() -> tuple[np.ndarray, np.ndarray]:
    """Sample a Gaussian-blurred step at different widths and subpixel offsets."""
    sigma = np.arange(4, 41) / 10
    offsets = np.arange(-5, 6) / 5
    x = np.arange(8) - 3.5
    z = (x - offsets[:, None]) / (math.sqrt(2) * sigma[:, None, None])
    steps = np.vectorize(math.erf)(z).reshape(-1, 8)
    # Centering and unit norm remove the unknown black level and contrast.
    steps -= steps.mean(axis=1, keepdims=True)
    steps /= np.linalg.norm(steps, axis=1, keepdims=True)
    return np.repeat(sigma, len(offsets)), steps.astype(np.float32)


_SIGMA, _STEPS = _step_bank()


def _luma(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.astype(np.float32), cv2.COLOR_RGB2GRAY)


def _edge_widths(rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """Fit one strong vertical transition per three-column strip of the rim and lip."""
    gray = _luma(rgb)
    strips = cv2.blur(gray, (3, 1))[:, 1::3].T
    windows = np.lib.stride_tricks.sliding_window_view(strips, 8, axis=1)
    left = windows[:, :, 2] + windows[:, :, 3]
    right = windows[:, :, 4] + windows[:, :, 5]
    strength = abs(right - left)
    edges = windows[np.arange(len(strips)), strength.argmax(axis=1)]
    contrast = abs(edges[:, :2].mean(1) - edges[:, -2:].mean(1))

    edges -= edges.mean(axis=1, keepdims=True)
    edges /= np.maximum(np.linalg.norm(edges, axis=1, keepdims=True), 1)
    # Both polarities. Reject low contrast and poor step fits (e.g. a thin glint).
    scores = abs(np.einsum("ij,kj->ik", edges, _STEPS))
    accepted = np.flatnonzero((contrast >= 40) & (scores.max(axis=1) >= 0.985))
    widths = _SIGMA[scores[accepted].argmax(axis=1)]
    span = int(np.ptp(accepted)) * 3 if accepted.size else 0
    return widths, span


def _residuals(rgb: np.ndarray) -> np.ndarray:
    """White-noise-equivalent luma residual per smooth 8x8 tile below the fastener."""
    gray = _luma(rgb)
    # A second difference in both directions cancels ramps. The kernel's L2 norm
    # is one, so independent noise keeps its standard deviation through the filter.
    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32) / 6
    residual = cv2.filter2D(gray, -1, kernel)
    smooth = cv2.GaussianBlur(gray, (5, 5), 1)

    def tiles(a: np.ndarray) -> np.ndarray:
        return np.lib.stride_tricks.sliding_window_view(a[2:-2, 2:-2], (8, 8))[::8, ::8]

    # Select by low-frequency structure, independently of residual amplitude.
    base = tiles(smooth)
    axes = (-2, -1)
    flat = (base.std(axes) <= 5) & (base.min(axes) > 15) & (base.max(axes) < 240)
    return tiles(residual)[flat].std(axes)


def _materials_match(gold: np.ndarray, silver: np.ndarray) -> bool:
    """Require warm yellow above nearly neutral metal across the sample width."""

    def thirds(patch: np.ndarray) -> np.ndarray:
        return np.array([part.mean((0, 1)) for part in np.array_split(patch, 3, axis=1)])

    r, g, b = thirds(gold).T
    neutral = thirds(silver)

    def clipped(patch: np.ndarray) -> float:
        return float(np.any((patch <= 2) | (patch >= 253), axis=2).mean())

    return bool(
        np.all((r >= g - 4) & (g - b >= np.maximum(12, 0.32 * (r - b))))
        and np.all(np.ptp(neutral, axis=1) <= 6 + 0.30 * neutral.mean(axis=1))
        and neutral.min() > 18
        and neutral.max() < 240
        and max(clipped(gold), clipped(silver)) < 0.35
    )


def _summary(samples: np.ndarray) -> tuple[float, float]:
    low, median, high = np.quantile(samples, [0.25, 0.5, 0.75])
    return float(median), float(high - low)


def profile(rgb: np.ndarray, x: float, y: float, width: float) -> dict[str, bool | int | float]:
    """Measure the native RGB8 plate near the supplied center and apparent width.

    Use only keys whose corresponding *_available flag is true. Missing estimates
    are omitted. 'available' requires all three, 'uncertain' also flags weak support
    or broad scatter. IQRs describe variation among local samples. The frame must
    contain all sample windows. Supported apparent widths range from 80 to 240 px.

    gold_{r,g,b} and silver_{r,g,b} are mean 8-bit levels. light_scale (gold) and
    silver_scale are their decoded lumas divided by 255. Take ratios to a visible
    reference on the same material. Reflectance and exposure remain entangled.
    psf_sigma_px is an isotropic Gaussian approximation from nearly horizontal
    edges. It includes motion, material softness and codec effects. noise_sigma_8bit
    measures decoded luma residual, including fine texture and quantization.
    """
    result: dict[str, bool | int | float] = {
        "available": False,
        "uncertain": True,
        "light_available": False,
        "psf_available": False,
        "noise_available": False,
        "edge_count": 0,
        "flat_count": 0,
    }
    if (
        not isinstance(rgb, np.ndarray)
        or rgb.shape != (1080, 1920, 3)
        or rgb.dtype != np.uint8
        or not all(isinstance(v, Real) for v in (x, y, width))
        or not (0 <= x < 1920 and 0 <= y < 1080)
        or not 80 <= width <= 240
    ):
        return result

    x, y, width = float(x), float(y), float(width)
    if x < 0.45 * width or x + 0.65 * width > 1920 or y < 0.15 * width or y + 0.68 * width > 1080:
        return result

    def patch(left: float, top: float, right: float, bottom: float) -> np.ndarray:
        return rgb[
            round(y + top * width) : round(y + bottom * width),
            round(x + left * width) : round(x + right * width),
        ]

    # Include the front highlight and shaded band together. The strip below
    # samples the face of the carrier, avoiding its bright rolled edge.
    gold = patch(-0.34, -0.11, 0.34, 0.11)
    silver = patch(-0.34, 0.23, 0.34, 0.35)
    if not _materials_match(gold, silver):
        return result

    result["light_available"] = True
    for label, sample, key in (("gold", gold, "light_scale"), ("silver", silver, "silver_scale")):
        r, g, b = map(float, sample.mean((0, 1)))
        result.update({f"{label}_r": r, f"{label}_g": g, f"{label}_b": b})
        result[key] = (0.299 * r + 0.587 * g + 0.114 * b) / 255

    widths, span = _edge_widths(patch(-0.45, -0.15, 0.45, 0.46))
    noise = _residuals(patch(-0.45, 0.20, 0.65, 0.68))
    result.update(edge_count=len(widths), flat_count=len(noise))
    if len(widths) >= 6 and span >= 0.30 * width:
        sigma, spread = _summary(widths)
        # At either limit the step fit provides only a bound.
        if _SIGMA.min() < sigma < _SIGMA.max():
            result.update(psf_available=True, psf_sigma_px=sigma, psf_iqr_px=spread)
    if len(noise) >= 8:
        level, scatter = _summary(noise)
        if level <= 10:
            result.update(noise_available=True, noise_sigma_8bit=level, noise_iqr_8bit=scatter)
    if result["psf_available"] and result["noise_available"]:
        result["available"] = True
        result["uncertain"] = bool(
            len(widths) < 12
            or len(noise) < 16
            or result["psf_iqr_px"] > 0.8
            or result["psf_sigma_px"] >= 2.5  # Few plateau samples in an eight-pixel window.
            or result["noise_iqr_8bit"] > max(0.5, result["noise_sigma_8bit"])
            or result["light_scale"] < 0.3
        )
    return result
