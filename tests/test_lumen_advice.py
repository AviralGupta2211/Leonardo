"""Synthetic stand-ins for development composites. No model files or GPU needed."""

import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from experiments import lumen_advice as lumen


@pytest.fixture
def frames(tmp_path):
    folder = tmp_path / "frames"
    folder.mkdir()
    for f in (1, 48, 96):
        im = Image.new("RGB", (192, 108))
        im.putdata(
            [
                ((x * 5 + f) % 245, (y * 4 + f) % 225, (x + y + f) % 130)
                for y in range(im.height)
                for x in range(im.width)
            ]
        )
        im.save(folder / f"frame_{f:04d}.png", compress_level=1)
    (folder / "frame_0002.png").write_bytes(b"unrelated")
    return folder


def test_panel_replay_balance_and_visible_pixels(frames, tmp_path):
    dest = tmp_path / "a"
    result = lumen.run(frames, dest)
    replay = lumen.run(frames, tmp_path / "b")
    assert result["workers"] == {}
    assert result["requests_sha256"] == replay["requests_sha256"]
    assert result["audit_sha256"] == replay["audit_sha256"]
    audit = lumen.trial.read(dest / "audit.local.json")
    assert lumen.trial.digest(audit) == result["audit_sha256"]
    rows = audit["rows"]
    assert len(rows) == len({p.read_bytes() for p in dest.glob("*.png")}) == 12
    for half in (list(rows.values())[:6], list(rows.values())[6:]):
        assert sum(r["kind"] == "clean" for r in half) == 3
        assert sum(r["truth"] == "A" for r in half) == 3
    assert Counter(r["kind"] for r in rows.values()) == {
        "shift": 2,
        "clipping": 1,
        "inset": 2,
        "stale": 1,
        "clean": 6,
    }
    images, hashes = lumen.load_frames(frames)
    assert hashes == result["input_sha256"]
    for f in images:
        cases = [r for r in rows.values() if r["frame"] == f]
        assert len({tuple(r["box"]) for r in cases}) == 4
        assert {(r["order"], r["kind"] == "clean") for r in cases} == {
            (order, clean) for order in ("AB", "BA") for clean in (True, False)
        }
        assert Counter(r["truth"] for r in cases) == {"A": 2, "B": 2}
        assert sum(r["reference_right"] for r in cases) == 2

    for key, row in rows.items():
        with Image.open(dest / f"{key}.png") as sheet:
            assert sheet.size == (448, 224) and sheet.mode == "RGB" and not sheet.info
            left, right = sheet.crop((0, 0, 224, 224)), sheet.crop((224, 0, 448, 224))
        assert lumen.measure(left, right) == row["metrics"]
        ref, candidate = (right, left) if row["reference_right"] else (left, right)

        def render(frame, box):
            return images[frame].crop(box).resize((224, 224), Image.Resampling.LANCZOS)

        def peak(a, b):
            return max(hi for _, hi in ImageChops.difference(a, b).getextrema())

        frame, box, kind = row["frame"], row["box"], row["kind"]
        pristine = render(frame, box)
        assert peak(ref, pristine) <= 2
        assert (peak(ref, candidate) <= 2) == (kind == "clean")
        assert row["truth"] == row["order"][kind != "clean"]
        if kind == "shift":
            dx = 3 if frame == 1 else -3
            x, y, end, bottom = box
            assert peak(candidate, render(frame, (x + dx, y, end + dx, bottom))) <= 2
        elif kind == "inset":
            diff = ImageChops.difference(ref, candidate).point(lambda v: 255 if v > 2 else 0)
            x, y, end, bottom = diff.getbbox()
            assert 70 <= x < end <= 154 and 70 <= y < bottom <= 154
        elif kind == "clipping":
            assert any(hi == 255 for _, hi in candidate.getextrema())
        elif kind == "stale":
            assert frame == 96 and peak(candidate, render(48, box)) <= 2
        vote = row["order"][row["metrics"]["mae"] > 2]
        assert vote == audit["answers"]["mae"][key]

    assert result["scores"]["mae"]["false_alarms"] == 0
    with pytest.raises(FileExistsError):
        lumen.run(frames, dest)


@pytest.fixture
def workers(tmp_path, monkeypatch):
    events = []
    lock = tmp_path / "active-model.lock"
    dest = tmp_path / "out"

    def verify(root):
        assert lock.is_dir() and root.parent == tmp_path
        assert Path(tempfile.gettempdir()) == dest
        events.append(root.name)

    def complete(root, prompt, options, *, metal, timeout):
        assert metal and 0 < timeout <= 180 and lock.is_dir()
        assert options == ["A", "B"]
        assert "Mean absolute RGB difference" in prompt and prompt.isascii()
        assert str(tmp_path) not in prompt and "frame_" not in prompt
        events.append(prompt)
        return {"response": "A", "metal_reported": True, "seconds": 0.01}

    def batch(root, requests, deadline):
        assert lock.is_dir() and 0 < lumen.trial.remaining(deadline) <= lumen.advice.LIMIT_S
        assert len(requests) == 12
        assert len({r["prompt"] for r in requests}) == 2
        rows = []
        for i, req in enumerate(requests):
            assert set(req) == {"id", "options", "prompt", "image"}
            assert req["id"] == f"q{i:02d}" and req["options"] == ["A", "B"]
            assert req["image"] == str(dest / f"q{i:02d}.png")
            assert req["prompt"].startswith(lumen.QUESTION)
            assert events[i + 1].endswith(req["prompt"])
            assert str(tmp_path) not in req["prompt"] and "frame_" not in req["prompt"]
            label = "A" if "A = clean match" in req["prompt"] else "B"
            rows.append({"id": req["id"], "response": label})
        rows[-1]["usage"] = {"device_type": "gpu", "mlx_peak_GiB": 1, "worker_s": 0.1}
        return rows

    monkeypatch.setattr(lumen.advice.deep, "verify", verify)
    monkeypatch.setattr(lumen.advice.deep, "complete", complete)
    monkeypatch.setattr(lumen.trial, "verify_kimi", verify)
    monkeypatch.setattr(lumen.trial, "kimi_batch", batch)
    return events


def test_pinned_adapter_scoring(tmp_path, frames, workers):
    original = tempfile.tempdir
    dest = tmp_path / "out"
    receipt = lumen.run(frames, dest, tmp_path)
    assert tempfile.tempdir == original
    assert workers[0] == "DeepSeek" and len(workers) == 14 and workers[-1] == "Kimi"
    assert not (tmp_path / "active-model.lock").exists()
    assert receipt == lumen.trial.read(dest / "receipt.json")
    assert str(tmp_path) not in json.dumps(receipt)
    assert receipt["workers"]["deepseek"]["worker_s"] == pytest.approx(0.12)
    assert receipt["workers"]["kimi"]["backend"] == "mlx-metal"
    scores = receipt["scores"]
    assert scores["deepseek"]["correct"] == scores["kimi"]["correct"] == 6
    assert scores["deepseek"]["false_alarms"] == 3
    assert scores["kimi"]["false_alarms"] == 0 and scores["kimi"]["missed"] == 6
    for role, record in receipt["workers"].items():
        assert record["wall_s"] > 0
        s = scores[role]
        assert s["correct"] == scores["mae"]["correct"] + s["fixes"] - s["regressions"]


@pytest.mark.parametrize("problem", ["timeout", "invalid", "reordered", "backend"])
def test_failed_batch_is_private_and_unscored(
    tmp_path, frames, workers, monkeypatch, capsys, problem
):
    dest = tmp_path / "out"
    batch = lumen.trial.kimi_batch

    def fail(*args):
        rows = batch(*args)
        if problem == "timeout":
            raise TimeoutError(f"private path {tmp_path}")
        if problem == "invalid":
            rows[0]["response"] = "C"  # Valid beam action, invalid binary choice.
        if problem == "reordered":
            rows[0], rows[1] = rows[1], rows[0]
        if problem == "backend":
            rows[-1].pop("usage")
        return rows

    monkeypatch.setattr(lumen.trial, "kimi_batch", fail)
    monkeypatch.setattr(sys, "argv", ["lumen", str(frames), str(dest), "--models", str(tmp_path)])
    assert lumen.main() == 1
    summary = capsys.readouterr().out
    assert str(tmp_path) not in summary
    receipt = json.loads(summary)
    assert receipt == lumen.trial.read(dest / "receipt.json")
    assert receipt["workers"]["kimi"]["error"]
    assert receipt["workers"]["kimi"]["wall_s"] > 0
    assert set(receipt["scores"]) == {"mae", "deepseek"}
    assert not (tmp_path / "active-model.lock").exists()


def test_busy_lease_is_preserved(tmp_path, frames, workers):
    lock = tmp_path / "active-model.lock"
    lock.mkdir()
    receipt = lumen.run(frames, tmp_path / "out", tmp_path)
    assert lock.is_dir() and workers == []
    assert set(receipt["scores"]) == {"mae"}
    assert all(w["error"] == "FileExistsError" for w in receipt["workers"].values())


def test_bad_inputs_before_inference(frames, tmp_path, workers):
    path = frames / "frame_0096.png"
    path.write_bytes((frames / "frame_0048.png").read_bytes())
    with pytest.raises(ValueError, match="Repeated"):
        lumen.run(frames, tmp_path / "out", tmp_path)
    Image.new("RGB", (128, 80)).save(path)
    with pytest.raises(ValueError, match="Mismatched"):
        lumen.run(frames, tmp_path / "out", tmp_path)
    assert not (tmp_path / "out").exists() and not workers


def test_cli_requires_opt_in_and_fresh_output(frames, tmp_path, workers, monkeypatch, capsys):
    dest = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["lumen", str(frames), str(dest)])
    assert lumen.main() == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["workers"] == {} and not workers
    assert summary["control_s"] > 0 and summary["prepare_s"] > 0
    assert lumen.main() == 1
    error = capsys.readouterr().out
    assert str(tmp_path) not in error and json.loads(error)["error"] == "FileExistsError"
    assert summary == lumen.trial.read(dest / "receipt.json")
