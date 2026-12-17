"""Synthetic observer records made without the scene builder or Blender."""

import json
from math import cos, sin

import pytest

from leonardo.studio.contacts import audit


def _report(tracks, fps=30):
    rows = []
    for i, boxes in enumerate(zip(*tracks.values(), strict=True), 1):
        heroes = {name: {"world_bounds": box} for name, box in zip(tracks, boxes)}
        rows.append({"frame": i, "heroes": heroes, "hero_motion": 42, "bottom_z": -99})
    return {"passed": True, "fps": fps, "frames": rows, "hero_count": len(tracks)}


def _audit(mode, report):
    result = audit({"family": "kinetic", "subjects": [mode]}, report)
    json.dumps(result, allow_nan=False)
    return result


def _failure(mode, report, check):
    result = _audit(mode, report)
    assert result["status"] == "fail", result
    assert check in [c["check"] for c in result["counterexamples"]]


def _move(report, frame, name, axis, shift):
    bounds = report["frames"][frame - 1]["heroes"][name]["world_bounds"]
    bounds[axis] += shift
    bounds[axis + 3] += shift


def _sphere(x, z, y=0):
    return [x - 0.2, y - 0.2, z - 0.2, x + 0.2, y + 0.2, z + 0.2]


def _bounce(ids=(2,), speed=3, g=9.81):
    def box(index, i):
        t = (i - 8.25) / 30
        velocity = -3.6 if t < 0 else speed
        return _sphere(index, 0.71 + velocity * t - g * t * t / 2)

    return _report({f"Hero.Rebound {j}": [box(j, i) for i in range(25)] for j in ids})


@pytest.mark.parametrize("ids", [(2,), (1, 3), (1, 2, 3)])
def test_fractional_impact_and_gravity_from_individual_tracks(ids):
    result = _audit("bounce", _bounce(ids))
    assert result["status"] == "pass", result["counterexamples"]
    hits = [c["impacts"][0] for c in result["checks"] if "impacts" in c]
    assert len(hits) == len(ids)
    for hit in hits:
        assert hit["frame"] == pytest.approx(9.25, abs=0.001)
        assert hit["support_z_m"] == pytest.approx(0.51, abs=0.001)
        assert hit["outgoing_m_s"] == pytest.approx(3, abs=0.001)
    assert next(
        c["gravity_m_s2"] for c in result["checks"] if "gravity_m_s2" in c
    ) == pytest.approx(9.81)


def test_energy_gain_wrong_gravity_and_lateral_teleport():
    _failure("bounce", _bounce(speed=4.3), "passive reversal")
    _failure("bounce", _bounce(g=5), "sustained upward force")
    _failure("bounce", _bounce(g=14), "no downward impulse")
    report = _bounce((1, 3))
    _move(report, 7, "Hero.Rebound 3", 0, 0.04)
    _failure("bounce", report, "vertical path")


def _angles(length, inertia, angle, speed, count):
    # Integrate the equation of motion in small steps from initial data.
    dt = 1 / 600
    for _ in range(count):
        yield angle
        for _ in range(20):
            speed -= dt * 9.81 * sin(angle) / (length * inertia)
            angle += speed * dt


def _roll(count=1):
    return _report(
        {
            f"Hero.Roller {j + 1}": [
                _sphere(2 * sin(a), 3 - 2 * cos(a), j) for a in _angles(2, 1.4, 0.51, 0, 90)
            ]
            for j in range(count)
        }
    )


@pytest.mark.parametrize("count", [1, 2])
def test_rolling_arc_checks_dynamics_and_geometry_separately(count):
    report = _roll(count)
    result = _audit("roll", report)
    assert result["status"] == "pass", result["counterexamples"]
    assert any("slip" in line for line in result["limitations"])
    report["fps"] = 25
    _failure("roll", report, "tangential gravity")
    report["fps"] = 30
    _move(report, 18, f"Hero.Roller {count}", 2, 0.03)
    _failure("roll", report, "fixed circular path")


def _cradle():
    tracks = {f"Hero.Bob {i + 1}": [] for i in range(5)}
    angles = list(_angles(1.5, 1, 0, 1.3, 17))
    for i in range(-16, 17):
        for j, name in enumerate(tracks):
            angle = -angles[-i] if i < 0 and j == 0 else angles[i] if i > 0 and j == 4 else 0
            tracks[name].append(_sphere(0.4 * j + 1.5 * sin(angle), 2 - 1.5 * cos(angle)))
    return _report(tracks)


def test_transfer_requires_a_stationary_contact_chain():
    report = _cradle()
    result = _audit("pendulum", report)
    assert result["status"] == "pass", result
    for i in range(1, 34):
        _move(report, i, "Hero.Bob 3", 0, 0.02)
    _failure("pendulum", report, "touching middle")


def test_delay_breaks_handoff_even_when_both_arcs_are_valid():
    report = _cradle()
    rows = report["frames"]
    for i in reversed(range(17, len(rows))):
        rows[i]["heroes"]["Hero.Bob 5"] = rows[i - 1]["heroes"]["Hero.Bob 5"]
    _failure("pendulum", report, "impulse transfer")


def _tile(x, a):
    # Project the four core corners and expand by the rounded edge.
    points = [
        (x + u * cos(a) + v * sin(a), 0.32 + v * cos(a) - u * sin(a))
        for u in (-0.16, 0)
        for v in (0, 1.06)
    ]
    xs, zs = zip(*points)
    return [min(xs) - 0.02, -0.3, min(zs) - 0.02, max(xs) + 0.02, 0.3, max(zs) + 0.02]


def _cascade():
    # Solve for an angle bringing the upper corner onto the next back face.
    def contact(b):
        lo, hi = b, 1.55
        for _ in range(30):
            a = (lo + hi) / 2
            if (1.06 * sin(a) - 0.5) * cos(b) - 1.06 * cos(a) * sin(b) < -0.2:
                lo = a
            else:
                hi = a
        return hi

    tracks = {f"Hero.Domino {i + 1}": [] for i in range(3)}
    poses = [(a, 0, 0) for a in (0.08, 0.16, 0.24)]
    poses.extend((contact(b), b, 0) for b in (0.04, 0.12, 0.20, 0.26))
    poses.extend((contact(contact(c)), contact(c), c) for c in (0.05, 0.13, 0.24, 0.31))
    for angles in poses:
        for i, (track, a) in enumerate(zip(tracks.values(), angles)):
            track.append(_tile(0.5 * i, a))
    return _report(tracks)


def test_leaning_chain_needs_contact_even_when_boxes_overlap():
    report = _cascade()
    result = _audit("domino", report)
    assert result["status"] == "pass", result
    for i in range(1, 12):
        _move(report, i, "Hero.Domino 3", 0, 0.035)
    _failure("domino", report, "leaning contact")


def test_lift_and_skipped_follower():
    report = _cascade()
    _move(report, 6, "Hero.Domino 1", 2, 0.02)
    _failure("domino", report, "common support plane")
    report = _cascade()
    report["frames"][1]["heroes"]["Hero.Domino 3"]["world_bounds"] = _tile(1, 0.13)
    _failure("domino", report, "ordered onset")


@pytest.mark.parametrize(
    "mode,factory",
    [("bounce", _bounce), ("pendulum", _cradle), ("roll", _roll), ("domino", _cascade)],
)
def test_two_frames_do_not_prove_physics(mode, factory):
    report = factory()
    report["frames"] = report["frames"][:2]
    result = _audit(mode, report)
    assert result["status"] == "inconclusive", result
    assert result["inconclusive"]
    name = next(iter(report["frames"][1]["heroes"]))
    _move(report, 2, name, 1, 0.05)
    assert _audit(mode, report)["status"] == "fail"


def test_missing_or_corrupt_observations_do_not_pass():
    report = _roll(2)
    del report["frames"][3]["heroes"]["Hero.Roller 1"]
    assert _audit("roll", report)["status"] == "inconclusive"
    report = _bounce()
    report["frames"][2]["heroes"]["Hero.Rebound 2"]["world_bounds"][0] = float("nan")
    assert _audit("bounce", report)["status"] == "inconclusive"
    report = _cradle()
    del report["frames"][2]
    assert _audit("pendulum", report)["status"] == "inconclusive"


def test_wrong_gravity_is_measured_even_when_it_fails():
    report = _bounce(g=6.1)
    result = _audit("bounce", report)
    check = next(c for c in result["counterexamples"] if c["check"] == "free fall")
    assert check["gravity_m_s2"] == pytest.approx(6.1)


def test_partial_take_keeps_available_evidence():
    report = _bounce()
    report["frames"] = report["frames"][:8]
    result = _audit("bounce", report)
    assert result["status"] == "inconclusive"
    assert any(c["check"] == "free fall" and c["status"] == "pass" for c in result["checks"])
    assert any(c["check"] == "resolved rebounds" for c in result["inconclusive"])
    report = _cascade()
    report["frames"] = report["frames"][:6]
    result = _audit("domino", report)
    assert result["status"] == "inconclusive"
    assert any(c["check"] == "ordered onset" and c["status"] == "pass" for c in result["checks"])


def test_unexpected_ball_sets_never_pass():
    for mode, report in [("roll", _roll(3)), ("bounce", _bounce((1, 2, 3, 4)))]:
        assert _audit(mode, report)["status"] == "inconclusive"


def test_ballistic_arcs_with_a_second_impact_in_midair():
    # Both impacts lose energy. Their implied pad elevations disagree.
    boxes = []
    for i in range(31):
        t = (i - 6) / 30
        z = 0.8 + (-3.7 if t < 0 else 3.2) * t - 9.81 * t * t / 2
        if t > 0.5:
            u = t - 0.5
            z = 0.8 + 3.2 * 0.5 - 9.81 * 0.5**2 / 2 + 1.5 * u - 9.81 * u * u / 2
        boxes.append(_sphere(0, z))
    _failure("bounce", _report({"Hero.Rebound 2": boxes}), "common rebound level")


def test_changing_size_with_an_unchanged_center():
    report = _roll()
    box = report["frames"][9]["heroes"]["Hero.Roller 1"]["world_bounds"]
    box[0] -= 0.05
    box[3] += 0.05
    _failure("roll", report, "constant spherical extents")
