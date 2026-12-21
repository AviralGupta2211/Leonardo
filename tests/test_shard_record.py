"""Synthetic receipts for the parallel archive experiment."""

from itertools import permutations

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
