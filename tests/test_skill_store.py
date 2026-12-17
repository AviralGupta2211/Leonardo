import pytest
from leonardo.learning.skill_store import SkillExperiment,SkillStore

def test_skill_store_persists_and_ranks(tmp_path):
    s=SkillStore(tmp_path/"skills.sqlite3")
    s.record(SkillExperiment("metal","v1",.91,60,10,"baseline"))
    s.record(SkillExperiment("metal","v2",.90,20,4,"faster"))
    ranked=s.ranked("metal")
    assert len(ranked)==2 and "utility_score" in ranked[0]

def test_validation():
    with pytest.raises(ValueError,match="between 0 and 1"): SkillExperiment("bad","v1",1.1,10).validate()
    with pytest.raises(ValueError,match="greater than zero"): SkillExperiment("bad","v1",.5,0).validate()
