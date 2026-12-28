"""Flat-shutter silhouette coverage for the public ribbon in the film Python environment.

Each open training interval contributes its full duration at one withheld instant.
This is a numerical pinhole projection witness. It does not evaluate a renderer.
"""

import numpy as np

from . import audit, kinetic, samples
from .samples import need

_WIDTH, _HEIGHT = 1920, 1080
_PERIOD, _HALF = 3200, 672  # integer ticks per frame, and per half shutter
_SPAN = 2 * _HALF

# The exact kinetic.faces() disk has two long sides and two ends, wound CCW in +Y up.
_GRID = np.arange(729).reshape(81, 9)
_RIM = np.concatenate((_GRID[:-1, 0], _GRID[-1, :-1], _GRID[:0:-1, -1], _GRID[0, :0:-1]))
_NONADJACENT = np.triu(np.ones((len(_RIM), len(_RIM)), dtype=bool), k=2)
_NONADJACENT[0, -1] = False


def _clock(times):
    train, withheld = samples.grid()
    need(
        type(times) is np.ndarray
        and times.dtype == np.float64
        and times.shape == (796,)
        and np.array_equal(times, withheld)
        and train.shape == (797,)
        and np.all((train[:-1] < times) & (times < train[1:])),
        "expected the exact withheld clock, one marker inside each training interval",
    )
    ticks = np.rint(train * _PERIOD).astype(np.int64)
    frames = np.arange(1, 25)
    bounds = frames[:, None] * _PERIOD + [-_HALF, _HALF]
    # Both endpoints must be knots. Selecting by marker alone could silently
    # assign a straddling interval's entire weight to one side of the shutter.
    need(
        samples.PERIOD == _PERIOD
        and samples.OPEN == _HALF / _PERIOD
        and np.array_equal(samples.CENTRES, frames)
        and np.array_equal(ticks / _PERIOD, train)
        and np.isin(bounds, ticks).all()
        and np.isin(frames, train).all(),
        "training clock must contain every centre and shutter boundary",
    )
    return np.searchsorted(ticks, bounds), np.diff(ticks)


def _cross(u, v):
    return u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]


def _straddles(a, b, c, d):
    side_c = _cross(b - a, c - a)
    side_d = _cross(b - a, d - a)
    return (np.minimum(side_c, side_d) <= 0) & (np.maximum(side_c, side_d) >= 0)


def _simple(rim):
    end = np.roll(rim, -1, axis=0)
    lo, hi = np.minimum(rim, end), np.maximum(rim, end)
    overlap = (lo[:, None, 0] <= hi[:, 0]) & (lo[:, None, 1] <= hi[:, 1])
    i, j = np.nonzero(_NONADJACENT & overlap & overlap.T)
    if not len(i):
        return True
    a, b, c, d = rim[i], end[i], rim[j], end[j]
    # Inclusive tests also reject non-neighbour touches and collinear overlap.
    return not np.any(_straddles(a, b, c, d) & _straddles(c, d, a, b))


def _outlines(batch, count, faces):
    # Share only the input contract with audit. Solve the camera and measure
    # integrated occupancy independently of its vertex-distance calculation.
    points, poses, lenses = audit._batch(batch, count)
    need(points.shape[1] == _GRID.size, "expected all public ribbon vertices")
    outlines = np.empty((count, len(_RIM), 2))
    for index, (xyz, pose, lens) in enumerate(zip(points, poses, lenses, strict=True)):
        need(np.isfinite(xyz).all(), "nonfinite ribbon vertex")
        camera = np.linalg.solve(pose[:3, :3], (xyz - pose[:3, 3]).T)
        depth = -camera[2]
        need(np.all((0.001 <= depth) & (depth <= 40.0)), "invalid ribbon depth")
        xy = (camera[:2] * (lens * (_WIDTH / 36.0) / depth)).T
        need(np.isfinite(xy).all(), "nonfinite projection")

        # A disk with a simple boundary and strictly positive triangle signs
        # cannot cover a point twice. Interior directed edges cancel, leaving
        # the boundary winding number, at most one, as the sum of face windings.
        a, b, c = (xy[indices] for indices in faces.T)
        need(np.all(_cross(b - a, c - a) > 0), "expected positive projected winding")
        rim = xy[_RIM]
        need(_simple(rim), "projected ribbon boundary intersects itself")
        # Integer coordinates now denote pixel centres, rows increasing down.
        outlines[index] = rim * [1, -1] + [(_WIDTH - 1) / 2, (_HEIGHT - 1) / 2]
    return outlines


def _integrate(outlines, weights, top, bottom, areas):
    # Scan pixel centres using half-open spans. Accumulate signed crossings
    # first, then prefix-sum once per exposure instead of storing sample masks.
    delta = np.zeros((bottom - top, _WIDTH + 1), dtype=np.int32)
    for rim, weight in zip(outlines, weights, strict=True):
        y = np.ceil(rim[:, 1]).clip(top, bottom).astype(np.int32)
        end = np.roll(y, -1)
        counts = np.abs(end - y)
        edge = np.repeat(np.arange(len(rim)), counts)
        # Enumerate [first row, last row) separately along each edge.
        offsets = np.cumsum(counts) - counts
        rows = np.arange(len(edge)) + (np.minimum(y, end) - offsets)[edge]
        # Always interpolate from the upper endpoint so shared vertices on
        # pixel centres give exactly the same crossing in either direction.
        down = end[edge] > y[edge]
        following = (edge + 1) % len(rim)
        x0, y0 = rim[np.where(down, edge, following)].T
        x1, y1 = rim[np.where(down, following, edge)].T
        x = x0 + ((rows - y0) / (y1 - y0)) * (x1 - x0)
        cols = np.ceil(x).clip(0, _WIDTH).astype(np.int32)
        # With clockwise screen winding, a downward crossing enters the mask.
        sign = np.where(down, 1, -1)
        np.add.at(delta, (rows - top, cols), sign * weight)
        # Summing right minus left gives the binary area without a sample mask.
        areas.append(int(-np.sum(cols * sign)))
    return np.cumsum(delta[:, :-1], axis=1, dtype=np.int32)


def measure(times, reference, returned, faces, centres):
    """Compare two moving batches and a held reference-centre control at 1080p.

    Supply samples.grid()[1], audit-style tuples at those times, kinetic.faces()
    and the reference tuple at samples.CENTRES. Invalid inputs raise ValueError.
    Each arm's edge_mae uses the same reference pixels with fractional coverage,
    pooled over 24 exposures (None if none sweep). absolute_error_px sums
    absolute coverage gaps across the entire gate and shot. peak is the largest
    such gap, with earliest frame and zero-based row-major pixel on ties.
    area_px lists the 24 time-averaged foreground areas. binary_area_range_px
    gives the smallest and largest instantaneous areas across open samples.
    """
    import cv2

    bounds, widths = _clock(times)
    need(
        type(faces) is np.ndarray
        and faces.dtype == np.int32
        and np.array_equal(faces, kinetic.faces()),
        "expected the public ribbon topology and face order",
    )
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            source = _outlines(reference, len(times), faces)
            moving = _outlines(returned, len(times), faces)
            held = _outlines(centres, len(bounds), faces)
    except (FloatingPointError, np.linalg.LinAlgError) as exc:
        raise ValueError("invalid camera or projection arithmetic") from exc

    result = {
        "frames": len(bounds),
        "withheld": len(times),
        "size": [_WIDTH, _HEIGHT],
        "shutter": [-samples.OPEN, samples.OPEN],
        "exposed": int(np.sum(bounds[:, 1] - bounds[:, 0])),
        "edge_pixels": 0,
    }
    arms = ("reference", "moving", "held")
    areas = {name: [] for name in arms}
    for name in arms:
        result[name] = {"area_px": []}
    for name in arms[1:]:
        result[name].update(edge_mae=0, absolute_error_px=0, peak=-1)

    for frame, (lo, hi) in enumerate(bounds, start=1):
        polygons = (source[lo:hi], moving[lo:hi], held[frame - 1 : frame])
        weights = (widths[lo:hi], widths[lo:hi], [_SPAN])
        # Outside the common row crop all three full-frame masks are zero.
        top = int(np.clip(np.ceil(min(p[..., 1].min() for p in polygons)), 0, _HEIGHT - 1))
        bottom = int(np.clip(np.ceil(max(p[..., 1].max() for p in polygons)), top + 1, _HEIGHT))
        for name, outlines, ticks in zip(arms, polygons, weights, strict=True):
            coverage = _integrate(outlines, ticks, top, bottom, areas[name])
            row = result[name]
            row["area_px"].append(cv2.sumElems(coverage)[0] / _SPAN)
            if name == "reference":
                truth = coverage
                edge = cv2.inRange(truth, 1, _SPAN - 1).astype(bool)
                result["edge_pixels"] += int(np.count_nonzero(edge))
                continue
            gap = cv2.absdiff(truth, coverage)
            row["edge_mae"] += int(gap[edge].sum())
            row["absolute_error_px"] += int(cv2.sumElems(gap)[0])
            _, peak, _, (x, y) = cv2.minMaxLoc(gap)
            if peak > row["peak"]:
                row.update(peak=peak, peak_frame=frame, peak_xy=[x, y + top] if peak else [0, 0])

    for name, counts in areas.items():
        row = result[name]
        row["binary_area_range_px"] = [min(counts), max(counts)]
        if name != "reference":
            total = result["edge_pixels"] * _SPAN
            row["edge_mae"] = row["edge_mae"] / total if total else None
            row["absolute_error_px"] /= _SPAN
            row["peak"] /= _SPAN
    return result
