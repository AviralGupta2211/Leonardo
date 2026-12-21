"""Synthetic checks of crop geometry and expected failed-pixel coverage."""

from itertools import combinations
from random import Random

import pytest

from experiments.rescue_rect import select


def _area(rect):
    x0, y0, x1, y1 = rect
    return (x1 - x0) * (y1 - y0)


def _mass(scores, width, height, rect):
    # Directly sum the covered source blocks, independent of the crop grid.
    x0, y0, x1, y1 = rect
    stride = (width + 15) // 16
    return sum(
        scores[y // 16 * stride + x // 16] * min(16, width - x) * min(16, height - y)
        for y in range(y0, y1, 16)
        for x in range(x0, x1, 16)
    )


@pytest.mark.parametrize("width,height", [(320, 192), (339, 201), (17, 130), (121, 7)])
def test_bounds_budget_and_disjointness(width, height):
    rng = Random(72)
    scores = [rng.random() for _ in range(((width + 15) // 16) * ((height + 15) // 16))]
    for budget in (0.01, 0.12, 0.5, 1.0):
        for count in (1, 2, 3):
            rects = select(scores, width, height, budget, count)
            assert len(rects) <= count
            assert sum(map(_area, rects)) <= budget * (width * height)
            for x0, y0, x1, y1 in rects:
                assert 0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height
                assert x0 % 32 == y0 % 32 == 0
                assert x1 == width or x1 % 32 == 0
                assert y1 == height or y1 % 32 == 0
            for a, b in combinations(rects, 2):
                assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_hot_clusters_beat_uniform_selection():
    width, height = 320, 192
    uniform = [0.125] * (20 * 12)
    budget = 0.1  # Six crop cells
    baseline = select(uniform, width, height, budget)
    assert baseline == select(uniform, width, height, budget)
    assert sum(map(_area, baseline)) == 6 * 32**2
    scores = uniform.copy()
    hot = [(32, 32, 96, 96), (224, 128, 288, 160)]
    for x0, y0, x1, y1 in hot:
        for y in range(y0, y1, 16):
            for x in range(x0, x1, 16):
                scores[y // 16 * 20 + x // 16] = 1.0
    rects = select(scores, width, height, budget, 2)
    assert sorted(rects) == hot
    assert sum(_mass(scores, width, height, r) for r in baseline) < 6 * 32**2


def test_broad_clusters_outweigh_isolated_spikes():
    scores = [0.0] * (24 * 16)
    for x, y, size, probability in [
        (0, 0, 4, 0.75),
        (20, 12, 4, 0.75),
        (10, 2, 2, 1.0),
        (14, 12, 2, 1.0),
    ]:
        for row in range(y, y + size):
            for col in range(x, x + size):
                scores[row * 24 + col] = probability
    rects = select(scores, 384, 256, 8 / 96, 2)
    assert sorted(rects) == [(0, 0, 64, 64), (320, 192, 384, 256)]


def test_spare_budget_does_not_add_empty_margins():
    scores = [0.0] * (10 * 8)
    scores[3 * 10 + 5] = 1.0
    assert select(scores, 160, 128, 1, 1) == [(64, 32, 96, 64)]
    scores[-1] = 1.0
    assert sorted(select(scores, 160, 128, 1)) == [(64, 32, 96, 64), (128, 96, 160, 128)]


def test_three_islands_from_top_down_source_blocks():
    scores = [0.0] * (10 * 8)
    scores[3] = scores[4 * 10] = scores[7 * 10 + 9] = 1.0
    rects = select(scores, 160, 128, 0.15)
    assert sorted(rects) == [(0, 64, 32, 96), (32, 0, 64, 32), (128, 96, 160, 128)]


def test_clipped_corner_uses_true_area():
    scores = [0.0] * 24 + [1.0]
    assert select(scores, 65, 67, 2 / (65 * 67)) == []
    assert select(scores, 65, 67, 3 / (65 * 67)) == [(64, 64, 65, 67)]
    assert select([1.0], 7, 9, 1) == [(0, 0, 7, 9)]


def test_thin_edge_can_span_several_rows():
    scores = [0.0, 0.0, 1.0] * 6
    assert select(scores, 35, 96, 3 / 35, 1) == [(32, 0, 35, 96)]


def test_partial_block_probability_is_weighted_by_pixels():
    # The last two columns of pixels do not outweigh a full 32x32 cell.
    scores = [0.125, 0.125, 1.0] * 2
    assert select(scores, 34, 32, 32 / 34, 1) == [(0, 0, 32, 32)]


def test_single_crop_matches_exhaustive_search():
    width, height = 147, 103
    rng = Random(7)
    scores = [rng.random() for _ in range(10 * 7)]
    candidates = [
        (l, t, r, b)
        for l, r in combinations([*range(0, width, 32), width], 2)
        for t, b in combinations([*range(0, height, 32), height], 2)
    ]
    for budget in (0.005, 0.03, 0.07, 0.18, 0.45, 0.8, 1.0):
        best = max(
            (
                _mass(scores, width, height, r)
                for r in candidates
                if _area(r) <= budget * (width * height)
            ),
            default=0,
        )
        actual = select(scores, width, height, budget, 1)
        assert sum(_mass(scores, width, height, r) for r in actual) == pytest.approx(best)


def test_nothing_to_render():
    assert select([0.0] * 4, 32, 32, 1) == []
    assert select([1.0] * 4, 32, 32, 0) == []
    assert select([1.0] * 4, 32, 32, 1, 0) == []
    assert select([1.0] * 4, 32, 32, 0.999) == []


@pytest.mark.parametrize("scores", [[], [1, 0], [-0.1], [1.1], [float("nan")]])
def test_invalid_scores(scores):
    with pytest.raises(ValueError):
        select(scores, 16, 16, 1)
