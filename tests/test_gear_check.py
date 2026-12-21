"""Synthetic polar profiles only. No planner or rendering dependencies."""

import json
from math import atan, cos, pi, radians, sin, sqrt, tan, tau

import pytest

from leonardo.gear_check import inspect


def _profile(n, extra=0.0):
    pitch = n * 0.02
    root, tip = pitch - 0.05, pitch + 0.04
    pressure = radians(20)
    base = pitch * cos(pressure)
    start = sqrt(max(0, (root / base) ** 2 - 1))
    stop = sqrt((tip / base) ** 2 - 1)
    half_angle = (pi / 2 - 0.045 + extra) / n + tan(pressure) - pressure
    side = []
    for i in range(13):
        t = start + (stop - start) * i / 12
        side.append((base * sqrt(1 + t * t), half_angle - t + atan(t)))
    if base > root:
        side.insert(0, (root, half_angle))
    tooth = [(r, -a) for r, a in side] + [(tip, 0)] + side[::-1] + [(root, pi / n)]
    return [
        [r * cos(i * tau / n + a), r * sin(i * tau / n + a)] for i in range(n) for r, a in tooth
    ]


def _plan(counts=(20, 50)):
    ids = ["driver", "output"] if len(counts) == 2 else ["driver", "idler", "output"]
    wheels = []
    x, phase = 0.0, 0.0
    for i, (name, n) in enumerate(zip(ids, counts)):
        if i:
            x += (counts[i - 1] + n) * 0.02
            phase = ((n - 1) * pi - phase * counts[i - 1]) % tau / n
        wheels.append(
            {
                "id": name,
                "teeth": n,
                "center": [x, 0],
                "phase": phase,
                "omega": (-1) ** i * tau * counts[0] / n,
                "profile": _profile(n),
            }
        )
    return {
        "module": 0.04,
        "turns": 1,
        "wheels": wheels,
        "goal": {
            "ratio": [5, 2],
            "direction": "opposite" if len(counts) == 2 else "same",
            "max_width": 5.1,
            "max_height": 2.5,
            "min_driver": 18,
            "max_driver": 30,
        },
    }


@pytest.mark.parametrize("counts", [(20, 50), (18, 45), (20, 19, 50), (24, 24, 60)])
def test_valid(counts):
    plan = _plan(counts)
    result = inspect(plan)
    json.dumps(result, allow_nan=False)
    assert result["passed"], result
    assert result["ratio"] == [5, 2]
    assert result["speed_ratio"] == pytest.approx(2.5)
    assert result["width"] == pytest.approx(0.04 * sum(counts) + 0.08)
    assert result["height"] == pytest.approx(0.04 * max(counts) + 0.08)
    assert [w["outline_teeth"] for w in result["wheels"]] == list(counts)
    assert result["mesh_checks"] == (len(counts) - 1) * (96 + 65)
    for pair in result["pairs"]:
        assert pair["frames_checked"] == 96
        assert pair["period_samples"] == 65
        assert pair["interference_samples"] == 0
        assert 1.5 < pair["contact_ratio"] < 1.9
        assert pair["max_phase_error"] < 1e-10


def test_half_pitch_slip():
    plan = _plan((20, 21, 50))
    plan["wheels"][-1]["phase"] += pi / 50
    result = inspect(plan)
    assert result["failures"] == ["interference", "phase"]
    first, last = result["pairs"]
    assert first["interference_samples"] == 0
    assert last["interference_samples"] > 0
    assert last["max_phase_error"] == pytest.approx(0.5)


def test_backlash_allows_small_phase_error_without_overlap():
    plan = _plan()
    plan["wheels"][0]["phase"] += 0.002 * tau / 20
    assert inspect(plan)["failures"] == ["phase"]


def test_overlap_detected_even_with_aligned_phases():
    plan = _plan()
    plan["wheels"][0]["profile"] = _profile(20, extra=0.16)
    assert inspect(plan)["failures"] == ["interference", "profile"]


def test_goal_constraints():
    plan = _plan()
    plan["goal"].update(
        min_driver=21, ratio=[3, 1], direction="same", max_width=2.87, max_height=2.07
    )
    assert set(inspect(plan)["failures"]) == {
        "ratio",
        "direction",
        "width",
        "height",
        "driver_teeth",
    }


def test_measures_actual_speed_and_drift():
    plan = _plan()
    plan["wheels"][1]["omega"] *= -0.9
    result = inspect(plan)
    assert {"kinematics", "phase", "ratio", "direction"} <= set(result["failures"])
    assert result["pairs"][0]["max_phase_error"] > 0.45


def test_center_distance_and_contact_ratio():
    plan = _plan()
    plan["wheels"][1]["center"][0] += 0.05
    result = inspect(plan)
    assert result["failures"] == ["centers", "contact_ratio"]
    assert result["pairs"][0]["contact_ratio"] < 1


def test_measure_outline_independently_of_teeth_field():
    plan = _plan()
    plan["wheels"][0]["profile"] = _profile(19)
    result = inspect(plan)
    assert {"tooth_count", "radii"} <= set(result["failures"])
    assert result["wheels"][0]["outline_teeth"] == 19
    assert result["wheels"][0]["tip_radius"] == pytest.approx(0.42)


def test_invalid_outline_and_nonfinite_input_fail_closed():
    plan = _plan()
    plan["wheels"][0]["profile"].reverse()
    assert inspect(plan)["failures"] == ["profile"]
    plan = _plan()
    plan["wheels"][0]["omega"] = float("nan")
    result = inspect(plan)
    json.dumps(result, allow_nan=False)
    assert not result["passed"]


def test_rounded_coordinates_at_tooth_limits_and_wrapped_start():
    plan = _plan((18, 84))
    plan["goal"].update(ratio=[14, 3], max_height=3.44)
    for wheel in plan["wheels"]:
        points = [[round(x, 6), round(y, 6)] for x, y in wheel["profile"]]
        wheel["profile"] = points[39:] + points[:39]
    result = inspect(plan)
    assert result["passed"], result
    assert result["pairs"][0]["contact_ratio"] == pytest.approx(1.680864, abs=0.0001)


def test_counts_module_and_order():
    plan = _plan((20, 17, 50))
    plan["module"] = 0.03
    plan["wheels"][1]["id"] = "output"
    plan["wheels"][1]["center"][1] = 0.01
    assert {"teeth", "module", "centers", "sequence"} <= set(inspect(plan)["failures"])


def test_motion_must_match_turns_even_with_correct_gearing():
    plan = _plan()
    for wheel in plan["wheels"]:
        wheel["omega"] *= 2
    assert inspect(plan)["failures"] == ["kinematics"]
