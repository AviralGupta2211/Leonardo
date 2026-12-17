from itertools import combinations, pairwise, product
from math import inf, nan, nextafter, ulp
from sys import float_info

import pytest

from leonardo.keyframes import compress, reconstruct, uniform


def _fits(values, keys, tolerance):
    # Check each sample directly, clearing the interpolation denominator.
    for a, b in pairwise(keys):
        for i in range(a + 1, b):
            error = (values[i] - values[a]) * (b - a) - (values[b] - values[a]) * (i - a)
            if abs(error) > tolerance * (b - a):
                return False
    return True


@pytest.mark.parametrize("n", range(2, 8))
def test_minimum_against_all_subsets(n):
    paths = [
        (0, *middle, n - 1)
        for size in range(n - 1)
        for middle in combinations(range(1, n - 1), size)
    ]
    for values in product((-1, 0, 1), repeat=n):
        for tolerance in (0, 0.5, 1):
            valid = [path for path in paths if _fits(values, path, tolerance)]
            keys = compress(values, tolerance)
            assert tuple(keys) in valid
            assert len(keys) == min(map(len, valid))
            restored = reconstruct(values, keys)
            assert all(abs(x - y) <= tolerance for x, y in zip(values, restored, strict=True))


def test_shortest_path_can_skip_the_farthest_feasible_first_key():
    # Taking frame 2 forces a key at 3, while frame 1 can reach the end.
    assert compress([0, 1, 0, 2, 1], 1) == [0, 1, 4]


def test_infeasible_endpoint_can_be_an_interior_sample():
    assert compress([0, 1, -1, 0], 1) == [0, 3]


@pytest.mark.parametrize("values", [[], [3.5], [1, -1]])
def test_short_tracks(values):
    keys = list(range(len(values)))
    assert compress(values, 0) == uniform(len(values), len(keys)) == keys
    assert reconstruct(values, keys) == values


def test_exact_error_bound():
    assert compress([0, 1, 3], 0.5) == [0, 2]
    assert compress([0, 1, 3], nextafter(0.5, 0)) == [0, 1, 2]
    assert compress([0, ulp(0.0), 0], 0) == [0, 1, 2]


def test_opposite_extremes_do_not_overflow():
    values = [float_info.max, 0, -float_info.max]
    assert compress(values, 0) == [0, 2]
    assert reconstruct(values, [0, 2]) == values


def test_interpolate_only_from_keys():
    result = reconstruct([1, 9, 3, -5, 11, -3], [0, 2, 5])
    assert result == [1, 2, 3, 1, -1, -3]
    assert all(isinstance(x, float) for x in result)


def test_uniform_uses_the_full_key_budget():
    assert uniform(6, 3) == [0, 2, 5]
    for n in range(2, 25):
        for k in range(2, n + 1):
            keys = uniform(n, k)
            assert len(keys) == k and keys[0] == 0 and keys[-1] == n - 1
            gaps = [b - a for a, b in pairwise(keys)]
            assert min(gaps) > 0 and max(gaps) - min(gaps) <= 1


@pytest.mark.parametrize("bad", [nan, inf, -inf, True, "1", None])
def test_invalid_numbers(bad):
    with pytest.raises(ValueError):
        compress([0, bad, 1], 0)
    with pytest.raises(ValueError):
        compress([], bad)
    with pytest.raises(ValueError):
        reconstruct([0, bad, 1], [0, 2])


def test_negative_tolerance():
    with pytest.raises(ValueError):
        compress([1], -1)


@pytest.mark.parametrize(
    "indices", [[], [1, 2], [0, 1], [0, 3], [0, 0, 2], [0, 2, 1, 2], [0, 1.0, 2], [0, True, 2]]
)
def test_invalid_indices(indices):
    with pytest.raises(ValueError):
        reconstruct([1, 2, 3], indices)


@pytest.mark.parametrize(
    "count, keys", [(-1, 0), (0, 1), (1, 0), (3, 1), (3, 4), (2.0, 2), (1, True)]
)
def test_invalid_counts(count, keys):
    with pytest.raises(ValueError):
        uniform(count, keys)
