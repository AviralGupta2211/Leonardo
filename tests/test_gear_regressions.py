import struct
from math import atan2, hypot, remainder, tau

import pytest

from experiments.gear_reopen import connectivity
from leonardo.gear_check import inspect
from leonardo.transmission import design

GOAL = {
    "min_driver": 20,
    "max_driver": 26,
    "max_width": 3.76,
    "max_height": 1.85,
    "direction": "opposite",
    "ratio": [7, 4],
}


def test_missing_or_twisted_side():
    counts = [3, 3, 4, 4, 4]
    indices = [2, 1, 0, 3, 4, 5, 0, 1, 4, 3, 1, 2, 5, 4, 2, 0, 3, 5]
    assert connectivity(3, counts, indices)
    assert not connectivity(3, counts[:-1], indices[:-4])
    assert not connectivity(3, counts, indices[:-2] + [5, 3])


def test_chord_to_tip_center_fails_on_the_edge():
    plan = design(GOAL)
    driver = plan["wheels"][0]
    n = driver["teeth"]
    driver["profile"] = [
        [x, y]
        for x, y in driver["profile"]
        if hypot(x, y) <= 0.02 * n + 1e-9 or abs(remainder(atan2(y, x), tau / n)) < 1.0e-8
    ]
    report = inspect(plan)
    assert "profile" in report["failures"]
    assert report["wheels"][0]["flank_edge_bound"] > 0.005


@pytest.mark.parametrize("turns", [0.0001, 0.0000001])
def test_short_stroke_never_extrapolated(turns):
    def f(x):
        return struct.unpack("f", struct.pack("f", x))[0]

    plan = design(GOAL, turns=turns)
    for w in plan["wheels"]:
        end = f(w["phase"] + w["omega"])
        w["phase"] = f(w["phase"])
        w["omega"] = end - w["phase"]
    report = inspect(plan)
    assert report["passed"], report
    assert report["pairs"][0]["max_phase_error"] < 1.0e-5
    assert report["pairs"][0]["first_interference_time"] is None
