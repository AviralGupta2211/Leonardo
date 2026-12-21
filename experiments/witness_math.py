"""Two-reference diagnostics for one aligned RGB frame.

Use candidate x (seed 37) and two renders a, b with identical reference
settings and independent seeds (e.g. 101 and 211). The caller establishes
alignment, settings and seed provenance. Production frames are 1920x1080.

Average over all pixels and channels in displayed RGB code space scaled
to [0, 1]. Conditional on x, assume a and b are i.i.d. draws independent
of x, with per-component mean mu and variance v. Then

    E[(x-a)(x-b) | x] = (x-mu)^2
    E[(a-b)^2 / 2] = v

No independence across pixels or channels is needed for these expectations.
The signed estimate can be negative on a single pair. It targets distance
to the reference mean, which can itself be biased. Neither the estimate nor
overlapping structural failures establish ground truth.
"""

from PIL import Image, ImageChops

from . import rescue_metric, take_metrics


def _squared_error(left, right):
    # RGB histograms concatenate three sets of 256 absolute difference bins.
    histogram = ImageChops.difference(left, right).histogram()
    return sum((i % 256) ** 2 * count for i, count in enumerate(histogram))


def measure(x: Image.Image, a: Image.Image, b: Image.Image) -> dict:
    """Return a JSON-safe frame summary for three equal-sized, nonempty RGB images.

    Suffixes xa, xb and ab identify the two candidate comparisons and the
    reference control. Count luma SSIM < 0.92 on the take_metrics 16x16 grid,
    including clipped edge blocks. failures_both counts the intersection.
    The worst persistent block minimizes the better of its two SSIM scores
    within that intersection. Ties go to the first in row-major order.
    Its half-open pixel box and score are both None for an empty intersection.
    """
    if any(image.mode != "RGB" for image in (x, a, b)):
        raise ValueError("Expected three RGB images")
    if x.size != a.size or x.size != b.size or min(x.size) <= 0:
        raise ValueError("Expected matching nonempty image dimensions")

    # 2(x-a)(x-b) = (x-a)^2 + (x-b)^2 - (a-b)^2. Subtract exact integer
    # sums before normalization so near-cancellation preserves the sign.
    xa = _squared_error(x, a)
    xb = _squared_error(x, b)
    ab = _squared_error(a, b)
    scale = x.width * x.height * 3 * 255**2

    scores_xa = rescue_metric.scores(x, a)
    scores_xb = rescue_metric.scores(x, b)
    scores_ab = rescue_metric.scores(a, b)
    floor = take_metrics._LIMITS["min_ssim"]
    both = agreed = 0
    worst = None
    worst_box = None
    for index, (sa, sb) in enumerate(zip(scores_xa, scores_xb, strict=True)):
        better = max(sa, sb)
        if better < floor:
            both += 1
            if scores_ab[index] >= floor:
                agreed += 1
            if worst is None or better < worst:
                worst = better
                worst_box = take_metrics._box(index, x.size)

    return {
        "signed_mse": (xa + xb - ab) / (2 * scale),
        "mse_xa": xa / scale,
        "mse_xb": xb / scale,
        "noise_floor": ab / (2 * scale),
        "blocks": len(scores_xa),
        "failures_xa": sum(s < floor for s in scores_xa),
        "failures_xb": sum(s < floor for s in scores_xb),
        "failures_ab": sum(s < floor for s in scores_ab),
        "failures_both": both,
        "failures_both_with_agreement": agreed,
        "worst_persistent_xyxy": worst_box,
        "worst_persistent_ssim": worst,
    }
