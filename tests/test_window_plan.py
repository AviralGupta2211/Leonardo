"""Small independent allocation and stability oracles. No scene files required."""

import random
from itertools import pairwise, product

import pytest

from experiments import window_plan as win


def _runs(values):
    return 1 + sum(a != b for a, b in pairwise(values))


def _assert_covers(rect, bound, size, grid, margin):
    w, h = size
    x, y, r, b = rect
    xx, yy, rr, bb = bound
    assert 0 <= x <= max(0, xx - margin)
    assert 0 <= y <= max(0, yy - margin)
    assert min(w, rr + margin) <= r <= w
    assert min(h, bb + margin) <= b <= h
    assert not any(v % grid for v in (x, y, w - r, h - b))


@pytest.mark.parametrize("grid", [32, 64])
@pytest.mark.parametrize("size", [(1920, 1080), (640, 360), (1280, 720)])
def test_both_edges_and_nondivisible_heights(grid, size):
    w, h = size
    bounds = [
        (0, 0, 155, 114),
        (53, 70, 203, 288),
        (w - 240, h - 186, w, h),
        (0, h - 172, 224, h - 2),
    ]
    for mode in ("moving", "fixed", "tight", "interval"):
        rects = win.plan(mode, bounds, size, grid, 32, 2)
        for rect, bound in zip(rects, bounds, strict=True):
            _assert_covers(rect, bound, size, grid, 32)
        if mode == "moving":
            assert len(set(map(win.dimensions, rects))) == 1
            assert rects[0][:2] == (0, 0) and rects[2][2:] == size
            assert win.dimensions(rects[0])[1] % grid == h % grid
            assert len(set(rects)) > 1
        if mode == "fixed":
            assert set(rects) == {(0, 0, w, h)}
        if mode == "interval":
            assert _runs(list(map(win.dimensions, rects))) <= 2


def test_pilot_allocation_accounts_for_unrendered_pose():
    job = {
        "mode": "moving",
        "size": [1920, 1080],
        "grid": 32,
        "margin": 32,
        "runs": 4,
        "frames": list(win.PILOT),
    }
    bounds = [(120, 260, 630, 541)] * 96
    bounds[28] = (620, 155, 1460, 781)
    schedule = win.schedule(job, bounds)
    assert schedule["size_runs"] == 1
    assert schedule["rect_runs"] == 3
    for frame in win.PILOT:
        assert win.dimensions(schedule["rects"][frame - 1]) == win.dimensions(
            win.aligned(bounds[28], job["size"], 32, 32)
        )
    with pytest.raises(ValueError, match="96"):
        win.schedule(job, bounds[:3])
    bounds[85] = (0, 0, 1920, 1080)
    assert win.schedule(job, bounds)["fraction"] == 1
    job["mode"] = "native"
    assert win.schedule(job, None)["fraction"] == 1


def _partitions(boxes):
    for cuts in product([0, 1], repeat=len(boxes) - 1):
        start = 0
        groups = []
        for end, cut in enumerate((*cuts, 1), 1):
            if cut:
                groups.append(boxes[start:end])
                start = end
        yield groups


def _minimal_size(group):
    widths, heights = zip(*(win.dimensions(b) for b in group), strict=True)
    return max(widths), max(heights)


def test_interval_cost_and_origin_holds_against_exhaustive_partitions():
    rng = random.Random(99)
    size = 640, 360
    for length in range(1, 9):
        bounds = []
        for _ in range(length):
            x = rng.randrange(435)
            y = rng.randrange(200)
            bounds.append((x, y, x + rng.randrange(40, 205), y + rng.randrange(35, 160)))
        tight = win.plan("tight", bounds, size)
        partitions = list(_partitions(tight))
        for limit in (1, 2, 4, length):
            result = win.plan("interval", bounds, size, runs=limit)
            candidates = []
            for partition in partitions:
                if len(partition) <= limit:
                    total = 0
                    for group in partition:
                        width, height = _minimal_size(group)
                        total += len(group) * width * height
                    candidates.append((total, len(partition)))
            assert (sum(map(win.area, result)), _runs(list(map(win.dimensions, result)))) == min(
                candidates
            )
            for rect, bound in zip(result, bounds, strict=True):
                _assert_covers(rect, bound, size, 32, 32)

        width, height = _minimal_size(tight)
        feasible = []
        for partition in partitions:
            spans = [win.dimensions(win.union(group)) for group in partition]
            if all(w <= width and h <= height for w, h in spans):
                feasible.append(len(partition))
        moving = win.plan("moving", bounds, size)
        assert _runs(moving) == min(feasible)
        assert moving == win.plan("interval", bounds, size, runs=1)


@pytest.mark.parametrize("bounds", [None, [], [(-1, 0, 1, 2)], [(1, 2, 1, 4)], [(True, 1, 2, 3)]])
def test_reject_bad_support(bounds):
    with pytest.raises(ValueError):
        win.plan("moving", bounds, (640, 360))
