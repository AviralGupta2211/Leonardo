import subprocess
import sys

import pytest

from experiments import block_audit, scan_study
from leonardo.studio.runtime import read
from tests.test_studio_evidence import PASS, run, save, seal


def test_missing_manifest_does_not_discard_other_arm(tmp_path, monkeypatch):
    def fake(folder, *args, **kwargs):
        run(folder, PASS)
        if folder.name == "reuse":
            (folder / "take-00/checksums.json").unlink()
        return {"selected": "take-00", "status": "technical_pass", "wall_s": 3.0}

    monkeypatch.setattr(scan_study, "measure", fake)
    monkeypatch.setattr("experiments.studio_evidence.verify_movie", lambda *args: {})

    # Add the separate extraction time to the report for both synthetic takes.
    def measured(folder, *args, **kwargs):
        record = fake(folder, *args, **kwargs)
        path = folder / "report.json"
        report = read(path)
        report["takes"][0]["expansion_s"] = 0.0
        save(path, report)
        return record

    monkeypatch.setattr(scan_study, "measure", measured)
    pair = scan_study.pair(tmp_path / "out", reverse=True)
    assert pair["order"] == ["reuse", "full"]
    assert pair["runs"]["reuse"]["status"] == "error"
    assert pair["runs"]["full"]["status"] == "technical_pass"
    assert pair["comparison"] is None
    assert pair == read(tmp_path / "out/pair.json")


@pytest.mark.parametrize(
    "comparison,code", [(None, 2), ({"passed": True, "protocol_passed": False}, 3)]
)
def test_incomplete_or_failed_comparison_exit(monkeypatch, comparison, code):
    monkeypatch.setattr(sys, "argv", ["scan", "out"])
    monkeypatch.setattr(scan_study, "pair", lambda **kwargs: {"runs": {}, "comparison": comparison})
    with pytest.raises(SystemExit) as error:
        scan_study.main()
    assert error.value.code == code


def test_replay_seals_and_rejects_tampering(tmp_path, monkeypatch):
    monkeypatch.setattr("experiments.studio_evidence.verify_movie", lambda *args: {})
    a, b = tmp_path / "a", tmp_path / "b"
    run(a, PASS)
    report = run(b, PASS)
    folder = b / "take-00"
    path = folder / "settings.json"
    save(path, {**read(path), "samples": 8})
    item = report["takes"][0]
    item["settings"]["samples"] = 8
    seal(folder, item)
    save(b / "report.json", report)
    with pytest.raises(ValueError):
        block_audit.replay(a, b, tmp_path / "false.json")
    path = folder / "render.json"
    save(path, {**read(path), "samples": 8})
    item["render"]["samples"] = 8
    seal(folder, item)
    save(b / "report.json", report)
    with pytest.raises(ValueError):
        block_audit.replay(a, b, tmp_path / "false2.json")
    path = folder / "geometry.json"
    save(path, {**read(path), "render_samples": 8})
    seal(folder, report["takes"][0])
    save(b / "report.json", report)
    assert block_audit.replay(a, b, tmp_path / "ok.json")["metrics"]["protocol_passed"]
    (folder / "frames/frame_0001.png").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Changed take"):
        block_audit.replay(a, b, tmp_path / "no.json")


def test_ffprobe_failure_does_not_abort_pair(tmp_path, monkeypatch):
    def arm(folder, *args, **kwargs):
        run(folder, PASS)
        return {"status": "technical_pass", "wall_s": 5.2, "selected": "take-00"}

    def fail(*args):
        raise subprocess.CalledProcessError(1, "ffprobe")

    monkeypatch.setattr(scan_study, "measure", arm)
    monkeypatch.setattr("experiments.studio_evidence.verify_movie", fail)
    result = scan_study.pair(tmp_path / "pair")
    assert len(result["runs"]) == 2
    for row in result["runs"].values():
        assert (
            row["wall_s"] == 5.2
            and row["status"] == "error"
            and row["evidence_error"] == "CalledProcessError"
        )
