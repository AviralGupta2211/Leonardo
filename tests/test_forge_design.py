"""Exercise the Forge CLI with public plans and simulated Blender subprocesses."""

import json
from itertools import count

import pytest

from experiments import forge_design as forge
from experiments.gear_trial import REQUESTS
from leonardo.transmission import design


def blender(cmd, *, check, **kwargs):
    assert check and cmd[:4] == ["fake", "-b", "--factory-startup", "--disable-autoexec"]
    split = cmd.index("--")
    assert cmd[split - 4 : split - 1] == ["--python-exit-code", "1", "-P"]
    script, args = cmd[split - 1], cmd[split + 1 :]
    if script == forge.HERE / "forge_stage.py":
        source, blend, preset = args
        assert split == 8 and source == blend.with_suffix(".json")
        blend.write_text(preset)
        return

    blend = cmd[4]
    plan = json.loads(blend.with_suffix(".json").read_bytes())
    if script == forge.HERE / "forge_audit.py":
        source, report = args
        assert source == blend.with_suffix(".json")
        measured = report.with_suffix(".measured.json")
        plan["wheels"][0]["phase"] = 1e-8
        forge.write(measured, plan)
        forge.write(
            report,
            {
                "blender": [4, 5, 18],
                "passed": True,
                "failures": [],
                "frames_checked": 96,
                "plan_sha256": forge.digest(source),
                "blend_sha256": forge.digest(blend),
                "measured_sha256": forge.digest(measured),
            },
        )
        return

    assert script == forge.HERE / "alloy_extract.py"
    (export,) = args
    assert export.is_absolute() and export.name == "export" + blend.stem
    export.mkdir()
    triangles = export / "tri.bin"
    triangles.write_bytes(bytes(128))
    width = {"original": 3.76, "edit": 2.72}[blend.stem]
    preset = blend.read_text()
    frames = [
        {
            "frame": i + 1,
            "camera": forge.motion(i / 95, width, preset)[0],
            "transforms": [[]],
            "lights": [None] * 4,
        }
        for i in range(96)
    ]
    forge.write(
        export / "scene.json",
        {
            "project": forge.digest(blend),
            "triangles": forge.digest(triangles),
            "sky": forge.light_balance(preset)[0],
            "frames": frames,
            "objects": [{"offset": 0, "count": 1}],
        },
    )


@pytest.fixture
def pair(tmp_path, monkeypatch):
    plans = tmp_path / "plans"
    plans.mkdir()
    requests = json.loads(REQUESTS.read_bytes())
    for name in forge.SHOTS:
        forge.write(plans / f"{name}.json", design(requests[name]))

    def check(observed):
        assert observed["wheels"][0]["phase"] == 1e-8
        return {"passed": True}

    monkeypatch.setattr(forge.subprocess, "run", blender)
    monkeypatch.setattr(forge, "inspect", check)
    monkeypatch.setattr(forge, "certify", check)
    monkeypatch.setattr(forge, "perf_counter", count().__next__)
    return plans, tmp_path / "root"


def test_timed_build_and_read_only_verification(pair, monkeypatch, capsys):
    plans, root = pair
    args = [str(plans), str(root), "--preset", "detail"]
    forge.main([*args, "--blender", "fake"])
    rows = json.loads(capsys.readouterr().out)
    for name in ("original", "edit"):
        saved = json.loads((root / "design" / f"{name}-receipt.json").read_bytes())
        assert saved == rows[name]
        assert saved["preset"] == "detail"
        assert len(saved["sha256"]) == 6
        assert rows[name].pop("timing") == dict.fromkeys(forge.STEPS, 1) | {"wall_s": 11}
    with pytest.raises(ValueError, match="fresh"):
        forge.run(plans, root, blender="fake")
    monkeypatch.setattr(forge, "perf_counter", lambda: pytest.fail("unexpected timer"))
    monkeypatch.setattr(forge.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected job"))
    forge.main([*args, "--verify-existing"])
    assert json.loads(capsys.readouterr().out) == rows
    with pytest.raises(ValueError, match="preset"):
        forge.run(plans, root, "hero")


def test_wrong_plan_rejected_before_build(pair):
    plans, root = pair
    (plans / "edit.json").write_bytes((plans / "original.json").read_bytes())
    with pytest.raises(ValueError, match="Wrong edit plan"):
        forge.run(plans, root, blender="fake")
    assert not root.exists()


def test_legacy_pair_and_stale_measurement(pair):
    plans, root = pair
    forge.run(plans, root, blender="fake")
    for name in forge.SHOTS:
        (root / "design" / f"{name}-receipt.json").unlink()
    assert all("timing" not in row for row in forge.run(plans, root).values())
    assert not list((root / "design").glob("*-receipt.json"))
    (root / "design" / "original-report.measured.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="audit"):
        forge.run(plans, root)


@pytest.mark.parametrize("check", ["inspect", "certify"])
def test_failed_measured_check_stops_before_extraction(pair, monkeypatch, check):
    plans, root = pair
    monkeypatch.setattr(forge, check, lambda observed: {"passed": False})
    with pytest.raises(ValueError, match="failed"):
        forge.run(plans, root, blender="fake")
    assert not (root / "exportoriginal").exists()
    assert not (root / "design" / "original-receipt.json").exists()


@pytest.mark.parametrize("damage", ["receipt", "timing", "triangles", "scene"])
def test_fresh_readback_after_edit(pair, monkeypatch, damage):
    plans, root = pair
    write = forge.write

    def corrupt(path, data):
        write(path, data)
        if path.name != "edit-receipt.json":
            return
        if damage == "triangles":
            (root / "exportoriginal" / "tri.bin").write_bytes(b"x" * 128)
        elif damage == "scene":
            with (root / "exportoriginal" / "scene.json").open("a") as f:
                f.write(" ")
        else:
            receipt = root / "design" / "original-receipt.json"
            saved = json.loads(receipt.read_bytes())
            if damage == "timing":
                saved["timing"]["stage_s"] = -1
            else:
                saved["geometry"]["passed"] = False
            receipt.write_text(json.dumps(saved))

    monkeypatch.setattr(forge, "write", corrupt)
    with pytest.raises(ValueError, match="Changed|Receipt mismatch|Invalid timing"):
        forge.run(plans, root, blender="fake")
