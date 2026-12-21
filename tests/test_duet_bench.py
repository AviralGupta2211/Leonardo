"""Synthetic clocks and receipts only. Never invoke the benchmark CLI or spawn workers."""

import hashlib
import json
import signal
import subprocess
from unittest.mock import Mock

import pytest

from experiments import duet
from experiments import duet_bench as bench


@pytest.fixture
def control(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "_swap", lambda: None)
    movie = tmp_path / "movie.mp4"
    result = tmp_path / "result.json"
    movie.write_bytes(b"control")
    hashes = [hashlib.sha256(bytes([i])).hexdigest() for i in range(96)]
    verified = {
        "probe": {"width": 1920, "height": 1080, "pts": list(range(96))},
        "movie_sha256": hashlib.sha256(b"control").hexdigest(),
        "movie_bytes": 7,
        "decoded_rgb_sha256": hashes,
    }
    result.write_text(json.dumps({"sink": {**verified, "rgb_sha256": hashes}}))
    return movie, result, verified


@pytest.mark.parametrize("reverse", [False, True])
def test_counterbalanced_pairs_and_all_samples(control, monkeypatch, reverse):
    movie, result, verified = control
    tuning = duet.Threads(3, 6, 2, 1)
    requests = []

    def worker(request):
        requests.append(request["arm"])
        assert request["hashes"] == verified["decoded_rgb_sha256"]
        assert request["size"] == [1920, 1080]
        baseline = request["arm"] == "baseline"
        assert request["tuning"] == ({} if baseline else vars(tuning))
        return {"verified": verified, "verify_s": 2 if baseline else 1, "worker_wall_s": 3}

    monkeypatch.setattr(bench, "_isolated", worker)
    report = bench.benchmark(movie, result, repeats=3, reverse=reverse, tuning=tuning)
    first = ["duet", "baseline"] if reverse else ["baseline", "duet"]
    assert requests == first + first[::-1] + first
    assert [s["arm"] for s in report["samples"]] == requests
    assert report["paired_baseline_over_duet"] == [2, 2, 2]
    assert report["result_sha256"] == hashlib.sha256(result.read_bytes()).hexdigest()
    assert report["matched"] == verified
    saved = tuning.raw
    report["duet_threads"]["raw"] = -1
    assert tuning.raw == saved


@pytest.mark.parametrize("problem", ["source", "sha", "symlink", "duplicate", "size", "timeline"])
def test_invalid_control_prevents_any_run(control, monkeypatch, problem):
    movie, result, _ = control
    monkeypatch.setattr(bench, "_isolated", lambda request: pytest.fail("launched"))
    record = json.loads(result.read_bytes())
    if problem == "source":
        record["sink"]["rgb_sha256"].reverse()
    if problem == "sha":
        movie.write_bytes(b"changed")
    if problem == "size":
        record["size"] = [1920.0, 1080]
    if problem == "timeline":
        record["frames"] = list(range(96))
    result.write_text(json.dumps(record))
    if problem == "duplicate":
        result.write_text('{"sink": null, ' + json.dumps(record)[1:])
    if problem == "symlink":
        link = result.with_suffix(".link")
        link.symlink_to(result)
        result = link
    with pytest.raises(ValueError):
        bench.benchmark(movie, result)


@pytest.mark.parametrize("problem", ["baseline", "duet", "movie", "receipt", "timeout"])
def test_bad_sample_aborts(control, monkeypatch, problem):
    movie, result, verified = control

    def worker(request):
        if problem == "movie":
            movie.write_bytes(b"changed")
        elif problem == "receipt":
            result.write_bytes(result.read_bytes() + b" ")
        elif problem == "timeout":
            raise subprocess.TimeoutExpired("worker", 75)
        elif request["arm"] == problem:
            verified["probe"]["pts"][1] = True
        return {"verified": verified, "verify_s": 1, "worker_wall_s": 2}

    monkeypatch.setattr(bench, "_isolated", worker)
    with pytest.raises(subprocess.TimeoutExpired if problem == "timeout" else ValueError):
        bench.benchmark(movie, result)


def test_baseline_watchdog_kills_group_and_reaps(monkeypatch):
    child = Mock(pid=123)
    child.wait.side_effect = [subprocess.TimeoutExpired("worker", 75), -9]
    spawn = Mock(return_value=child)
    kill = Mock()
    monkeypatch.setattr(bench.subprocess, "Popen", spawn)
    monkeypatch.setattr(bench.os, "killpg", kill)
    with pytest.raises(subprocess.TimeoutExpired):
        bench._isolated({"arm": "baseline"})
    assert spawn.call_args.kwargs["start_new_session"]
    kill.assert_called_once_with(child.pid, signal.SIGKILL)
    child.wait.assert_called_with(timeout=5)


def test_worker_selects_original_control_and_candidate(control, monkeypatch):
    movie, _, verified = control
    baseline, candidate = Mock(return_value=verified), Mock(return_value=verified)
    monkeypatch.setattr(bench.stream_sink, "_verify", baseline)
    monkeypatch.setattr(duet, "verify", candidate)
    hashes = verified["decoded_rgb_sha256"]
    for arm in ("baseline", "duet"):
        row = bench._worker(
            {
                "arm": arm,
                "sources": bench._sources(),
                "movie": str(movie),
                "size": [1920, 1080],
                "hashes": hashes,
                "tuning": {"filters": 2},
            }
        )
        assert row["verified"] == verified
    baseline.assert_called_once_with(movie, (1920, 1080), hashes)
    candidate.assert_called_once_with(movie, (1920, 1080), hashes, tuning=duet.Threads(filters=2))


def test_worker_rejects_different_sources():
    with pytest.raises(ValueError, match="sources changed"):
        bench._worker({"sources": {}})


def test_report_publish_never_clobbers(tmp_path):
    output = tmp_path / "fresh.json"
    bench._publish(output, "first")
    with pytest.raises(FileExistsError):
        bench._publish(output, "second")
    assert output.read_text() == "first"
    assert list(tmp_path.iterdir()) == [output]
