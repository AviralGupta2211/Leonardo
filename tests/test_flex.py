"""Host-only checks on the sampled ball and cloth, independent of scene code."""

import json
import runpy
from itertools import groupby, pairwise
from math import sqrt
from pathlib import Path

import pytest

from leonardo.studio import flex


@pytest.fixture(scope="module")
def shot():
    return flex.solve()


def _gap(row):
    z, depth = row
    return z - 0.12 + depth


def test_standalone_deterministic_json(shot, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(flex.__file__).parent))
    standalone = runpy.run_module("flex")["solve"]
    assert standalone(frames=96, fps=24) == shot
    assert json.loads(json.dumps(shot, allow_nan=False)) == shot
    assert set(shot) == {"samples", "settings", "costs", "diagnostic", "convergence"}
    assert isinstance(shot["diagnostic"], str) and shot["diagnostic"].strip()
    assert len(shot["samples"]) == 96
    for row in shot["samples"]:
        assert isinstance(row, list) and len(row) == 2
        assert all(type(value) is float for value in row)


def test_gravity_unilateral_contact_and_two_clear_flights(shot):
    samples = shot["samples"]
    assert samples[0] == [0.84, 0.0]
    assert min(map(_gap, samples)) >= 0
    assert max(d for _, d in samples) < 0.43
    segments = [list(rows) for _, rows in groupby(samples, lambda row: _gap(row) > 1e-8)]
    drop, dip, first, recoil, second, landing = segments
    assert len(drop) == 10
    for i, (z, depth) in enumerate(drop):
        assert z == pytest.approx(0.84 - 9.81 * (i / 24) ** 2 / 2, abs=1e-10)
        assert depth == 0
    for a, b, c in zip(samples, samples[1:], samples[2:]):
        acceleration = (a[0] - 2 * b[0] + c[0]) * 24**2
        assert acceleration >= -9.81 - 1e-9  # no tensile pull
        if min(map(_gap, (a, b, c))) > 1e-8:
            assert acceleration == pytest.approx(-9.81, abs=1e-9)

    assert len(first) > len(second) >= 5
    assert 0.20 < max(map(_gap, first)) < 0.45
    assert 0.05 < max(map(_gap, second)) < 0.15
    # The unloaded cloth overshoots and rings down while the ball is aloft.
    assert min(d for _, d in first) < -0.01
    assert max(d for _, d in first) > 0.005
    assert min(len(dip), len(recoil)) >= 4
    peaks = [max(d for _, d in run) for run in (dip, recoil, landing)]
    assert 0.30 > peaks[0] > peaks[1] > peaks[2] > 0.055
    assert peaks[0] > 0.16
    for run in (dip, recoil):
        assert max(d for _, d in run) > max(run[0][1], run[-1][1]) + 0.04


def test_settles_under_load_without_freezing(shot):
    rest = 9.81 / shot["settings"]["stiffness_s2"]
    assert 0.02 < rest < 0.055
    tail = shot["samples"][-24:]
    assert all(abs(_gap(row)) < 1e-10 for row in tail)
    assert max(abs(d - rest) for _, d in tail) < 0.001
    assert 0 < abs(tail[-1][1] - rest) < abs(tail[0][1] - rest)


def test_subframe_passivity_and_refinement(shot):
    # Estimate energy independently with centred velocities at high resolution.
    fps = 768
    dense = flex.solve(4 * fps, fps)
    rows = dense["samples"]
    assert min(map(_gap, rows)) >= 0
    mass = shot["settings"]["mass_ratio"]
    k = shot["settings"]["stiffness_s2"]
    energy = []
    for a, (z, depth), b in zip(rows, rows[1:], rows[2:]):
        v = (b[0] - a[0]) * fps / 2
        u = (b[1] - a[1]) * fps / 2
        energy.append(9.81 * (z - 0.12) + (v * v + mass * u * u + k * depth**2) / 2)
    assert max(b - a for a, b in pairwise(energy)) < 1e-7
    assert energy[0] - energy[-1] > 7

    evidence = shot["convergence"]
    times = evidence["event_times_s"]
    assert len(times) == 5 and times == sorted(times)
    assert times[0] == pytest.approx(sqrt(2 * 0.72 / 9.81), abs=1e-10)
    assert 0 < evidence["medium_to_fine_m"] < evidence["coarse_to_medium_m"] < 1e-5
    assert dense["settings"] == shot["settings"]
    for row, reference in zip(shot["samples"], rows[::32], strict=True):
        assert row == pytest.approx(reference, abs=1e-6)


def test_search_ranks_feasibility_before_cost(shot):
    trials = shot["costs"]
    assert len({tuple(row["settings"].items()) for row in trials}) == len(trials) > 10
    assert 1 < sum(row["viable"] for row in trials) < len(trials)
    assert trials == sorted(trials, key=lambda row: (not row["viable"], row["score"]))
    assert trials[0]["settings"] == shot["settings"]
    for row in trials:
        assert row["viable"] == (not row["rejected"])
        assert row["score"] == pytest.approx(row["rebound"] + row["contact"] + row["rest"])
        if row["viable"]:
            first, second = row["peak_gaps_m"]
            assert first > second >= 0.05
            assert row["rest_error_m"] <= 0.001


def test_search_does_not_fall_back_to_a_third_rebound(monkeypatch):
    monkeypatch.setattr(flex, "_MASS_RATIOS", (0.10,))
    monkeypatch.setattr(flex, "_STIFFNESSES", (240.0,))
    monkeypatch.setattr(flex, "_DAMPING_RATES", (10.0,))
    with pytest.raises(ValueError, match="No feasible"):
        flex.solve()


def test_short_preview_keeps_physical_time(shot):
    assert flex.solve(1)["samples"] == [[0.84, 0.0]]
    assert flex.solve(24, 12)["samples"] == shot["samples"][:48:2]


@pytest.mark.parametrize(
    "frames, fps", [(0, 24), (2.5, 24), (True, 24), (96, 0), (96, float("nan"))]
)
def test_invalid_timing(frames, fps):
    with pytest.raises(ValueError):
        flex.solve(frames, fps)
