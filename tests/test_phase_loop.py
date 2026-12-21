import json
from pathlib import Path

import pytest

from experiments.phase_loop import propose
from experiments.phase_study import score, summarize

HERE = Path(__file__).resolve().parents[1]


def test_accept_only_unanimous_one_wheel():
    ok = {"a": "aligned", "b": "aligned"}
    move = {"a": "aligned", "b": "slip"}
    assert propose([ok] * 3) is None
    assert propose([move] * 3) == "b"
    for votes in (
        [ok, move, move],
        [{"a": "unknown"}] * 3,
        [{"a": "slip", "b": "slip"}] * 3,
        [],
        [{}] * 3,
        [ok] * 2,
    ):
        with pytest.raises(ValueError):
            propose(votes)


def test_account_for_misses_and_wraparound():
    failures = [
        ("a", "slip", -0.49),
        ("b", "aligned", 0),
        ("c", "unknown", None),
        ("d", "slip", 0.2),
    ]
    rows = [
        {"wheel": k, "decision": decision, "error": error, "amplitude": 0.08}
        for k, decision, error in failures
    ]
    data = score(rows, {"a": 0.5, "b": -0.4, "c": 0.2, "d": 0.0})
    totals = summarize([{"decisions": data}])
    assert data[0]["inference_error"] == pytest.approx(0.01)
    assert totals["positive"] == 3
    assert totals["correct"] == totals["miss"] == totals["abstain"] == totals["false_alarm"] == 1


def test_stored_counts_and_decisions():
    folder = HERE / "evidence/33-phase"
    raw = json.loads((folder / "scores.json").read_text())
    assert {name: summarize(rows) for name, rows in raw["groups"].items()} == raw["summary"]
    receipts = json.loads((folder / "repairs.json").read_text())
    for letter, row in receipts["results"].items():
        votes = [
            {item["wheel"]: item["decision"] for item in r["decisions"]}
            for r in raw["groups"]["held_out_cases"]
            if r["sample"] == letter
        ]
        assert row["before"]["decisions"] == votes
        assert row["before"]["proposal"] == propose(votes)
        assert ("after" in row) == (propose(votes) is not None)
        if "after" in row:
            assert propose(row["after"]["decisions"]) is None
