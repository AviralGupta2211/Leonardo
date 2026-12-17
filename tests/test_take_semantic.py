"""Verify counterfactual labels stay independent of the image adapter."""

import json
from contextlib import nullcontext

import pytest

from experiments import take_semantic as review


def panel(tmp):
    rows = {}
    for key, subject in (("q", "leaf"), ("r", "perfume")):
        fake = tmp / (key + ".png")
        fake.write_bytes(b"placeholder")
        rows[key] = {
            "image": str(fake),
            "brief": "special lighting",
            "subject": subject,
        }
    return rows


def test_balanced_foils(tmp_path):
    rows = panel(tmp_path)
    first = review.questions(rows)
    assert [r[1] for r in first] == [
        "a leaf",
        "a perfume bottle",
        "a perfume bottle",
        "a leaf",
    ]
    assert [r[3] for r in first] == [r[3] for r in review.questions(rows, True)]
    assert all("special lighting" in r[2] and "special lighting" not in r[3] for r in first)
    with pytest.raises(ValueError):
        review.questions({"q": rows["q"]})


@pytest.mark.parametrize("examples", [False, True])
def test_no_autopromotion(tmp_path, monkeypatch, examples):
    monkeypatch.setattr(review.runtime, "lease", lambda p: nullcontext())
    monkeypatch.setattr(review.runtime, "verify_kimi", lambda p: None)
    monkeypatch.setattr(review.deep, "verify", lambda p: None)

    def language(root, prompt, options):
        return {"response": "1" if examples else "Yes", "seconds": 0.02}

    def vision(root, queries, deadline):
        return [
            {"id": row["id"], "response": "Yes" if row["id"].endswith("0") else "No"}
            for row in queries
        ]

    monkeypatch.setattr(review.deep, "complete", language)
    monkeypatch.setattr(review.runtime, "kimi_batch", vision)
    result = review.run(tmp_path, panel(tmp_path), tmp_path / "out", examples)
    assert result["rows"]["q0"]["compatible"]
    assert not result["rows"]["r1"]["compatible"]
    assert "accept" not in result and "special lighting" not in json.dumps(result)
