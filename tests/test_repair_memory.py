import json
import math

import pytest

from leonardo.learning.repair_memory import RepairMemory
from leonardo.learning.skill_store import SkillExperiment, SkillStore


def record(memory, parameter, evidence, *, accepted=True, skill="margin", context="wide"):
    memory.record(
        skill=skill,
        context=context,
        parameter=parameter,
        accepted=accepted,
        evidence=evidence,
        seconds=0.25,
    )


def test_persistence_and_deduplication_alongside_skill_store(tmp_path):
    path = tmp_path / "learning" / "skills.sqlite3"
    store = SkillStore(path)
    store.record(SkillExperiment("margin", "v1", 0.9, 2.0))
    memory = RepairMemory(path)
    record(memory, 0.8, "run-b", accepted=False)
    record(memory, 0.2, "run-a")

    reopened = RepairMemory(path)
    record(reopened, 0.8, "run-b")
    record(reopened, 0.1, "run-a")
    assert reopened.recall("margin", "wide") == 0.2
    rows = reopened.history()
    assert json.loads(json.dumps(rows, allow_nan=False)) == rows
    assert [row["evidence"] for row in rows] == ["run-b", "run-a"]
    assert [row["parameter"] for row in rows] == [0.8, 0.2]
    assert rows[0]["accepted"] is False
    assert rows[1]["accepted"] is True
    assert rows[1]["seconds"] == 0.25
    assert [row["quality_score"] for row in store.experiments()] == [0.9]


def test_recall_is_scoped_to_skill_context_and_version(tmp_path, monkeypatch):
    memory = RepairMemory(tmp_path / "skills.db")
    assert memory.recall("margin", "wide") is None
    record(memory, 1.0, "run", accepted=False)
    record(memory, 2.0, "run", context="close")
    record(memory, 3.0, "run", skill="offset")
    assert memory.recall("margin", "wide") is None
    assert memory.recall("margin", "close") == 2.0
    assert memory.recall("offset", "wide") == 3.0

    monkeypatch.setattr(RepairMemory, "VERSION", "v2")
    assert memory.recall("offset", "wide") is None
    record(memory, 4.0, "run", skill="offset")
    assert memory.recall("offset", "wide") == 4.0
    assert [row["version"] for row in memory.history()] == ["v1", "v1", "v1", "v2"]


def test_recall_selects_an_observed_success_even_with_outliers(tmp_path):
    memory = RepairMemory(tmp_path / "skills.db")
    record(memory, 3.0, "failed", accepted=False)
    record(memory, 4.0, "first")
    record(memory, 2.0, "second")
    assert memory.recall("margin", "wide") == 2.0
    record(memory, 1000.0, "outlier")
    assert memory.recall("margin", "wide") == 4.0


@pytest.mark.parametrize("field", ["parameter", "seconds"])
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_rejects_nonfinite_values(tmp_path, field, value):
    memory = RepairMemory(tmp_path / "skills.db")
    values = {"parameter": 0.0, "seconds": 0.0}
    values[field] = value
    with pytest.raises(ValueError, match=field):
        memory.record(skill="margin", context="wide", accepted=True, evidence="run", **values)
    assert memory.history() == []


def test_rejects_ambiguous_outcomes_and_missing_evidence(tmp_path):
    memory = RepairMemory(tmp_path / "skills.db")
    with pytest.raises(TypeError, match="accepted"):
        record(memory, 1.0, "run", accepted="False")
    with pytest.raises(ValueError, match="evidence"):
        record(memory, 1.0, " ")
    assert memory.history() == []
