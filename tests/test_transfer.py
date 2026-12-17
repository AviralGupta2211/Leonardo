from dataclasses import replace

from leonardo.benchmarks import challenge
from leonardo.repair import Reading, bundle


def test_joint_proposal_requires_compatible_skills():
    plan = challenge("transfer", 640, 24, 8)
    measured = Reading(0.12, 0, 0.12, True, -0.093, 1.045, 0.194, 0, 12, 12)
    memory = {"contact": 1.0, "framing": 0.095, "exposure": 0.19, "horizon": 1.0}
    result, actions = bundle(plan, measured, memory.get)
    assert len(actions) == 4 and all(a.source == "memory" for a in actions)
    assert result.camera_location == plan.camera_location
    assert result.studio_sweep and not plan.studio_sweep
    assert result.lens_mm < plan.lens_mm and result.exposure_ev > plan.exposure_ev
    del memory["contact"]
    assert bundle(plan, measured, memory.get) == (plan, [])


def test_refuse_joint_edit_with_unequal_contact():
    plan = challenge("uneven", 640, 24, 8)
    measured = Reading(0.12, 0, 0.12, True, -0.093, 1.045, 0.194, 0, 12, 12)
    result, actions = bundle(plan, replace(measured, spread=0.12), lambda _: 1.0)
    assert not actions and result is plan
