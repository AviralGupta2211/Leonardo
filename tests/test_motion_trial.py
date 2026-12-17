"""Contract tests run without models, network access or hidden evaluation cases."""

import json
from pathlib import Path

import pytest

from experiments import motion_deepseek as deep
from experiments import motion_policy as policy
from experiments import motion_trial as trial


def example():
    return {
        "camera": [[-2, 3], [-1, 3], [30, -4], [31, -4], [2, 3], [3, 3], [4, 3]],
        "aligned": [[0, 0], [1, 0], [32, -7], [33, -7], [4, 0], [5, 0], [6, 0]],
        "baseline": {"frames": [], "repair": {}},
    }


def test_task_routing():
    row = example()
    row["baseline"]["secret"] = "forbidden"
    row["truth"] = "hidden"
    first = policy.prompt("deepseek", row)
    second = policy.prompt("kimi", row)
    assert "F3(30,-4)" in first and "F3(32,-7)" not in first
    assert "F3(32,-7)" in second and "F3(30,-4)" not in second
    assert "forbidden" not in first + second and "hidden" not in first + second
    assert "F3(30,-7)" in policy.prompt("kimi", row, representation="residual")


@pytest.mark.parametrize("answer", ["x", "1", "7", "24", "3 4", "<tool>", True, None, "5\n6", "F3"])
def test_decline_malformed(answer):
    with pytest.raises(ValueError):
        policy.decode(answer)


def test_bounded_edits():
    observed = example()
    before = trial.digest(observed)
    assert policy.geometric_control(observed) == "34"
    p = policy.arms(observed, "34", "0")
    assert p["kimi"] == p["both"] == p["baseline"]
    assert p["deepseek"] == {"frames": [3, 4], "repair": {"3": [0, 3], "4": [1, 3]}}
    agree = policy.arms(observed, "34", "34")
    assert agree["both"] == p["deepseek"] == p["geometric"]
    assert agree["kimi"] == {"frames": [3, 4], "repair": {}}
    assert p["baseline"] == {"frames": [], "repair": {}}
    assert trial.digest(observed) == before


def test_protected_legacy_action():
    row = example()
    row["baseline"] = {"frames": [3], "repair": {"3": [0, 3]}}
    p = policy.arms(row, "0", "45")
    assert p["deepseek"] == p["kimi"] == p["both"] == row["baseline"]
    assert p["deepseek_only"] != row["baseline"]
    assert p["kimi_only"]["frames"] == [4, 5]


def test_no_lock_leak_and_no_concurrency(tmp_path):
    root = tmp_path / "Kimi"
    with pytest.raises(ValueError), trial.lease(root):
        with pytest.raises(FileExistsError), trial.lease(tmp_path / "DeepSeek"):
            pytest.fail("Concurrent inference")
        raise ValueError("simulated interruption")
    assert not (tmp_path / "active-model.lock").exists()


@pytest.mark.parametrize("text", ["", "..", "abc/def", "folder/../temp", "x" * 65, "x\n"])
def test_inputs_are_opaque(text):
    with pytest.raises(ValueError):
        policy.safe_id(text)


def test_answer_binding(tmp_path):
    dest = tmp_path / "job"
    dest.mkdir()
    job = {"observations": {"a": example(), "b": example()}, "representation": "raw"}
    requests = trial.make_requests(dest, job, "deepseek")
    rows = [{"id": "a", "response": "34"}, {"id": "b", "response": "0"}]
    checked = trial.validate_responses(requests, rows)
    assert checked["a"]["label"] == "34"
    for invalid in (rows[:1], rows[::-1], rows + rows, [rows[0], rows[0]]):
        with pytest.raises(ValueError):
            trial.validate_responses(requests, invalid)
    for row in rows:
        row.update(metal_reported=True, seconds=0.4)
    trial.write(dest / "deepseek.local.json", rows)
    record = {
        "role": "deepseek",
        "version": trial.VERSION,
        "job_sha256": trial.digest(job),
        "weights": {deep.MODEL: deep.MODEL_SHA},
        "raw_sha256": trial.digest(rows),
        "wall_s": 1,
        "answers": checked,
        "mlx_peak_GiB": None,
        "device_requested": "Metal",
        "backend": "llama.cpp-Metal",
        "worker_s": 0.8,
        "cpu_s": 1,
        "child_peak_rss_bytes": 10,
        "verify_s": 0.1,
        "start": "2026-01-01T00:00:00+00:00",
        "end": "2026-01-01T00:00:01+00:00",
    }
    trial.write(dest / "deepseek.json", record)
    assert trial.verify_answers(dest, job, "deepseek") == record
    with pytest.raises(FileExistsError):
        trial.write(dest / "deepseek.json", record)
    for updates in [
        {"debug": "unexpected"},
        {"child_peak_rss_bytes": -1},
        {"cpu_s": -0.1},
        {"cpu_s": float("nan")},
        {"start": record["end"], "wall_s": 44},
        {"device_requested": "CPU"},
        {"verify_s": False},
        {"worker_s": 1},
    ]:
        with pytest.raises(ValueError):
            trial.validate_record({**record, **updates}, "deepseek", rows)
    with pytest.raises(ValueError):
        trial.backend("deepseek", "Metal", [{**rows[0], "metal_reported": False}])
    with pytest.raises(ValueError):
        trial.backend("kimi", "Metal", [{}])
    assert trial.backend(
        "kimi", "Metal", [{"usage": {"mlx_peak_GiB": 1, "worker_s": 0.7, "device_type": "gpu"}}]
    ) == ("mlx-metal", 0.7)
    (dest / "deepseek.local.json").write_text(json.dumps(rows[::-1]))
    with pytest.raises(ValueError):
        trial.verify_answers(dest, job, "deepseek")


def metric(fixed=4, located=4):
    return {
        "cases": 12,
        "submitted_cases": 12,
        "bad_cases": 8,
        "clean_cases": 4,
        "successful_repairs": fixed,
        "exact_bad_localizations": located,
        "missed_frames": 5,
        "false_positive_frames": 0,
        "clean_false_positive_cases": 0,
        "collateral_edits": 0,
        "clean_cases_edited": 0,
    }


def test_no_joint_or_incomplete_credit():
    scores = {
        "baseline": metric(),
        "suspected": metric(),
        "deepseek": metric(),
        "kimi": metric(),
        "both": metric(8, 8),
    }
    assert not any(trial.judge(scores).values())
    scores.update(deepseek=metric(7, 7), kimi=metric(4, 8))
    assert all(trial.judge(scores).values())
    scores["deepseek"]["collateral_edits"] = 1
    scores["kimi"]["false_positive_frames"] = 1
    assert not any(trial.judge(scores).values())
    scores["both"]["submitted_cases"] = 11
    with pytest.raises(ValueError):
        trial.judge(scores)


def test_repeat_independent_panels(monkeypatch):
    def fixture(case, job, *, sealed=True):
        return {
            "purpose": "qualification",
            "input_sha256": case,
            "truth_sha256": case,
            "representation": "raw",
            "code": "control",
            "improved": {"deepseek": True, "kimi": job == 1},
        }

    monkeypatch.setattr(trial, "evaluate", fixture)
    assert trial.summarize([("a", 1), ("b", 1)])["qualified"]
    assert not trial.summarize([("a", 1), ("b", 0)])["qualified"]
    with pytest.raises(ValueError):
        trial.summarize([("a", 1), ("a", 1)])
    with pytest.raises(ValueError):
        trial.summarize([("a", 1)])
    for key, value in [("code", "new"), ("representation", "residual"), ("purpose", "development")]:
        old = fixture("a", 1)
        changed = {**fixture("b", 1), key: value}
        monkeypatch.setattr(
            trial,
            "evaluate",
            lambda case, _, old=old, changed=changed, **kw: old if case == "a" else changed,
        )
        with pytest.raises(ValueError):
            trial.summarize([("a", 1), ("b", 1)])


def test_sanitized_environment(monkeypatch, tmp_path):
    invoked = []

    def complete(argv, **kwargs):
        assert "--offline" in argv and "--no-conversation" in argv
        assert "TEST_DUMMY_TOKEN" not in kwargs["env"]
        assert "Camera" in Path(kwargs["cwd"], "input.txt").read_text()
        invoked.append(1)
        return type("Result", (), {"returncode": 0, "stdout": "34 [end of text]\n", "stderr": ""})

    monkeypatch.setenv("TEST_DUMMY_TOKEN", "no")
    monkeypatch.setattr(deep.subprocess, "run", complete)
    assert deep.complete(tmp_path, "Camera", list(policy.LABELS))["response"] == "34"
    with pytest.raises(ValueError):
        deep.complete(tmp_path, "<bad input>", list(policy.LABELS))
    assert len(invoked) == 1


def test_no_credit_for_already_suspected():
    scores = {
        "baseline": metric(),
        "deepseek": metric(5, 5),
        "suspected": metric(4, 6),
        "kimi": metric(4, 6),
        "both": metric(8, 8),
    }
    assert trial.judge(scores) == {"deepseek": True, "kimi": False}


def test_campaign_tampering(tmp_path):
    d = tmp_path / "A"
    d.mkdir()
    job = {"fingerprint": {}, "representation": "raw"}
    spec = {
        "panels": [{"job_sha256": trial.digest(job)}, {}],
        "representation": "raw",
        "policy": {},
        "version": trial.VERSION,
        "device": {"deepseek": "CPU", "kimi": "Metal"},
        "limit": trial.TIME_LIMIT,
    }
    trial.write(tmp_path / "seal.json", spec)
    seal = trial.digest(spec)
    trial.check_seal(d, job, "deepseek", "CPU", seal)
    for args in ((job, "Metal", seal), (job, "CPU", "bad"), ({**job, "tag": "other"}, "CPU", seal)):
        data, device, fingerprint = args
        with pytest.raises(ValueError):
            trial.check_seal(d, data, "deepseek", device, fingerprint)


def test_duplicate_images_with_renamed_case(monkeypatch):
    def fake(folder):
        return {folder.parent.name: {"frame_0001.png": "same", "track.json": folder.parent.name}}

    monkeypatch.setattr(trial, "inputs", fake)
    with pytest.raises(ValueError, match="Repeated"):
        trial.check_unique(trial.campaign_paths(Path("trial")))


def test_expired_deadline():
    with pytest.raises(TimeoutError):
        trial.remaining(0)


def test_start_marker_prevents_retry(monkeypatch, tmp_path):
    monkeypatch.setattr(
        trial, "check_job", lambda dest: {"purpose": "development", "observations": {}}
    )

    def invalid(root):
        raise ValueError("bad weights")

    monkeypatch.setattr(deep, "verify", invalid)
    with pytest.raises(ValueError, match="bad weights"):
        trial.predict(tmp_path, "deepseek", tmp_path, False)
    with pytest.raises(FileExistsError):
        trial.predict(tmp_path, "deepseek", tmp_path, False)


@pytest.mark.parametrize("role", ["deepseek", "kimi"])
@pytest.mark.parametrize("mode", ["keys", "pairs", "examples"])
def test_independent_key_decisions(tmp_path, role, mode):
    job = {"observations": {"a_b": example()}, "representation": mode}
    (tmp_path / "sheets").mkdir()
    (tmp_path / "sheets/a_b.png").write_bytes(b"test")
    requests = trial.make_requests(tmp_path, job, role)
    assert [req["id"] for req in requests] == ["a_b_" + str(i) for i in range(2, 7)]
    positive, negative = (
        ("Replace", "Keep") if role == "deepseek" and mode == "keys" else ("Yes", "No")
    )
    if mode == "examples" and role == "deepseek":
        positive, negative = "1", "0"
    rows = [
        {"id": req["id"], "response": positive if i in (3, 4) else negative}
        for i, req in enumerate(requests, 2)
    ]
    assert trial.validate_responses(requests, rows)["a_b"]["label"] == "34"
    with pytest.raises(ValueError):
        trial.validate_responses(requests[:-1], rows[:-1])
    rows[-1]["response"] = positive
    with pytest.raises(ValueError):
        trial.validate_responses(requests, rows)
    rows[-1]["response"] = "bad"
    with pytest.raises(ValueError):
        trial.validate_responses(requests, rows)


def test_geometric_controls_are_independent():
    x = example()
    x["aligned"] = [[0, 0]] * 7
    results = policy.arms(x, "0", "0")
    assert results["geometric"] == x["baseline"]
    assert results["camera_geometric"]["frames"] == [3, 4]
