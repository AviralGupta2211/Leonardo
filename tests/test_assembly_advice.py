"""No model files or inference needed."""

import json
import sys
from collections import Counter
from pathlib import Path

import pytest
from PIL import Image

from experiments import assembly_advice as advice


def test_controls_match_rendered_geometry(tmp_path):
    a = advice.run(tmp_path / "a")
    b = advice.run(tmp_path / "b")
    assert a["workers"] == {}
    assert a["requests_sha256"] == b["requests_sha256"]
    assert Counter(a["truth_dx"].values()) == {0: 4, 56: 2, -56: 2}
    assert a["scores"]["keep"]["missed"] == 4
    assert a["scores"]["geometry"]["exact"] == 8
    for key, dx in a["truth_dx"].items():
        with Image.open(tmp_path / "a" / f"{key}.png") as image:

            def extent(y):
                xs = [x for x in range(image.width) if image.getpixel((x, y)) != (255, 255, 255)]
                return xs[0], xs[-1]

            beam = extent(83)
            posts = extent(84)
            assert 2 * dx == sum(posts) - sum(beam)
            assert (beam[0] <= posts[0] and beam[1] >= posts[1]) == (dx == 0)
    with pytest.raises(FileExistsError):
        advice.run(tmp_path / "a")


@pytest.fixture
def workers(tmp_path, monkeypatch):
    events = []
    labels = iter("BCCABBCA")

    def verify(path):
        assert path.parent == tmp_path and (tmp_path / "active-model.lock").is_dir()
        events.append(path.name)

    def complete(root, prompt, options, *, metal, timeout):
        assert metal and 0 < timeout <= 180 and options == ["A", "B", "C"]
        assert "Posts " in prompt and prompt.endswith(advice.QUESTION)
        return {"response": next(labels), "metal_reported": True, "seconds": 0.01}

    def batch(root, requests, deadline):
        assert advice.trial.remaining(deadline) <= advice.LIMIT_S
        assert all(Path(r["image"]).is_file() and r["prompt"] == advice.QUESTION for r in requests)
        rows = [
            {"id": r["id"], "response": label}
            for r, label in zip(requests, "ACBABCAA", strict=True)
        ]
        rows[-1]["usage"] = {"device_type": "gpu", "mlx_peak_GiB": 1, "worker_s": 0.1}
        return rows

    monkeypatch.setattr(advice.deep, "verify", verify)
    monkeypatch.setattr(advice.deep, "complete", complete)
    monkeypatch.setattr(advice.trial, "verify_kimi", verify)
    monkeypatch.setattr(advice.trial, "kimi_batch", batch)
    return events


def test_independent_and_agreement_arms(tmp_path, workers):
    dest = tmp_path / "out"
    receipt = advice.run(dest, tmp_path)
    assert json.loads((dest / "receipt.json").read_text()) == receipt
    assert workers == ["DeepSeek", "Kimi"]
    assert not (tmp_path / "active-model.lock").exists()
    assert receipt["workers"]["deepseek"]["worker_s"] == pytest.approx(0.08)
    assert receipt["workers"]["kimi"]["backend"] == "mlx-metal"
    for role, record in receipt["workers"].items():
        raw = advice.trial.read(dest / f"{role}.local.json")
        assert record["raw_sha256"] == advice.trial.digest(raw)
    scores = receipt["scores"]
    assert scores["deepseek"]["wrong_direction"] == 3
    assert scores["kimi"]["exact_repairs"] == 3
    assert scores["both"] == {
        "total": 8,
        "exact": 4,
        "exact_repairs": 1,
        "clean_edits": 1,
        "missed": 3,
        "wrong_direction": 0,
    }


@pytest.mark.parametrize("error", ["missing", "reordered", "invalid", "timeout", "backend"])
def test_failed_worker_is_unscored(tmp_path, workers, monkeypatch, error):
    batch = advice.trial.kimi_batch

    def broken(*args):
        rows = batch(*args)
        if error == "timeout":
            raise TimeoutError("worker stopped")
        if error == "missing":
            return rows[:-1]
        if error == "reordered":
            rows[0], rows[1] = rows[1], rows[0]
        if error == "invalid":
            rows[0]["response"] = "A "
        if error == "backend":
            rows[-1].pop("usage")
        return rows

    monkeypatch.setattr(advice.trial, "kimi_batch", broken)
    dest = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["assembly_advice", str(dest), "--models", str(tmp_path)])
    assert advice.main() == 1
    receipt = json.loads((dest / "receipt.json").read_text())
    assert receipt["workers"]["kimi"]["error"]
    assert receipt["workers"]["kimi"]["wall_s"] > 0
    assert set(receipt["scores"]) == {"keep", "geometry", "deepseek"}
    assert not (tmp_path / "active-model.lock").exists()


def test_pin_failure_allows_other_worker(tmp_path, workers, monkeypatch):
    def reject(root):
        raise ValueError("Digest mismatch")

    monkeypatch.setattr(advice.deep, "verify", reject)
    receipt = advice.run(tmp_path / "out", tmp_path)
    assert workers == ["Kimi"]
    assert "Digest mismatch" in receipt["workers"]["deepseek"]["error"]
    assert set(receipt["scores"]) == {"keep", "geometry", "kimi"}
