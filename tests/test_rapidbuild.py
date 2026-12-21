"""Exercise the single-shot host, readback and consumer contracts without Blender."""

import json
import subprocess
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments import alloy_control, rapidbuild, rapidbuild_reopen, relay_run
from experiments import forge_design as forge
from experiments.gear_trial import REQUESTS
from leonardo.transmission import design

BLENDER = Path("/fake/Blender")


def payload(name):
    return json.dumps(design(json.loads(REQUESTS.read_bytes())[name])).encode()


def simulated_export(dest, blend, plan, preset):
    dest.mkdir()
    triangles = dest / "tri.bin"
    triangles.write_bytes(bytes(forge.TRIANGLE.size))
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    forge.write(
        dest / "scene.json",
        {
            "project": forge.digest(blend),
            "triangles": forge.digest(triangles),
            "sky": forge.light_balance(preset)[0],
            "objects": [{"offset": 0, "count": 1}],
            "frames": [
                {
                    "frame": frame,
                    "camera": forge.motion((frame - 1) / 95, width, preset)[0],
                    "transforms": [[]],
                    "lights": [None] * 4,
                }
                for frame in range(1, 97)
            ],
        },
    )


@pytest.fixture
def worker(monkeypatch):
    flags = [BLENDER, "-b", "--factory-startup", "--disable-autoexec"]
    script = ["--python-exit-code", "1", "-P"]
    state = SimpleNamespace(calls=[], fault=None)

    def stage(cmd, *, stdout, stderr, check):
        assert cmd[:8] == [*flags, *script, forge.HERE / "forge_stage.py"]
        assert check and stderr == subprocess.STDOUT
        delimiter, source, blend, preset = cmd[8:]
        assert delimiter == "--" and source == blend.with_suffix(".json")
        blend.write_text(preset)
        state.calls.append("stage")

    class Reopen:
        def __init__(self, cmd, *, stdout, stderr):
            assert stdout == subprocess.PIPE and stderr == subprocess.STDOUT
            blend = cmd[4]
            assert cmd[:10] == [*flags, blend, *script, forge.HERE / "rapidbuild_reopen.py", "--"]
            source, report, preset, *exports = cmd[10:]
            assert source.with_suffix(".blend") == blend and blend.read_text() == preset
            state.calls.append("reopen")
            plan = json.loads(source.read_bytes())
            # A small measured deviation distinguishes the observation from the input.
            plan["wheels"][0]["phase"] = 1e-8
            measured = report.with_suffix(".measured.json")
            forge.write(measured, plan)
            audit = {
                "blender": [4, 5, 18],
                "passed": True,
                "failures": [],
                "frames_checked": 96,
                "plan_sha256": forge.digest(source),
                "blend_sha256": forge.digest(blend),
                "measured_sha256": forge.digest(measured),
            }
            if state.fault == "short":
                audit["frames_checked"] = 95
            forge.write(report, audit)
            if state.fault == "stale":
                measured.write_bytes(b"{}")
            if exports:
                (pending,) = exports
                assert pending.is_absolute() and pending.parent != source.parent.parent
                simulated_export(pending, blend, plan, preset)
                if state.fault == "triangles":
                    (pending / "tri.bin").write_bytes(b"x" * forge.TRIANGLE.size)
                state.calls.append("export")
            self.blend = blend
            marker = b"" if state.fault == "silent" else rapidbuild.AUDITED
            self.stdout = BytesIO(b"Reading blend\n" + marker + b"\nBlender quit\n")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            assert not self.stdout.read()

        def wait(self):
            if state.fault == "changed":
                self.blend.write_bytes(b"changed after audit")
            state.calls.append("exit")
            return int(state.fault == "exit")

    def check(kind):
        def validate(observed):
            assert observed["wheels"][0]["phase"] == 1e-8
            state.calls.append(kind)
            return {"passed": state.fault != kind}

        return validate

    monkeypatch.setattr(subprocess, "run", stage)
    monkeypatch.setattr(subprocess, "Popen", Reopen)
    monkeypatch.setattr(forge, "inspect", check("inspect"))
    monkeypatch.setattr(forge, "certify", check("certify"))
    return state


@pytest.mark.parametrize("name,export", [("original", True), ("edit", False)])
def test_build_and_consumers(tmp_path, worker, name, export):
    data = payload(name)
    row = rapidbuild.build(tmp_path, name, data, "hero", BLENDER, export=export)
    assert worker.calls == [
        "stage",
        "reopen",
        *(["export"] if export else []),
        "inspect",
        "certify",
        "exit",
    ]
    folder = tmp_path / "design"
    receipt = folder / f"{name}-receipt.json"
    assert json.loads(receipt.read_bytes()) == row
    assert row["frames_checked"] == 96 and row["geometry"]["passed"] and row["clearance"]["passed"]
    assert len(row["sha256"]) == (6 if export else 4)
    assert not list(folder.glob(".rapidbuild-*"))
    for path, expected in row["sha256"].items():
        assert forge.digest(tmp_path / path) == expected
    control = alloy_control.inputs(folder, name)
    assert control["project"] == row["sha256"][f"design/{name}.blend"]
    if export:
        assert row["triangles"] == 1
        for leaf in ("relay", "agx.png", "test.metal"):
            (tmp_path / leaf).write_bytes(b"stub")
        scene, _ = relay_run.inputs(tmp_path, name, tmp_path, tmp_path / "test.metal")
        assert scene["project"] == control["project"]
        verified = forge.shot(tmp_path, name, data, forge.read_plan(data), "hero", None)
        forge.check_receipt(receipt, verified)
    else:
        assert row["triangles"] is None and row["timing"]["extract_s"] == 0
        assert not (tmp_path / f"export{name}").exists()
    with pytest.raises(ValueError, match="fresh"):
        rapidbuild.build(tmp_path, name, data, "hero", BLENDER)


@pytest.mark.parametrize(
    "fault",
    ["short", "stale", "silent", "inspect", "certify", "exit", "triangles", "changed"],
)
def test_no_publication_on_rejection(tmp_path, worker, fault):
    worker.fault = fault
    error = subprocess.CalledProcessError if fault == "exit" else ValueError
    with pytest.raises(error):
        rapidbuild.build(tmp_path, "edit", payload("edit"), "hero", BLENDER)
    assert not (tmp_path / "exportedit").exists()
    assert not (tmp_path / "design/edit-receipt.json").exists()
    assert not list((tmp_path / "design").glob(".rapidbuild-*"))
    if fault == "inspect":
        assert "certify" not in worker.calls


def test_invalid_input_before_launch(tmp_path, worker):
    data = payload("original")
    with pytest.raises(ValueError, match="Wrong edit plan"):
        rapidbuild.build(tmp_path, "edit", data, "hero", BLENDER)
    with pytest.raises(ValueError, match="Unknown"):
        rapidbuild.build(tmp_path, "../edit", data, "hero", BLENDER)
    with pytest.raises(ValueError, match="Unknown"):
        rapidbuild.build(tmp_path, "original", data, "wrong", BLENDER)
    (tmp_path / "exportoriginal").symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError, match="fresh"):
        rapidbuild.build(tmp_path, "original", data, "hero", BLENDER)
    assert not (tmp_path / "design").exists()
    assert worker.calls == []


@pytest.mark.parametrize("case", ["cycles", "wrong_eye", "failed_audit", "failed_extraction"])
def test_worker_checks_preset_and_restores_modules(tmp_path, monkeypatch, capsys, case):
    worker = rapidbuild_reopen
    source, report = tmp_path / "edit.json", tmp_path / "edit-report.json"
    source.write_bytes(payload("edit"))
    render = SimpleNamespace(
        engine="CYCLES",
        resolution_x=1920,
        resolution_y=1080,
        resolution_percentage=100,
        fps=24,
        fps_base=1,
    )
    scene = SimpleNamespace(
        render=render,
        get={"forge_preset": "hero"}.get,
        frame_current_final=96,
        world=SimpleNamespace(color=forge.light_balance("hero")[0]),
    )
    bpy = SimpleNamespace(
        context=SimpleNamespace(scene=scene),
        data=SimpleNamespace(filepath=str(source.with_suffix(".blend"))),
    )
    eye = forge.motion(1, 2.72, "detail" if case == "wrong_eye" else "hero")[0]
    camera = SimpleNamespace(matrix_world=SimpleNamespace(translation=eye))
    original_bounds = worker.audit.screen_bounds
    original_pack = worker.alloy.pack_mesh

    def rig():
        return camera, None, None

    def audit(*args):
        assert isinstance(worker.audit.screen_bounds, worker.Projection)
        worker.audit.rig()
        return {"passed": case != "failed_audit", "failures": ["invalid geometry"]}

    def extract(*args):
        assert case == "failed_extraction" and worker.alloy.pack_mesh is worker.pack_mesh
        raise ValueError("invalid material")

    monkeypatch.setattr(worker.audit, "rig", rig)
    monkeypatch.setattr(worker.audit, "run", audit)
    monkeypatch.setattr(worker.alloy, "run", extract)
    if case == "cycles":
        worker.run(bpy, source, report, "hero")
    else:
        with pytest.raises(
            ValueError, match="wrong camera preset|invalid geometry|invalid material"
        ):
            worker.run(bpy, source, report, "hero", tmp_path / "pending")
    signaled = worker.AUDITED.decode() in capsys.readouterr().out
    assert signaled == (case in ("cycles", "failed_extraction"))
    assert worker.audit.screen_bounds is original_bounds and worker.audit.rig is rig
    assert worker.alloy.pack_mesh is original_pack
