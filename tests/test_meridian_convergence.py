"""Spatial and receipt checks for Meridian. No Blender or saved project required."""

import json
from pathlib import Path

import pytest
from PIL import Image

from experiments import meridian_convergence as probe
from experiments import take_metrics


@pytest.fixture
def meta():
    return {
        "times": [[37, 1], [62, 2], [80, 3]],
        "project_sha256": "project",
        "blender": "4.5",
        "device": ["Apple GPU"],
        "backend": "METAL",
        "engine": "CYCLES",
        "compute": "GPU",
        "samples": 12,
        "seed": 37,
        "animated_seed": False,
        "adaptive": False,
        "denoiser": "OPENIMAGEDENOISE",
        "gpu_denoise_requested": True,
        "moving": True,
        "size": [640, 360],
        "percentage": 100,
        "view_transform": "AgX",
        "look": "AgX - Medium High Contrast",
    }


def test_ordered_receipts(meta):
    probe.validate(meta, 12, 37, "project", 3)
    a, b, c = meta["times"]
    for times in ([a, b], [b, a, c], [a, b, b, c], [a, b, [96, 3]]):
        with pytest.raises(ValueError, match="frame writes"):
            probe.validate({**meta, "times": times}, 12, 37, "project", 4)
    for stamps in ([0, 2, 3], [1, 1, 3], [2, 1, 3], [1, float("nan"), 3], [1, 2, 5]):
        times = list(zip((37, 62, 80), stamps, strict=True))
        with pytest.raises(ValueError, match="write times"):
            probe.validate({**meta, "times": times}, 12, 37, "project", 4)


@pytest.mark.parametrize(
    "key,value",
    [
        ("project_sha256", "other"),
        ("seed", 193),
        ("samples", 48),
        ("animated_seed", True),
        ("adaptive", True),
        ("moving", False),
        ("compute", "CPU"),
        ("backend", "CUDA"),
        ("device", []),
        ("gpu_denoise_requested", False),
        ("denoiser", None),
        ("size", [1280, 720]),
        ("view_transform", "Standard"),
    ],
)
def test_mismatched_receipt(meta, key, value):
    with pytest.raises(ValueError, match=key):
        probe.validate({**meta, key: value}, 12, 37, "project", 4)


def test_mixed_runs(meta):
    for change in ({"blender": "4.6"}, {"device": ["Other GPU"]}):
        with pytest.raises(ValueError, match="changed"):
            probe.validate({**meta, **change}, 12, 37, "project", 4, meta)


def test_sparse_comparison(monkeypatch):
    boxes = {37: [192, 224, 208, 240], 62: [256, 192, 272, 208]}
    reads = []

    def read(path, size):
        assert size == (640, 360)
        reads.append(str(path))
        image = Image.new("RGB", size, "black")
        if path == Path("193/frame_0037.png"):
            image.paste("white", (16, 0, 32, 16))
        if path == Path("193/frame_0062.png"):
            image.paste("gray", boxes[62])
        return image

    monkeypatch.setattr(take_metrics, "_read", read)
    result = probe.compare([Path("37"), Path("193")], boxes)
    assert reads == [f"{s}/frame_{f:04d}.png" for f in (37, 62, 80) for s in (37, 193)]
    assert result["worst_frame"] == 37
    assert result["min_block_xyxy"] == [16, 0, 32, 16]
    assert result["min_block_ssim"] < result["block_floor"] == 0.92
    assert result["min_ssim"] > 0.99
    assert result["below_floor_frames"] == [37, 62]
    assert result["max_temporal_mae"] is None
    assert "passed" not in result and "protocol_passed" not in result
    first, second, control = result["frame_metrics"]
    assert all(r["temporal_mae"] is None for r in result["frame_metrics"])
    assert first["pilot_block"]["ssim"] == 1
    assert first["worst_block"]["luma_mean_8bit"] == [0, 255]
    assert second["pilot_block"]["ssim"] == second["min_block_ssim"]
    assert second["pilot_block"]["luma_mean_8bit"] == [0, 128]
    assert control["min_block_ssim"] == 1 and "pilot_block" not in control
    at_floor = probe.summarize(result["frame_metrics"], second["min_block_ssim"])
    assert at_floor["below_floor_frames"] == [37]


def test_no_temporal_or_incomplete_summary():
    rows = [{"frame": f, "temporal_mae": None} for f in (37, 62, 80)]
    with pytest.raises(ValueError, match="spatial"):
        probe.summarize(rows[:2], 0.92)
    rows[1]["temporal_mae"] = 0
    with pytest.raises(ValueError, match="spatial"):
        probe.summarize(rows, 0.92)


def test_controller_schedule(monkeypatch, capsys):
    runs = []
    root = probe.SCRIPT.parent / "fake-output"

    def render(args, dest, samples, seed, project_hash, previous):
        assert args.project == probe.SCRIPT and args.blender == "fake-blender"
        assert dest.parent == root and project_hash == probe.digest(probe.SCRIPT)
        runs.append((samples, seed))
        return {"process_wall_s": 2}

    def compare(folders, boxes):
        assert boxes == {37: [192, 224, 208, 240], 62: [256, 192, 272, 208]}
        assert [f.name for f in folders] == [f"samples-{s}-seed-{i}" for s, i in runs[-2:]]
        return {"min_block_ssim": {12: 0.5, 48: 0.8, 192: 0.7}[runs[-1][0]]}

    monkeypatch.setattr(Path, "mkdir", lambda path: None)
    monkeypatch.setattr(probe, "render", render)
    monkeypatch.setattr(probe, "compare", compare)
    monkeypatch.setattr(probe, "write_json", lambda path, data: json.dumps(data))
    probe.main(
        [str(probe.SCRIPT), str(root), "--blender", "fake-blender", "--samples", "12", "48", "192"]
    )
    report = json.loads(capsys.readouterr().out)
    assert runs == [(s, i) for s in (12, 48, 192) for i in (37, 193)]
    assert report["total_process_wall_s"] == 12
    assert report["baseline_samples"] == 12
    assert report["comparisons"]["192"]["min_block_ssim_change"] == pytest.approx(0.2)
    assert report["matches_pilot_project"] is False
