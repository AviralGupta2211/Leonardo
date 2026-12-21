"""Outward-only Cycles borders in top-down, half-open pixels."""

from itertools import pairwise

if __package__:
    from .interval_plan import area, dimensions, union
    from .lathe_schema import require
else:
    from interval_plan import area, dimensions, union
    from lathe_schema import require

MODES = ("native", "fixed", "moving", "interval", "tight")
FRAMES = tuple(range(1, 97))
PILOT = (1, 48, 96)


def aligned(bound, size, grid, margin):
    """Quantize the four *removed margins*, including on a 1080-high film."""
    w, h = size
    x, y, r, b = bound
    require(
        all(type(v) is int for v in bound) and 0 <= x < r <= w and 0 <= y < b <= h,
        "Invalid projected box",
    )

    def remove(available):
        return max(0, available - margin) // grid * grid

    return remove(x), remove(y), w - remove(w - r), h - remove(h - b)


def _groups(boxes, limit):
    """Least submitted area with at most limit consecutive constant-size runs.

    Every aligned width is W modulo the grid step, likewise for H. Thus
    independent maxima are simultaneously attainable even at a film edge.
    DP[k,j] minimizes area on the first j poses ending in run number k.
    """
    n = len(boxes)
    dims = [dimensions(box) for box in boxes]
    if limit == 1:
        yield 0, n, max(w for w, _ in dims), max(h for _, h in dims)
        return
    costs = [[0] + [float("inf")] * n]
    previous = {}
    for k in range(1, min(n, limit) + 1):
        row = [float("inf")] * (n + 1)
        for end in range(k, n + 1):
            width = height = 0
            for start in range(end - 1, k - 2, -1):
                w, h = dims[start]
                width, height = max(width, w), max(height, h)
                candidate = costs[-1][start] + (end - start) * width * height
                if candidate < row[end]:
                    row[end] = candidate
                    previous[k, end] = start, width, height
        costs.append(row)
    k = min(range(1, len(costs)), key=lambda i: costs[i][n])
    end = n
    while k:
        start, width, height = previous[k, end]
        yield start, end, width, height
        k, end = k - 1, start


def _origins(boxes, width, height, size, grid):
    """Hold the same origin over the longest possible prefix, then repeat.

    A constant window can cover the prefix iff the legal origins intersect.
    Ending the first hold any earlier cannot reduce later holds, since a
    suffix of any cover is still feasible. Use the central legal grid point.
    """
    start = 0
    while start < len(boxes):
        left = top = 0
        right, bottom = size[0] - width, size[1] - height
        end = start
        while end < len(boxes):
            x, y, r, b = boxes[end]
            a, c = max(left, r - width), min(right, x)
            d, e = max(top, b - height), min(bottom, y)
            if a > c or d > e:
                break
            left, top, right, bottom = a, d, c, e
            end += 1
        require(end > start, "No feasible grid origin")
        x = (left + right) // (2 * grid) * grid
        y = (top + bottom) // (2 * grid) * grid
        yield from [(x, y, x + width, y + height)] * (end - start)
        start = end


def plan(mode, bounds, size, grid=32, margin=32, runs=4):
    """Plan the whole timeline even if the renderer will sample only three poses."""
    require(
        mode in MODES
        and len(size) == 2
        and all(type(v) is int and v > 0 for v in size)
        and type(grid) is int
        and grid in (32, 64)
        and type(margin) is int
        and 16 <= margin <= max(size)
        and type(runs) is int
        and 1 <= runs <= len(FRAMES),
        "Invalid window parameters",
    )
    if mode == "native":
        require(bounds is None, "Native control has no projection pass")
        return [(0, 0, *size)] * len(FRAMES)
    require(bounds and len(bounds) <= len(FRAMES), "Missing or excessive poses")
    boxes = [aligned(b, size, grid, margin) for b in bounds]
    if mode == "fixed":
        return [union(boxes)] * len(boxes)
    if mode == "tight":
        return boxes

    result = boxes.copy()
    for start, end, w, h in _groups(boxes, 1 if mode == "moving" else runs):
        result[start:end] = _origins(boxes[start:end], w, h, size, grid)
    return result


def schedule(job, bounds):
    require(bounds is None or len(bounds) == len(FRAMES), "Need all 96 bounds")
    rects = plan(job["mode"], bounds, job["size"], job["grid"], job["margin"], job["runs"])
    w, h = job["size"]
    dims = [dimensions(r) for r in rects]
    return {
        "bounds": bounds,
        "rects": [list(r) for r in rects],
        "fraction": sum(map(area, rects)) / (w * h * len(rects)),
        "size_runs": 1 + sum(a != b for a, b in pairwise(dims)),
        "rect_runs": 1 + sum(a != b for a, b in pairwise(rects)),
    }
