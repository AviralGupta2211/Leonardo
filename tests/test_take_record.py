"""Keep physical and logical results distinct and fail closed on invalid records."""

import json

import pytest

from experiments.take_record import collect, record, sha, verify_evidence, write


def test_keeps_timed_out_jobs_and_explicit_aliases(tmp_path):
    panel = tmp_path / "prompts.json"
    write(panel, [{"id": "a", "brief": "A sample."}])
    write(
        tmp_path / "timing.json",
        {"wall_s": 905, "attempts": {"a-off": {"exit": -9, "wall_s": 901}}},
    )
    write(
        tmp_path / "schedule.json",
        {"panel": sha(panel), "jobs": [["a-off", None], ["a-on", "a-off"]]},
    )
    run = collect(tmp_path, panel)
    assert run["policy_runs"] == 2 and run["physical_runs"] == 1
    assert run["results"]["a-on"] == {"same_as": "a-off"}
    assert run["results"]["a-off"]["status"] == "controller error"
    panel.write_text("[]")
    with pytest.raises(ValueError):
        collect(tmp_path, panel)


def test_only_release_fields(tmp_path):
    values = {
        "status": "unsupported",
        "brief": "not public",
        "stage": "plan",
        "seconds": {"plan": 1},
        "samples": 16,
        "human_edits": 0,
        "legacy": {"status": "unsupported", "reason": "local input"},
    }
    write(tmp_path / "result.json", values)
    row = record(tmp_path, {"exit": 0, "wall_s": 1})
    assert "not public" not in json.dumps(row)
    assert "local input" not in json.dumps(row)


def test_reject_two_matching_incomplete_lists(tmp_path):
    d = tmp_path / "scene"
    d.mkdir()
    project = d / "shot.blend"
    project.write_bytes(b"dummy")
    frames = []
    for n in range(1, 97):
        p = d / f"frame_{n:04d}.png"
        p.write_bytes(str(n).encode())
        frames.append({"frame": n, "sha256": sha(p)})
    receipt = {
        "mode": "direct",
        "project": sha(project),
        "pixels": {"frames": 96},
        "timeline": {"rows": frames[:-1]},
    }
    audit = {"passed": True, "frames": frames[:-1], "blend_sha256": sha(project)}
    output = tmp_path / "audit.json"
    write(output, audit)
    with pytest.raises(ValueError, match="Incomplete"):
        verify_evidence(tmp_path, receipt)
    receipt["timeline"]["rows"] = frames
    audit["frames"] = frames
    output.write_text(json.dumps(audit))
    assert verify_evidence(tmp_path, receipt)["checked"] == 96
    frames[0]["frame"] = 2
    with pytest.raises(ValueError, match="Incomplete"):
        verify_evidence(tmp_path, receipt)
    frames[0]["frame"] = 1
    (d / "frame_0096.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        verify_evidence(tmp_path, receipt)


def test_reject_unsuccessful_attempt_before_loading_any_pixels(tmp_path):
    from experiments.take_pair import verify

    write(tmp_path / "subject.json", {"exit": -9, "wall_s": 900})
    with pytest.raises(ValueError, match="Unsuccessful attempt"):
        verify(tmp_path / "subject", "direct")
