"""Counterexamples and host-generated controls for the opt-in spatial audit."""

import pytest
from test_spatial import HOOK, SETTLE, _audit, _box, _drop, _move, _report, _row
from test_studio_curve import _Box, _build


@pytest.mark.parametrize("name, frame", [("Hero.Domino 1", 5), ("Hero.Domino 6", 32)])
def test_reflected_centre_reverses_signed_progress(name, frame):
    report = _row()
    first = _box(report, 0, name)
    box = _box(report, frame - 1, name)
    # Reflect only the centre. Dimensions, radial travel and tipping line all agree.
    for axis in (0, 1):
        shift = first[axis] + first[axis + 3] - box[axis] - box[axis + 3]
        _move(box, axis, shift)

    failures = _audit(HOOK, report, "fail")["counterexamples"]
    assert [(c["check"], c["subject"], c["frame"]) for c in failures] == [
        ("signed progress", name, frame)
    ]


@pytest.mark.parametrize("frame, lift", [(36, 0.0015), (61, 0.016), (92, 0.016)])
def test_impossible_acceleration_below_rebound_resolution(frame, lift):
    report = _drop()
    name = "Hero.Rebound 2"
    box = _box(report, frame - 1, name)
    _move(box, 2, lift)

    result = _audit(SETTLE, report, "fail")
    fit = next(c for c in result["checks"] if "flight_frames" in c)
    rest = next(c for c in result["checks"] if c["check"] == "rest on support")
    assert fit["flight_frames"] < frame <= len(report["frames"]) - rest["required_frames"]
    assert box[2] < fit["resolution_m"]
    assert fit["status"] == rest["status"] == "pass"
    (failure,) = result["counterexamples"]
    assert (failure["check"], failure["subject"], failure["frame"]) == (
        "landing continuity",
        name,
        frame,
    )


def _bounds(center, half):
    return [c + sign * h for sign in (-1, 1) for c, h in zip(center, half, strict=True)]


def test_generated_hook_contacts():
    _, tiles, _ = _build(effects=HOOK["effects"])
    axes = [(1, 0, 0), (0, 1, 0), (0, 0, 1)]
    tracks = {}
    for tile in tiles:
        angles = tile.keys["rotation_euler", 1]
        boxes = [_Box(tile, angles[f]) for f in range(1, 97)]
        tracks[tile.name] = [_bounds(b.center, [b.extent(a) for a in axes]) for b in boxes]
    _audit(HOOK, _report(tracks))


@pytest.mark.parametrize("ground", [True, False])
def test_generated_unresolved_rebounds(ground):
    plan = dict(SETTLE, count=3, art={"bare_ground": ground})
    _, balls, _ = _build("bounce", art=plan["art"], effects=plan["effects"], count=3)
    tracks = {}
    for ball in balls:
        x, y, _ = ball.location
        heights = ball.keys["location", 2]
        tracks[ball.name] = [_bounds((x, y, heights[f]), (ball.radius,) * 3) for f in range(1, 97)]
    _audit(plan, _report(tracks))
