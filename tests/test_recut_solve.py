"""Synthetic timelines and an independent exhaustive cut evaluator."""

from bisect import bisect_right
from copy import deepcopy
from itertools import combinations
from random import Random

import pytest

from leonardo.recut.solve import solve


def _plan(frames, cuts, spans=None):
    return {
        "frames": frames,
        "cuts": cuts,
        "shots": [{"first": a, "last": b} for a, b in (spans or [(1, frames)] * len(cuts))],
    }


def _enumerate(plan, direction, suspect):
    frames, shots, original = plan["frames"], plan["shots"], plan["cuts"]
    timeline = range(1, frames + 1)
    approved = [bisect_right(original, frame) for frame in timeline]
    scores = []
    for rest in combinations(range(2, frames + 1), len(shots) - 1):
        cuts = [1, *rest]
        if any(b - a < direction["min_hold"] for a, b in zip(cuts, cuts[1:] + [frames + 1])):
            continue
        if any(cuts[i - 1] != f for i, f in direction["start"]):
            continue
        shown = [bisect_right(cuts, frame) for frame in timeline]
        if any(shown[f - 1] != approved[f - 1] for f in direction["lock"]):
            continue
        if any(i in shown[a - 1 : b] for i, a, b in direction["avoid"] + suspect):
            continue
        if any(
            not shots[i - 1]["first"] <= f <= shots[i - 1]["last"] for f, i in zip(timeline, shown)
        ):
            continue
        error = sum(abs((cuts[i - 1] - 1) * 2000 - s) for i, s in direction["cue"])
        changed = sum(a != b for a, b in zip(approved, shown))
        shift = sum(abs(a - b) for a, b in zip(original, cuts))
        scores.append((error, changed, shift, cuts))
    return min(scores)[-1] if scores else None


def _ranges(rng, spans):
    ranges = []
    for _ in range(rng.choice([0, 0, 1, 2])):
        shot = rng.randint(1, len(spans))
        low, high = spans[shot - 1]
        first = rng.randint(low, high)
        ranges.append([shot, first, rng.randint(first, high)])
    return ranges


def test_matches_all_legal_cuts_on_small_timelines():
    rng = Random(244)
    for _ in range(600):
        frames = rng.randint(1, 10)
        count = rng.randint(1, min(5, frames))
        cuts = [1, *sorted(rng.sample(range(2, frames + 1), count - 1))]
        spans = [
            (rng.randint(1, a), rng.randint(b - 1, frames))
            for a, b in zip(cuts, cuts[1:] + [frames + 1])
        ]
        plan = _plan(frames, cuts, spans)
        direction = {
            "min_hold": rng.choice([1, 1, 1, 2, 3]) if frames >= 3 else 1,
            "avoid": _ranges(rng, spans),
            "lock": [f for f in range(1, frames + 1) if rng.random() < 0.15],
            "start": [
                [i, rng.randint(*spans[i - 1])] for i in range(2, count + 1) if rng.random() < 0.2
            ],
            "cue": [
                [i, rng.randrange(2000 * frames)] for i in range(2, count + 1) if rng.random() < 0.7
            ],
        }
        suspect = _ranges(rng, spans)
        expected = _enumerate(plan, direction, suspect)
        if expected is None:
            with pytest.raises(ValueError):
                solve(plan, direction, suspect)
        else:
            assert solve(plan, direction, suspect) == expected, (plan, direction, suspect)


def test_handles_samples_and_immutable_inputs():
    plan = _plan(96, [1, 37, 73], [(1, 39), (37, 72), (73, 96)])
    assert solve(plan, {}, []) == [1, 37, 73]
    assert solve(plan, {"cue": [[2, 73000]]}, []) == [1, 37, 73]
    assert solve(plan, {"cue": [[2, 73001]]}, []) == [1, 38, 73]
    assert solve(plan, {"cue": [[2, 191999]]}, []) == [1, 40, 73]
    assert solve(plan, {"cue": [[2, 191999]], "lock": [38]}, []) == [1, 38, 73]
    assert solve(plan, {"cue": [[2, 0]], "start": [[2, 39]]}, []) == [1, 39, 73]
    direction = {"cue": [[2, 0]], "avoid": [[2, 37, 38]], "lock": [1, 40]}
    suspect = [[2, 38, 39]]
    before = deepcopy((plan, direction, suspect))
    assert solve(plan, direction, suspect) == [1, 40, 73]
    assert (plan, direction, suspect) == before


def test_global_objective_and_ties():
    # Four changed pictures beat five even though the cuts move six frames versus five.
    plan = _plan(9, [1, 2, 3, 9])
    assert solve(plan, {"avoid": [[2, 4, 4], [3, 4, 4]]}, []) == [1, 5, 6, 9]
    # Equal picture changes favor less displacement, then the earliest cut vector.
    plan = _plan(7, [1, 5, 6, 7])
    assert solve(plan, {"start": [[2, 2], [4, 5]]}, []) == [1, 2, 4, 5]
    assert solve(_plan(5, [1, 3, 4]), {}, [[2, 3, 3]]) == [1, 2, 3]


def test_holds_locks_and_conflicts():
    plan = _plan(9, [1, 4, 7])
    assert solve(plan, {"min_hold": 2, "cue": [[2, 16000]], "lock": [6]}, []) == [1, 6, 8]
    with pytest.raises(ValueError, match="locked frame 6.*shot 2"):
        solve(plan, {"lock": [6]}, [[2, 6, 6]])
    with pytest.raises(ValueError, match="min_hold"):
        solve(plan, {"min_hold": 4}, [])
    with pytest.raises(ValueError, match="shot 3"):
        solve(plan, {"min_hold": 2, "start": [[3, 9]]}, [])
    with pytest.raises(ValueError, match=r"shot 2 starting at 5.*last frame.*4\.\.4"):
        solve(plan, {"start": [[2, 5], [3, 5]]}, [])


@pytest.mark.parametrize(
    "direction",
    [
        None,
        [],
        {"path": "../"},
        {1: []},
        {"min_hold": True},
        {"min_hold": 0},
        {"min_hold": 1.0},
        {"lock": "1"},
        {"lock": [True]},
        {"lock": [0]},
        {"lock": [7]},
        {"cue": [[1, 0]]},
        {"cue": [[2, -1]]},
        {"cue": [[2, 12000]]},
        {"cue": [[2, False]]},
        {"cue": [[2, 0], [2, 1]]},
        {"start": [[2, 3], [2, 3]]},
        {"start": [[1, 1]]},
        {"start": [[2, 7]]},
        {"start": [[2, "4"]]},
        {"start": [(2, 3)]},
        {"cue": [[2]]},
    ],
)
def test_invalid_direction(direction):
    with pytest.raises(ValueError):
        solve(_plan(6, [1, 4]), direction, [])


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        [1],
        [(1, 1, 2)],
        [[1, 1]],
        [[0, 1, 2]],
        [[3, 1, 2]],
        [[True, 1, 1]],
        [[1, True, 2]],
        [[1, 1, 2.0]],
        [[2, 2, 4]],
        [[1, 1, 5]],
        [[2, 5, 4]],
    ],
)
def test_invalid_exclusions(bad):
    plan = _plan(6, [1, 4], [(1, 4), (3, 6)])
    with pytest.raises(ValueError, match="avoid"):
        solve(plan, {"avoid": bad}, [])
    with pytest.raises(ValueError, match="suspect"):
        solve(plan, {}, bad)


def test_full_overlap_at_project_limits():
    cuts = list(range(1, 10000, 101))
    cues = [[i, frame * 2000] for i, frame in enumerate(cuts[1:], 2)]
    result = solve(_plan(9999, cuts), {"cue": cues}, [])
    assert result == [1, *(frame + 1 for frame in cuts[1:])]
