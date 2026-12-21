"""Candidate-only predictors for 16-pixel block SSIM failures.

Train on concatenated feature rows and aligned bad-block flags. The returned
dict contains the initial log odds and additive trees in original feature
units. A leaf is a log-odds increment, an internal node is
[feature index, threshold, <= subtree, > subtree].
"""

from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from math import exp, log, sqrt
from random import Random

from PIL import Image, ImageChops

FEATURE_NAMES = (
    "luma",
    "luma_sd",
    "chroma",
    "saturation",
    "red_minus_green",
    "blue_minus_green",
    "edge",
    "edge_rms",
    "strong_edge_fraction",
    "directionality",
    "edge_to_contrast",
    "coarse_sd",
    "surround_luma",
    "luma_minus_surround",
    "surround_sd",
    "surround_edge",
    "peak_nearby_edge",
)
_BLOCK = 16
_SQUARE = [v * v for v in range(256)]
_STRONG = [int(v >= 12) for v in range(256)]
_Row = tuple[float, ...]


def _means(plane: Image.Image, factor: int = _BLOCK, lut=None) -> array:
    # Floating point reductions retain sub-code-value changes in dark/flat
    # blocks. Pillow divides partial sums by the number of actual pixels.
    values = plane.convert("F") if lut is None else plane.point(lut, "F")
    return array("f", values.reduce(factor).tobytes())


def _gradient(luma: Image.Image, shift: tuple[int, int]) -> Image.Image:
    # Leave the first row/column in place instead of wrapping the far edge.
    shifted = luma.copy()
    shifted.paste(luma, shift)
    return ImageChops.difference(luma, shifted)


def features(image: Image.Image) -> list[_Row]:
    """Return rows in raster order, including any right and bottom remainders."""
    if image.mode != "RGB" or min(image.size) == 0:
        raise ValueError("expected a nonempty 8-bit RGB image")

    luma = image.convert("L")
    means = _means(luma)
    squares = _means(luma, lut=_SQUARE)
    # Contrast remaining after 4x4 pooling separates broad shapes from grain.
    coarse = luma.reduce(4)
    low = _means(coarse, 4)
    low_sq = _means(coarse, 4, _SQUARE)

    r, g, b = image.split()
    bright = ImageChops.lighter(ImageChops.lighter(r, g), b)
    dark = ImageChops.darker(ImageChops.darker(r, g), b)
    chroma = _means(ImageChops.subtract(bright, dark))
    value = _means(bright)
    rgb = image.reduce(_BLOCK)
    width, height = rgb.size
    colors = rgb.tobytes()

    dx = _gradient(luma, (1, 0))
    dy = _gradient(luma, (0, 1))
    edge = ImageChops.lighter(dx, dy)
    strength = _means(edge)
    power = _means(edge, lut=_SQUARE)
    density = _means(edge, lut=_STRONG)
    imbalance = _means(ImageChops.difference(dx, dy))

    rows = []
    for i, mean in enumerate(means):
        y, x = divmod(i, width)
        red, green, blue = colors[3 * i : 3 * i + 3]
        sd = sqrt(max(0.0, squares[i] - mean * mean))
        # Clipped 3x3 block window, including the centre. Only content
        # statistics are exposed to the classifier.
        nearby = [
            j * width + k
            for j in range(max(0, y - 1), min(height, y + 2))
            for k in range(max(0, x - 1), min(width, x + 2))
        ]
        count = len(nearby)
        surround = sum(means[j] for j in nearby) / count
        variance = sum(squares[j] for j in nearby) / count - surround * surround
        edges = [strength[j] for j in nearby]
        rows.append(
            (
                mean,
                sd,
                chroma[i],
                chroma[i] / max(1.0, value[i]),
                float(red - green),
                float(blue - green),
                strength[i],
                sqrt(power[i]),
                density[i],
                imbalance[i] / (1.0 + strength[i]),
                strength[i] / (1.0 + sd),
                sqrt(max(0.0, low_sq[i] - low[i] ** 2)),
                surround,
                mean - surround,
                sqrt(max(0.0, variance)),
                sum(edges) / count,
                max(edges),
            )
        )
    return rows


def _bins(column):
    # Include both extreme gaps even if a rare value falls between quantiles.
    ordered = sorted(column)
    n = len(ordered)
    boundaries = {bisect_right(ordered, ordered[k * n // 64]) for k in range(64)}
    boundaries.add(bisect_left(ordered, ordered[-1]))
    cuts = []
    for i in sorted(boundaries):
        if 0 < i < n:
            lo, hi = ordered[i - 1], ordered[i]
            mid = (lo + hi) / 2
            cuts.append(mid if mid < hi else lo)
    return cuts, bytes(bisect_left(cuts, v) for v in column)


def _grow(indices, columns, gradients, weights, minimum, penalty, depth=3):
    """Greedy Newton step for logistic loss, with L2 shrinkage on leaves."""
    total = sum(gradients[i] for i in indices)
    weight = sum(weights[i] for i in indices)
    best = total * total / (weight + penalty)
    split = None
    if depth and len(indices) >= 2 * minimum:
        for feature, cuts, bins in columns:
            size = len(cuts) + 1
            sums = [0.0] * size
            masses = [0.0] * size
            counts = [0] * size
            for i in indices:
                b = bins[i]
                sums[b] += gradients[i]
                masses[b] += weights[i]
                counts[b] += 1
            left_sum = left_mass = 0.0
            count = 0
            for b, cut in enumerate(cuts):
                if not counts[b]:
                    continue
                left_sum += sums[b]
                left_mass += masses[b]
                count += counts[b]
                if count < minimum or len(indices) - count < minimum:
                    continue
                right_sum = total - left_sum
                score = left_sum * left_sum / (left_mass + penalty)
                score += right_sum * right_sum / (weight - left_mass + penalty)
                if score > best + 1e-10:
                    best = score
                    split = feature, cut, bins, b

    if split is None:
        return 0.18 * max(-2.0, min(2.0, total / (weight + penalty)))

    feature, cut, bins, boundary = split
    left, right = [], []
    for i in indices:
        (left if bins[i] <= boundary else right).append(i)
    args = columns, gradients, weights, minimum, penalty, depth - 1
    return [feature, cut, _grow(left, *args), _grow(right, *args)]


def _increment(tree, row):
    while isinstance(tree, list):
        feature, cut, left, right = tree
        tree = left if row[feature] <= cut else right
    return tree


def _check_width(X, width):
    if not width or any(len(row) != width for row in X):
        raise ValueError("inconsistent or zero feature width")


def train(X: Sequence[_Row], y: Sequence[bool]) -> dict:
    """Fit a deterministic JSON-serializable ensemble. True denotes failure."""
    n = len(X)
    if not n or n != len(y):
        raise ValueError("expected equally many nonempty feature rows and labels")
    width = len(X[0])
    _check_width(X, width)
    positives = sum(y)
    bias = log((positives + 0.5) / (n - positives + 0.5))
    trees = []
    names = list(FEATURE_NAMES) if width == len(FEATURE_NAMES) else [f"x{i}" for i in range(width)]
    model = {"features": names, "bias": bias, "trees": trees}
    if positives in (0, n):
        return model

    columns = []
    for j, col in enumerate(zip(*X)):
        cuts, bins = _bins(col)
        if cuts:
            columns.append((j, cuts, bins))
    if not columns:
        return model

    # Bound histogram work per tree and sample without class reweighting
    # so that the model learns the observed base rate.
    rng = Random(72)
    size = min(n, 12288)
    minimum = max(1, size // 512)
    penalty = min(1.0, size / 100)
    scores = [bias] * n
    for _ in range(24):
        sample = rng.sample(range(n), size) if n > size else range(n)
        subset = rng.sample(columns, min(10, len(columns)))
        probabilities = [1.0 / (1.0 + exp(-s)) for s in scores]
        gradients = [label - p for label, p in zip(y, probabilities)]
        weights = [p * (1.0 - p) for p in probabilities]
        tree = _grow(sample, subset, gradients, weights, minimum, penalty)
        trees.append(tree)
        scores = [s + _increment(tree, row) for s, row in zip(scores, X)]
    return model


def predict(model: dict, X: Sequence[_Row]) -> list[float]:
    """Predict one failure probability per row, preserving input order."""
    _check_width(X, len(model["features"]))
    bias, trees = model["bias"], model["trees"]
    return [1.0 / (1.0 + exp(-bias - sum(_increment(t, row) for t in trees))) for row in X]
