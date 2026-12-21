"""Small offline development checks. No local weights or model execution."""

import json
import sys
from collections import Counter, defaultdict
from itertools import permutations
from pathlib import Path

import pytest
from PIL import Image

from experiments import fit_advice as fit


def test_counterbalanced_and_blind(tmp_path):
    rows = fit.cases()
    assert len(rows) == len({r["intent"] for r in rows.values()}) == 18
    for kind in fit.INTENTS:
        tier = [r for r in rows.values() if r["kind"] == kind]
        assert Counter(r["truth"] for r in tier) == {"A": 2, "B": 2, "C": 2}
        assert {tuple(r["order"]) for r in tier} == set(permutations(fit.FACES))
        for style in zip(*fit.INTENTS[kind], strict=True):
            assert sorted(r["truth"] for r in tier if r["intent"] in style) == list("ABC")
        assert Counter(r["order"]["ABC".index(r["truth"])] for r in tier) == dict.fromkeys(
            fit.FACES, 2
        )

    # Request construction must work without any labels or scoring categories.
    inputs = {k: {"intent": r["intent"], "order": r["order"]} for k, r in rows.items()}
    jobs = fit.requests(tmp_path, inputs)
    answers_by_png = defaultdict(list)
    centers = {"top": (84, 64), "front": (64, 128), "right": (132, 112)}
    for text, visual in zip(jobs["deepseek"], jobs["kimi"], strict=True):
        assert text.keys() == {"id", "prompt", "options"}
        assert text["options"] == list("ABC")
        assert text["prompt"].isascii() and len(text["prompt"]) <= 4096
        path = Path(visual["image"])
        assert visual == {**text, "image": str(path)}
        row = rows[text["id"]]
        assert row["intent"] in text["prompt"]
        answers_by_png[path.read_bytes()].append(row["truth"])
        with Image.open(path) as im:
            for i, face in enumerate(row["order"]):
                assert f"{'ABC'[i]} = {face}" in text["prompt"]
                for name, (x, y) in centers.items():
                    orange = im.getpixel((x + i * 168, y)) == (255, 133, 27)
                    assert orange == (name == face)
    assert len(answers_by_png) == 6
    assert all(sorted(v) == list("ABC") for v in answers_by_png.values())


def test_no_model_default_and_reproducible_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(fit.advice, "predict", lambda *args: pytest.fail("unexpected worker"))
    run = fit.run(tmp_path / "a")
    repeat = fit.run(tmp_path / "b")
    assert run["workers"] == {}
    for key in ("requests_sha256", "panel_sha256", "scores", "audit_sha256"):
        assert run[key] == repeat[key]
    assert run["scores"]["first"]["correct"] == 6
    base = run["scores"]["lexicon"]
    assert base["by_kind"]["direct_or_paraphrase"]["correct"] == 6
    assert 6 < base["correct"] < 18
    for order in permutations(fit.FACES):
        assert fit.baseline("Slide vertically in depth", order) == "ABC"[order.index("right")]
        assert fit.baseline("Keep the front and lid clear", order) == "ABC"[order.index("right")]
    with pytest.raises(FileExistsError):
        fit.run(tmp_path / "a")


@pytest.fixture
def fake_models(tmp_path, monkeypatch):
    verified = []
    prompts = []

    def verify(root):
        assert root.parent == tmp_path and (tmp_path / "active-model.lock").is_dir()
        verified.append(root.name)

    def complete(root, prompt, options, *, metal, timeout):
        assert metal and 0 < timeout <= 180 and options == list("ABC")
        prompts.append(prompt)
        return {"response": "A", "seconds": 0.01, "metal_reported": True}

    def batch(root, requests, deadline):
        assert [r["prompt"] for r in requests] == prompts
        assert all(Path(r["image"]).is_file() for r in requests)
        assert 0 < fit.trial.remaining(deadline) <= fit.advice.LIMIT_S
        rows = [{"id": r["id"], "response": "AB"[i % 2]} for i, r in enumerate(requests)]
        rows[-1]["usage"] = {"device_type": "gpu", "worker_s": 0.1, "mlx_peak_GiB": 1}
        return rows

    monkeypatch.setattr(fit.advice.deep, "verify", verify)
    monkeypatch.setattr(fit.advice.deep, "complete", complete)
    monkeypatch.setattr(fit.trial, "verify_kimi", verify)
    monkeypatch.setattr(fit.trial, "kimi_batch", batch)
    return verified


def test_paired_cost_votes_and_provenance(tmp_path, fake_models):
    dest = tmp_path / "out"
    result = fit.run(dest, tmp_path)
    assert fake_models == ["DeepSeek", "Kimi"]
    assert not (tmp_path / "active-model.lock").exists()
    assert fit.trial.read(dest / "receipt.json") == result
    assert str(tmp_path) not in json.dumps(result)
    workers = result["workers"]
    assert result["paired_model_wall_s"] == sum(w["wall_s"] for w in workers.values())
    assert workers["deepseek"]["worker_s"] == pytest.approx(0.18)
    assert workers["kimi"]["worker_s"] == 0.1
    audit = fit.trial.read(dest / "audit.local.json")
    assert fit.trial.digest(audit) == result["audit_sha256"]
    votes = audit["answers"]
    for role, record in workers.items():
        raw = fit.trial.read(dest / f"{role}.local.json")
        assert fit.trial.digest(raw) == record["raw_sha256"]
        assert votes[role] == {r["id"]: r["response"] for r in raw}
    scores = result["scores"]
    assert scores["deepseek"]["correct"] == 6
    assert scores["consensus"]["answered"] == 9
    assert scores["fallback"]["answered"] == 18
    for k, label in votes["kimi"].items():
        assert votes["consensus"][k] == ("A" if label == "A" else None)
        assert votes["fallback"][k] == ("A" if label == "A" else votes["lexicon"][k])
    fallback = scores["fallback"]
    assert fallback["correct"] - scores["lexicon"]["correct"] == (
        fallback["fixes"] - fallback["regressions"]
    )


@pytest.mark.parametrize("error", ["invalid", "private"])
def test_failed_worker_never_counts_as_a_vote(tmp_path, fake_models, monkeypatch, capsys, error):
    batch = fit.trial.kimi_batch

    def broken(*args):
        if error == "private":
            raise RuntimeError(f"failure in {tmp_path}")
        rows = batch(*args)
        rows[0]["response"] = "D"
        return rows

    dest = tmp_path / "out"
    monkeypatch.setattr(fit.trial, "kimi_batch", broken)
    monkeypatch.setattr(sys, "argv", ["fit_advice", str(dest), "--models", str(tmp_path)])
    assert fit.main() == 1
    public = capsys.readouterr().out
    assert str(tmp_path) not in public
    result = json.loads(public)
    assert result == fit.trial.read(dest / "receipt.json")
    assert set(result["scores"]) == {"first", "lexicon", "deepseek"}
    assert result["workers"]["kimi"]["error"]
    assert "paired_model_wall_s" not in result
    assert not (tmp_path / "active-model.lock").exists()
