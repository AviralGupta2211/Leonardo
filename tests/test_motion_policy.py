from unittest.mock import patch

import pytest

from leonardo.studio import motion
from leonardo.studio.runtime import Settings


def rows():
    return {
        "passed": True,
        "frames": [
            {
                "camera_position": [0, 0, 0],
                "camera_rotation": [0, 0, 0],
                "projection": [[1]],
                "lens_mm": 50,
                "sun_direction": [0, 0, 1],
                "world_bounds": [1, 2, z],
                "heroes": {"Hero": {"world_bounds": [1, 2, z]}},
            }
            for z in (1, 0.6, 0, 0, 0, 0, 0)
        ],
    }


def measure(plan, geometry, repeats, status="pass", drift=0.02):
    raw = {
        "defects": ["dark", "frozen"],
        "passed": False,
        "repeated_frames": repeats,
        "max_drift": drift,
        "thresholds": {"min_drift": 0.0002},
        "defect_frames": {"frozen": repeats[0], "dark": 1},
    }
    with patch.object(motion, "observe", return_value=raw) as check:
        verdict = motion.inspect_pixels(
            None, Settings(frames=7), plan, geometry, {"status": status}
        )
        assert check.call_args.args[-1] is True
    return verdict


SETTLE = {
    "family": "kinetic",
    "camera": "locked",
    "moving_light": False,
    "effects": {"settle": True},
}


def test_only_verified_rest_keeps_original_diagnostics_and_unrelated_failures():
    result = measure(SETTLE, rows(), [4, 5, 6, 7])
    assert result["verified_rest_start"] == 3
    assert result["raw_freeze_frame"] == 4
    assert result["repeated_frames"] == [4, 5, 6, 7]
    assert result["defects"] == ["dark"] and not result["passed"]


@pytest.mark.parametrize(
    "override",
    [{"repeats": [2, 5, 7]}, {"status": "inconclusive"}, {"status": "fail"}, {"drift": 0}],
)
def test_unverified_freezes_are_never_waived(override):
    assert "frozen" in measure(SETTLE, rows(), **{"repeats": [5, 7], **override})["defects"]


@pytest.mark.parametrize("field", ["camera_position", "sun_direction", "world_bounds", "heroes"])
def test_changing_pose_or_light_invalidates_hold(field):
    observed = rows()
    observed["frames"][-2][field] = {} if field == "heroes" else [11, 22, 33]
    assert "frozen" in measure(SETTLE, observed, [5, 7])["defects"]


@pytest.mark.parametrize("fx", ["waterfall", "steam"])
def test_effects_have_motion_even_if_camera_locked(fx):
    plan = dict(SETTLE, family="tabletop" if fx == "steam" else "landscape", effects={fx: True})
    assert "frozen" in measure(plan, rows(), [5, 7])["defects"]


@pytest.mark.parametrize("name", ["lake", "river"])
def test_animated_water_needs_motion_with_a_locked_camera(name):
    plan = {"family": "landscape", "camera": "locked", "moving_light": False, "subjects": [name]}
    assert "frozen" in measure(plan, rows(), [5, 7])["defects"]
