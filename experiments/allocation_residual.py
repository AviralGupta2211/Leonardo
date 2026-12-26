"""Offline two-seed luma diagnostics on a fixed grid of 16 by 16 pixel blocks.

All statistics use displayed 8-bit luma codes. Let e_i = C_i - R_i for candidate
C and reference R. For each of total, dc (block means broadcast to actual pixels)
and ac (subtract those means), apply the same projection to every input. Then

    sse             = (||e0||² + ||e1||²) / 2
    cross           = <e0, e1>
    target_noise    = ||C0 - C1||² / 2
    reference_noise = ||R0 - R1||² / 2
    all_pairs_sse   = sum_ij ||Ci - Rj||² / 4
    mean_shift      = all_pairs_sse - target_noise - reference_noise

Divide these sums by n for population means, and by 255² again for unit luma.
For fixed masks and mutually independent draws with common means within each
setting, cross and mean_shift both estimate squared distance between means.
Individual estimates can be negative. No independence across pixels is needed.
Masks selected using these same observations can bias those interpretations,
including held-out results. These diagnostics establish no physical cause.
"""

from itertools import combinations
from math import fsum, hypot

import numpy as np

_SIDE = 16
_ROWS = 4 * _SIDE
_COMPONENTS = ("total", "dc", "ac")


def _snapshot(candidates, controls):
    if any(not isinstance(p, (tuple, list)) or len(p) != 2 for p in (candidates, controls)):
        raise ValueError("Expected two candidates and two controls")
    images = (*candidates, *controls)
    for a in images:
        if not isinstance(a, np.ndarray) or a.ndim != 2 or a.dtype != np.uint8:
            raise ValueError("Expected 2D uint8 luma")
        if a.size == 0 or a.shape != images[0].shape:
            raise ValueError("Expected matching nonempty dimensions")
    if any(np.shares_memory(a, b) for a, b in combinations(images, 2)):
        raise ValueError("Aliased luma arrays")
    copies = tuple(np.array(a, copy=True, order="C") for a in images)
    if any(np.array_equal(a, b) for a, b in combinations(copies, 2)):
        raise ValueError("Duplicate decoded luma")
    return copies


def _groups(eligible, persistent, size):
    for mask in (eligible, persistent):
        if not isinstance(mask, (set, frozenset)) or any(
            isinstance(i, bool) or not isinstance(i, (int, np.integer)) or not 0 <= i < size
            for i in mask
        ):
            raise ValueError("Expected sets of valid raster block indices")
    if not persistent <= eligible:
        raise ValueError("Persistent blocks must be eligible")
    return {
        name: np.array(sorted(mask), dtype=np.intp)
        for name, mask in (
            ("all", eligible),
            ("persistent", persistent),
            ("other", eligible - persistent),
        )
    }


def _blocks(a):
    """Sum actual pixels, including the last partial row and column."""
    h, w = a.shape
    cols = np.add.reduceat(a, np.arange(0, w, _SIDE), axis=1, dtype=np.float64)
    return np.add.reduceat(cols, np.arange(0, h, _SIDE), axis=0).ravel()


def _bands(shape, n):
    h, w = shape
    counts = n.reshape(-1, (w + _SIDE - 1) // _SIDE)
    for start in range(0, h, _ROWS):
        end = min(h, start + _ROWS)
        yield start, end, counts[start // _SIDE : (end + _SIDE - 1) // _SIDE]


def _moments(images, n):
    def product(a, b):
        # Use a common denominator n per cell through all signed subtractions.
        total = n * _blocks(a * b)
        dc = _blocks(a) * _blocks(b)
        return np.stack((total, dc, total - dc))

    def noise(a, b):
        diff = np.subtract(a, b, dtype=np.float64)
        return 0.5 * product(diff, diff)

    c0, c1, r0, r1 = images
    e0 = np.subtract(c0, r0, dtype=np.float64)
    e1 = np.subtract(c1, r1, dtype=np.float64)
    paired = 0.5 * (product(e0, e0) + product(e1, e1))
    cross = product(e0, e1)
    target, reference = noise(c0, c1), noise(r0, r1)
    # ||(C0+C1-R0-R1)/2||² plus half the two per-draw noise estimates.
    all_pairs = 0.5 * (paired + cross + target + reference)
    return {
        "error_sum": np.stack((_blocks(e0), _blocks(e1))),
        "sse": paired / n,
        "cross": cross / n,
        "target_noise": target / n,
        "reference_noise": reference / n,
        "all_pairs_sse": all_pairs / n,
        "mean_shift": (all_pairs - target - reference) / n,
    }


def _strips(candidate, reference, n):
    """Keep a row of context on either side for central differences at strip seams."""
    h, w = candidate.shape
    for start, end, sizes in _bands(candidate.shape, n):
        top = max(0, start - 1)
        padded = candidate[top : end + 1].astype(np.float64)
        crop = slice(start - top, end - top)
        c = padded[crop]
        # One-sided differences only at frame edges. A singleton axis is flat.
        x = np.gradient(c, axis=1) if w > 1 else np.zeros_like(c)
        y = np.gradient(padded, axis=0)[crop] if h > 1 else np.zeros_like(c)
        yield c, c - reference[start:end], x, y, sizes


def _shift(xx, xy, yy, xe, ye):
    """Solve least squares on a radius-0.5 disk, including rank-deficient images."""
    # Half-code differences give exact quarter-code products. Scale to integers
    # so that a rank-one gradient field has an exactly zero determinant.
    a, b, c, u, v = (int(4 * t) for t in (xx, xy, yy, xe, ye))
    trace = a + c
    if trace == 0:
        return 0.0, 0.0
    det = a * c - b * b
    p, q = c * u - b * v, a * v - b * u
    # In rank one the right side lies in the eigenspace with eigenvalue trace.
    x, y = (p / det, q / det) if det else (u / trace, v / trace)
    if hypot(x, y) <= 0.5:
        return x, y

    # Solve (G + lambda I)s = h. The norm decreases monotonically with lambda.
    # A radial rescaling of an anisotropic unconstrained solution can miss the optimum.
    def solve(lam):
        divisor = det + lam * (trace + lam)
        return (p + lam * u) / divisor, (q + lam * v) / divisor

    lo, hi = 0.0, 4 * hypot(u, v)
    for _ in range(80):
        mid = (lo + hi) / 2
        if hypot(*solve(mid)) > 0.5:
            lo = mid
        else:
            hi = mid
    return solve(hi)


def _fit(strips, ids, pixels):
    """Fit three separate one-view models using eligible training pixels only."""
    parts = []
    for c, e, x, y, sizes in strips:
        n = sizes.ravel()
        sc, se = _blocks(c), _blocks(e)
        # Remove block DC before dividing to preserve exact zero covariance.
        cc = (n * _blocks(c * c) - sc * sc) / n
        ce = (n * _blocks(c * e) - sc * se) / n
        gram = (_blocks(x * x), _blocks(x * y), _blocks(y * y), _blocks(x * e), _blocks(y * e))
        parts.append(np.stack((se, cc, ce, *gram)))
    totals = np.concatenate(parts, axis=1)[:, ids].sum(axis=1)
    signed, energy, covariance, *gram = map(float, totals)
    offset = -signed / pixels if pixels else 0.0
    gain = 1 - covariance / energy if energy else 1.0
    shift = _shift(*gram)
    return {"offset": [offset], "contrast": [gain], "shift": list(shift)}


def _project(strips, fit):
    """Held-out squared residuals per block, without clipping or quantizing predictions."""
    dx, dy = fit["shift"]
    parts = {"baseline": [], "offset": [], "contrast": [], "shift": []}
    for c, e, x, y, sizes in strips:
        h, w = c.shape
        means = _blocks(c).reshape(sizes.shape) / sizes
        centered = c - means[np.arange(h)[:, None] // _SIDE, np.arange(w) // _SIDE]
        parts["baseline"].append(_blocks(e**2))
        parts["offset"].append(_blocks((e + fit["offset"][0]) ** 2))
        parts["contrast"].append(_blocks((e + (fit["contrast"][0] - 1) * centered) ** 2))
        parts["shift"].append(_blocks((e - dx * x - dy * y) ** 2))
    return {key: np.concatenate(rows) for key, rows in parts.items()}


def _direction(train, fit, scores, ids, pixels):
    def mse(sse):
        return fsum(sse) / pixels if pixels else None

    baseline = scores["baseline"][ids]
    row = {"train": train, "test": 1 - train, "baseline_mse": mse(baseline)}
    for name, coef in fit.items():
        projected = scores[name][ids]
        # A numerical tie affects block counts only. Keep every MSE unrounded.
        tol = (32 * np.finfo(float).eps) * np.maximum(1, np.maximum(baseline, projected))
        wins = int(np.count_nonzero(baseline - projected > tol))
        losses = int(np.count_nonzero(projected - baseline > tol))
        row[name] = {
            "coef": coef.copy(),
            "mse": mse(projected),
            "wins": wins,
            "losses": losses,
            "ties": len(ids) - wins - losses,
        }
    return row


def analyze(candidates, controls, eligible, persistent):
    """Summarize one pose and sample count. All return values are JSON-ready.

    Supply two pairs of uint8 arrays of shape (H,W). All four must be disjoint
    and have distinct luma content. Input values are checked again before return.
    The caller verifies image provenance, alignment, seeds and the #185 masks.
    Blocks are zero-based raster indices with ceil(W/16) columns. The all group
    is eligible, partitioned into persistent and other. Each includes block and
    pixel counts, error_sum for the two signed errors, and the three components
    defined above. Empty groups have zero sums and null MSEs.

    fits[train] uses all eligible pixels from pair train, then scores the other
    pair in each group with unchanged least-squares coefficients. Offset adds a
    code value. Contrast multiplies deviations from each block's own candidate
    mean by one unconstrained gain. Shift [dx,dy] translates content right/down using
    C(x-dx,y-dy) approximately C - dx*C_x - dy*C_y with length at most 0.5.
    Gradient stencils use neighboring candidate pixels across block boundaries.
    Flat features or absent training data give identity adjustments. Wins and
    losses compare held-out block SSE with baseline, counting differences within
    32 binary64 epsilons times max(1, both SSEs) as ties. mean_mse averages the
    two directions in squared luma codes. No fitted image is returned.
    """
    images = _snapshot(candidates, controls)
    h, w = images[0].shape
    heights = np.minimum(_SIDE, np.arange(h, 0, -_SIDE))
    widths = np.minimum(_SIDE, np.arange(w, 0, -_SIDE))
    n = np.outer(heights, widths).ravel()
    groups = _groups(eligible, persistent, n.size)
    parts = [
        _moments(tuple(a[start:end] for a in images), sizes.ravel())
        for start, end, sizes in _bands((h, w), n)
    ]
    moments = {k: np.concatenate([row[k] for row in parts], axis=1) for k in parts[0]}
    sums = moments.pop("error_sum")

    def strips(i):
        return _strips(images[i], images[i + 2], n)

    all_ids = groups["all"]
    population = int(n[all_ids].sum())
    directions = []
    for train in (0, 1):
        test = 1 - train
        fit = _fit(strips(train), all_ids, population)
        scores = _project(strips(test), fit)
        directions.append((train, fit, scores))

    result = {}
    for name, ids in groups.items():
        count = int(n[ids].sum())
        fits = [_direction(*d, ids, count) for d in directions]
        group = {
            "blocks": len(ids),
            "n": count,
            "error_sum": [int(s[ids].sum()) for s in sums],
            "fits": fits,
        }
        for i, key in enumerate(_COMPONENTS):
            group[key] = {k: fsum(values[i, ids]) for k, values in moments.items()}
        group["mean_mse"] = {
            "baseline": group["total"]["sse"] / count if count else None,
            **{
                model: (fits[0][model]["mse"] + fits[1][model]["mse"]) / 2 if count else None
                for model in ("offset", "contrast", "shift")
            },
        }
        result[name] = group

    if any(
        not isinstance(a, np.ndarray) or a.dtype != b.dtype or not np.array_equal(a, b)
        for a, b in zip((*candidates, *controls), images, strict=True)
    ):
        raise ValueError("Changed luma during analysis")
    if set(groups["all"]) != eligible or set(groups["persistent"]) != persistent:
        raise ValueError("Changed grid during analysis")
    return result
