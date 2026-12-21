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


def test_reject_one_misaligned_pose(tmp_path):
    opts = study.arguments(tmp_path, tmp_path, tmp_path, "rapid", "original", "identity")
    frames = [{"frame": i, "camera": [0, 0, 0, 36 / 118]} for i in range(1, 97)]
    frames[27]["camera"][3] = 36 / 70
    with pytest.raises(ValueError, match="59 mm"):
        study.aligned(opts, {"frames": frames}, {})


def test_bind_to_exported_control(tmp_path, monkeypatch):
    opts = study.arguments(tmp_path, tmp_path, tmp_path, "rapid", "edit", "strong")
    frames = [{"frame": i, "camera": [0, 0, 0, 36 / 118]} for i in range(1, 97)]
    scene = {"frames": frames, "project": "project", "triangles": "geometry"}
    code = {"scene.json": "scene", "edit-report.json": "audit", "agx.png": "agx"}
    frozen = {
        "backend": "relay",
        "project": "project",
        "triangles": "geometry",
        "frames": list(range(1, 97)),
        "size": [1920, 1080],
        "samples": 2,
        "mode": 1,
        "seed": 37,
        "iterations": 4,
        "code": {**code, "relay": "relay", "joint.metal": "joint.metal"},
    }
    monkeypatch.setattr(study, "read", lambda path: frozen)
    monkeypatch.setattr(study, "digest", lambda path: path.name)
    study.aligned(opts, scene, code)
    for field in code:
        with pytest.raises(ValueError, match="Mismatched"):
            study.aligned(opts, scene, {**code, field: "other"})
