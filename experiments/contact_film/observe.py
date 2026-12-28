"""Independent image observations for the switch shot, in native pixel coordinates.

Two fixed search windows suit this framing. No tracking state, animation, audio, or
interpolation enters the measurements. The rivet ellipse describes the *visible
silhouette*, including the front wall. Its ratio is not a calibrated surface tilt.
"""

from itertools import groupby

import cv2
import numpy as np


def _lower_arc(contour, top, brightness):
    """Fit the near rim when the back rivet shares the same colour component."""
    # Only the lower part has two uncontaminated lateral extrema. Locate the
    # physical step up in brightness at the foot, inside the yellow reflection.
    x, y = contour.T
    lower = x[y >= top + 0.38 * (y.max() - top)]
    left, right = int(lower.min()), int(lower.max())
    cx, width = (left + right) / 2, right - left + 1
    # The far rivet can run into the left side. The exposed right end
    # should taper. A long vertical cut there shifts the centre left.
    end = y[(y >= top) & (abs(x - right) <= 1)]
    if width < 128 or len(np.unique(end)) > 0.42 * (y.max() - top):
        return None
    bottom = np.zeros(brightness.shape[1], dtype=int)
    np.maximum.at(bottom, x, y)
    cols = np.flatnonzero(abs(np.arange(len(bottom)) - cx) < 0.44 * width)
    probe = bottom[cols] + np.arange(-10, 2)[:, None]
    if probe.min() < 0 or probe.max() >= len(brightness):
        return None
    rise = np.gradient(brightness, axis=0)[probe, cols]
    edge = probe[rise.argmax(axis=0), np.arange(len(cols))]
    strong = rise.max(axis=0) > 6

    # Shallow roll approximation. A point on the lower half lies one vertical
    # radius plus the elliptical arc below the seam, with a linear roll term.
    dx = cols - cx
    model = np.column_stack((1 + np.sqrt(1 - (2 * dx / width) ** 2), dx))
    height = edge - top
    estimate = np.linalg.lstsq(model, height, rcond=None)[0]
    keep = strong & (np.abs(height - model @ estimate) < 3)
    if min(keep[dx < 0].mean(), keep[dx > 0].mean()) < 0.55:
        return None
    radius, slope = np.linalg.lstsq(model[keep], height[keep], rcond=None)[0]
    errors = np.abs(height - model @ [radius, slope])
    return cx, top + radius, width, 2 * radius, np.degrees(np.arctan(slope)), errors, strong


def _single(contour):
    """A separate cap has a complete outline. Reject clipped or boxy impostors."""
    if len(contour) < 12:
        return None
    (cx, cy), (minor, major), angle = cv2.fitEllipse(contour)
    if not (minor > 0 and major > 0):
        return None
    angle -= 90
    t = np.radians(angle)
    dx, dy = contour.T - np.array([[cx], [cy]])
    u = (dx * np.cos(t) + dy * np.sin(t)) / major
    v = (dy * np.cos(t) - dx * np.sin(t)) / minor
    errors = np.abs(np.hypot(u, v) - 0.5) * minor
    left, right = contour[:, 0].min(), contour[:, 0].max()
    missing = (left - (cx - major / 2), (cx + major / 2) - right)
    if max(missing) > 3 or min(missing) < -0.06 * major:
        return None

    # Fitting the union of two overlapping discs can give a small residual
    # but a centre between them. Look for inward dents on opposing flanks.
    hull = cv2.convexHull(contour)
    dents = [0.0, 0.0]
    for point in contour.tolist():
        if abs(point[0] - cx) > 0.2 * major:
            side = int(point[0] > cx)
            dents[side] = max(dents[side], cv2.pointPolygonTest(hull, point, True))
    if min(dents) > 4:
        return None
    return (left + right) / 2, cy, right - left + 1, minor, angle, errors, np.ones(len(dx), bool)


def _fit(contour, green, blue):
    """Disambiguate the front cap before attempting an ellipse fit."""
    x, y, w, h = cv2.boundingRect(contour)
    middle = green[y : y + h, x + w // 3 : x + 2 * w // 3].mean(axis=1)
    start = h // 4
    split = start + int(middle[start : round(h * 0.56)].argmin())
    contrast = min(middle[:split].max(), middle[split:].max()) - middle[split]
    if h > 0.24 * w and contrast > 14:
        return "seam", _lower_arc(contour, y + split, green + blue)

    # A deep waist can separate two touching matte ellipses even in the
    # absence of a highlight. A tall blob with no separation is ambiguous.
    if h > 0.32 * w:
        rows = contour[:, 1] - y
        left, right = np.full(h, x + w), np.zeros(h, dtype=int)
        np.minimum.at(left, rows, contour[:, 0])
        np.maximum.at(right, rows, contour[:, 0])
        spans = right - left
        waist = start + int(spans[start : h - start].argmin())
        if spans[waist] >= 0.70 * min(spans[:waist].max(), spans[waist:].max()):
            return "unresolved_merge", None
        return "waist", _single(contour[rows > waist])
    return "outline", _single(contour)


def _rivet(rgb):
    # Normalized yellow survives the passing shadow. The absolute colour test
    # below rejects nearly black patches with an unstable chromaticity.
    x0, y0 = 1280, 560
    crop = rgb[y0:700, x0:1560].astype(np.float32)
    r, g, b = cv2.split(cv2.GaussianBlur(crop, (0, 0), 1.5))
    yellow = np.minimum(r, g) - b
    mask = (yellow > 0.35 * np.minimum(r, g)).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    reason = "no_complete_rim"
    for c in sorted(contours, key=lambda p: p[:, 0, 1].max(), reverse=True):
        x, y, w, h = cv2.boundingRect(c)
        if not (128 <= w <= 210 and 14 <= h <= 0.65 * w):
            continue
        if min(x, y, mask.shape[1] - x - w, mask.shape[0] - y - h) < 3:
            continue
        method, fit = _fit(c[:, 0], g, b)
        if fit is None:
            reason = "unresolved_merge" if method == "unresolved_merge" else "weak_outline"
            continue
        cx, cy, width, height, angle, errors, strong = fit
        ratio = height / width
        # The upper, more distant cap alone must not become a reacquisition.
        if not (625 <= y0 + cy <= 680 and 128 <= width <= 210 and 0.10 <= ratio <= 0.35):
            continue
        if abs(angle) > 10 or not np.all(np.isfinite(errors)):
            continue
        core = yellow[round(cy) : y + h, round(cx - width / 6) : round(cx + width / 6)]
        if core.size == 0:
            continue
        colour = core.mean(axis=1).max()
        support = np.mean(strong & (errors < 3))
        if colour < 32 or support < 0.70:
            reason = "weak_outline"
            continue
        # Descriptive evidence strength, not a calibrated probability.
        confidence = support * min(1.0, colour / 80) / (1 + np.median(errors) / 5)
        return {
            "valid": True,
            "x": float(x0 + cx),
            "y": float(y0 + cy),
            "width": float(width),
            "ratio": float(ratio),
            "angle_deg": float(angle),
            "confidence": float(confidence),
            "method": method,
            "edge_support": float(support),
            "median_residual_px": float(np.median(errors)),
        }
    return {
        "valid": False,
        "x": None,
        "y": None,
        "width": None,
        "ratio": None,
        "angle_deg": None,
        "confidence": 0.0,
        "reason": reason,
    }


def _contact_span(rgb):
    """Vertical separation of the upper contact and moving blade's underside."""
    crop = rgb[500:650, 1075:1190].astype(np.float32)
    r, g, b = cv2.split(cv2.GaussianBlur(crop, (5, 5), 1))
    colour = (np.minimum(r, g) - b)[:75].mean(axis=1)
    upper = int(colour.argmax())
    # Look just to the left of the moving contact tip to avoid its shadow.
    strip = g[:, :40].mean(axis=1)
    if upper < 10 or colour[upper] < 12:
        return None
    if min(strip[upper - 10], strip[upper + 14]) - strip[upper] < 18:
        return None
    fall = (strip[:-5] - strip[5:])[upper + 26 : upper + 71]
    if fall.max() < 25:
        return None
    return 26 + int(fall.argmax()) + 2.5


def _events(spans):
    # Require an adjacent jump and evidence of stable geometry on both sides.
    # Never timestamp a change across missing observations.
    cycles = []
    press = None
    for i in range(2, len(spans) - 1):
        a, b = spans[i - 1 : i + 1]
        if a is None or b is None:
            press = None
            continue
        if abs(b - a) < 8:
            continue
        before = spans[max(0, i - 3) : i - 1]
        after = spans[i + 1 : i + 3]
        if not any(v is not None and abs(v - a) <= 3 for v in before):
            continue
        if not any(v is not None and abs(v - b) <= 3 for v in after):
            continue
        if b < a:
            press = i
        elif press is not None:
            cycles.append({"press": press, "release": i})
            press = None
    primary = max(cycles, key=lambda c: c["release"] - c["press"], default=None)
    return {
        "press": primary["press"] if primary else None,
        "release": primary["release"] if primary else None,
        "sound_cue": primary["press"] if primary else None,
        "cycles": cycles,
    }


def study(frames):
    """Read one native RGB stream. Report image evidence only, with zero-based indices.

    Width is the horizontal extent in pixels, ratio is minor / major, and angle_deg
    is clockwise from image horizontal. Invalid rows never borrow another frame's
    geometry. Gaps include both endpoints. contact_span_px is an edge separation,
    not the air gap. The sound cue is the first closed sample of the longest
    complete press. The image cannot resolve sub-frame impact or electrical bounce.
    """
    cv2.setNumThreads(1)
    rows = []
    for i, rgb in frames():
        if (
            isinstance(i, bool)
            or not isinstance(i, (int, np.integer))
            or i != len(rows)
            or i >= 356
        ):
            raise ValueError("Expected consecutive native indices 0..355")
        if rgb.shape != (1080, 1920, 3) or rgb.dtype != np.uint8:
            raise ValueError("Expected native 1920x1080 uint8 RGB")
        rows.append({"i": int(i), "contact_span_px": _contact_span(rgb), **_rivet(rgb)})
    if len(rows) != 356:
        raise ValueError("Expected 356 frames")
    gaps = []
    for valid, group in groupby(rows, key=lambda row: row["valid"]):
        if not valid:
            missing = [row["i"] for row in group]
            gaps.append({"start": missing[0], "end": missing[-1], "count": len(missing)})
    return {"rows": rows, "events": _events([row["contact_span_px"] for row in rows]), "gaps": gaps}
