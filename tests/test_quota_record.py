from pathlib import Path

import pytest

from experiments import quota_record as study


def test_balanced_orders_and_equal_path_counts():
    rows = list(study.cases())
    assert len(set(rows)) == len(rows) == 24
    for budget in study.BUDGETS:
        first, second = (
            [variant for b, n, variant in rows if b == budget and n == name]
            for name in ("original", "edit")
        )
        assert first == second[::-1]
        assert set(first) == {"identity", "uniform", "selective", "strong"}
        settings = set()
        for variant in first:
            opts = study.arguments(Path("scene"), Path("lut"), Path("out"), budget, "edit", variant)
            settings.add((opts.samples, opts.mode, opts.iterations, opts.seed, opts.frames))
        assert len(settings) == 1


def test_reject_unexpected_kernel_before_render(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "build", lambda _: b"table")
    monkeypatch.setattr(study.relay_shader, "source", lambda *_: b"source")
    monkeypatch.setattr(study.quota_shader, "source", lambda *_: b"variant")
    (tmp_path / "joint-identity.metal").write_bytes(b"different")
    with pytest.raises(ValueError, match="shader"):
        study.execute(None, None, None, tmp_path, False)
