"""Synthetic receipts for the parallel archive experiment."""

import os
import select
import sys
from itertools import permutations
from pathlib import Path

import pytest

from experiments import shard_record as bench


def test_counterbalanced_schedule():
    rows = list(bench.schedule())
    assert len({label for label, _ in rows}) == len(rows) == 18
    counts = [n for _, n in rows]
    assert {tuple(counts[i : i + 3]) for i in range(0, 18, 3)} == set(permutations((1, 2, 4)))


def test_fixture_replay(tmp_path, monkeypatch):
    folder = tmp_path / "1-1-1"
    folder.mkdir()
    rgb = [str(i) for i in range(96)]
    binding = {"versions": {}, "rgb": rgb, "probe": {}}
    verified = {"decoded_rgb_sha256": rgb, "movie_bytes": 3, "movie_sha256": "abc", "probe": {}}
    sink = {**verified, "encode_s": 1, "verify_s": 0.5, "wall_s": 1.75, "rgb_sha256": rgb}
    record = {"parts": 1, "arm": "1-1-1", "versions": {}, "sink": sink}
    clock = {"receipt": "sha", "wall_s": 2, "peak_rss_bytes": 1, "cpu_s": 1}
    monkeypatch.setattr(bench, "read", lambda p: clock if p.name == "clock.json" else record)
    monkeypatch.setattr(bench, "digest", lambda p: "sha")
    monkeypatch.setattr(bench.stream_sink, "_verify", lambda *_: verified)

    def replay():
        return bench.audit(tmp_path, "1-1-1", 1, binding)

    assert replay()["clock"] == clock
    with pytest.raises(ValueError):
        bench.audit(tmp_path, "1-1-1", 2, binding)
    sink["verify_s"] = 1
    with pytest.raises(ValueError):
        replay()
    sink["verify_s"] = 0.5
    verified["decoded_rgb_sha256"] = rgb[::-1]
    with pytest.raises(ValueError):
        replay()


def test_bad_source_rejected(tmp_path):
    (tmp_path / "movie.mp4").write_bytes(b"archive")
    rgb = ["same"] * 96
    bench.write(
        tmp_path / "result.json",
        {
            "sink": {
                "movie_sha256": bench.digest(tmp_path / "movie.mp4"),
                "rgb_sha256": rgb,
                "decoded_rgb_sha256": rgb,
            }
        },
    )
    with pytest.raises(ValueError, match="Changed source"):
        bench.sources(tmp_path)


@pytest.mark.parametrize("run", [True, False])
def test_guard_covers_study_and_replay(tmp_path, monkeypatch, run):
    folder, root = tmp_path / "source", tmp_path / "work"
    report = {"cases": [{"clock": {"wall_s": 1}}]}
    command_seen = []

    def guard(command, timeout):
        assert 0 < timeout < float("inf")
        assert ("--run" in command) == run
        assert command[3:5] == [str(folder), str(root)]
        command_seen.append(command)
        bench.write(Path(command[5]), report)

    monkeypatch.setattr(bench, "_guard", guard)
    assert bench.study(folder, root, run) == report
    assert not Path(command_seen[0][5]).exists()


def test_guard_kills_stalled_descendant(tmp_path, monkeypatch):
    # The grandchild holds the FIFO open. EOF proves it was stopped too.
    fifo = tmp_path / "live"
    os.mkfifo(fifo)
    descendant = """
import os, sys, time
with open(sys.argv[1], "w") as pipe:
    print(os.getpgrp(), file=pipe, flush=True)
    time.sleep(8)
"""
    leader = """
import subprocess, sys
subprocess.run([sys.executable, "-c", sys.argv[1], sys.argv[2]], check=True)
"""
    killed = []
    killpg = os.killpg

    def kill(group, sig):
        assert group > 1 and group != os.getpgrp()
        killed.append(group)
        killpg(group, sig)

    monkeypatch.setattr(os, "killpg", kill)
    with os.fdopen(os.open(fifo, os.O_RDONLY | os.O_NONBLOCK), "rb", buffering=0) as pipe:
        with pytest.raises(TimeoutError, match="study"):
            bench._guard([sys.executable, "-c", leader, descendant, str(fifo)], 1)
        assert killed == [int(pipe.read(64))]
        assert select.select([pipe], [], [], 2)[0] and pipe.read(1) == b""


def test_guard_success_never_signals(monkeypatch):
    monkeypatch.setattr(os, "killpg", lambda *_: pytest.fail("unexpected group signal"))
    bench._guard([sys.executable, "-c", "pass"], 3)


def test_failed_leader_is_reserved_until_cleanup(monkeypatch):
    groups = []

    def check_group(pid, sig):
        assert pid > 1 and pid != os.getpgrp()
        assert os.getpgid(pid) == pid
        groups.append(pid)

    monkeypatch.setattr(os, "killpg", check_group)
    with pytest.raises(ValueError, match="status 7"):
        bench._guard([sys.executable, "-c", "raise SystemExit(7)"], 3)
    assert len(groups) == 1
    with pytest.raises(ChildProcessError):
        os.waitpid(groups[0], os.WNOHANG)
