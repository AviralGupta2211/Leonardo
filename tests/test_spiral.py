"""Host checks of measured lamp setting transfer and storage."""

from types import SimpleNamespace

import pytest

from experiments import spiral, strip_tune
from leonardo.studio.runtime import sha, write


@pytest.mark.parametrize(
    "changed", ["", "watts", "scope", "measured_assets", "source", "evidence", "operation"]
)
def test_transfer_requires_matching_records(tmp_path, monkeypatch, changed):
    repair = tmp_path / "repair"
    repair.mkdir()
    summary = {"status": "technical_pass"}
    write(repair / "summary.json", summary)
    original = "a" * 64
    digest = sha(repair / "summary.json")
    write(
        tmp_path / "tuning.json",
        {
            "original": original,
            "repair": digest,
            "status": "technical_pass",
            "selected": "repair",
            "proposed_watts": 0.0325,
        },
    )
    saved = {
        "source": original,
        "evidence": digest,
        "watts": 0.0325,
        "scope": "spiral",
        "operation": "set_strip_power",
        "measured_assets": "procedural",
    }
    if changed:
        saved[changed] = 0.125 if changed == "watts" else "other"
    write(tmp_path / "skill.json", saved)

    def verify(p):
        assert p == repair
        return summary, {"watts": 0.0325}, SimpleNamespace(assets="procedural"), {}, {}

    monkeypatch.setattr(strip_tune, "verify", verify)
    if changed:
        with pytest.raises(ValueError):
            spiral.retained_power(tmp_path)
    else:
        assert spiral.retained_power(tmp_path) == 0.0325


def test_rejects_basis_in_reference(tmp_path):
    row = {"render": {"basis": None}}
    spiral.validate_basis(tmp_path, False, row, {})
    (tmp_path / "basis").mkdir()
    with pytest.raises(ValueError, match="full render"):
        spiral.validate_basis(tmp_path, False, row, {})


def test_basis_must_have_seven_responses(tmp_path):
    write(tmp_path / "checksums.json", {})
    with pytest.raises(ValueError, match="Inconsistent"):
        spiral.validate_basis(tmp_path, True, {"render": {"basis": {}}}, {})


@pytest.mark.parametrize("watts", [0, -1, 4, float("nan"), float("inf")])
def test_power_range(tmp_path, watts):
    with pytest.raises(ValueError):
        spiral.run(tmp_path / "bad", spiral.Settings(), watts=watts)
    assert not (tmp_path / "bad").exists()


def test_standalone_missing_strip_fails_before_status(monkeypatch, tmp_path):
    folder = tmp_path / "run"

    def launch(cmd, log):
        if log.stem == "render":
            (folder / "shot.blend").write_bytes(b"fixture")
            write(folder / "render.json", {"basis": {"basis_count": 7}})
            (folder / "basis").mkdir()
            for i in range(6):
                (folder / f"basis/strip_{i:02}.exr").write_bytes(b"strip")
        else:
            write(folder / "check.json", {"status": "pass"})

    monkeypatch.setattr(spiral, "launch", launch)
    monkeypatch.setattr(spiral, "locate_blender", lambda _: "Blender")
    monkeypatch.setattr(spiral, "inspect_render", lambda *a, **kw: SimpleNamespace(passed=True))
    monkeypatch.setattr(spiral.images, "observe", lambda *a, **kw: {"passed": True, "defects": []})
    monkeypatch.setattr(spiral.glint, "inspect", lambda _: {"status": "pass"})
    monkeypatch.setattr(spiral, "movie", lambda _: None)
    monkeypatch.setattr(spiral, "verify_movie", lambda *a: {})
    with pytest.raises(ValueError, match="Inconsistent strip responses"):
        spiral.run(folder, spiral.Settings(), basis=True)
    failure = spiral.read(folder / "summary.json")
    assert failure["status"] == "error" and failure["failed_stage"] == "responses"
