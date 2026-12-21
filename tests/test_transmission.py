"""Exercise the transmission trial in memory, without launching Blender."""

import json
from copy import deepcopy
from math import pi, tau

import pytest

from experiments import gear_trial
from leonardo.gear_check import inspect
from leonardo.transmission import design, options, rephase


@pytest.fixture
def requests():
    return json.loads(gear_trial.REQUESTS.read_text())


# Exact ratios and the two outside tip clearances leave these idler ranges.
CASES = [
    (
        "original",
        [24, 26, 42],
        [[20, n, 35] for n in range(18, 38)] + [[24, n, 42] for n in range(18, 27)],
    ),
    ("edit", [24, 42], [[20, 35], [24, 42]]),
    ("variation", [20, 29, 36], [[20, n, 36] for n in range(18, 30)]),
]


@pytest.mark.parametrize("name,best,feasible", CASES)
def test_options_and_design(requests, name, best, feasible):
    goal = requests[name]
    before = deepcopy(goal)
    candidates = options(goal)
    assert sorted(candidates) == sorted(feasible)
    assert candidates[0] == best
    areas = [sum(n * n for n in counts) for counts in candidates]
    assert areas == sorted(areas, reverse=True)

    plan = design(goal)
    assert goal == before
    assert plan["goal"] == before
    assert [w["teeth"] for w in plan["wheels"]] == best
    assert plan["wheels"][0]["omega"] == pytest.approx(tau)
    snapshot = deepcopy(plan)
    report = inspect(plan)
    assert plan == snapshot
    assert report["passed"], report["failures"]
    assert report["direction"] == goal["direction"]
    assert report["ratio"] == goal["ratio"]
    assert [w["outline_teeth"] for w in report["wheels"]] == best
    assert report["width"] <= goal["max_width"] + 1e-10
    assert report["height"] <= goal["max_height"] + 1e-10

    goal["ratio"][0] += 1
    assert plan["goal"] == before


@pytest.mark.parametrize("goal", [None, {}, []])
def test_missing_goal_fields(goal):
    for solve in (options, design):
        with pytest.raises(ValueError):
            solve(goal)


def test_exact_fit_and_fractional_turns(requests):
    goal = dict(requests["edit"], ratio=[14, 8], max_width=2.28, max_height=1.48)
    assert options(goal) == [[20, 35]]
    plan = design(goal, turns=0.5)
    driver, output = plan["wheels"]
    assert driver["omega"] == pytest.approx(pi)
    assert output["omega"] == pytest.approx(-4 * pi / 7)
    assert inspect(plan)["passed"]


@pytest.mark.parametrize(
    "change",
    [
        {"min_driver": 21, "max_driver": 23},  # No integral output count.
        {"ratio": [1, 2]},  # Output below the minimum.
        {"ratio": [5, 1]},  # Output above the maximum.
        {"max_width": 2.999},  # Even the smallest idler needs 3.0.
        {"max_height": 1.479},
    ],
)
def test_infeasible_request(requests, change):
    goal = requests["original"] | change
    assert options(goal) == []
    with pytest.raises(ValueError, match="no exact ratio"):
        design(goal)


@pytest.mark.parametrize(
    "change",
    [
        {"extra": 1},
        {"direction": "reverse"},
        {"ratio": [7]},
        {"ratio": [7, 0]},
        {"ratio": [True, 4]},
        {"ratio": [7.0, 4]},
        {"ratio": [10001, 4]},
        {"min_driver": 17},
        {"max_driver": 85},
        {"min_driver": 27},
        {"max_driver": 26.0},
        {"max_width": True},
        {"max_width": 0},
        {"max_height": float("nan")},
        {"max_height": 21},
    ],
)
def test_malformed_request(requests, change):
    goal = requests["edit"] | change
    for solve in (options, design):
        with pytest.raises(ValueError):
            solve(goal)


@pytest.mark.parametrize("turns", [False, True, 0, -1, 4.01, float("nan"), "1"])
def test_invalid_stroke(requests, turns):
    with pytest.raises(ValueError, match="stroke"):
        design(requests["edit"], turns=turns)


@pytest.mark.parametrize("name", ["original", "edit", "variation"])
def test_trial_repairs_only_output_phase(requests, name):
    source = design(requests[name])
    original = deepcopy(source)
    fault = gear_trial.inject(source)
    expected = deepcopy(original)
    output = expected["wheels"][-1]
    output["phase"] += pi / output["teeth"]
    assert fault == expected
    assert source == original

    # A reopened center can differ slightly from the authored coordinate.
    measured = deepcopy(fault)
    measured["wheels"][0]["center"][0] += 1e-8
    before = deepcopy(measured)
    diagnosis = inspect(measured)
    assert not diagnosis["passed"]
    assert set(diagnosis["failures"]) == {"phase", "interference"}
    assert diagnosis["pairs"][-1]["max_phase_error"] == pytest.approx(0.5)
    assert diagnosis["pairs"][-1]["interference_samples"] > 0

    repaired = gear_trial.repair(measured, fault)
    assert repaired == original
    assert inspect(repaired)["passed"]
    assert measured == before
    assert fault == expected

    repaired["wheels"][0]["profile"][0][0] += 1
    assert fault == expected
    assert measured == before
    fault["wheels"][0]["profile"][0][0] += 1
    assert source == original


@pytest.mark.parametrize("defect", ["clean", "phase_only", "wrong_speed"])
def test_trial_rejects_other_diagnoses(requests, defect):
    measured = design(requests["edit"])
    output = measured["wheels"][-1]
    if defect == "phase_only":
        output["phase"] += 0.002 * tau / output["teeth"]
        assert inspect(measured)["failures"] == ["phase"]
    elif defect == "wrong_speed":
        output["omega"] *= 0.9
        assert {"phase", "interference", "kinematics"} <= set(inspect(measured)["failures"])
    authored = deepcopy(measured)
    before = deepcopy(measured)
    with pytest.raises(ValueError, match="expected an observed phase slip"):
        gear_trial.repair(measured, authored)
    assert measured == authored == before


def test_repair_rechecks_authored_geometry(requests):
    measured = gear_trial.inject(design(requests["edit"]))
    authored = deepcopy(measured)
    authored["wheels"][0]["center"][0] -= 0.05
    before = deepcopy(authored)
    with pytest.raises(ValueError, match="unverified proposal"):
        gear_trial.repair(measured, authored)
    assert authored == before


def test_rephase_requires_a_diagnosed_phase_fault(requests):
    plan = design(requests["edit"])
    before = deepcopy(plan)
    with pytest.raises(ValueError, match="no diagnosed phase defect"):
        rephase(plan, inspect)
    assert plan == before


def test_rephase_rejects_unresolved_geometry(requests):
    plan = gear_trial.inject(design(requests["edit"]))
    plan["wheels"][-1]["center"][0] -= 0.01
    before = deepcopy(plan)
    with pytest.raises(ValueError, match="does not resolve"):
        rephase(plan, inspect)
    assert plan == before
