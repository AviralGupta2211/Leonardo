"""Independent synthetic observations, in metres, sampled at frame centres."""

import json
from math import cos, pi, sin

import pytest

from leonardo.studio import contacts, spatial

HOOK = {"family": "kinetic", "subjects": ["domino"], "effects": {"hook": True}}
SETTLE = {
    "family": "kinetic",
    "subjects": ["bounce"],
    "effects": {"settle": True},
    "count": 1,
    "art": {"bare_ground": True},
}


def _report(tracks, fps=24):
    rows = []
    for i, boxes in enumerate(zip(*tracks.values(), strict=True), 1):
        heroes = {name: {"world_bounds": box} for name, box in zip(tracks, boxes)}
        rows.append({"frame": i, "heroes": heroes, "hero_motion": 99, "bottom_z": -10})
    return {"fps": fps, "frames": rows, "hero_count": len(tracks), "passed": True}


def _audit(plan, report, status="pass"):
    result = spatial.audit(plan, report)
    json.dumps(result, allow_nan=False)
    assert result["status"] == status, result["counterexamples"] or result["inconclusive"]
    return result


def _fails(plan, report, check):
    result = _audit(plan, report, "fail")
    assert check in {row["check"] for row in result["counterexamples"]}


def _box(report, i, name):
    return report["frames"][i]["heroes"][name]["world_bounds"]


def _move(box, axis, shift):
    box[axis] += shift
    box[axis + 3] += shift


def _drop(g=9.81, restitution=0.61, floor=0, fps=24):
    # Integrate successive launches from an off-frame first impact.
    first = t = 0.407
    speed = g * t * restitution
    boxes = []
    for i in range(4 * fps):
        now = i / fps
        if now < first:
            z = g * (first**2 - now**2) / 2
        else:
            while speed > 0.15 and now >= t + 2 * speed / g:
                t += 2 * speed / g
                speed *= restitution
            u = now - t
            z = speed * u - g * u**2 / 2 if speed > 0.15 else 0
        boxes.append([-0.2, -0.2, floor + z, 0.2, 0.2, floor + z + 0.4])
    return _report({"Hero.Rebound 2": boxes}, fps)


@pytest.mark.parametrize("fps", [24, 30, 48])
def test_long_hold_excluded_from_gravity_and_fractional_contacts(fps):
    report = _drop(fps=fps)
    checks = _audit(SETTLE, report)["checks"]
    fall = next(c for c in checks if c["check"] == "free fall")
    assert fall["gravity_m_s2"] == pytest.approx(9.81)
    hits = next(c["impacts"] for c in checks if "impacts" in c)
    assert hits[0]["frame"] == pytest.approx(1 + 0.407 * fps, abs=0.002)
    assert max(abs(h["support_z_m"]) for h in hits) < 0.001
    assert len(hits) >= 2


def test_bare_floor_differs_from_inferred_pad():
    report = _drop(floor=0.15)
    _fails(SETTLE, report, "impact on support")
    _audit(dict(SETTLE, art={}), report)
    _fails(SETTLE, _drop(floor=-0.02), "above ground")


def test_nonballistic_drop_and_unsettled_tail():
    _fails(SETTLE, _drop(g=6.2), "free fall")
    _fails(SETTLE, _drop(restitution=0.96), "rest on support")
    report = _drop()
    _move(_box(report, -2, "Hero.Rebound 2"), 2, 0.007)
    _fails(SETTLE, report, "rest on support")
    _move(_box(report, -1, "Hero.Rebound 2"), 0, 0.01)
    _fails(SETTLE, report, "fixed horizontal position")


def test_one_drop_and_freeze_cannot_pass():
    _fails(SETTLE, _drop(restitution=0), "descending rebound heights")


def _tile(x, y, yaw, tilt):
    # Project all eight corners of a block tipping about its lower edge.
    points = []
    for u in (-0.16, 0):
        for v in (-0.24, 0.24):
            for w in (0, 1.05):
                a = u * cos(tilt) + w * sin(tilt)
                z = 0.23 + w * cos(tilt) - u * sin(tilt)
                points.append((x + a * cos(yaw) - v * sin(yaw), y + a * sin(yaw) + v * cos(yaw), z))
    return [op(axis) for op in (min, max) for axis in zip(*points)]


def _row(turn=pi / 5, delay=6, terminal=pi / 2):
    tracks = {}
    x, y = 2.7, -1.4
    for i in range(9):
        yaw = 0.37 + max(0, i - 3) * turn
        end = terminal if i == 8 else 1.23
        tracks[f"Hero.Domino {i + 1}"] = [
            _tile(x, y, yaw, end * min(1, max(0, (frame - delay * i) / 12))) for frame in range(96)
        ]
        x += 0.63 * cos(yaw)
        y += 0.63 * sin(yaw)
    return _report(tracks)


@pytest.mark.parametrize("turn", [-pi / 5, pi / 5])
def test_ordered_fall_in_either_direction(turn):
    report = _row(turn)
    for frame in report["frames"]:
        frame["heroes"] = dict(reversed(frame["heroes"].items()))
    result = _audit(HOOK, report)
    starts = next(c["first_motion_frames"] for c in result["checks"] if "first_motion_frames" in c)
    assert starts == list(range(2, 51, 6))


def test_legacy_assumptions_are_unsuitable_for_drafts():
    for plan, report, check in [(HOOK, _row(), "aligned tiles"), (SETTLE, _drop(), "free fall")]:
        assert check in {c["check"] for c in contacts.audit(plan, report)["counterexamples"]}


def test_shape_handoff_order_and_last_tile_are_independent_requirements():
    _fails(HOOK, _row(turn=0), "hook layout")
    _fails(HOOK, _row(delay=0), "ordered onset")
    _fails(HOOK, _row(delay=1), "reach at handoff")
    _fails(HOOK, _row(terminal=1.4), "flat terminal tile")


def test_lift_retreat_and_changing_stationary_orientation():
    report = _row()
    _move(_box(report, 2, "Hero.Domino 1"), 2, 0.02)
    _fails(HOOK, report, "common deck")
    report = _row()
    _move(_box(report, -2, "Hero.Domino 2"), 0, 0.03)
    _fails(HOOK, report, "no retreat")
    report = _row()
    box = _box(report, 3, "Hero.Domino 7")
    box[0] -= 0.02
    box[3] += 0.02
    _fails(HOOK, report, "stationary before tipping")


@pytest.mark.parametrize("plan, factory", [(SETTLE, _drop), (HOOK, _row)])
def test_opt_in_only_and_incomplete_evidence(plan, factory):
    report = factory()
    _audit({"subjects": plan["subjects"]}, report, "inconclusive")
    _audit(dict(plan, effects={next(iter(plan["effects"])): False}), report, "inconclusive")
    report["frames"] = report["frames"][:12]
    result = _audit(plan, report, "inconclusive")
    assert any(c["status"] == "pass" for c in result["checks"])
    report["frames"][3]["heroes"].clear()
    _audit(plan, report, "inconclusive")
    report = factory()
    next(iter(report["frames"][2]["heroes"].values()))["world_bounds"][0] = float("nan")
    _audit(plan, report, "inconclusive")


def test_ordered_instant_switches_and_mid_fall_deformation():
    report = _row()
    for i, frame in enumerate(report["frames"]):
        for j, name in enumerate(frame["heroes"]):
            state = report["frames"][0 if i <= j * 6 else -1]
            frame["heroes"][name] = state["heroes"][name]
    _fails(HOOK, report, "tile tipped")
    report = _row()
    box = _box(report, 28, "Hero.Domino 5")
    box[0] -= 0.04
    box[3] += 0.04
    _fails(HOOK, report, "rigid tip")


def test_truncating_a_rebound_in_midair_is_not_rest():
    report = _drop()
    for frame in report["frames"][26:]:
        frame["heroes"] = report["frames"][-1]["heroes"]
    _fails(SETTLE, report, "landing continuity")


def test_a_short_take_still_reports_contradictions():
    report = _row()
    report["frames"] = report["frames"][:3]
    _move(_box(report, 1, "Hero.Domino 5"), 2, 0.025)
    _fails(HOOK, report, "common deck")


def test_a_delayed_follower_and_a_backward_terminal_tip():
    report = _row()
    for i in reversed(range(1, 96)):
        report["frames"][i]["heroes"]["Hero.Domino 9"] = report["frames"][max(0, i - 12)]["heroes"][
            "Hero.Domino 9"
        ]
    _fails(HOOK, report, "moving predecessor")
    report = _row()
    first = _box(report, 0, "Hero.Domino 9")
    for i in range(1, 96):
        box = _box(report, i, "Hero.Domino 9")
        for axis in [0, 1]:
            _move(box, axis, first[axis] + first[axis + 3] - box[axis] - box[axis + 3])
    _fails(HOOK, report, "along the row")


def test_rounded_edges_and_submillimetre_noise():
    report = _row()
    for frame in report["frames"]:
        for hero in frame["heroes"].values():
            box = hero["world_bounds"]
            for i in range(3):
                box[i] -= 0.015
                box[i + 3] += 0.015
    _move(_box(report, 17, "Hero.Domino 3"), 2, 0.0004)
    _audit(HOOK, report)


def test_each_ball_needs_its_own_valid_observations():
    tracks = {}
    for i in (1, 3):
        report = _drop(restitution=0.5 + i / 15)
        boxes = [_box(report, j, "Hero.Rebound 2") for j in range(len(report["frames"]))]
        for box in boxes:
            _move(box, 0, i)
        tracks[f"Hero.Rebound {i}"] = boxes
    pair = _report(tracks)
    plan = dict(SETTLE, count=2)
    _audit(plan, pair)
    _audit(SETTLE, pair, "inconclusive")
    _move(_box(pair, 12, "Hero.Rebound 3"), 1, 0.04)
    _fails(plan, pair, "fixed horizontal position")


@pytest.mark.parametrize("change", [{"frame_end": 97}, {"frame_step": 2}, {"fps": 0}])
def test_invalid_sampling_metadata(change):
    _audit(SETTLE, dict(_drop(), **change), "inconclusive")


def test_equal_rebound_heights_are_not_damping():
    _fails(SETTLE, _drop(restitution=1), "descending rebound heights")


def test_cannot_lift_and_hover_after_rest():
    report = _drop()
    for i in range(60, 80):
        _move(_box(report, i, "Hero.Rebound 2"), 2, 0.016)
    _fails(SETTLE, report, "unresolved support")


def test_inferred_pad_clearance_includes_end_of_hold():
    report = _drop(floor=0.15)
    _move(_box(report, 60, "Hero.Rebound 2"), 2, -0.010)
    _fails(dict(SETTLE, art={}), report, "inferred support clearance")
