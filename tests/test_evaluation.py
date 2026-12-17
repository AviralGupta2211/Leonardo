import hashlib
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from leonardo.blender import runner
from leonardo.evaluation import inspect_render
from leonardo.planner import BriefPlanner


def fixture(root):
    (root / "scene.blend").write_bytes(b"stand-in for file checks only")
    frames = root / "frames"
    frames.mkdir()
    for i in range(1, 4):
        Image.new("RGB", (64, 64), "navy").save(frames / f"frame_{i:04d}.png")
    return frames


def test_missing_artifacts_fail(tmp_path):
    report = inspect_render(tmp_path, expected_frames=3)
    assert not report.passed and not report.frame_count and not report.blend_file_exists


def test_holds_can_reuse_pixels(tmp_path):
    fixture(tmp_path)
    report = inspect_render(tmp_path, 3, size=(64, 64), blend_name="scene.blend")
    assert report.passed and report.frame_count == 3
    assert not inspect_render(tmp_path, 3, size=(64, 128)).passed
    assert not inspect_render(tmp_path, 3, blend_name="other.blend").passed


def test_png_headers_and_empty_project_fail(tmp_path):
    folder = fixture(tmp_path)
    (folder / "frame_0002.png").unlink()
    for path in folder.iterdir():
        path.write_bytes(path.read_bytes()[:8])
    (tmp_path / "scene.blend").write_bytes(b"")
    report = inspect_render(tmp_path, 2)
    assert not report.passed and not report.blend_file_exists
    assert len(report.invalid_png_frames) == 2
    assert report.missing_expected_frames == ("frame_0002.png",)


def test_equal_count_with_stale_frame_fails(tmp_path):
    folder = fixture(tmp_path)
    (folder / "frame_0001.png").rename(folder / "frame_0004.png")
    assert not inspect_render(tmp_path, 3).passed


def test_truncated_png(tmp_path):
    path = fixture(tmp_path) / "frame_0001.png"
    path.write_bytes(path.read_bytes()[:48])
    assert not inspect_render(tmp_path, 3).passed


def test_reused_output_is_untouched(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "locate_blender", lambda _: "blender")
    folder = fixture(tmp_path)
    with pytest.raises(ValueError, match="new output"):
        runner.run_blender(BriefPlanner().plan("robot"), tmp_path)
    assert len(list(folder.iterdir())) == 3


@pytest.mark.parametrize("marker", [None, "stale"])
def test_missing_or_wrong_completion(tmp_path, monkeypatch, marker):
    output = tmp_path / "fresh"
    monkeypatch.setattr(runner, "locate_blender", lambda _: "blender")

    def pretend(argv, **kwargs):
        assert argv.index("--python-exit-code") < argv.index("--python")
        if marker:
            (output / "blender-completion.json").write_text(json.dumps({"plan_sha256": marker}))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(runner.subprocess, "run", pretend)
    with pytest.raises(RuntimeError, match="completion"):
        runner.run_blender(BriefPlanner().plan("robot"), output)
    assert not (output / "run-manifest.json").exists()


@pytest.mark.parametrize("cut", [1, 4, 8, 12])
def test_incomplete_end_chunk(tmp_path, cut):
    path = fixture(tmp_path) / "frame_0001.png"
    path.write_bytes(path.read_bytes()[:-cut])
    assert inspect_render(tmp_path, 3).invalid_png_frames == (str(path),)


def test_optional_encoder_launch_failure_keeps_verified_manifest(tmp_path, monkeypatch):
    plan = BriefPlanner().plan("robot")
    output = tmp_path / "run"
    monkeypatch.setattr(runner, "locate_blender", lambda _: "blender")
    monkeypatch.setattr(runner.shutil, "which", lambda _: "ffmpeg")
    monkeypatch.setattr(runner.platform, "platform", lambda: "test")

    def pretend(argv, **kwargs):
        if argv[0] == "ffmpeg":
            assert (output / "run-manifest.json").exists()
            raise OSError("encoder vanished")
        spec = (output / "scene-plan.json").read_bytes()
        data = {"plan_sha256": hashlib.sha256(spec).hexdigest()}
        if "--disable-autoexec" in argv:
            data["world_centers"] = {}
            (output / "reopened.json").write_text(json.dumps(data))
        else:
            (output / f"{plan.name}.blend").write_bytes(b"scene")
            r = plan.render
            count = round(r.fps * r.duration_seconds)
            data.update(
                frame_start=1,
                frame_end=count,
                component_count=len(plan.components),
                render_engine=r.engine,
            )
            (output / "blender-completion.json").write_text(json.dumps(data))
            first = output / "frames" / "frame_0001.png"
            Image.new("RGB", (r.width, r.height)).save(first)
            for i in range(2, count + 1):
                (first.parent / f"frame_{i:04d}.png").hardlink_to(first)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(runner.subprocess, "run", pretend)
    result = runner.run_blender(plan, output)
    saved = json.loads((output / "run-manifest.json").read_text())
    assert saved["artifact_integrity"]["passed"]
    assert saved["video_assembly_warning"] == result["video_assembly_warning"] == "encoder vanished"
    assert "video_file" not in saved
