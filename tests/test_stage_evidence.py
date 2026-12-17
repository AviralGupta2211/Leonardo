"""Audit published scalar evidence in host CI. This does not rerun Blender."""

import json
from pathlib import Path

import pytest


def episodes():
    for path in sorted(Path("evidence").glob("*/*.json")):
        value = json.loads(path.read_text())
        if isinstance(value, dict) and "takes" in value:
            yield path, value


@pytest.mark.parametrize(
    ("path", "report"), list(episodes()), ids=lambda x: str(x) if isinstance(x, Path) else ""
)
def test_published_outcomes(path, report):
    takes = report["takes"]
    assert len(takes) <= report["limits"]["edits"] + 1
    assert report["preserved"] and report["human_edits_inside_loop"] == 0
    assert report["totals"]["frames"] == sum(t["cost"]["frames"] for t in takes)
    assert report["totals"]["pixel_samples"] == sum(t["cost"]["pixel_samples"] for t in takes)
    seen = set()
    incumbent = takes[0]
    for index, take in enumerate(takes):
        if index:
            assert take["parent"] in seen
            if take["accepted"]:
                incumbent = take
            if take.get("skill_evidence", {}).get("promoted"):
                assert take["accepted"] and report["status"] == "passed"
                if report.get("audit_version", 1) >= 2:
                    assert take["skill_evidence"]["coefficient"] == take["proposal"]["parameter"]
        assert take["id"] not in seen
        seen.add(take["id"])
        assert all(len(take[key]) == 64 for key in ("plan", "project", "hashes"))
        assert take["cost"]["wall_s"] > 0
    assert incumbent["id"] == report["selected"]
    assert report["remaining"] == incumbent["defects"]
    if report["status"] == "passed":
        assert not report["remaining"]
        q = incumbent["measurements"]
        limits = report["limits"]
        assert q["supported"] and q["worst_gap"] <= limits["world_gap"]
        assert q["height"] >= limits["min_height"] and q["margin"] >= limits["min_margin"]
        assert limits["median_p95"][0] <= q["p95"] <= limits["median_p95"][1]
        assert q["white"] <= limits["max_white_fraction"]
        if "seam_trigger" in limits:
            assert q["seam"] < limits["seam_trigger"]
        if "abrupt_horizontal_motion" in limits:
            assert q["jump"] == 0


def test_trials_match_and_use_identical_starting_plans():
    folder = Path("evidence/03-transfer")
    trials = json.loads((folder / "trials.json").read_text())
    plans = {}
    for row in trials:
        episode = json.loads((folder / (row["trial"] + ".json")).read_text())
        assert episode["totals"] == row["totals"]
        assert not episode["learning_enabled"]
        assert episode["takes"][0]["plan"] == row["initial_plan"]
        case = row["trial"].split("-")[1]
        plans.setdefault(case, set()).add(row["initial_plan"])
    assert set(plans) == {"transfer", "reverse", "uneven"}
    assert all(len(s) == 1 for s in plans.values())
