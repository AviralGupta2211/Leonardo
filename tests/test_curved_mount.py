import json
from copy import deepcopy
from math import dist, hypot, sqrt
from pathlib import Path

import pytest

from leonardo import face_audit, swept
from leonardo.curved_mount import repair
from leonardo.fitting import solve

CLOCK = Path(__file__).resolve().parents[1] / "experiments" / "transfer" / "03.fit"
PAIR = """ground body sphere 40 40 40 oak
fit eye sphere 10 10 10 teal onto body top 3 4 0 0"""


def _check(brief, result):
    frozen = deepcopy(result)
    report = repair(brief, result)
    assert result == frozen
    json.dumps(report, allow_nan=False)
    return report


def _reject(brief, result):
    report = _check(brief, result)
    assert report["status"] == "unsupported"
    assert report["plan"] is None and report["changes"] == []
    assert report["reason"]
    return report["reason"]


def _center(part, t):
    return [(1 - t) * a + t * b for a, b in zip(part["start"], part["end"])]


def test_frozen_clock_only_moves_both_eyes_along_y():
    brief = CLOCK.read_text()
    result = solve(brief)
    audit = face_audit.inspect(brief, result)
    assert audit["checked"] == 15
    assert {g["child"] for g in audit["gaps"]} == {"eye_a", "eye_b"}

    report = _check(brief, result)
    assert report["status"] == "verified"
    assert [c["child"] for c in report["changes"]] == ["eye_a", "eye_b"]
    assert "mesh" in report["limitations"]
    hits = swept.collisions(report["plan"])
    assert hits == report["proven_aabb_overlaps"]
    assert [(h["a"], h["b"]) for h in hits] == [("bird", "eye_a"), ("bird", "eye_b")]

    original = deepcopy(result["plan"])
    parts = {p["id"]: p for p in original["parts"]}
    repaired = {p["id"]: p for p in report["plan"]["parts"]}
    inward = (31 - sqrt(31**2 - 12**2 - 10**2)) / 1000
    gap = (hypot(31, 12, 10) - 31) / 1000
    for change in report["changes"]:
        eye = change["child"]
        assert (change["parent"], change["face"], change["axis"]) == ("bird", "front", "y")
        assert change["inward_m"] == pytest.approx(inward)
        assert change["shift_xyz_m"] == pytest.approx([0, inward, 0])
        for endpoint in ("start", "end"):
            assert change["separation_before_m"][endpoint] == pytest.approx(gap)
            assert change["separation_after_m"][endpoint] == pytest.approx(0, abs=1e-15)
            old, new = parts[eye][endpoint], repaired[eye][endpoint]
            assert new[1] - old[1] == pytest.approx(inward)
            old[1] = new[1]
        bird = repaired["bird"]
        for t in (0, 0.25, 0.5, 0.75, 1):
            distance = dist(_center(bird, t), _center(repaired[eye], t))
            assert distance == pytest.approx(0.031, abs=1e-15)
    assert original == report["plan"]


@pytest.mark.parametrize(
    "face,axis,sign",
    [
        ("left", 0, -1),
        ("right", 0, 1),
        ("front", 1, -1),
        ("back", 1, 1),
        ("top", 2, 1),
        ("bottom", 2, -1),
    ],
)
def test_positive_root_on_selected_side(face, axis, sign):
    brief = PAIR.replace("top", face)
    if face == "bottom":
        brief = """ground post box 20 20 80 oak
fit body sphere 40 40 40 oak onto post right 0 0 0 0
""" + brief.splitlines()[1]
    result = solve(brief)
    result["decisions"].reverse()
    report = _check(brief, result)
    assert report["status"] == "verified"
    parts = {p["id"]: p for p in report["plan"]["parts"]}
    expected = [0.003, 0.004]
    expected.insert(axis, sign * sqrt(600) / 1000)
    for endpoint in ("start", "end"):
        p, q = parts["body"][endpoint], parts["eye"][endpoint]
        assert [b - a for a, b in zip(p, q)] == pytest.approx(expected)


def test_passing_mount_is_unchanged_and_independent():
    brief = PAIR.replace("3 4", "0 0")
    result = solve(brief)
    report = _check(brief, result)
    assert report["status"] == "verified" and report["changes"] == []
    assert report["plan"] == result["plan"]
    report["plan"]["parts"][0]["start"][2] = 99
    assert result["plan"]["parts"][0]["start"][2] != 99


@pytest.mark.parametrize(
    "brief,reason",
    [
        (PAIR.replace("3 4 0 0", "3 4 -6 0"), "stationary"),
        (PAIR + "\nfit dot box 2 2 2 brass onto eye top 0 0 0 0", "leaf"),
        (PAIR.replace("3 4", "15 20"), "positive"),
        (PAIR.replace("3 4", "20 20"), "positive"),
        (PAIR.replace("sphere 10", "box 10").replace("3 4", "7 0"), "spheres"),
        (PAIR.replace("sphere 40", "box 40").replace("3 4", "23 0"), "spheres"),
        (PAIR + "\nfit ear box 4 4 4 brass onto body left 6 0 0 0", "spheres"),
        (PAIR.replace("10 10 10", "80 80 80").replace("3 4", "42 42"), "floor"),
        # After seating, the eye hits a passing sphere mount on the same parent.
        (
            PAIR.replace("3 4", "24 0")
            + "\nfit bead sphere 10 10 10 brass onto body right 0 0 0 0",
            "collision",
        ),
        # Even disjoint siblings cannot share AABB volume under the pair-specific rule.
        (
            PAIR.replace("3 4", "22 9")
            + "\nfit bead sphere 10 10 10 brass onto body right 0 0 0 0",
            "collision",
        ),
        # Both endpoint boxes clear the eye. The sliding block crosses it mid-stroke.
        (
            """ground base box 100 100 20 oak
fit body sphere 40 40 40 oak onto base top 0 0 0 0
fit eye sphere 10 10 10 teal onto body top 24 0 0 0
fit slide box 10 10 26 brass onto base top 26 -15 0 30""",
            "collision",
        ),
    ],
)
def test_unsupported_is_atomic(brief, reason):
    result = solve(brief)
    assert result["status"] == "verified"
    assert reason in _reject(brief, result)


@pytest.mark.parametrize("axis", range(3))
def test_failed_mount_must_match_frozen_offsets_and_plane(axis):
    result = solve(PAIR)
    eye = next(p for p in result["plan"]["parts"] if p["id"] == "eye")
    eye["end"][axis] *= -1
    _reject(PAIR, result)


def test_invalid_input_cannot_pass_as_empty_audit():
    _reject(PAIR, {"status": "infeasible", "plan": None})
    _reject("invalid", solve(PAIR))
