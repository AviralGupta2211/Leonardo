import json

import pytest

from leonardo.studio import softshot
from leonardo.studio.runtime import Settings, read

BRIEF = "Drop a yellow rubber ball on blue fabric with light from the left."


def test_partial_direction_keeps_brief():
    d = softshot.compile_drop(BRIEF)
    assert d["brief"] == BRIEF and d["status"] == "partial"
    assert d["light_from"] == "left" and d["review"]


@pytest.mark.parametrize(
    "bad",
    [
        "",
        None,
        "ball on a rigid floor",
        "Orbit around a bouncing ball on cloth",
        "Two balls bounce on fabric",
    ],
)
def test_invalid_membrane_request(bad):
    with pytest.raises(ValueError):
        softshot.compile_drop(bad)


def test_existing_directory_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(softshot, "locate_blender", lambda _: "blender")
    marker = tmp_path / "report.json"
    marker.write_text("existing")
    with pytest.raises(FileExistsError):
        softshot.run(BRIEF, tmp_path, Settings())
    assert marker.read_text() == "existing"


def test_failure_preserves_timing(tmp_path, monkeypatch):
    monkeypatch.setattr(softshot, "locate_blender", lambda _: "blender")

    def fail():
        raise ValueError("intentional")

    monkeypatch.setattr(softshot, "solve", fail)
    with pytest.raises(ValueError, match="intentional"):
        softshot.run(BRIEF, tmp_path / "run", Settings())
    result = read(tmp_path / "run/report.json")
    assert result["status"] == "error" and result["total_s"] > 0


def test_fresh_take_never_overwrites_failed_take(tmp_path, monkeypatch):
    monkeypatch.setattr(softshot, "locate_blender", lambda _: "blender")
    monkeypatch.setattr(softshot, "solve", dict)

    def fake(path, plan, cfg, solution, exe):
        path.mkdir()
        (path / "evidence.json").write_text(json.dumps(plan))
        (path / "checksums.json").write_text(
            json.dumps({"evidence.json": softshot.sha(path / "evidence.json")})
        )
        return {
            "take": path.name,
            "p95": 0.1,
            "defects": ["dark"] if cfg.ev == 0 else [],
            "evidence": softshot.sha(path / "checksums.json"),
        }

    monkeypatch.setattr(softshot, "execute", fake)
    r = softshot.run(BRIEF, tmp_path / "run", Settings())
    assert r["selected"] == "take-01" and r["takes"][0]["defects"] == ["dark"]
    assert r["creative_acceptance"] == "incomplete"
