"""Controller behavior only. These fixtures do not measure model accuracy."""

import json

import pytest

from experiments import take_relay as relay


def test_fail_closed():
    assert relay.choose(["No", "Yes"]) == 1
    assert relay.choose(["Yes", "Yes", "No"]) == 0
    assert relay.choose(["No", "No"]) is None
    for malformed in ([], ["Yes"] * 4, ["Yes", "Unknown"], [None]):
        with pytest.raises(ValueError):
            relay.choose(malformed)
    with pytest.raises(ValueError):
        relay.subject_query("<invalid>")
    assert all(word.isalnum() for word in relay.NOUNS)


def test_only_finite_subject_crosses_between_models(tmp_path, monkeypatch):
    from PIL import Image

    paths = []
    for i in range(2):
        path = tmp_path / f"sample{i}.png"
        Image.new("RGB", (10, 10), "white").save(path)
        paths.append(str(path))
    items = {"a": {"brief": "A ceramic mug with an unusual glaze.", "previews": paths}}
    with pytest.raises(ValueError):
        relay.load({"a": {"brief": "A mug", "previews": [paths[0]] * 2}})
    prompts = []

    def infer(root, prompt, options):
        assert "unusual glaze" in prompt
        return {"response": "mug", "metal_reported": True, "seconds": 1}

    def judge(root, requests, deadline):
        answers = []
        for index, r in enumerate(requests):
            prompts.append(r["prompt"])
            answers.append(
                {
                    "id": r["id"],
                    "response": ("No", "Yes")[index],
                    "usage": {"mlx_peak_GiB": 1, "worker_s": 1, "device_type": "gpu"},
                }
            )
        return answers

    monkeypatch.setattr(relay.deep, "verify", lambda root: None)
    monkeypatch.setattr(relay.deep, "complete", infer)
    monkeypatch.setattr(relay.runtime, "verify_kimi", lambda root: None)
    monkeypatch.setattr(relay.runtime, "kimi_batch", judge)
    outcome = relay.run(tmp_path, items, tmp_path / "results")
    assert all("mug" in p and "glaze" not in p for p in prompts)
    assert outcome["rows"]["a"]["first_positive"] == 1
    assert str(tmp_path) not in json.dumps(outcome)
    assert not (tmp_path / "active-model.lock").exists()
    monkeypatch.setattr(relay.runtime, "kimi_batch", lambda *args: judge(*args)[::-1])
    with pytest.raises(ValueError):
        relay.run(tmp_path, items, tmp_path / "reordered")
    assert not (tmp_path / "active-model.lock").exists()
