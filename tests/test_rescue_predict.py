"""The selector must run with no labelled comparison frames on disk."""

import pytest
from PIL import Image

from experiments import rescue_predict as policy
from experiments import rescue_record
from experiments.halo_run import write
from experiments.rescue_metric import mask, scores
from experiments.take_metrics import _measure


def test_partial_block_agreement():
    a = Image.new("RGB", (33, 20), "white")
    b = a.copy()
    b.putpixel((32, 19), (0, 0, 0))
    row, _ = _measure(1, a, b, None)
    values = scores(a, b)
    assert len(values) == 6
    assert min(values) == values[-1] == row["min_block_ssim"]
    assert mask(a.size, [[32, 16, 33, 20]]) == [False] * 5 + [True]
    with pytest.raises(ValueError):
        mask(a.size, [[31, 16, 33, 20]])


def test_only_candidate_pixels(monkeypatch, tmp_path):
    folder = tmp_path / "movie"
    folder.mkdir()
    write(
        folder / "result.json",
        {
            "frames": list(range(1, 97)),
            "size": list(policy.SIZE),
            "writes": [{"frame": f} for f in range(1, 97)],
        },
    )
    model = tmp_path / "weights.json"
    write(model, {"frames": policy.TRAIN, "model": {}})
    seen = []

    def pixels(path, record, f):
        assert path == folder and f not in policy.TRAIN
        seen.append(f)
        return f

    def no_labels(*_):
        raise AssertionError("selection used a label")

    monkeypatch.setattr(policy, "scores", no_labels)
    monkeypatch.setattr(policy, "pixels", pixels)
    monkeypatch.setattr(policy, "features", lambda frame: frame)
    monkeypatch.setattr(policy, "predict", lambda model, x: [0.1] * 8160)
    monkeypatch.setattr(policy, "select", lambda _p, w, h, budget, count: [[0, 0, 32, 32]])
    result = policy.plan(folder, model, 1)
    assert (
        seen
        == [r["frame"] for r in result["rows"]]
        == [f for f in range(1, 97) if f not in policy.TRAIN]
    )
    assert set(policy.PROBES).issubset(seen)


def test_replay_rejects_modified_selection():
    data = {"wall_s": 0.2, "rows": [{"frame": 5, "rects": [[0, 0, 32, 32]], "seconds": 0.01}]}
    rescue_record.check(data, {**data, "wall_s": 0.3})
    with pytest.raises(ValueError):
        rescue_record.check(data, {**data, "rows": [{"frame": 5, "rects": []}]})
