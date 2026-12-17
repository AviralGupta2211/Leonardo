import json
from dataclasses import replace

import pytest

from leonardo import improve
from leonardo.benchmarks import challenge
from leonardo.learning.repair_memory import RepairMemory
from leonardo.repair import Action, Reading, decision


def light(y, white=0.0):
    return Reading(0, 0, 0, True, 0.09, 0.73, y, white, 12, 12)


def test_clipping_blocks_exposure_even_if_aggregate_better():
    ok, reason = decision(
        light(0.22), light(0.67, 0.024), Action("exposure", 0.19, 2.0, "analytic")
    )
    assert not ok
    assert "clipping" in reason


def mock_job(monkeypatch, sequence):
    def take(plan, root, index, exe):
        value = sequence[index]
        if value is None:
            raise RuntimeError("bad project")
        return value, {
            "id": str(index),
            "defects": value.defects(),
            "hashes": f"example-{index}",
            "plan": str(index),
            "cost": {
                "wall_s": 1.0,
                "render_process_s": 0.5,
                "observer_s": 0.1,
                "frames": 1,
                "pixel_samples": 42,
            },
        }

    monkeypatch.setattr(improve, "take", take)
    monkeypatch.setattr(improve, "locate_blender", lambda _: "blender")
    monkeypatch.setattr(improve, "validate_take", lambda *_: None)


def test_replay_only_uses_actually_executed_gain(tmp_path, monkeypatch):
    mock_job(monkeypatch, [light(0.20), light(0.62)])
    db = tmp_path / "skills.sqlite3"
    params = {"plan": challenge("studio", 640, 24, 8), "memory": db}
    r = improve.improve(output=tmp_path / "train", **params)
    learned = RepairMemory(db).recall("exposure", r["contract"])
    assert learned == r["takes"][1]["proposal"]["parameter"] == 0.19
    assert r["takes"][1]["observed_response"] != learned
    assert (
        improve.improve(output=tmp_path / "test", learn=False, **params)["takes"][1]["proposal"][
            "source"
        ]
        == "memory"
    )
    cold = improve.improve(output=tmp_path / "cold", use_memory=False, **params)
    assert not cold["learning_enabled"] and cold["takes"][1]["proposal"]["source"] == "analytic"
    assert len(RepairMemory(db).history()) == 1


def test_rejected_take_is_not_promoted(tmp_path, monkeypatch):
    mock_job(monkeypatch, [light(0.25), light(0.69, 0.023), light(0.24)])
    report = improve.improve(challenge("studio", 640, 24, 8), tmp_path / "job")
    assert report["status"] == "unresolved" and report["selected"] == "0"
    assert not any(x["skill_evidence"]["promoted"] for x in report["takes"][1:])


def test_failure_persists_incumbent_and_cost(tmp_path, monkeypatch):
    mock_job(monkeypatch, [light(0.25), None])
    with pytest.raises(RuntimeError, match="bad project"):
        improve.improve(challenge("studio", 640, 24, 8), tmp_path / "job")
    r = json.loads((tmp_path / "job/report.json").read_text())
    assert r["status"] == "error" and r["selected"] == "0"
    assert r["failure"]["index"] == 1 and "elapsed_s" in r["totals"]


def test_serial_never_attaches_a_backdrop_to_an_exposure_retry(tmp_path, monkeypatch):
    mock_job(monkeypatch, [light(0.25), replace(light(0.64), seam=10), light(0.64)])
    result = improve.improve(challenge("transfer", 640, 24, 8), tmp_path / "job", batch=False)
    assert result["status"] == "passed"
    assert not result["takes"][1]["accepted"]
    assert not any("companion_edit" in row for row in result["takes"])
