"""Small synthetic Studio and exposure runs. Only the external processes are faked."""

import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from experiments import radiance as lab
from experiments import studio_evidence
from leonardo.studio.language import interpret
from leonardo.studio.runtime import read, sha, write
from tests.test_studio_evidence import run, save, seal

SIZE = (256, 144)


def observation(curve, edited):
    return {
        "timing": {"start": 1, "end": 2, "step": 1, "fps": 24, "fps_base": 1.0},
        "render": {"engine": "CYCLES", "samples": 12, "resolution": [*SIZE, 100]},
        "animation": "a" * 64,
        "frames": [
            {
                "frame": n,
                "pose": [n] * 12,
                "sun_direction": [n, 0, 1],
                **dict.fromkeys(
                    ("camera", "geometry", "lights", "settings", "materials"), "b" * 64
                ),
            }
            for n in (1, 2)
        ],
        "exposures": curve,
        "exposure_keys": [[n, ev] for n, ev in enumerate(curve, 1)] if edited else [],
    }


@pytest.fixture
def scene(tmp_path, monkeypatch):
    root, out = tmp_path / "source", tmp_path / "experiment"
    plan = interpret("Orbit a mug under moving daylight")
    report = run(root, (160, 0, True), plan=plan)
    folder = root / "take-00"
    save(folder / "pixels.json", lab.observe(folder / "frames", 2, SIZE))
    seal(folder, report["takes"][0])
    save(root / "report.json", report)
    scale = {"capture": 0, "full": 4, "replay": 4}

    def launch(command, log):
        target = Path(command[-1])
        if target.name == "original.json":
            write(target, observation([0.0, 0.0], False))
            return
        if target.name == "observed.json":
            write(target, observation(read(target.parent / "worker.json")["exposures"], True))
            return
        job = read(target)
        mode, path = job["mode"], Path(job["root"])
        (path / "shot.blend").write_bytes(mode.encode())
        (path / "frames").mkdir()
        worker = {
            "source_sha256": sha(folder / "shot.blend"),
            "width": SIZE[0],
            "height": SIZE[1],
            "mode": mode,
            "frames": 2,
            "samples": 12,
            "traced_frames": 0 if mode == "replay" else 2,
            "exposures": job["exposures"],
            "version": "4.5",
            "device": "CPU",
            "device_name": "CPU",
            "view_transform": "AgX",
            "look": "Medium High",
            "gamma": 1.0,
            "display_device": "sRGB",
            "engine": "CYCLES",
        }
        if mode == "capture":
            (path / "linear").mkdir()
            worker["linear_sha256"] = []
        for n, ev in enumerate(job["exposures"], 1):
            if mode == "capture":
                exr = path / f"linear/frame_{n:04}.exr"
                exr.write_bytes(bytes([n]))
                worker["linear_sha256"].append(sha(exr))
            level = 130 + n * 3 + round(ev * scale[mode])
            image = Image.new("RGB", SIZE, (level,) * 3)
            image.paste((level - 20,) * 3, (0, 0, 128, 144))
            image.save(path / f"frames/frame_{n:04}.png")
        write(path / "worker.json", worker)

    monkeypatch.setattr(lab, "locate_blender", lambda _: "unused")
    monkeypatch.setattr(lab, "launch", launch)
    monkeypatch.setattr(lab, "movie", lambda p: (p / "preview.mp4").write_bytes(b"movie"))
    monkeypatch.setattr(lab, "verify_movie", lambda p, cfg: {"width": cfg.width})
    monkeypatch.setattr(studio_evidence, "verify_movie", lab.verify_movie)
    return root, out, scale


def test_source_replaced_after_collection(scene, monkeypatch):
    root, out, _ = scene

    def collect(path):
        evidence = studio_evidence.collect(path)
        (path / "take-00/shot.blend").write_bytes(b"replaced")
        return evidence

    monkeypatch.setattr(lab, "collect", collect)
    with pytest.raises(ValueError, match="Source changed"):
        lab.experiment(root, out)
    assert not (out / "original.json").exists()
    assert read(out / "summary.json")["failed_stage"]["name"] == "setup"


@pytest.mark.parametrize(
    "changed",
    [
        "capture/linear/frame_0002.exr",
        "capture/frames/frame_0001.png",
        "full/shot.blend",
        "full/preview.mp4",
        "replay/observed.json",
        "replay/worker.json",
        "capture/stage.json",
        "full-job.json",
        "original.json",
        "../source/take-00/shot.blend",
        "../source/take-00/preview.mp4",
    ],
)
def test_changed_during_comparison_cannot_qualify(scene, monkeypatch, changed):
    root, out, _ = scene
    compare = lab.compare

    def corrupt(*args):
        metrics = compare(*args)
        target = out / changed
        if target.suffix == ".png":
            # Valid, identical pixels with different bytes.
            with Image.open(target) as image:
                image.copy().save(target, compress_level=0)
        else:
            with target.open("ab") as stream:
                stream.write(b" ")
        return metrics

    monkeypatch.setattr(lab, "compare", corrupt)
    monkeypatch.setattr(lab, "qualify", lambda *_: pytest.fail("Qualified before final hashes"))
    with pytest.raises((ValueError, RuntimeError)):
        lab.experiment(root, out)
    result = read(out / "summary.json")
    assert result["status"] == "error"
    assert result["failed_stage"]["name"] == "comparison"


@pytest.mark.parametrize("full,replay", [(0, 0), (-4, -4), (4, 0), (0, 4)])
def test_agreement_cannot_mask_missing_or_reversed_edit(scene, full, replay):
    root, out, scale = scene
    scale.update(full=full, replay=replay)
    result = lab.experiment(root, out)
    assert result["comparison"]["protocol_passed"]
    assert all(row["pixels"]["passed"] for row in result["stages"].values())
    assert result["status"] == "failed"
    for mode in ("full", "replay"):
        assert result["exposure_response"][mode]["passed"] == (scale[mode] > 0)
    with pytest.raises(ValueError, match="qualification"):
        lab.recheck(root, out, dict(result, status="technical_pass"))


def test_response_uses_every_nonzero_edit_and_rejects_token_changes(tmp_path):
    for mode in lab.MODES:
        frames = tmp_path / mode / "frames"
        frames.mkdir(parents=True)
        for i, ev in enumerate(lab.ramp(5), 1):
            code = 200 - 20 * i
            if mode != "capture":
                code += round(2 * ev)
            image = Image.new("RGB", (16, 16), (code,) * 3)
            if mode == "replay" and i == 2:
                image.paste((160,) * 3, (0, 0, 16, 16))
                image.putpixel((0, 0), (159,) * 3)
            image.save(frames / f"frame_{i:04}.png")
    checks = lab._response(tmp_path, 5, (16, 16))
    assert checks["full"]["passed"] and checks["full"]["nonzero_frames"] == 4
    assert checks["full"]["first_delta_luma"] == pytest.approx(-1 / 255)
    assert not checks["replay"]["passed"] and checks["replay"]["worst_frame"] == 2


def test_full_length_ramp_allows_sub_code_means_near_zero(tmp_path):
    for mode in lab.MODES:
        frames = tmp_path / mode / "frames"
        frames.mkdir(parents=True)
        for i, ev in enumerate(lab.ramp(96), 1):
            image = Image.new("RGB", (128, 1), (100,) * 3)
            if mode != "capture":
                # Only a few pixels change by one code near the midpoint.
                width = math.ceil(256 * abs(ev))
                level = 99 if ev < 0 else 101
                image.paste((level,) * 3, (0, 0, width, 1))
            image.save(frames / f"frame_{i:04}.png")
    checks = lab._response(tmp_path, 96, (128, 1))
    assert all(row["passed"] and row["nonzero_frames"] == 96 for row in checks.values())


def legacy_summary(out):
    result = read(out / "summary.json")
    for key in ("stage_sha256", "original_sha256", "exposure_response"):
        del result[key]
    for name, row in result["stages"].items():
        del row["job_sha256"], row["worker_sha256"]
        save(out / name / "stage.json", row)
    save(out / "summary.json", result)
    return result


@pytest.mark.parametrize("legacy", [True, False])
def test_read_only_recheck_and_portable_results(scene, legacy):
    root, out, _ = scene
    lab.experiment(root, out, reverse=True)
    result = legacy_summary(out) if legacy else read(out / "summary.json")
    before = {p: sha(p) for p in out.rglob("*") if p.is_file()}
    checks = lab.recheck(root, out, result)
    assert checks["passed"] and checks["source_preserved"]
    assert checks["original_hash_recorded"] is not legacy
    assert checks["stages"]["capture"]["exr_frames"] == 2
    assert checks["exposure_response"]["replay"]["last_delta_luma"] == pytest.approx(2 / 255)
    assert checks["comparison"] == result["comparison"]
    assert checks["identical_png_files"] == 2
    assert str(out.parent) not in json.dumps(checks)
    assert read(out / "summary.json") == result
    assert before == {p: sha(p) for p in out.rglob("*") if p.is_file()}


def test_missing_hash_does_not_enable_legacy_mode(scene):
    root, out, _ = scene
    result = lab.experiment(root, out)
    del result["original_sha256"]
    with pytest.raises(ValueError, match="Incomplete integrity"):
        lab.recheck(root, out, result)


def test_legacy_no_op_fails_despite_matching_metrics(scene):
    root, out, scale = scene
    scale.update(full=0, replay=0)
    lab.experiment(root, out)
    result = legacy_summary(out)
    result["status"] = "technical_pass"
    with pytest.raises(ValueError, match="qualification"):
        lab.recheck(root, out, result)


@pytest.mark.parametrize(
    "changed", ["comparison", "pixels", "worker", "original", "exr", "source", "job", "elapsed"]
)
def test_legacy_recheck_replays_evidence(scene, changed):
    root, out, _ = scene
    lab.experiment(root, out)
    result = legacy_summary(out)
    if changed == "comparison":
        result["comparison"]["mean_ssim"] = 0.9
    elif changed == "pixels":
        full = result["stages"]["full"]
        full["pixels"]["p95"] = 0.1
        save(out / "full/stage.json", full)
    elif changed == "worker":
        path = out / "capture/worker.json"
        save(path, dict(read(path), traced_frames=0))
    elif changed == "original":
        path = out / "original.json"
        save(path, dict(read(path), animation="0" * 64))
    elif changed == "exr":
        (out / "capture/linear/frame_0001.exr").write_bytes(b"x")
    elif changed == "job":
        path = out / "full-job.json"
        save(path, dict(read(path), exposures=[0.0, 0.0]))
    elif changed == "elapsed":
        result["total_s"] = result["setup_s"]
    else:
        result["source"] = "0" * 64
    with pytest.raises(ValueError):
        lab.recheck(root, out, result)


def test_failed_stage_keeps_completed_work_and_charges_time_once(scene, monkeypatch):
    root, out, _ = scene
    clock = SimpleNamespace(wall=0, cpu=0)
    monkeypatch.setattr(lab, "time", SimpleNamespace(perf_counter=lambda: clock.wall))
    monkeypatch.setattr(lab, "cpu", lambda: clock.cpu)
    launch = lab.launch

    def fail(command, log):
        clock.wall += 5
        clock.cpu += 2
        if log.name == "full.log":
            raise RuntimeError("interrupted")
        launch(command, log)

    monkeypatch.setattr(lab, "launch", fail)
    with pytest.raises(RuntimeError, match="interrupted"):
        lab.experiment(root, out)
    result = read(out / "summary.json")
    assert result["failed_stage"] == {"name": "full", "wall_s": 5, "cpu_s": 2}
    assert set(result["stages"]) == {"capture"}
    assert result["setup_s"] == 5 and result["stages"]["capture"]["wall_s"] == 10
    assert result["total_s"] == 20 and result["cpu_s"] == 8
