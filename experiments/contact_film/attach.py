"""Photographic fit for one tracked insert. Work in a display-linear approximation.

This is not an inverse camera or an illumination solve. The visible fastener we
replace is itself a light reference. Transfer its low spatial frequencies to
the CG element. Never sample an occluding thumb as a highlight on the metal.
The soft contact extends the photographed shadow. No source pixels outside
the effect footprint are graded or dithered.
"""

import math

import cv2
import numpy as np

from . import matte, optical_fit
from .plate import need

BOX = np.s_[352:768, 1120:1760]
SIZE = (640, 416)


def linear(s):
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


def display(f):
    f = np.clip(f, 0, 1)
    return np.where(f <= 0.0031308, 12.92 * f, 1.055 * f ** (1 / 2.4) - 0.055)


def blur(image, sx, sy=None):
    return cv2.GaussianBlur(image, (0, 0), sigmaX=float(sx), sigmaY=float(sy or sx))


def check_motion(trail):
    need(np.shape(trail) == (2,) and math.hypot(*trail) < 14, "optics")


def registered(rgba, pose, soft, trail):
    """Project, integrate camera travel then match the photographed edge.

    The element's 15 mm gate contains the 10.076 mm diameter of the mount.
    Trail is the estimated smear in the photographed exposure itself.
    """
    h, w, c = rgba.shape
    need(w * 9 == h * 16 and c == 4 and rgba.dtype == np.uint16, "RGBA16 insert")
    check_motion(trail)
    need(math.isfinite(soft) and 0.25 <= soft <= 4, "optics")
    x, y = pose["x"] - 1120, pose["y"] - 352
    scale = 1.052 * pose["width"] * 15 / (10.076 * w)
    need(144 < x < 496 and 112 < y < 340 and 0.25 < scale < 0.9, "projection outside study")
    v = rgba.astype("f") / 65535
    v[:, :, :3] = linear(v[:, :, :3]) * v[:, :, 3:]
    # Registration is at the near middle of the wall of the mount.
    # Coordinates represent pixel centres in both images.
    matrix = np.array(
        [[scale, 0, x - (w - 1) * scale / 2], [0, scale, y - 1.75 - (h - 1) * scale / 2]]
    )
    taps = min(13, 1 + 2 * math.ceil(max(0, math.hypot(*trail) - 0.35) / 2))
    result = np.zeros((416, 640, 4), "f")
    for k in range(taps):
        offset = matrix.copy()
        offset[:, 2] += np.asarray(trail) * ((k + 0.5) / taps - 0.5)
        result += cv2.warpAffine(v, offset, SIZE, flags=cv2.INTER_LINEAR)
    result = blur(result / taps, soft)
    a = result[:, :, 3].clip(0, 1)
    return result[:, :, :3] / np.maximum(a[:, :, None], 0.00001), a


def motion(rows, j, times):
    """Native camera displacement across half of one original frame period.

    Use the bracket samples immediately bracketing this source time, never
    the longer 24 fps interval across cuts. This shutter length is assumed.
    """
    i = rows[j]["source"]
    left, right = max(0, i - 1), min(len(times) - 1, i + 1)
    need(left < right and times[right]["i"] == right and times[left]["i"] == left, "native timing")
    a, b = times[left], times[right]
    if not a["valid"] or not b["valid"]:
        return (0.0, 0.0)
    return tuple((b[k] - a[k]) * 0.5 / (right - left) for k in ("x", "y"))


def survey(rgb, pose):
    return optical_fit.profile(rgb, pose["x"], pose["y"], pose["width"])


def gold(original, hand, alpha, fit):
    """Use normalized convolution across missing gold samples under the finger."""
    r, g, b = original.transpose(2, 0, 1)
    valid = ((r > g + 0.025) & (g > b + 0.085) & (r > b + 0.18) & (r > 0.22)).astype("f")
    support = valid * alpha * (1 - hand) ** 2
    mass = blur(support, 11, 4)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    observed = blur(support * luma, 11, 4)
    if fit["light_available"]:
        reference = fit["light_scale"]
    elif support.sum() > 80:
        reference = float((support * luma).sum() / support.sum())
    else:
        reference = 0.48
    local = (observed + 0.08 * reference) / (mass + 0.08)
    # Keep some specularity on the insert. Restrict transfer to coarser
    # structure to avoid printing the old fastener onto the new dial.
    exposure = (0.58 * reference + 0.42 * local) / 0.645
    return np.clip(exposure, 0.40, 1.21), float(reference), float(support.sum())


def contact(alpha, x, y, width, roll):
    """Short ambient shadow on the mounting plate near the footprint."""
    v, u = np.ogrid[:416, :640]
    down = ((v - y) * math.cos(roll) - (u - x) * math.sin(roll)).astype("f")
    band = np.clip((down + 2) / 8, 0, 1) * np.clip((width * 0.23 - down) / 6, 0, 1)
    under = cv2.warpAffine(alpha, np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 1.6]]), SIZE)
    return band * (0.28 * blur(under, 3, 1.45) + 0.17 * blur(under, 7, 4))


def finish(rgb, element, pose, travel, *, simple=False):
    """Return a lossless replacement tile, editable layers and local diagnostics."""
    check_motion(travel)
    target = rgb[BOX]
    # The file is authoritative. Round the foreground once, before using
    # it for colour, lighting, grain, shadow, coverage or leak accounting.
    raw = matte.foreground(rgb)
    need(
        raw.shape == target.shape[:2]
        and np.isfinite(raw).all()
        and 0 <= raw.min()
        and raw.max() <= 1,
        "foreground",
    )
    screen = np.rint(raw * 65535).astype(np.float32) / 65535
    # A foreground colour must never become our reference, including in
    # the larger grain and edge windows. Fall back to the masked local
    # estimate and fixed optical prior if any of those windows is occluded.
    x, y, w = pose["x"], pose["y"], pose["width"]
    left, right = round(x - 0.45 * w) - 1120, round(x + 0.65 * w) - 1120
    top, bottom = round(y - 0.15 * w) - 352, round(y + 0.68 * w) - 352
    clear = 0 <= left < right <= SIZE[0] and 0 <= top < bottom <= SIZE[1]
    if clear and not screen[top:bottom, left:right].any():
        fit = survey(rgb, pose)
    else:
        fit = {
            "available": False,
            "uncertain": True,
            "light_available": False,
            "psf_available": False,
            "noise_available": False,
            "reference_hidden": True,
        }
    # The reference edge fit already includes motion. Deconvolve a uniform
    # trail's second moment before integrating explicitly along the motion.
    sigma = fit.get("psf_sigma_px", 1.46)
    residual = math.sqrt(max(0.36, min(4.0, sigma * sigma) - travel[1] ** 2 / 12))
    if simple:
        residual = 0.44
        travel = (0.0, 0.0)
    obj, alpha = registered(element, pose, residual, travel)
    need(alpha.sum() > 0, "empty projection")
    plate = target.astype("f") / 255
    exposure, light, support = gold(plate, screen, alpha, fit)
    x, y = pose["x"] - 1120, pose["y"] - 352
    shade = contact(alpha, x, y, pose["width"], math.radians(pose["roll_deg"]))
    noise = 0.0
    if simple:
        shade.fill(0)
        exposure.fill(1)
        ink = obj
        visible = np.ones_like(screen)
    else:
        # The photographed alloy is warmer and yellower than the studio key.
        # Retain a floor from the case and preserve hot ruby highlights.
        ink = (obj + 0.0045) * np.float32([1.12, 1.02, 0.65])
        strength = exposure[:, :, None] ** 2.02
        ink *= strength
        if pose["active"]:
            ink[:, :, 0] += (
                obj[:, :, 0]
                * np.clip(obj[:, :, 0] - 2 * obj[:, :, 1], 0, 1)
                * 0.31
                * (1 - np.minimum(1, strength[:, :, 0]))
            )
        visible = 1 - screen
        noise = float(np.clip(fit.get("noise_sigma_8bit", 0.52), 0.2, 1.6))
    base = linear(plate)
    lit = base * (1.0 - shade[:, :, None])
    # Keep the final 16-bit integer exactly on unaffected pixels, including
    # the interior of a blurred, moving occluder.
    full = lit + (ink - lit) * alpha[:, :, None]
    joined = base + (full - base) * visible[:, :, None]
    code = display(joined)
    if noise:
        rng = np.random.default_rng(260000 + pose["source"])
        grain = rng.standard_normal(alpha.shape, dtype=np.float32)
        code += ((noise / 255) * grain * visible * alpha)[:, :, None]
    value = np.rint(np.clip(code, 0, 1) * 65535).astype("uint16")
    hit = (visible > 0) & ((alpha > 0) | (shade > 0))
    old = target.astype("uint16") * 257
    value[~hit] = old[~hit]
    changed = np.any(value != old, axis=2)
    protected = (screen == 1) & (alpha > 0.01)
    leak = int(np.sum(changed & (screen == 1)))
    if not simple:
        need(leak == 0, "covered pixel edited")
    weight = alpha * visible
    layers = {
        "Foreground": screen,
        "Coverage": alpha,
        "Shadow": shade,
        "Light": exposure / 1.25,
        "Visible": weight,
    }
    return (
        value,
        layers,
        {
            "fit": fit,
            "light": light,
            "samples": support,
            "sigma": residual,
            "trail": list(travel),
            "noise": noise,
            "changed": int(changed.sum()),
            "covered": int(protected.sum()),
            "leaked": leak,
            "visible": float(weight.sum() / alpha.sum()),
            "shadow_area": int(((shade > 0.015) & (alpha < 0.5) & (visible > 0.5)).sum()),
        },
    )
