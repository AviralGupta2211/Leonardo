"""Synthetic Studio outputs and a real CLI rejection before renderer discovery."""

import json
import sys
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from experiments import measure_take as mt
from leonardo.studio.language import interpret
from leonardo.studio.runtime import Settings

OPTIONS = {"assets": "hybrid", "device": "CPU", "frames": 6, "width": 320, "samples": 2}


def attempt(index, seconds, defects, ev=0):
    return {
        "take": f"take-{index:02}",
        "settings": asdict(Settings(**OPTIONS, ev=ev)),
        "render": {"render_s": seconds, "device": "private-host"},
        "technical_pass": not defects,
        "defects": defects,
    }


def test_process_boundary_and_selected_repair(tmp_path, monkeypatch):
    out = tmp_path / "parent" / "run"
    brief = "A bouncing ball"
    plan = interpret(brief)
    report = {
        "status": "technical_pass",
        "plan": plan,
        "selected": "take-01",
        "takes": [attempt(0, 2, ["dark"]), attempt(1, 3, [], 1)],
        "elapsed_s": 777,
        "cpu_s": 888,
        "output": str(out),
    }
    geometry = {"frames": [], "fps": 24}

    def run(argv):
        assert argv[:2] == [sys.executable, "-c"]
        assert "leonardo.cli" in argv[2] and argv[3] == "studio"
        assert argv[-1] == brief
        for key, value in dict(OPTIONS, repairs=1, seed=41, out=out).items():
            assert argv[argv.index("--" + key) + 1] == str(value)
        assert out.parent.is_dir() and not out.exists()
        out.mkdir()
        (out / "report.json").write_text(json.dumps(report))
        folder = out / "take-01"
        folder.mkdir()
        (folder / "geometry.json").write_text(json.dumps(geometry))
        return 0, 4096

    ticks = iter([10, 21, 22, 24])
    cpu = iter([(1, 2, 3, 4, 100), (2, 4, 7, 12, 200)])
    monkeypatch.setattr(mt, "_run", run)
    monkeypatch.setattr(mt, "time", SimpleNamespace(perf_counter=lambda: next(ticks)))
    monkeypatch.setattr(mt, "os", SimpleNamespace(times=lambda: next(cpu)))
    record = mt.measure(out, brief, **OPTIONS, repairs=1, extra=("--seed", "41"))
    assert record["wall_s"] == 11 and record["cpu_s"] == 15
    assert record["peak_rss_bytes"] == 4096 and record["peak_rss_scope"]
    assert record["human_intervention_s"] == record["human_edits_inside_loop"] == 0
    assert record["render_s"] == 5 and record["take_count"] == 2
    assert record["selected"] == "take-01" and record["settings"]["ev"] == 1
    assert record["status"] == "technical_pass" and record["defects"] == []
    assert record["audit_s"] == 2 and record["physics"]["status"] == "inconclusive"
    assert record["plan"]["family"] == "kinetic"
    assert json.loads((out / "report.json").read_text()) == report
    payload = json.dumps(record, allow_nan=False)
    assert str(tmp_path) not in payload and "private-host" not in payload and brief not in payload


def test_unresolved_keeps_incumbent_and_counts_rejected_cost(tmp_path, monkeypatch):
    out = tmp_path / "take"
    report = {
        "status": "unresolved",
        "plan": interpret("A mug"),
        "selected": "take-00",
        "takes": [attempt(0, 2, ["dark"]), attempt(1, 4, ["bright"], 1)],
    }

    def run(argv):
        out.mkdir()
        (out / "report.json").write_text(json.dumps(report))
        return 3, None

    monkeypatch.setattr(mt, "_run", run)
    record = mt.measure(out, "A mug", repairs=1, **OPTIONS)
    assert record["status"] == "unresolved" and record["selected"] == "take-00"
    assert record["render_s"] == 6 and record["defects"] == ["dark"]
    assert record["physics"] is None and record["settings"]["ev"] == 0
    stale = mt.measure(out, "A mug", **OPTIONS)
    assert stale["status"] == "error" and stale["selected"] is None


@pytest.mark.parametrize("failure", ["spawn", "setup", "missing", "malformed", "partial"])
def test_errors_keep_measurements(tmp_path, monkeypatch, failure):
    out = tmp_path / "run"

    def run(argv):
        if failure == "spawn":
            raise OSError(str(tmp_path))
        if failure == "setup":
            return 2, None
        if failure in ("malformed", "partial"):
            out.mkdir()
            data = "{" if failure == "malformed" else json.dumps({"status": "error"})
            (out / "report.json").write_text(data)
        return 0, None

    monkeypatch.setattr(mt, "_run", run)
    record = mt.measure(out, "A mug", **OPTIONS)
    assert record["status"] == "error" and record["selected"] is None
    assert record["wall_s"] >= 0 and record["cpu_s"] >= 0
    assert str(tmp_path) not in json.dumps(record, allow_nan=False)


def test_unsupported_cli_without_renderer(tmp_path):
    out = tmp_path / "trial"
    record = mt.measure(
        out, "A spaceship", **OPTIONS, extra=("--blender", str(tmp_path / "nonexistent"))
    )
    assert record["returncode"] == 2 and record["status"] == "unsupported"
    assert record["selected"] is None and not out.exists()
    assert record["wall_s"] > 0 and record["cpu_s"] >= 0
    if sys.platform in ("darwin", "linux"):
        assert record["peak_rss_bytes"] > 0
    assert str(tmp_path) not in json.dumps(record, allow_nan=False)


@pytest.mark.parametrize("seconds", [None, 4.5])
def test_late_error_preserves_partial_measurements(tmp_path, monkeypatch, seconds):
    out = tmp_path / "run"

    def run(argv):
        folder = out / "take-00"
        folder.mkdir(parents=True)
        if seconds:
            (folder / "render.json").write_text(json.dumps({"render_s": seconds}))
        (out / "report.json").write_text(
            json.dumps({"plan": interpret("A mug"), "status": "error", "takes": []})
        )
        return 1, 123

    monkeypatch.setattr(mt, "_run", run)
    record = mt.measure(out, "A mug", **OPTIONS)
    assert record["take_count"] == 1 and record["render_s"] == seconds
    assert record["status"] == "error" and record["known_render_s"] == (seconds or 0)


def test_directed_input_not_blamed_for_setup_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(mt, "_run", lambda _: (2, None))
    cfg = {**OPTIONS, "width": 257, "extra": ("--directed",)}
    result = mt.measure(tmp_path / "run", "A mug for 4 seconds", **cfg)
    assert result["status"] == "error"


def test_draft_exit_four_is_not_a_creative_acceptance(tmp_path, monkeypatch):
    from leonardo.studio.draft import compile_brief

    out = tmp_path / "example"
    brief = "Blue mug with steam"
    draft = compile_brief(brief)
    report = {
        "draft": draft,
        "creative_acceptance": "incomplete",
        "plan": draft["plan"],
        "status": "technical_pass",
        "selected": "take-00",
        "takes": [attempt(0, 1.1, [])],
    }

    def launch(argv):
        out.mkdir()
        (out / "report.json").write_text(json.dumps(report))
        return 4, 4096

    monkeypatch.setattr(mt, "_run", launch)
    result = mt.measure(out, brief, **OPTIONS, extra=("--draft",))
    assert result["status"] == "technical_pass" and result["creative_acceptance"] == "incomplete"
