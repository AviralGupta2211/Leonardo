import pytest
from leonardo.planner import BriefPlanner
from leonardo.schemas import ComponentSpec,RenderSettings,ScenePlan

def test_planner_creates_valid_mechanical_scene():
    p=BriefPlanner().plan("A cinematic mechanical robot transforming in a hangar")
    assert len(p.components)>=30 and any(c.name=="torso" for c in p.components)
    assert any(c.name=="piston_L" for c in p.components); p.validate()

def test_plan_round_trip(tmp_path):
    p=BriefPlanner().plan("Mechanical assembly",duration=2.5,width=640,height=360)
    q=ScenePlan.load(p.save(tmp_path/"plan.json"))
    assert q.brief==p.brief and q.render.duration_seconds==2.5

def test_duplicate_names_rejected():
    p=BriefPlanner().plan("test")
    with pytest.raises(ValueError,match="unique"): ScenePlan("bad","bad",components=p.components+(p.components[1],)).validate()

def test_unknown_parent_rejected():
    with pytest.raises(ValueError,match="unknown parent"):
        ScenePlan("bad","bad",components=(ComponentSpec("part","cube",parent="missing"),)).validate()

def test_dimensions_guarded():
    with pytest.raises(ValueError,match="8192"): RenderSettings(width=10000).validate()

def test_parent_cycles_rejected():
    a=ComponentSpec("a","cube",parent="b"); b=ComponentSpec("b","cube",parent="a")
    with pytest.raises(ValueError,match="cycle"): ScenePlan("cycle","cycle",components=(a,b)).validate()
