"""Exercise the CLI and Blender settings in process, without launching Blender."""

import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import pytest
from PIL import Image

from experiments import alloy_control as control
from experiments import alloy_cycles as cycles


@pytest.fixture
def shot(tmp_path, monkeypatch):
    design = tmp_path / "design"
    design.mkdir()
    project = design / "edit.blend"
    plan = design / "edit.json"
    measured = design / "edit-report.measured.json"
    report = design / "edit-report.json"
    project.write_bytes(b"mock project")
    plan.write_bytes(b"{}")
    measured.write_bytes(b"{}\n")
    cycles.write(
        report,
        {
            "passed": True,
            "frames_checked": 96,
            "blend_sha256": cycles.digest(project),
            "plan_sha256": cycles.digest(plan),
            "measured_sha256": cycles.digest(measured),
        },
    )
    dest = tmp_path / "render"
    args = [str(design), "edit", str(dest), "fake-blender"]
    monkeypatch.setattr(control.paper_series, "_timed", lambda *_: pytest.fail("unexpected job"))
    return SimpleNamespace(
        args=args, project=project, plan=plan, measured=measured, report=report, dest=dest
    )


@pytest.fixture
def blender(shot):
    ns = SimpleNamespace
    prefs = ns(
        refresh_devices=lambda: None,
        devices=[ns(name="CPU", type="CPU", use=True), ns(name="Apple", type="METAL", use=False)],
    )
    scene = ns(
        get={"leo_source_hash": cycles.digest(shot.plan)}.get,
        frame_start=1,
        frame_end=96,
        frame_step=1,
        camera=ns(name="Track", data=ns(type="PERSP", lens=59, sensor_width=36)),
        cycles=ns(max_bounces=3, diffuse_bounces=1, glossy_bounces=2, pixel_filter_type="GAUSSIAN"),
        render=ns(
            engine="CYCLES",
            film_transparent=False,
            use_border=False,
            resolution_percentage=100,
            image_settings=ns(),
        ),
        view_settings=ns(view_transform="AgX", look="AgX - Medium High Contrast"),
        frame_set=lambda frame: setattr(scene, "frame_current", frame),
    )

    def render(*, write_still):
        r = scene.render
        assert write_still and Path(r.filepath).name == f"frame_{scene.frame_current:04d}.png"
        assert vars(r.image_settings) == {
            "file_format": "PNG",
            "color_mode": "RGB",
            "color_depth": "8",
            "compression": 10,
        }
        Image.new("RGB", (r.resolution_x, r.resolution_y)).save(r.filepath)
        return {"FINISHED"}

    return ns(
        context=ns(scene=scene, preferences=ns(addons={"cycles": ns(preferences=prefs)})),
        app=ns(version_string="4.5.0"),
        data=ns(filepath=str(shot.project)),
        ops=ns(render=ns(render=render)),
    )


def simulate(shot, blender, monkeypatch, after=lambda: None):
    def timed(command, stdin, stdout, stderr):
        assert command == [
            "fake-blender",
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            str(shot.project),
            "--python-exit-code",
            "1",
            "-P",
            str(Path(cycles.__file__).resolve()),
            "--",
            str(shot.dest / "job.json"),
        ]
        assert stdout is stderr
        start = perf_counter()
        cycles.worker(blender, json.loads(Path(command[-1]).read_bytes()))
        after()
        return {"wall_s": perf_counter() - start, "cpu_s": 0.001, "peak_rss_bytes": 5000}

    monkeypatch.setattr(control.paper_series, "_timed", timed)


def test_probe(shot, blender, monkeypatch):
    simulate(shot, blender, monkeypatch)
    camera = blender.context.scene.camera
    control.main(
        shot.args
        + [
            "--height",
            "360",
            "--frames",
            "1,48,96",
            "--samples",
            "8",
            "--seed",
            "37",
            "--adaptive",
            "0.05",
        ]
    )
    result = json.loads((shot.dest / "result.json").read_bytes())
    assert result["backend"] == "cycles" and result["devices"] == ["Apple"]
    assert result["blender"] == "4.5.0" and "dest" not in result
    assert result["project"] == cycles.digest(shot.project)
    assert result["scene_sha256"] == cycles.digest(shot.plan)
    assert result["audit_sha256"] == cycles.digest(shot.report)
    assert result["size"] == [640, 360]
    assert result["frames"] == [r["frame"] for r in result["writes"]] == [1, 48, 96]
    assert sum(r["seconds"] for r in result["writes"]) <= result["worker"]["wall_s"]
    assert 0 < result["worker"]["wall_s"] <= result["wall_s"] and result["driver_cpu_s"] >= 0
    for row in result["writes"]:
        assert row["sha256"] == cycles.digest(shot.dest / f"frame_{row['frame']:04d}.png")
    scene = blender.context.scene
    assert scene.camera is camera
    c = scene.cycles
    assert (c.samples, c.seed, c.use_animated_seed) == (8, 37, False)
    assert c.use_adaptive_sampling and c.adaptive_threshold == 0.05
    assert c.device == "GPU" and c.pixel_filter_type == "BOX"
    assert c.use_denoising and c.denoiser == "OPENIMAGEDENOISE" and c.denoising_use_gpu
    assert scene.render.dither_intensity == 0 and scene.render.use_persistent_data
    assert result["bounces"] == {"max_bounces": 3, "diffuse_bounces": 1, "glossy_bounces": 2}
    assert result["look"] == "AgX - Medium High Contrast"


def test_full_hd_job_without_rendering(shot, blender, monkeypatch):
    def inspect(command, *_):
        job = json.loads(Path(command[-1]).read_bytes())
        assert job["size"] == [1920, 1080] and job["frames"] == list(range(1, 97))
        settings = cycles.configure(blender, job)
        assert not settings["use_adaptive_sampling"] and settings["seed"] == 193
        raise RuntimeError("stop before frames")

    monkeypatch.setattr(control.paper_series, "_timed", inspect)
    with pytest.raises(RuntimeError, match="stop before frames"):
        control.main(shot.args + ["--height", "1080", "--frames", "full", "--seed", "193"])
    assert not (shot.dest / "result.json").exists()


@pytest.mark.parametrize("name", ["project", "plan", "measured", "report"])
def test_stale_audit(shot, name):
    path = getattr(shot, name)
    if name == "report":
        path.write_text(json.dumps({**json.loads(path.read_bytes()), "frames_checked": 95}))
    else:
        path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="audit"):
        control.main(shot.args)
    assert not shot.dest.exists()


def test_preserves_existing_output(shot):
    shot.dest.mkdir()
    frame = shot.dest / "frame_0001.png"
    frame.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        control.main(shot.args)
    assert list(shot.dest.iterdir()) == [frame] and frame.read_bytes() == b"existing"


@pytest.mark.parametrize("option", ["--samples 0", "--seed -1", "--adaptive nan", "--frames 5,4"])
def test_invalid_job(shot, option):
    with pytest.raises(ValueError):
        control.main(shot.args + option.split())
    assert not shot.dest.exists()


@pytest.mark.parametrize("change", ["look", "lens", "bounces", "device"])
def test_wrong_control(shot, blender, monkeypatch, change):
    scene = blender.context.scene
    if change == "look":
        scene.view_settings.look = "None"
    elif change == "lens":
        scene.camera.data.lens = 62
    elif change == "bounces":
        scene.cycles.max_bounces = 12
    else:
        blender.context.preferences.addons["cycles"].preferences.devices.pop()
    simulate(shot, blender, monkeypatch)
    with pytest.raises((ValueError, RuntimeError), match="Nocturne|Metal unavailable"):
        control.main(shot.args)
    assert not list(shot.dest.glob("*.png"))


@pytest.mark.parametrize("change", ["project", "frame", "order", "timing", "settings"])
def test_rejects_bad_result(shot, blender, monkeypatch, change):
    def tamper():
        path = shot.dest / "worker.json"
        data = json.loads(path.read_bytes())
        if change == "project":
            shot.project.write_bytes(b"changed")
        elif change == "frame":
            Image.new("RGBA", (640, 360)).save(shot.dest / "frame_0001.png")
        elif change == "order":
            data["writes"].reverse()
        elif change == "timing":
            data["writes"][0]["seconds"] = -1
        else:
            data["pixel_filter_type"] = "GAUSSIAN"
        path.write_text(json.dumps(data))

    simulate(shot, blender, monkeypatch, tamper)
    with pytest.raises(ValueError):
        control.main(shot.args)
    assert not (shot.dest / "result.json").exists()
