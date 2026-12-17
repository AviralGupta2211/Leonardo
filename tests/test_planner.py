import pytest

from leonardo.planner import BriefPlanner
from leonardo.schemas import ComponentSpec, RenderSettings, ScenePlan


def test_planner_creates_valid_mechanical_scene():
    planner = BriefPlanner()
    scene_plan = planner.plan("A cinematic mechanical robot transforming in a hangar")
    assert len(scene_plan.components) >= 30
    assert any(component.name == "torso" for component in scene_plan.components)
    assert any(component.name == "piston_L" for component in scene_plan.components)
    scene_plan.validate()


def test_plan_round_trip(tmp_path):
    scene_plan = BriefPlanner().plan(
        "Mechanical assembly",
        duration=2.5,
        width=640,
        height=360,
    )
    loaded = ScenePlan.load(scene_plan.save(tmp_path / "plan.json"))
    assert loaded.brief == scene_plan.brief
    assert loaded.render.duration_seconds == 2.5


def test_duplicate_names_rejected():
    scene_plan = BriefPlanner().plan("test")
    with pytest.raises(ValueError, match="unique"):
        ScenePlan(
            "bad",
            "bad",
            components=scene_plan.components + (scene_plan.components[1],),
        ).validate()


def test_unknown_parent_rejected():
    with pytest.raises(ValueError, match="unknown parent"):
        ScenePlan(
            "bad",
            "bad",
            components=(ComponentSpec("part", "cube", parent="missing"),),
        ).validate()


def test_dimensions_guarded():
    with pytest.raises(ValueError, match="8192"):
        RenderSettings(width=10000).validate()


def test_parent_cycles_rejected():
    first = ComponentSpec("a", "cube", parent="b")
    second = ComponentSpec("b", "cube", parent="a")
    with pytest.raises(ValueError, match="cycle"):
        ScenePlan(
            "cycle",
            "cycle",
            components=(first, second),
        ).validate()
