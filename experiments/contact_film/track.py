"""Attach to a fixed bent bracket using one annotated region at native resolution.

The setup is the front fastener's centre and nominal ellipse, the surrounding
metal sampling windows and the upper lip in the same reference image. Fit the
side face directly to that image every time. Never update templates through
occlusion. The fastener sits behind the side face, so also estimate parallax
from the rear corner of the upper lip after removing the side-face motion.

This is a local weak-perspective model. Roll is clockwise relative to the
reference, in image coordinates. Width is the scaled nominal major diameter.
Ratio estimates the projected circular top, with a floor near grazing angles.
Neither a calibrated camera nor the visibility of the fastener is inferred.
"""

import math

import cv2
import numpy as np

REFERENCE_FRAME = 300
FRAME_COUNT = 356
_CENTRE = complex(1424, 650)
_WIDTH = 148.0
_RATIO = 0.16
_ORIGIN = complex(900, 320)

# Centre x, y, half width and half height. First register the upper arm,
# then use the bend, upright and lower flange to increase the baseline.
_WINDOWS = (
    (1069, 531, 17, 16),
    (1116, 531, 24, 14),
    (1157, 531, 24, 14),
    (1200, 531, 24, 14),
    (1242, 531, 24, 14),
    (1280, 533, 22, 15),
    (1307, 546, 18, 15),
    (1293, 591, 9, 16),
    (1293, 635, 9, 16),
    (1324, 701, 16, 7),
    (1360, 701, 24, 7),
    (1410, 701, 24, 7),
    (1460, 701, 24, 7),
    (1510, 701, 24, 7),
    (1555, 701, 21, 7),
    (1594, 701, 21, 7),
)
_POINTS = np.array([complex(x, y) for x, y, _, _ in _WINDOWS])


def _detail(gray):
    # A bounded 8 px footprint, including prefilter. Suppress broad shadows
    # and clip highlights so they cannot dominate the surface texture.
    fine = cv2.GaussianBlur(gray, (5, 5), 0.85).astype(np.float32)
    high = np.clip(fine - cv2.GaussianBlur(fine, (13, 13), 3), -12, 12)
    # Quantize away floating-point noise in uniform occluders. Otherwise
    # normalized correlation can give spurious perfect scores on flat fields.
    return np.rint(high * 8) / 8


def _side_detail(gray):
    # Blank the held region before filtering, including in the reference.
    side = gray.copy()
    side[256:360, 417:] = 0
    return _detail(side)


def _subpixel(line, i):
    if i <= 0 or i >= len(line) - 1:
        return 0.0
    left, centre, right = map(float, line[i - 1 : i + 2])
    return 0.5 * (right - left) / (2 * centre - left - right + 1e-8)


def _match(ref, current, window, radius):
    x, y, w, h = window
    x -= int(_ORIGIN.real)
    y -= int(_ORIGIN.imag)
    template = ref[y - h : y + h + 1, x - w : x + w + 1]
    # TM_CCOEFF_NORMED returns 1 for constant templates.
    if template.std() < 1.0:
        return 0j, 0.0
    w += radius
    h += radius
    search = current[y - h : y + h + 1, x - w : x + w + 1]
    scores = cv2.matchTemplate(search, template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (u, v) = cv2.minMaxLoc(scores)
    dx = u - radius + _subpixel(scores[v], u)
    dy = v - radius + _subpixel(scores[:, u], v)
    return complex(dx, dy), score


def _fit(points, observed, scores, minimum):
    """Robust similarity q = a*p + b. Complex multiplication rotates and scales."""
    strong = scores >= 0.40
    if strong.sum() < minimum:
        return None
    delta = (observed - points)[strong]
    a = 1.0
    b = complex(np.median(delta.real), np.median(delta.imag))
    for cutoff in (16.0, 5.0, 2.5, 2.5):
        error = abs(a * points + b - observed)
        weights = np.maximum(scores - 0.38, 0) ** 1.5 / np.maximum(error / cutoff, 1) ** 2
        weights[error > 2 * cutoff] = 0
        if np.count_nonzero(weights) < minimum:
            return None
        weights /= weights.sum()
        p = weights @ points
        q = weights @ observed
        a = np.vdot(points - p, weights * (observed - q)) / (weights @ abs(points - p) ** 2)
        b = q - a * p
    residual = abs(a * points + b - observed)
    keep = strong & (residual <= 3.0)
    if (
        keep.sum() < minimum
        or np.ptp(points[keep].real) < 85
        or not 0.88 <= abs(a) <= 1.12
        or abs(np.angle(a, deg=True)) > 10
    ):
        return None
    return a, b, keep, float(np.sqrt(np.mean(residual[keep] ** 2)))


def _align(gray, a, b):
    offset = a * _ORIGIN + b - _ORIGIN
    matrix = np.array([[a.real, -a.imag, offset.real], [a.imag, a.real, offset.imag]])
    return cv2.warpAffine(
        gray, matrix, gray.shape[::-1], flags=cv2.WARP_INVERSE_MAP | cv2.INTER_LINEAR
    )


def _first_peak(profile, floor):
    # Scan in from the background. The nearer glint can be stronger.
    strong = profile[1:-1] >= max(floor, 0.4 * profile.max())
    peaks = np.flatnonzero(strong & (profile[1:-1] > profile[:-2]) & (profile[1:-1] >= profile[2:]))
    i = int(peaks[0] + 1) if len(peaks) else int(profile.argmax())
    return i + _subpixel(profile, i)


def _lip(gray):
    """Rear corner in rectified pixels. The top disappears as the end face opens."""
    cap = gray[130:258, 80:260]  # native (980, 450) through (1159, 577)
    blur = cv2.GaussianBlur(cap, (9, 9), 1.6)
    dx = abs(cv2.Sobel(blur, cv2.CV_32F, 1, 0, scale=0.125))
    dy = abs(cv2.Sobel(blur, cv2.CV_32F, 0, 1, scale=0.125))
    profile = dy[20:67, 92:160].mean(axis=1)
    if profile.max() < 1.6:
        return None
    top = 20 + _first_peak(profile, 1.2)
    y = round(top)
    # Locate the start of the long top edge at half contrast.
    tip = dy[y - 3 : y + 5, 50:100].max(axis=0)
    level = max(1.5, tip.max() * 0.5)
    crossing = np.flatnonzero(tip > level)
    if not len(crossing):
        return None
    k = int(crossing[0])
    x = 50 + k
    if k:
        x -= float((tip[k] - level) / (tip[k] - tip[k - 1]))
    # At oblique views the vertical end edge separates from the front
    # chamfer. Use a sustained edge and allow for the bevel at the corner.
    end = cv2.boxFilter(dx, -1, (1, 15))[y + 9 : y + 34, 30:82].max(axis=0)
    left = 30 + _first_peak(end, 2.0)
    if end.max() < 2:
        return None
    # A response far from the end face can be a background edge.
    if y >= 50 or abs(x - left) > 8:
        x = left + 2
    if top > 57 and left <= 55:
        side = dy[y - 11 : y + 26, round(left) + 3 : round(left) + 10].mean(axis=1)
        top = y - 11 + _first_peak(side, 1.7) - 2
    return complex(x, top)


def _register(ref, gray):
    # Protect the target even during the broad search. Only the top arm
    # can seed a pose. The coarse mask is applied before any convolution.
    upper = gray[:360, :510].copy()
    upper[235:, 370:] = 0
    features = _detail(upper)
    matches = [_match(ref, features, w, 120) for w in _WINDOWS[:5]]
    shifts, scores = map(np.array, zip(*matches, strict=True))
    rough = _fit(_POINTS[:5], _POINTS[:5] + shifts, scores, 3)
    if rough is None:
        return None
    a, b, _, _ = rough

    # In aligned coordinates no fine search (6 px), including filter
    # footprint (8 px), touches x >= 1317 and 576 <= y < 680. Both
    # fasteners and their surround lie within this excluded band.
    aligned = _align(gray, a, b)
    features = _side_detail(aligned)
    matches = [_match(ref, features, w, 6) for w in _WINDOWS]
    shifts, scores = map(np.array, zip(*matches, strict=True))
    fit = _fit(_POINTS, a * (_POINTS + shifts) + b, scores, 4)
    if fit is None:
        return None
    a, b, keep, rms = fit
    quality = float(np.median(scores[keep]))
    if quality < 0.5:
        return None
    aligned = _align(gray, a, b)
    metal = aligned[202:222, 185:353]
    n = int(keep.sum())
    lower = int(keep[9:].sum())
    # Support and residuals measure registration, not visibility, and
    # extrapolating from just one arm deserves a substantial discount.
    confidence = quality * (0.5 + 0.5 * n / len(keep)) / (1 + (rms / 2.5) ** 2)
    if lower == 0:
        confidence *= 0.7
    return (
        a,
        b,
        _lip(aligned),
        {
            "confidence": float(confidence),
            "inliers": n,
            "lower_inliers": lower,
            "residual_px": rms,
            "ncc": quality,
            "metal_luma": float(metal.mean() / 255),
        },
    )


def _records(fits):
    ref = fits[REFERENCE_FRAME]
    lip = ref[2] if ref else None
    if lip is not None and not (70 <= lip.real <= 90 and 28 <= lip.imag <= 52):
        lip = None

    rows = []
    for i, fit in enumerate(fits):
        if fit is None:
            rows.append(None)
            continue
        a, b, corner, stats = fit
        plane = a * _CENTRE + b
        depth = corner is not None and lip is not None
        shift = corner - lip if depth else 0j
        # Assume the mounting centre sits about half a lip depth behind
        # the side. A nominal 200 px lip depth converts pitch into aspect.
        centre = plane + a * (0.55 * shift)
        rows.append(
            {
                "i": i,
                "x": float(centre.real),
                "y": float(centre.imag),
                "plane_x": float(plane.real),
                "plane_y": float(plane.imag),
                "width": float(_WIDTH * abs(a)),
                "ratio": max(0.035, _RATIO - shift.imag / 200),
                "roll_deg": math.degrees(math.atan2(a.imag, a.real)),
                "valid": True,
                "mode": "measured",
                "interpolated": False,
                "parallax": depth,
                **stats,
            }
        )

    good = [i for i, row in enumerate(rows) if row is not None]
    # Keep rejected frames in the timeline. Never award tracking credit for
    # a linear bridge or for holding the nearest fit outside measured time.
    for i, row in enumerate(rows):
        if row is not None:
            continue
        bridge = bool(good and good[0] < i < good[-1])
        fallback = {
            "x": _CENTRE.real,
            "y": _CENTRE.imag,
            "width": _WIDTH,
            "ratio": _RATIO,
            "roll_deg": 0.0,
        }
        if good:
            for key in fallback:
                fallback[key] = float(np.interp(i, good, [rows[j][key] for j in good]))
        rows[i] = {
            "i": i,
            **fallback,
            "plane_x": None,
            "plane_y": None,
            "confidence": 0.0,
            "valid": False,
            "mode": "interpolated" if bridge else "held" if good else "unavailable",
            "interpolated": bridge,
            "parallax": False,
            "inliers": 0,
            "lower_inliers": 0,
            "residual_px": None,
            "ncc": None,
            "metal_luma": None,
        }
    return rows


def solve(frames):
    """Read one ordered RGB stream. Invalid poses remain explicit in all 356 rows.

    metal_luma is the mean code value (0..1) on the same upper metal face,
    sensitive to specular reflections. residual_px is in-sample, in native
    pixels. Confidence is a support heuristic, not a calibrated probability.
    """
    cv2.setNumThreads(1)
    pending = []
    fits = []
    for i, rgb in frames():
        if i != len(pending) + len(fits) or i >= FRAME_COUNT:
            raise ValueError("expected consecutive frames 0..355")
        if rgb.shape != (1080, 1920, 3) or rgb.dtype != np.uint8:
            raise ValueError("expected native 1920x1080 uint8 RGB")
        gray = cv2.cvtColor(rgb[320:820, 900:1760], cv2.COLOR_RGB2GRAY)
        if i < REFERENCE_FRAME:
            pending.append(gray)
            continue
        if i == REFERENCE_FRAME:
            ref = _side_detail(gray)
            fits.extend(_register(ref, frame) for frame in pending)
            pending.clear()
        fits.append(_register(ref, gray))
    if len(fits) != FRAME_COUNT:
        raise ValueError("expected 356 frames")
    return _records(fits)
