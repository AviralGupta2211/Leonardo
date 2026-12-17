import json
from dataclasses import replace

import pytest

from leonardo import improve
from leonardo.benchmarks import challenge
from leonardo.repair import Action, Reading, calibration, decision, propose, summarize
from leonardo.schemas import ScenePlan

GOOD = Reading(0, 0, 0, True, 0.10, 0.78, 0.65, 0.001, 1, 1)


def test_repair_is_one_world_translation_even_in_parent_chain():
    plan = challenge("studio", 640, 24, 8)
    before = replace(GOOD, gap=0.22, worst_gap=0.22)
    action = propose(plan, before, "contact")
    recovered = action.apply(plan)
    assert recovered.camera_location == plan.camera_location
    for old, new in zip(plan.components, recovered.components, strict=True):
        assert new.location[2] - old.location[2] == pytest.approx(-0.22)
    assert action.change == pytest.approx(-0.22)
    assert decision(before, GOOD, action)[0]


def test_bad_contact_cannot_be_fixed_by_shifting_whole_robot():
    plan = challenge("uneven", 640, 12, 4)
    bad = replace(GOOD, spread=0.12, worst_gap=0.12, gap=0.06)
    assert not propose(plan, bad, "contact")
    assert not propose(plan, replace(bad, spread=0, supported=False), "contact")


def test_camera_math_preserves_path():
    plan = challenge("studio", 640, 24, 8)
    fault = replace(GOOD, margin=-0.08, height=1.04)
    act = propose(plan, fault, "framing")
    new = act.apply(plan)
    assert new.camera_location == plan.camera_location
    assert new.components == plan.components
    assert new.lens_mm == pytest.approx(plan.lens_mm * 0.405 / 0.58)
    assert not propose(plan, replace(fault, height=0.6), "framing")


def test_memory_is_bounded_and_cannot_override_rollback():
    before = replace(GOOD, p95=0.30)
    plan = challenge("studio", 640, 24, 8)
    act = propose(plan, before, "exposure", 0.15)
    assert act.source == "memory"
    assert calibration(before, replace(GOOD, p95=0.69), act) == pytest.approx(0.15)
    assert not decision(before, replace(GOOD, margin=-0.1), act)[0]
    assert not decision(before, before, act)[0]
    assert decision(before, GOOD, act)[0]
    with pytest.raises(ValueError):
        Action("exposure", 1, 8, "bad").apply(plan)


def test_original_v1_plans_load_and_out_of_range_optics_rejected(tmp_path):
    raw = challenge("original", 640, 24, 8).to_dict()
    del raw["lens_mm"], raw["exposure_ev"]
    path = tmp_path / "old.json"
    path.write_text(json.dumps(raw))
    plan = ScenePlan.load(path)
    assert plan.exposure_ev == 0 and plan.lens_mm == 55
    for kwargs in ({"lens_mm": 201}, {"exposure_ev": float("nan")}):
        with pytest.raises(ValueError):
            replace(plan, **kwargs).validate()


def test_missing_measurements_and_corruption_are_not_passes(tmp_path):
    with pytest.raises(ValueError):
        summarize([], [])
    path = tmp_path / "take-00"
    path.mkdir()
    (path / "project.blend").write_bytes(b"changed")
    improve.write(path / "checksums.json", {"project.blend": "original"})
    with pytest.raises(RuntimeError, match="mutated"):
        improve.validate_take(
            tmp_path, {"id": "take-00", "hashes": improve.digest(path / "checksums.json")}
        )


def test_existing_take_never_overwritten(tmp_path):
    with pytest.raises(ValueError, match="new output"):
        improve.improve(challenge("original", 640, 24, 8), tmp_path)
