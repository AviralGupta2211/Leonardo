import json
from itertools import combinations
from random import Random

import pytest

from leonardo.assembly import At, Part, Plan, compile_assembly
from leonardo.swept import TOLERANCE_M, collisions


def box(name, start=(0, 0, 0), end=None, size=(1, 1, 1)):
    return {
        "id": name,
        "shape": "box",
        "finish": "steel",
        "size": list(size),
        "start": list(start),
        "end": list(start if end is None else end),
    }


def face_distances(a, b, s):
    """Signed distances between opposing faces, positive on the inside."""

    def bounds(part, i):
        centre = (1 - s) * part["start"][i] + s * part["end"][i]
        half = part["size"][i] / 2
        return centre - half, centre + half

    distances = []
    for i in range(3):
        left, right = bounds(a, i)
        lo, hi = bounds(b, i)
        distances.extend((right - lo, hi - left))
    return distances


def test_between_all_96_samples():
    plan = Plan()
    for name, x in [("pin", At()), ("slider", At(offset=-0.5, travel=1))]:
        part = Part(name, "box", (0.001, 0.01, 0.01), "steel")
        plan.add(part, x=x, y=At(), z=At(offset=0.1))
    compiled = json.loads(json.dumps(compile_assembly(plan)))
    a, b = compiled["parts"]
    for frame in range(96):
        t = frame / 95
        for s in (t, t * t * (3 - 2 * t)):
            assert min(face_distances(a, b, s)) < 0

    (hit,) = collisions(compiled)
    assert (hit["a"], hit["b"]) == ("pin", "slider")
    assert hit["enter"] == pytest.approx(0.499 + TOLERANCE_M, abs=1e-14)
    assert hit["leave"] == pytest.approx(0.501 - TOLERANCE_M, abs=1e-14)
    assert hit["at"] == 0.5
    assert hit["penetration"] == pytest.approx(0.001)


@pytest.mark.parametrize(
    "start,end",
    [
        ((1, 0, 0), (1, 0.5, 0)),  # sliding face contact
        ((1, 1, 0), (1, 1, 0)),  # stationary edge
        ((2, 2, 2), (1, 1, 1)),  # final corner
        ((0, 2, 0), (2, 0, 0)),  # only simultaneous contact is at s = 1/2
        ((0, 0, 3), (3, 0, 0)),  # swept volumes intersect at different times
        ((0, 0, 1 - 0.5e-9), (0, 0, 1 - 0.5e-9)),
    ],
)
def test_clear_or_touching(start, end):
    assert collisions({"parts": [box("a"), box("b", start, end)]}) == []


def test_shared_motion_and_sorted_pairs():
    parts = [box(name, (0, 0, 0), (3, -2, 1)) for name in "cab"]
    parts.append(box("d", (1, 0, 0), (4, -2, 1)))
    expected = [
        {"a": a, "b": b, "enter": 0, "leave": 1, "at": 0.5, "penetration": 1}
        for a, b in combinations("abc", 2)
    ]
    assert collisions({"parts": parts}) == expected
    assert collisions({"parts": parts[::-1]}) == expected
    assert collisions({"parts": parts[:1]}) == []


def test_clipped_intervals_at_both_ends():
    parts = [box("a"), box("b", (0, 0, 0), (0, 0, -2)), box("c", (0, 2, 0), (0, 0, 0))]
    early, late = collisions({"parts": parts})
    assert early["enter"] == 0
    assert early["leave"] == pytest.approx((1 - TOLERANCE_M) / 2, abs=1e-14)
    assert late["enter"] == pytest.approx((1 + TOLERANCE_M) / 2, abs=1e-14)
    assert late["leave"] == 1


@pytest.mark.parametrize("travel", [1e10, 1e20, 1e308])
def test_no_time_epsilon(travel):
    parts = [box("a"), box("b", (-travel, 0, 0), (travel, 0, 0))]
    (hit,) = collisions({"parts": parts})
    assert 0 < hit["leave"] - hit["enter"] < 1e-9
    assert hit["enter"] < hit["at"] < hit["leave"]
    assert hit["at"] == 0.5


def test_small_spatial_penetration():
    (hit,) = collisions({"parts": [box("a"), box("b", (0, 1 - 2e-9, 0))]})
    assert hit["penetration"] == pytest.approx(2e-9)


def test_nested_penetration_is_separation_distance():
    (hit,) = collisions({"parts": [box("outer", size=(3, 4, 5)), box("inner")]})
    assert hit["penetration"] == 2


def test_unrepresentable_witness_fails_closed():
    # The crossing is within 1e-20 of 1/3 and no binary64 value lies inside.
    with pytest.raises(ValueError, match="witness"):
        collisions({"parts": [box("a"), box("b", (-1e20, 0, 0), (2e20, 0, 0))]})


@pytest.mark.parametrize("shape,height", [("sphere", 1), ("cylinder", 2)])
def test_conservative_bounds_even_when_round_solids_are_disjoint(shape, height):
    size = (1, 1, height)
    a = dict(box("a", size=size), shape=shape)
    b = dict(box("b", (0.9, 0.9, 0), size=size), shape=shape)
    (hit,) = collisions({"parts": [a, b]})
    assert hit["penetration"] == pytest.approx(0.1)


def maximum_depth(a, b):
    # Independent oracle: the minimum of six affine face distances peaks at
    # an endpoint or where two lines meet. No interval clipping or stepping.
    lines = list(zip(face_distances(a, b, 0), face_distances(a, b, 1)))
    candidates = [0, 1]
    for (x0, x1), (y0, y1) in combinations(lines, 2):
        delta = (x1 - x0) - (y1 - y0)
        if delta and 0 < (s := (y0 - x0) / delta) < 1:
            candidates.append(s)
    return max(min(face_distances(a, b, s)) for s in candidates)


def test_randomized_independent_controls():
    rng = Random(48)

    def vector(low, high):
        return [rng.randint(low, high) / 8 for _ in range(3)]

    positives = 0
    for _ in range(200):
        a, b = [box(k, vector(-8, 8), vector(-8, 8), vector(1, 10)) for k in "ab"]
        hits = collisions({"parts": [a, b]})
        assert bool(hits) == (maximum_depth(a, b) > TOLERANCE_M)
        if hits:
            positives += 1
            (hit,) = hits
            assert 0 <= hit["enter"] < hit["at"] < hit["leave"] <= 1
            depth = min(face_distances(a, b, hit["at"]))
            assert depth > TOLERANCE_M
            assert hit["penetration"] == pytest.approx(depth, abs=1e-14)
            for s in (hit["enter"], hit["leave"]):
                if 0 < s < 1:
                    assert min(face_distances(a, b, s)) == pytest.approx(TOLERANCE_M, abs=1e-14)
    assert 0 < positives < 200


@pytest.mark.parametrize("field", ["size", "start", "end"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), True, "1", 10**400])
def test_invalid_numbers_even_on_single_part(field, bad):
    part = box("a")
    part[field][2] = bad
    with pytest.raises(ValueError):
        collisions({"parts": [part]})


@pytest.mark.parametrize(
    "change",
    [
        {"id": ""},
        {"id": "a"},
        {"id": 42},
        {"size": [1, 0, 1]},
        {"size": [-1, 1, 1]},
        {"start": [0, 0]},
        {"end": None},
        {"shape": "cylinder"},
        {"shape": "sphere", "size": [1, 2, 1]},
        {"shape": "cone"},
        {"shape": []},
    ],
)
def test_invalid_parts(change):
    with pytest.raises(ValueError):
        collisions({"parts": [box("a"), box("b") | change]})


@pytest.mark.parametrize("plan", [None, {}, {"parts": []}, {"parts": [None]}, {"parts": [{}]}])
def test_malformed_plan(plan):
    with pytest.raises(ValueError):
        collisions(plan)
