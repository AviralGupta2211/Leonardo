"""Cost bounds, vetoes and aliases must be independently reproducible."""

import json

import pytest

from experiments.take_ledger import accepted, batch, optical_pair, seconds

VOTE = {
    "all96": True,
    "technical": True,
    "realism": True,
    "criteria": [True, True],
    "why": "A complete take",
    "accept": True,
}
ROW = {
    "status": "awaiting review",
    "project": "blend",
    "movie": "mp4",
    "human_edits": 0,
    "verified": {"checked": 96},
    "timing": {"wall_s": 40, "exit": 0},
    **{k: {"passed": True, "frames": 96} for k in ("timeline", "audit", "pixels")},
}


def test_independent_optical_replay_has_no_coverage(tmp_path):
    import hashlib

    from experiments.take_ledger import collect

    payload = json.dumps([{"id": "g", "requirements": ["One"]}])
    (tmp_path / "optics.json").write_text(payload)
    rows = {
        f"g-{asset}-{k}": {"status": "unsupported", "timing": {"wall_s": 1, "exit": 0}}
        for k in ("direct", "bilinear", "aperture")
        for asset in ("hybrid", "procedural")
    }
    record = {
        "sources": {"panel": hashlib.sha256(payload.encode()).hexdigest()},
        "physical_runs": 6,
        "policy_runs": 6,
        "results": rows,
        "timing": {"wall_s": 7, "setup_s": 0.1},
    }
    (tmp_path / "optics-runs.json").write_text(json.dumps(record))
    (tmp_path / "optics-review.json").write_text("{}")
    (tmp_path / "costs.json").write_text(
        json.dumps({"candidate": "aperture", "replay_upper_s": {"optics": 1}})
    )
    data = collect(tmp_path, optics_only=True)
    assert all(data[key] is None for key in ("general", "previous", "coverage", "groups"))
    assert data["matched"]["2"] == [] and not data["transfer"]
    with pytest.raises(KeyError):
        collect(tmp_path)


def test_require_two_complete_reviews():
    assert accepted(ROW, [VOTE, VOTE], 2)
    assert not accepted(ROW, [VOTE], 2)
    assert not accepted(ROW, [VOTE, VOTE], 3)
    for key in ("all96", "technical", "realism", "why", "accept"):
        assert not accepted(ROW, [VOTE, {k: v for k, v in VOTE.items() if k != key}], 2)
    assert not accepted(ROW, [VOTE, {**VOTE, "criteria": [True, False]}], 2)
    for prop in ({"verified": {"checked": 95}}, {"movie": None}, {"human_edits": 1}):
        assert not accepted({**ROW, **prop}, [VOTE, VOTE], 2)
    for t in (True, False, float("nan"), float("inf"), 0, -1):
        with pytest.raises(ValueError):
            seconds(t)


def test_single_physical_charge_for_two_policy_outcomes(tmp_path):
    import hashlib

    prompt = tmp_path / "general.json"
    prompt.write_text(json.dumps([{"id": "x", "requirements": ["one", "two"]}]))
    rows = {}
    physical = {}
    for asset in ("procedural", "hybrid"):
        root = f"x-{asset}"
        rows[root + "-off"] = ROW
        physical[root + "-off"] = [VOTE, VOTE]
        rows[root + "-on"] = {"same_as": root + "-off"}
    receipt = {
        "sources": {"panel": hashlib.sha256(prompt.read_bytes()).hexdigest()},
        "results": rows,
        "physical_runs": 2,
        "policy_runs": 4,
        "timing": {"setup_s": 0.5, "wall_s": 81},
    }
    (tmp_path / "general-runs.json").write_text(json.dumps(receipt))
    group = {
        "preparation_s": 2.4,
        "blind_review_s": 12,
        "combined_upper_s": 15,
        "brief": "x",
        "assessments": physical,
    }
    (tmp_path / "general-review.json").write_text(json.dumps({"review": group}))
    summary = batch(tmp_path, "general", ["off", "on"], 1)[0]
    assert summary["verified_frames"] == 192
    assert summary["aliases"] == 2 and summary["shared_s"] == 1
    assert summary["successes"] == {"on": ["x"], "off": ["x"]}
    assert summary["review_upper_s"] == 15
    group["combined_upper_s"] = 14
    (tmp_path / "general-review.json").write_text(json.dumps({"review": group}))
    with pytest.raises(ValueError):
        batch(tmp_path, "general", ["off", "on"], 1)


def test_both_arms_pay_review_candidate_pays_every_check(tmp_path):
    stem = "g-procedural"
    direct, control, candidate = [stem + "-" + m for m in ("direct", "bilinear", "adaptive")]
    rows = {direct: {**ROW, "timing": {"wall_s": 200}}, control: ROW, candidate: ROW}
    passed = dict.fromkeys(rows, True)
    group = {
        "comparable": [{"pair": [candidate, direct], "decisions": [True, True]}],
        "combined_upper_s": 40,
    }
    study = {
        "verification_s": 10.2,
        "pixel_match": True,
        "objective_transfer": True,
        "incremental_kernel_gain": False,
        "adaptive": {"frames": 96, "passed": True},
    }
    budget = {"comparison_upper_s": {stem: 11}, "search_s": 200}

    def account():
        (tmp_path / (stem + "-comparison.json")).write_text(json.dumps(study))
        return optical_pair(
            tmp_path,
            stem,
            "adaptive",
            {"shared_s": 1, "replay_upper_s": 2},
            passed,
            rows,
            dict.fromkeys(rows, group),
            budget,
        )

    result = account()
    assert result["transfer"] and not result["kernel_transfer"]
    assert result["charged_reference_s"] == 240
    assert result["charged_candidate_s"] == 94
    assert result["matched_ratio"] == 240 / 94
    assert result["search_payback_uses"] == 2
    passed[candidate] = False
    assert account()["matched_ratio"] is None and not account()["transfer"]
    passed[candidate] = True
    group["comparable"][0]["decisions"][0] = None
    assert account()["matched_ratio"] is None and account()["transfer"]
    group["comparable"][0]["decisions"][0] = True
    study["pixel_match"] = study["adaptive"]["passed"] = False
    assert account()["matched_ratio"] is None
    study["verification_s"] = 11.2
    with pytest.raises(ValueError):
        account()
