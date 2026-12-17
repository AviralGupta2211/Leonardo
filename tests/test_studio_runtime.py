import json
from dataclasses import replace

import pytest

from leonardo.studio import runtime as rt


@pytest.mark.parametrize(
    "fields",
    [
        {"width": 271},
        {"width": True},
        {"samples": 0},
        {"frames": 1},
        {"frames": 241},
        {"device": "x"},
        {"assets": "remote"},
        {"ev": float("nan")},
        {"framing": 0},
    ],
)
def test_invalid_setting(fields):
    with pytest.raises(ValueError):
        rt.Settings(**fields).check()


def test_only_an_explicit_exposure_or_crop_problem_has_a_repair():
    cfg = rt.Settings()
    assert rt.proposal(cfg, {"defects": ["frozen"]}) is None
    assert rt.proposal(cfg, {"defects": ["dark", "bright"]}) is None
    assert rt.proposal(cfg, {"defects": ["dark"], "p95": 0.1}) == replace(cfg, ev=2.0)
    assert rt.proposal(cfg, {"defects": ["framing"], "margin": -0.1}).framing > 1


@pytest.mark.parametrize(
    "second,status,selected",
    [
        ([], "technical_pass", "take-01"),
        (["bright"], "unresolved", "take-00"),
        (["frozen", "dark"], "unresolved", "take-00"),
    ],
)
def test_keep_verified_first_take(tmp_path, monkeypatch, second, status, selected):
    monkeypatch.setattr(rt, "locate_blender", lambda _: "blender")

    def fake_take(path, plan, cfg, exe):
        path.mkdir()
        rt.write(path / "plan.json", plan)
        rt.write(path / "checksums.json", {"plan.json": rt.sha(path / "plan.json")})
        defects = ["dark"] if cfg.ev == 0 else second
        return {
            "take": path.name,
            "technical_pass": not defects,
            "defects": defects,
            "p95": 0.2,
            "evidence": rt.sha(path / "checksums.json"),
        }

    monkeypatch.setattr(rt, "take", fake_take)
    root = tmp_path / "new"
    plan = rt.interpret("A ceramic mug in daylight")
    result = rt.run(plan, root, rt.Settings())
    assert result["status"] == status and result["selected"] == selected
    assert len(result["takes"]) == 2
    assert rt.read(root / "report.json") == result
    for item in result["takes"]:
        rt.preserve(root / item["take"], item)
    with pytest.raises(ValueError):
        rt.run(plan, root, rt.Settings())
    assert json.loads((root / "take-00/plan.json").read_text()) == plan
    (root / "take-00/plan.json").write_text("mutated")
    with pytest.raises(RuntimeError):
        rt.preserve(root / "take-00", result["takes"][0])


def test_cli_speed_override_preserves_input_plan(tmp_path, capsys):
    from leonardo.cli import parser

    plan = rt.interpret("A slow orbit around a teapot")
    path = tmp_path / "plan.json"
    rt.write(path, plan)
    args = parser().parse_args(["studio", "--plan", str(path), "--speed", "1.15", "--plan-only"])
    assert args.func(args) == 0
    assert json.loads(capsys.readouterr().out) == dict(plan, speed=1.15)
    assert rt.read(path) == plan
