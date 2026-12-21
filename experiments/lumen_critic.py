"""Independent diagnostics for a composite against a registered full render.

Inputs are opaque, display-referred RGB in the same color space. MAEs average
absolute code differences over channels and pixels, normalized by 255. Peaks
are worst-channel errors, also normalized. Flags are heuristics for review.
Independent render noise can trigger them. Use take_metrics for acceptance limits.

The crop includes its boundary. The seam samples two pixels on either side
of each cut (corners can contribute to both directions). Interior excludes
the inner seam. Image edges are not cuts. Background includes the outer seam.
Empty regions score zero. A wrong placement can leave errors both inside and
outside the crop, or paired gains and losses within it. Neither proves a shift.

In 8-bit codes, flag a regional mean of 4, an 8x8 channel mean of 12, a
single-channel error of 48, or an eight-pixel seam segment mean of 8.
Highlight loss means a luma drop of at least 16 from 220 or brighter.
Clipping counts channels changed by at least 8 to exactly 0 or 255.
"""

from PIL import Image, ImageChops


def _total(histogram):
    return sum((i % 256) * n for i, n in enumerate(histogram))


def _peak(image):
    return max(high for _, high in image.getextrema())


def _region(error, pixels):
    """Return mean, worst pixel and worst rounded 8x8 mean (per channel)."""
    if not pixels:
        return 0.0, 0.0, 0.0
    counts = error.histogram()
    peak = max(i % 256 for i, n in enumerate(counts) if n)
    return _total(counts) / (3 * 255 * pixels), peak / 255, _peak(error.reduce(8)) / 255


def _large(mean, peak, tile):
    return mean >= 4 / 255 or peak >= 48 / 255 or tile >= 12 / 255


def _seam(error, box):
    x, y, right, bottom = box
    w, h = error.size
    total = samples = peak = 0
    # Reduce along each cut only. Even a single short, thin line can matter.
    for edge in (x, right):
        if 0 < edge < w:
            strip = error.crop((max(0, edge - 2), y, min(w, edge + 2), bottom))
            total += _total(strip.histogram())
            samples += strip.width * strip.height
            peak = max(peak, _peak(strip.reduce((1, 8))))
    for edge in (y, bottom):
        if 0 < edge < h:
            strip = error.crop((x, max(0, edge - 2), right, min(h, edge + 2)))
            total += _total(strip.histogram())
            samples += strip.width * strip.height
            peak = max(peak, _peak(strip.reduce((8, 1))))
    return total / (3 * 255 * samples) if samples else 0.0, peak / 255


def _photometry(reference, candidate, error):
    # Test at corresponding pixels. A replacement highlight or an already
    # saturated background must not obscure a loss elsewhere.
    luma = reference.convert("L")
    loss = ImageChops.subtract(luma, candidate.convert("L"))
    bright = luma.point(lambda v: 255 if v >= 220 else 0)
    missing = sum(loss.histogram(mask=bright)[16:])

    # Count channel samples newly driven to either rail by at least 8 codes.
    rails = candidate.point(([255] + [0] * 254 + [255]) * 3)
    clipped = ImageChops.darker(error, rails).histogram()
    return missing, sum(n for i, n in enumerate(clipped) if i % 256 >= 8)


def _motion(current, prior):
    red, green, blue = ImageChops.difference(current, prior).split()
    return ImageChops.lighter(red, ImageChops.lighter(green, blue))


def _temporal(reference, candidate, previous, box):
    if previous is None:
        return None, None, None, None
    # Max-channel motion catches hue changes even at constant luma. Test
    # stationary pixels locally so unrelated movement cannot hide a freeze.
    a = _motion(reference, previous[0])
    b = _motion(candidate, previous[1])
    still = b.point(lambda v: 255 if v <= 1 else 0)
    lost = ImageChops.darker(a, still)
    frozen = lost.point(lambda v: 255 if v >= 8 else 0)
    # At least a quarter of a 4x4 tile, or one very strong change.
    suspect = frozen.reduce(4).getextrema()[1] >= 64 or lost.getextrema()[1] >= 48
    x, y, right, bottom = box
    scale = 255 * (right - x) * (bottom - y)
    ref_motion = _total(a.crop(box).histogram()) / scale
    cand_motion = _total(b.crop(box).histogram()) / scale
    return ref_motion, cand_motion, frozen.histogram()[255], suspect


def assess(reference, candidate, bounds, previous=None):
    """Return a flat JSON record for equal-sized Pillow RGB frames.

    Bounds are half-open (left, bottom, right, top) from the bottom left.
    Optional previous is (previous_reference, previous_candidate), also full
    frames. Motion means use the current crop in both frames. Freeze, highlight
    and clipping counts cover the whole frame. Temporal fields are null without
    history. A static reference provides no evidence of a frozen candidate.
    """
    if previous is not None and (not isinstance(previous, (tuple, list)) or len(previous) != 2):
        raise ValueError("previous must be a reference and candidate pair")
    for image in (reference, candidate, *(previous or ())):
        if (
            not isinstance(image, Image.Image)
            or image.mode != "RGB"
            or image.size != reference.size
        ):
            raise ValueError("expected equal-sized RGB images")
    w, h = reference.size
    if (
        not isinstance(bounds, (tuple, list))
        or len(bounds) != 4
        or any(type(v) is not int for v in bounds)
    ):
        raise ValueError("expected four integer pixel bounds")
    x, low, right, high = bounds
    if not (0 <= x < right <= w and 0 <= low < high <= h):
        raise ValueError("bounds must be nonempty and within the frame")
    y, bottom = h - high, h - low
    box = x, y, right, bottom
    pixels = (right - x) * (bottom - y)
    outside = w * h - pixels
    error = ImageChops.difference(reference, candidate)
    crop = _region(error.crop(box), pixels)
    seam_mean, seam_peak = _seam(error, box)
    ix, iy = x + (2 if x else 0), y + (2 if y else 0)
    ir, ib = right - (2 if right < w else 0), bottom - (2 if bottom < h else 0)
    interior = (0.0, 0.0, 0.0)
    if ix < ir and iy < ib:
        interior = _region(error.crop((ix, iy, ir, ib)), (ir - ix) * (ib - iy))
    missing, clipped = _photometry(reference, candidate, error)
    ref_motion, cand_motion, frozen, freeze = _temporal(reference, candidate, previous, box)

    # Zero the crop in our private buffer. Background tile means include
    # these zeros for tiles straddling the cut, but the MAE excludes them.
    error.paste((0, 0, 0), box)
    background = _region(error, outside)
    wrong_crop = _large(*crop) and _large(*background)
    # A one-pixel translation gives thin opposite-signed errors that can
    # individually fall below both the regional and tile mean thresholds.
    if not wrong_crop and crop[1] >= 24 / 255:
        a, b = reference.crop(box), candidate.crop(box)
        gains = ImageChops.subtract(b, a).getextrema()
        losses = ImageChops.subtract(a, b).getextrema()
        wrong_crop = any(min(gain[1], loss[1]) >= 24 for gain, loss in zip(gains, losses))

    result = {
        "rgb_mae": (crop[0] * pixels + background[0] * outside) / (w * h),
        "seam_rgb_mae": seam_mean,
        "seam_segment_peak": seam_peak,
        "missing_highlight_pixels": missing,
        "clipped_channels": clipped,
        "reference_crop_motion": ref_motion,
        "candidate_crop_motion": cand_motion,
        "frozen_pixels": frozen,
        "suspect_seam": seam_peak >= 8 / 255,
        "suspect_missing_highlight": missing > 0,
        "suspect_clipping": clipped > 0,
        "suspect_wrong_crop": wrong_crop,
        "suspect_freeze": freeze,
    }
    for name, stats in (("crop", crop), ("interior", interior), ("background", background)):
        result[f"{name}_rgb_mae"], result[f"{name}_peak"], result[f"{name}_tile_peak"] = stats
        result[f"suspect_{name}"] = _large(*stats)
    result["suspicious"] = any(v for k, v in result.items() if k.startswith("suspect_"))
    return result
