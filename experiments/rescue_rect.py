"""Choose disjoint, unpadded Cycles crops from a top-down block failure map."""

from itertools import pairwise
from math import isqrt, ulp

Rect = tuple[int, int, int, int]


def _prefix(scores: list[float], width: int, height: int) -> list[list[float]]:
    """Sum expected failed pixels on the crop grid, including partial blocks."""
    stride = (width + 15) // 16
    cols = (width + 31) // 32
    rows = (height + 31) // 32
    sums = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    for i, score in enumerate(scores):
        if not 0 <= score <= 1:
            raise ValueError("scores must be probabilities")
        y, x = divmod(i, stride)
        pixels = min(16, width - 16 * x) * min(16, height - 16 * y)
        sums[1 + y // 2][1 + x // 2] += score * pixels
    for prev, row in pairwise(sums):
        running = 0.0
        for x in range(1, cols + 1):
            running += row[x]
            row[x] = running + prev[x]
    return sums


def _mass(sums, rect: Rect) -> float:
    l, t, r, b = rect
    return (sums[b][r] - sums[t][r]) - (sums[b][l] - sums[t][l])


def _area(xs, ys, rect: Rect) -> int:
    l, t, r, b = rect
    return (xs[r] - xs[l]) * (ys[b] - ys[t])


def _single(sums, xs, ys, limit) -> list[Rect]:
    """Exact single crop in O(rows² * cols) using nonnegative mass."""
    best, rect = 0.0, None
    cols = len(xs) - 1
    for y0, top in enumerate(sums[:-1]):
        for y1 in range(y0 + 1, len(ys)):
            bottom = sums[y1]
            span = limit // (ys[y1] - ys[y0])
            # For each right edge only the widest affordable window is needed.
            # The clipped last column can sometimes fit one more grid cell.
            left = max(0, (xs[-1] - span + 31) // 32)
            if left >= cols:
                break
            mass = (bottom[cols] - top[cols]) - (bottom[left] - top[left])
            if mass > best:
                best, rect = mass, (left, y0, cols, y1)
            n = span // 32
            if not n:
                continue
            for right in range(n, cols):
                left = right - n
                mass = (bottom[right] - top[right]) - (bottom[left] - top[left])
                if mass > best:
                    best, rect = mass, (left, y0, right, y1)
    if not rect:
        return []
    # The widest window can include empty margins. Leave those pixels out.
    l, t, r, b = rect
    while _mass(sums, (l + 1, t, r, b)) == best:
        l += 1
    while _mass(sums, (l, t, r - 1, b)) == best:
        r -= 1
    while _mass(sums, (l, t + 1, r, b)) == best:
        t += 1
    while _mass(sums, (l, t, r, b - 1)) == best:
        b -= 1
    return [(l, t, r, b)]


def _overlap(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _grow(sums, xs, ys, limit, count, size) -> list[Rect]:
    """Compete new seeds against one-strip expansions by marginal mass per pixel."""
    cols, rows = len(xs) - 1, len(ys) - 1
    noise = ulp(sums[-1][-1]) * 4

    seeds = []
    for y in range(rows - size + 1):
        for x in range(cols - size + 1):
            rect = (x, y, x + size, y + size)
            area, mass = _area(xs, ys, rect), _mass(sums, rect)
            if area <= limit and mass > noise:
                seeds.append((mass / area, mass, area, rect))
    seeds.sort()

    chosen = []
    while True:
        best = 0.0
        index = len(chosen)
        # The free space and remaining budget only shrink, so discarded seeds
        # never become feasible again.
        if index < count:
            while seeds:
                density, _, area, rect = seeds[-1]
                if area <= limit and not any(_overlap(rect, old) for old in chosen):
                    best, cost, candidate = density, area, rect
                    break
                seeds.pop()
        for i, old in enumerate(chosen):
            l, t, r, b = old
            old_area, old_mass = _area(xs, ys, old), _mass(sums, old)
            for rect in ((l - 1, t, r, b), (l, t - 1, r, b), (l, t, r + 1, b), (l, t, r, b + 1)):
                if rect[0] < 0 or rect[1] < 0 or rect[2] > cols or rect[3] > rows:
                    continue
                delta = _area(xs, ys, rect) - old_area
                extra = _mass(sums, rect) - old_mass
                if delta > limit or extra <= noise or extra / delta < best:
                    continue
                if any(j != i and _overlap(rect, other) for j, other in enumerate(chosen)):
                    continue
                best, cost, candidate, index = extra / delta, delta, rect, i
        if not best:
            return chosen
        if index == len(chosen):
            chosen.append(candidate)
            seeds.pop()
        else:
            chosen[index] = candidate
        limit -= cost


def select(
    scores: list[float], width: int, height: int, budget: float, max_regions: int = 3
) -> list[Rect]:
    """Return exclusive pixel bounds (left, top, right, bottom) on a 32px grid.

    Scores are row-major probabilities for 16px blocks. Budget is a fraction
    of the true frame area. Compare the best single crop with greedy packings
    from individual hot cells and broader peaks. Multiple crops are heuristic.
    """
    if width <= 0 or height <= 0:
        raise ValueError("image dimensions must be positive")
    if len(scores) != ((width + 15) // 16) * ((height + 15) // 16):
        raise ValueError("expected one score per 16x16 block")
    if not 0 <= budget <= 1 or max_regions < 0:
        raise ValueError("expected a budget in [0, 1] and a nonnegative region count")
    limit = int(budget * (width * height))
    xs = [*range(0, width, 32), width]
    ys = [*range(0, height, 32), height]
    sums = _prefix(scores, width, height)
    if not max_regions or not sums[-1][-1] or limit < (width - xs[-2]) * (height - ys[-2]):
        return []
    options = [_single(sums, xs, ys, limit)]
    if max_regions > 1:
        # Larger seeds suppress isolated spikes. Aim for roughly half an
        # equal share of the budget per seed, leaving room for growth.
        broad = max(2, isqrt(limit // (2 * max_regions)) // 32)
        for size in (1, broad):
            options.append(_grow(sums, xs, ys, limit, max_regions, size))

    def rank(rects):
        mass = sum(_mass(sums, r) for r in rects)
        area = sum(_area(xs, ys, r) for r in rects)
        return mass, -area, -len(rects)

    chosen = max(options, key=rank)
    return [(xs[l], ys[t], xs[r], ys[b]) for l, t, r, b in chosen]
