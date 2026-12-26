"""Primary sample allocations for #185. Only the offline oracle sees failures.

Each cell costs its pixel count times its chosen spp. The budget is a ceiling, so
leftover primaries can stay unused. Allocations are always returned in raster order.
"""

from collections.abc import Sequence
from fractions import Fraction


def _remaining(pixels: Sequence[int], budget: int) -> int:
    if (
        not isinstance(pixels, Sequence)
        or not pixels
        or any(type(n) is not int or n <= 0 for n in pixels)
    ):
        raise ValueError("Expected a positive integer pixel count per cell")
    base = 4 * sum(pixels)
    if type(budget) is not int or budget < base:
        raise ValueError("Expected an integer budget covering 4 spp everywhere")
    return budget - base


def oracle(
    failures: Sequence[tuple[bool, bool, bool]], pixels: Sequence[int], budget: int
) -> tuple[int, ...]:
    """Repair the most 4 spp failures, then spend least, preferring earlier cells on ties.

    Each raster cell supplies three failure flags in order of 4, 8 and 16 spp.
    """
    remaining = _remaining(pixels, budget)
    if not isinstance(failures, Sequence) or len(failures) != len(pixels):
        raise ValueError("Expected one failure triple per cell")

    # Every repair is worth one cell. Its cheapest passing level dominates all other
    # upgrades, even if 16 fails after 8 passes. The cheapest k repairs therefore give
    # a lower bound on the cost of any k repairs, attained by this sorted prefix.
    repairs = []
    for i, row in enumerate(failures):
        if not isinstance(row, tuple) or len(row) != 3 or any(type(v) is not bool for v in row):
            raise ValueError("Expected three boolean failures at 4, 8 and 16 spp")
        fail4, fail8, fail16 = row
        if fail4 and not (fail8 and fail16):
            level = 16 if fail8 else 8
            repairs.append(((level - 4) * pixels[i], i, level))

    result = [4] * len(pixels)
    for cost, i, level in sorted(repairs):
        if cost > remaining:
            break
        result[i] = level
        remaining -= cost
    return tuple(result)


def ranked(order: Sequence[int], pixels: Sequence[int], budget: int) -> tuple[int, ...]:
    """Blindly promote each affordable cell from 4 to 16 spp in priority order."""
    remaining = _remaining(pixels, budget)
    count = len(pixels)
    if (
        not isinstance(order, Sequence)
        or len(order) != count
        or any(type(i) is not int for i in order)
        or set(order) != set(range(count))
    ):
        raise ValueError("Expected a permutation of the cell indices")

    result = [4] * count
    for i in order:
        cost = 12 * pixels[i]
        if cost <= remaining:
            result[i] = 16
            remaining -= cost
    return tuple(result)


def _score(luma: Sequence[int], width: int, height: int, x0: int, y0: int, side: int) -> Fraction:
    x1, y1 = min(x0 + side, width), min(y0 + side, height)
    low, high = 255, 0
    detail = jumps = 0
    for y in range(y0, y1):
        row = y * width
        above = row - width if y else row
        below = row + width if y + 1 < height else row
        for x in range(x0, x1):
            i = row + x
            p = luma[i]
            left = luma[i - 1] if x else p
            right = luma[i + 1] if x + 1 < width else p
            up, down = luma[above + x], luma[below + x]
            detail += abs(2 * p - left - right) + abs(2 * p - up - down)
            jumps += abs(p - left) + abs(p - right) + abs(p - up) + abs(p - down)
            low, high = min(low, p), max(high, p)

    # Both accumulated terms have four times the scale of a single luma difference.
    # Keep ties exact for cells of different areas, including the clipped bottom row.
    n = (x1 - x0) * (y1 - y0)
    return Fraction(2 * detail + jumps + 4 * n * (high - low), 16 * n)


def rank(luma: Sequence[int], width: int, height: int, side: int = 16) -> tuple[int, ...]:
    """Order raster cells by decreasing pilot-only risk, breaking ties in raster order.

    The frozen score in [0, 255] combines half the mean absolute deviation from the two
    neighbours' average on each axis, a quarter the mean absolute jump to the four neighbours,
    and a quarter the cell's luma range. Neighbours cross cells and clamp at image edges.
    """
    if any(type(n) is not int or n <= 0 for n in (width, height, side)):
        raise ValueError("Expected positive integer dimensions and cell side")
    if (
        not isinstance(luma, Sequence)
        or len(luma) != width * height
        or any(type(p) is not int or not 0 <= p <= 255 for p in luma)
    ):
        raise ValueError("Expected one row-major luma byte per pixel")

    scores = [
        _score(luma, width, height, x, y, side)
        for y in range(0, height, side)
        for x in range(0, width, side)
    ]
    return tuple(sorted(range(len(scores)), key=scores.__getitem__, reverse=True))
