"""Check the witness matrix and saved records without launching a renderer."""

import json
import os
import sys
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from experiments import alloy_control, alloy_cycles, witness_runs


def expected_runs():
    for shot in ("original", "edit"):
        for seed in (101, 211):
            yield f"seed{seed}{shot}", (shot, seed, 64, 0.02)
            yield f"low{seed}{shot}", (shot, seed, 8, 0.05)


def test_commands(tmp_path, monkeypatch):
    root = tmp_path / "forge hero"
    blender = Path("/fake path/Blender")
    parsed = []
    monkeypatch.setattr(alloy_control, "run", parsed.append)
    for argv in witness_runs.commands(root, blender):
        assert isinstance(argv, list) and all(isinstance(arg, str) for arg in argv)
        assert argv[:3] == [sys.executable, "-m", "experiments.alloy_control"]
        alloy_control.main(argv[3:])
    assert not root.exists()
    assert len(parsed) == 8
    assert {a.dest.name: (a.shot, a.seed, a.samples, a.adaptive) for a in parsed} == dict(
        expected_runs()
    )
    for a in parsed:
        assert a.design == root / "design" and a.dest.parent == root
        assert a.blender == str(blender)
        assert a.height == 1080 and a.frames == "1,48,96"


@pytest.fixture(scope="module")
def pngs():
    def png(color):
        buf = BytesIO()
        Image.new("RGB", (1920, 1080), color).save(buf, format="PNG")
        return buf.getvalue()

    return png("black"), png("white")


def make_design(design, shot):
    design.mkdir(exist_ok=True)
    project = design / f"{shot}.blend"
    plan = design / f"{shot}.json"
    measured = design / f"{shot}-report.measured.json"
    project.write_bytes(shot.encode())
    plan.write_text("{}")
    measured.write_text("[]")
    alloy_cycles.write(
        design / f"{shot}-report.json",
        {
            "passed": True,
            "frames_checked": 96,
            "blend_sha256": alloy_cycles.digest(project),
            "plan_sha256": alloy_cycles.digest(plan),
            "measured_sha256": alloy_cycles.digest(measured),
        },
    )
    return alloy_control.inputs(design, shot)


def make_run(dest, source, seed, samples, adaptive, png):
    dest.mkdir()
    job = {
        **source,
        "backend": "cycles",
        "size": [1920, 1080],
        "frames": [1, 48, 96],
        "samples": samples,
        "seed": seed,
        "adaptive": adaptive,
        "denoise": True,
    }
    alloy_cycles.write(dest / "job.json", {**job, "dest": str(dest.resolve())})
    for frame in job["frames"]:
        (dest / f"frame_{frame:04d}.png").write_bytes(png)
    worker = {
        **job,
        "blender": "fixture",
        "devices": ["fixture"],
        "device": "GPU",
        "compute_device_type": "METAL",
        "use_animated_seed": False,
        "use_adaptive_sampling": True,
        "denoiser": "OPENIMAGEDENOISE",
        "denoising_use_gpu": True,
        "pixel_filter_type": "BOX",
        "dither_intensity": 0.0,
        "use_persistent_data": True,
        "bounces": alloy_cycles.BOUNCES,
        "view": "AgX",
        "look": alloy_cycles.LOOK,
        "camera": "Track",
        "writes": [{"frame": f, "seconds": 0.1} for f in job["frames"]],
    }
    alloy_cycles.write(dest / "worker.json", worker)
    timing = {"wall_s": 0.5, "cpu_s": 0.2, "peak_rss_bytes": 1234}
    result = alloy_control.verify(dest, job, timing)
    result.update(wall_s=0.6, driver_cpu_s=0.05)
    alloy_cycles.write(dest / "result.json", result)
    return result


def test_full_records(tmp_path, pngs):
    sources = {s: make_design(tmp_path / "design", s) for s in ("original", "edit")}
    expected = {
        name: make_run(tmp_path / name, sources[shot], seed, samples, adaptive, pngs[0])
        for name, (shot, seed, samples, adaptive) in expected_runs()
    }
    assert witness_runs.verify(tmp_path) == expected
    (tmp_path / "design/edit.blend").write_bytes(b"changed")
    with pytest.raises(ValueError, match="audit"):
        witness_runs.verify(tmp_path)


@pytest.fixture
def first(tmp_path, pngs):
    source = make_design(tmp_path / "design", "original")
    make_design(tmp_path / "design", "edit")
    dest = tmp_path / "seed101original"
    make_run(dest, source, 101, 64, 0.02, pngs[0])
    return dest


def replace_bytes(path, data):
    # Preserve timestamps to exercise the independent content checks.
    info = path.stat()
    path.write_bytes(data)
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))


@pytest.mark.parametrize(
    "file, field, value, error",
    [
        ("job", "seed", 211, "job.json"),
        ("job", "dest", "/elsewhere", "job.json"),
        ("worker", "adaptive", 0.05, "settings"),
        ("worker", "camera", "Other", "settings"),
        ("worker", "project", "wrong", "inputs"),
        ("result", "audit_sha256", "wrong", "result.json"),
        ("result", "wall_s", 0.4, "timing"),
        ("result", "wall_s", float("inf"), "timing"),
        ("result", "driver_cpu_s", -1, "timing"),
        ("result", "worker", {"wall_s": 0.2}, "timing"),
    ],
)
def test_changed_record(first, file, field, value, error):
    path = first / f"{file}.json"
    data = json.loads(path.read_bytes())
    data[field] = value
    replace_bytes(path, json.dumps(data).encode())
    with pytest.raises(ValueError, match=error):
        witness_runs.verify(first.parent)


def test_changed_png(first, pngs):
    replace_bytes(first / "frame_0048.png", pngs[1])
    with pytest.raises(ValueError, match="result.json"):
        witness_runs.verify(first.parent)


def test_reject_consistent_but_wrong_seed(first):
    for file in ("job.json", "worker.json", "result.json"):
        path = first / file
        data = json.loads(path.read_bytes())
        data["seed"] = 37
        replace_bytes(path, json.dumps(data).encode())
    with pytest.raises(ValueError, match="job.json"):
        witness_runs.verify(first.parent)


def test_reject_newer_input_even_with_same_digest(first):
    newer = (first / "result.json").stat().st_mtime_ns + 1_000_000_000
    os.utime(first.parent / "design/original.json", ns=(newer, newer))
    with pytest.raises(ValueError, match="timestamps"):
        witness_runs.verify(first.parent)


@pytest.mark.parametrize("file", ["frame_0001.png", "worker.json", "result.json"])
def test_stale_output(first, file):
    os.utime(first / file, (1, 1))
    with pytest.raises(ValueError, match="timestamps"):
        witness_runs.verify(first.parent)
