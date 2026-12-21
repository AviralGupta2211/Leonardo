"""Offline tests using the public transmission plans and simulated measurement rounding."""

import json
from ctypes import c_float
from itertools import combinations
from math import hypot, pi
from pathlib import Path

import pytest

from experiments.gear_clearance import certify
from leonardo.transmission import design, inject

_REQUESTS = Path(__file__).parents[1] / "experiments/transmission/requests.json"


def _plan(name="edit"):
    return design(json.loads(_REQUESTS.read_text())[name])


def _float32(x):
    return c_float(x).value


@pytest.mark.parametrize("name", ["original", "edit", "variation"])
def test_measured_train(name):
    plan = _plan(name)
    wheels = plan["wheels"]
    for w in wheels:
        w["profile"] = [[_float32(x), _float32(y)] for x, y in w["profile"]]
        w["center"] = list(map(_float32, w["center"]))
        last = _float32(w["phase"] + w["omega"])
        w["phase"] = _float32(w["phase"])
        w["omega"] = last - w["phase"]

    before = json.dumps(plan)
    result = certify(plan)
    assert json.dumps(plan) == before
    json.dumps(result, allow_nan=False)
    assert result["passed"], result
    assert result["assumptions"]
    assert len(result["pairs"]) == len(list(combinations(wheels, 2)))
    for pair, (a, b) in zip(result["pairs"], combinations(wheels, 2), strict=True):
        assert pair["pair"] == [a["id"], b["id"]]
        assert pair["lower_bound"] > 0
        if len(wheels) == 3 and a is wheels[0] and b is wheels[-1]:
            assert pair["method"] == "disjoint disks"
            continue
        radius_a, radius_b = (max(hypot(*p) for p in w["profile"]) for w in (a, b))
        motion = pi * (radius_a / a["teeth"] + radius_b / b["teeth"]) / result["samples_per_period"]
        drift = radius_b * abs(b["omega"] + a["omega"] * a["teeth"] / b["teeth"])
        assert pair["symmetry_allowance"] > 0
        assert pair["lower_bound"] == pytest.approx(
            pair["sample_gap_target"]
            - motion
            - drift
            - pair["symmetry_allowance"]
            - result["rounding_allowance"]
        )


def test_injected_slip():
    result = certify(inject(_plan("original")))
    assert not result["passed"]
    failed = [pair for pair in result["pairs"] if not pair["passed"]]
    assert len(failed) == 1
    assert failed[0]["pair"] == ["idler", "output"]
    assert failed[0]["lower_bound"] == 0
    assert failed[0]["reason"] == "sample gap unproven"


def test_unseen_tooth_and_rate_drift_fail_closed():
    plan = _plan()
    output = plan["wheels"][-1]
    output["profile"][-1][0] += 2e-6
    assert not certify(plan)["passed"]
    plan = _plan()
    plan["wheels"][-1]["omega"] += 0.01
    assert not certify(plan)["passed"]


def test_near_symmetry_charges_both_copies():
    plan = _plan()
    points = plan["wheels"][0]["profile"]
    points[-1][0] += 5e-7
    points.append(points[0])
    result = certify(plan)
    assert result["passed"]
    assert result["pairs"][0]["symmetry_allowance"] == pytest.approx(1e-6)


def test_containment_is_not_separation():
    plan = _plan()
    plan["wheels"][1]["center"] = plan["wheels"][0]["center"]
    assert not certify(plan)["passed"]
