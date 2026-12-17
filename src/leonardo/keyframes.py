"""Minimum-key linear animation for scalar samples at integer frames."""

from collections.abc import Iterable
from fractions import Fraction
from itertools import chain, pairwise
from sys import float_info


def _scaled(values: Iterable[float]) -> tuple[list[int], int]:
    """Put finite samples on a common integer scale without rounding."""
    ratios = []
    for value in values:
        if type(value) not in (int, float) or not -float_info.max <= value <= float_info.max:
            raise ValueError("Expected finite numeric samples and tolerance")
        ratios.append(value.as_integer_ratio())
    # All denominators are powers of two, so the largest is a common multiple.
    scale = max((d for _, d in ratios), default=1)
    return [p * (scale // d) for p, d in ratios], scale


def compress(values: Iterable[float], tolerance: float) -> list[int]:
    """Return the fewest original keys within the inclusive error bound in meters.

    Frames form a DAG with one edge per feasible segment. Relax edges in frame
    order, using O(n²) time and O(n) space.
    """
    samples, _ = _scaled(chain(values, (tolerance,)))
    limit = samples.pop()
    if limit < 0:
        raise ValueError("Tolerance must be nonnegative")
    n = len(samples)
    if n < 2:
        return list(range(n))

    distance = [0] + [n] * (n - 1)
    previous = [-1] * n
    for start in range(n - 1):
        cost = distance[start] + 1
        if cost >= distance[-1]:
            continue

        # Bounds on slope are ratios. Initially -1/0 and 1/0 act as infinities
        # in the cross products, then the first sample sets both bounds.
        low, low_span = -1, 0
        high, high_span = 1, 0
        for end in range(start + 1, n):
            rise = samples[end] - samples[start]
            span = end - start
            if (
                cost < distance[end]
                and low * span <= rise * low_span
                and rise * high_span <= high * span
            ):
                distance[end] = cost
                previous[end] = start

            # A failed endpoint may still fit inside a longer segment. Only
            # an empty intersection rules out every later endpoint.
            if (rise - limit) * low_span > low * span:
                low, low_span = rise - limit, span
            if (rise + limit) * high_span < high * span:
                high, high_span = rise + limit, span
            if low * high_span > high * low_span:
                break

    path = [n - 1]
    while path[-1]:
        path.append(previous[path[-1]])
    path.reverse()
    return path


def reconstruct(values: Iterable[float], indices: Iterable[int]) -> list[float]:
    """Linearly interpolate between strictly increasing keys spanning the track."""
    samples, scale = _scaled(values)
    keys = list(indices)
    if not samples and not keys:
        return []
    if (
        not keys
        or any(type(i) is not int for i in keys)
        or keys[0] != 0
        or keys[-1] != len(samples) - 1
        or any(a >= b for a, b in pairwise(keys))
    ):
        raise ValueError("Keys must be increasing integer indices including both endpoints")

    result = [samples[0] / scale]
    for a, b in pairwise(keys):
        denominator = (b - a) * scale
        result.extend(
            ((b - i) * samples[a] + (i - a) * samples[b]) / denominator for i in range(a + 1, b + 1)
        )
    return result


def uniform(count: int, keys: int) -> list[int]:
    """Place keys uniformly across count frames, rounding ties to even."""
    if type(count) is not int or type(keys) is not int or count < 0:
        raise ValueError("Frame and key counts must be nonnegative integers")
    if not min(count, 2) <= keys <= count:
        raise ValueError("Key count must cover the endpoints and fit in the track")
    if keys < 2:
        return list(range(keys))
    step = Fraction(count - 1, keys - 1)
    return [round(i * step) for i in range(keys)]
