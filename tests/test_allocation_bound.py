"""Synthetic pilot grids and exhaustive small allocation problems, with no image files."""

from itertools import permutations, product
from statistics import mean

import pytest

from experiments.allocation_bound import _score, oracle, rank, ranked


def cost(levels, pixels):
    return sum(spp * n for spp, n in zip(levels, pixels, strict=True))


def allocations(failures, pixels):
    # Enumerate even regressions and wasted work. Compare final failure count, cost,
    # then the raster failure mask (a pass beats a failure at the first difference).
    for choices in product(range(3), repeat=len(pixels)):
        levels = tuple((4, 8, 16)[i] for i in choices)
        missed = tuple(row[i] for row, i in zip(failures, choices, strict=True))
        yield sum(missed), cost(levels, pixels), missed, levels


@pytest.mark.parametrize("pixels", [(1, 1, 1), (3, 1, 2), (1, 3, 1)])
def test_oracle_against_all_three_cell_outcomes_and_plans(pixels):
    triples = list(product((False, True), repeat=3))
    for failures in product(triples, repeat=3):
        plans = list(allocations(failures, pixels))
        # All possible costs are multiples of four.
        for budget in range(4 * sum(pixels), 16 * sum(pixels) + 1, 4):
            best = min(plan for plan in plans if plan[1] <= budget)
            assert oracle(list(failures), pixels, budget) == best[-1]


def test_oracle_nonmonotone_and_equal_cost_repairs():
    failures = [(True, True, False), (True, False, True), (False, True, True), (True,) * 3]
    pixels = [1, 3, 256, 128]
    base = 4 * sum(pixels)
    assert oracle(failures, pixels, base + 11) == (4, 4, 4, 4)
    assert oracle(failures, pixels, base + 12) == (16, 4, 4, 4)
    assert oracle(failures, pixels, base + 24) == (16, 8, 4, 4)
    assert oracle(failures, pixels, 10**30) == (16, 8, 4, 4)


def test_ranked_against_every_priority_and_feasible_promotion_subset():
    pixels = [1, 4, 2, 1]
    plans = list(product((4, 16), repeat=len(pixels)))
    for order in permutations(range(len(pixels))):
        for budget in range(4 * sum(pixels), 16 * sum(pixels) + 2):
            feasible = (plan for plan in plans if cost(plan, pixels) <= budget)
            best = max(feasible, key=lambda plan: tuple(plan[i] for i in order))
            assert ranked(order, pixels, budget) == best


def test_skip_large_cell_take_clipped_row_and_never_buy_eight():
    pixels = [256, 256, 128]
    base = 4 * sum(pixels)
    assert ranked([1, 0, 2], pixels, base + 12 * 128 - 1) == (4, 4, 4)
    assert ranked([1, 0, 2], pixels, base + 12 * 128) == (4, 4, 16)
    assert ranked([1, 0, 2], pixels, base + 12 * 256) == (4, 16, 4)
    assert ranked([1, 0, 2], pixels, 10**30) == (16, 16, 16)


def test_fine_stripes_beat_a_step_and_a_ramp_of_equal_range():
    row = list(range(0, 256, 17)) + [0] * 8 + [255] * 8 + [0, 255] * 8
    assert rank(bytes(row * 16), 48, 16) == (2, 1, 0)
    assert rank([255 - p for p in row] * 16, 48, 16) == (2, 1, 0)


def test_frozen_score_limits_and_linear_ramp():
    # The middle 2x2 has neighbours on every side. On the ramp its second differences
    # vanish, the mean jump is 10 and the range is 20.
    checker = [255 * ((x + y) % 2) for y in range(6) for x in range(6)]
    ramp = list(range(0, 120, 20)) * 6
    assert _score([77] * 36, 6, 6, 2, 2, 2) == 0
    assert _score(ramp, 6, 6, 2, 2, 2) == 7.5
    assert _score(checker, 6, 6, 2, 2, 2) == 255


def test_clipped_cells_normalize_by_actual_area_and_keep_raster_ties():
    assert rank(bytes(17 * 17), 17, 17) == (0, 1, 2, 3)
    assert rank(bytes(17 * 17 - 1) + b"\xff", 17, 17) == (3, 1, 2, 0)
    assert rank([0, 100] * 8 * 24, 16, 24) == (0, 1)
    assert rank([0, 100] * 8 * 16 + [0, 130] * 8 * 8, 16, 24) == (1, 0)
    assert rank([255], 1, 1) == (0,)


def literal_score(rows, cell):
    """Evaluate the frozen three terms directly, including neighbours outside a cell."""
    detail, jumps, values = [], [], []
    for x, y in cell:
        p = rows[y][x]
        values.append(p)
        for a, b in (
            (rows[y][max(x - 1, 0)], rows[y][min(x + 1, len(rows[y]) - 1)]),
            (rows[max(y - 1, 0)][x], rows[min(y + 1, len(rows) - 1)][x]),
        ):
            detail.append(abs(p - (a + b) / 2))
            jumps.extend((abs(p - a), abs(p - b)))
    return mean(detail) / 2 + mean(jumps) / 4 + (max(values) - min(values)) / 4


def test_pilot_score_all_small_ternary_images_including_cell_seams():
    for luma in product((0, 64, 255), repeat=6):
        rows = (luma[:3], luma[3:])
        for side in (1, 2):
            cells = {}
            for y, x in product(range(2), range(3)):
                cells.setdefault((x // side, y // side), []).append((x, y))
            scores = [literal_score(rows, cell) for cell in cells.values()]
            assert all(0 <= score <= 255 for score in scores)
            expected = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
            assert rank(luma, 3, 2, side) == tuple(expected)


@pytest.mark.parametrize(
    "pixels,budget",
    [
        ([], 4),
        (None, 4),
        ([0], 4),
        ([-1], 4),
        ([True], 4),
        ([1.0], 4),
        ([1], False),
        ([1], 4.0),
        ([1], -1),
        ([1], 3),
    ],
)
def test_invalid_counts_and_budgets(pixels, budget):
    with pytest.raises(ValueError):
        oracle([(False,) * 3], pixels, budget)
    with pytest.raises(ValueError):
        ranked([0], pixels, budget)


@pytest.mark.parametrize(
    "failures",
    [None, [], [(False,)], [(False,) * 4], [(True, False, 0)], [[True] * 3], [(True,) * 3] * 2],
)
def test_invalid_failure_rows_even_at_minimum_budget(failures):
    with pytest.raises(ValueError):
        oracle(failures, [1], 4)


@pytest.mark.parametrize(
    "order", [None, [0], [0, 1, 2], [1, 1], [0, -1], [2, 0], [False, 1], [0, 1.0], [0, []]]
)
def test_invalid_priorities_even_at_minimum_budget(order):
    with pytest.raises(ValueError):
        ranked(order, [1, 1], 8)


@pytest.mark.parametrize("luma", [None, [], [1, 2], [-1], [256], [True], [1.0], "a"])
def test_invalid_luma(luma):
    with pytest.raises(ValueError):
        rank(luma, 1, 1)


@pytest.mark.parametrize("shape", [(0, 1, 1), (1, -1, 1), (1, 1, 0), (True, 1, 1), (1, 1, 1.0)])
def test_invalid_grid(shape):
    with pytest.raises(ValueError):
        rank([0], *shape)
