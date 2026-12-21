"""Small synthetic PNG takes and receipts. No experiment data or Blender required."""

import json
from hashlib import sha256

import pytest
from PIL import Image

from experiments import dial_score
from experiments.meridian_run import frame_digest, summarize

SIZE = (32, 16)


def _render(folder, project, seed, frames, *, patch=False, seam=False, control=False):
    folder.mkdir(parents=True, exist_ok=True)
    meta = {
        "seed": seed,
        "samples": 768 if patch else 192,
        "moving": True,
        "gpu_denoise_requested": True,
        "blender": "4.5",
        "device": ["Apple GPU"],
        "times": [[frame, i] for i, frame in enumerate(frames, 1)],
    }
    hashes = {}
    for frame in frames:
        gray = 100 + frame
        offset = {37: 0, 193: -1, 811: 1}[seed]
        if seed == 193 and frame == 20 and not patch:
            offset = 90
        if control and seed == 811 and frame == 50:
            offset = 7
        if seam and patch and seed == 193:
            offset = {19: -1, 20: 1, 21: 6}[frame]
        image = Image.new("RGB", SIZE, (gray + offset,) * 3)
        if patch:
            image.putpixel((0, 0), (gray + 2,) * 3)
        path = folder / f"frame_{frame:04d}.png"
        # Distinguish seeds even when two different frames have the same gray value.
        image.putpixel((1, 0), (gray, gray + seed % 5, gray + int(patch)))
        image.save(path)
        hashes[path.name] = sha256(path.read_bytes()).hexdigest()

    project_hash = sha256(project.read_bytes()).hexdigest()
    wall = len(frames) + 1
    if patch:
        meta.update(
            project_sha256=project_hash,
            engine="CYCLES",
            backend="METAL",
            compute="GPU",
            animated_seed=False,
            adaptive=False,
            denoiser="OPENIMAGEDENOISE",
            size=[640, 360],
            percentage=100,
            view_transform="AgX",
            look="AgX - Medium High Contrast",
        )
        receipt = dict(meta, frame_count=len(frames), frame_sha256=hashes, process_wall_s=wall)
    else:
        meta.update(height=360, probe=False)
        receipt = dict(
            summarize(meta, wall),
            **{k: v for k, v in meta.items() if k != "times"},
            project_sha256=project_hash,
            frames_digest=frame_digest(folder, meta["times"]),
            frame_bytes=sum((folder / name).stat().st_size for name in hashes),
            peak_rss_bytes=1024,
            cpu_s=3.5,
        )
    (folder / "render.json").write_text(json.dumps(meta))
    (folder / "receipt.json").write_text(json.dumps(receipt))


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(dial_score, "_SIZE", SIZE)
    project = tmp_path / "fake.blend"
    project.write_bytes(b"synthetic")
    for seed in (37, 193, 811):
        _render(tmp_path / f"s{seed}", project, seed, range(1, 97))
    for seed in (37, 193):
        _render(tmp_path / "patch" / f"s{seed}", project, seed, [19, 20, 21], patch=True)
    return tmp_path, project


def test_selection_edges_overlap_and_strict_floor():
    rows = [
        {"frame": i, "min_block_ssim": 0.919 if i in (1, 3, 96) else 0.92} for i in range(1, 97)
    ]
    assert dial_score._targets(rows) == ([1, 3, 96], [1, 2, 3, 4, 95, 96])


def test_six_complete_pairs(run):
    root, project = run
    (root / "patch/s193/render.json").unlink()  # A patch receipt is self-contained.
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    result = dial_score.score(root, project)
    assert before == {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    assert str(root) not in json.dumps(result, allow_nan=False)
    assert result["below_floor_frames"] == [20]
    assert result["target_frames"] == [19, 20, 21]
    old, new = result["unchanged"], result["patched"]
    assert not old["whole_take_passed"] and new["whole_take_passed"]
    assert old["process_wall_s"] == 291
    assert new["reference_process_wall_s"] == 202
    assert new["control_process_wall_s"] == 97
    assert new["repair_process_wall_s"] == 8
    assert new["process_wall_s"] == result["total_process_wall_s"] == 299
    assert result["audit_wall_s"] >= old["comparison_wall_s"] + new["comparison_wall_s"]
    for arm in old, new:
        comparisons = arm["comparisons"]
        assert set(comparisons) == {"s37_vs_s193", "s811_vs_s37", "s811_vs_s193"}
        for pair in comparisons.values():
            rows = pair["frame_metrics"]
            assert [r["frame"] for r in rows] == list(range(1, 97))
            assert rows[0]["temporal_mae"] is None
            assert all(r["temporal_mae"] is not None for r in rows[1:])
        for seed in ("s37", "s193"):
            pair = comparisons[f"s811_vs_{seed}"]
            assert pair["reference_digest"] == result["originals"]["s811"]["frames_digest"]
            paths = [
                (root / "patch" if arm is new and i in (19, 20, 21) else root)
                / seed
                / f"frame_{i:04d}.png"
                for i in range(1, 97)
            ]
            assert (
                pair["candidate_digest"]
                == sha256(
                    b"".join(sha256(path.read_bytes()).digest() for path in paths)
                ).hexdigest()
            )
    assert old["comparisons"]["s37_vs_s193"]["failed_frames"] == [20, 21]
    assert new["comparisons"]["s37_vs_s193"]["failed_frames"] == []


def test_exit_transition_fails_on_untouched_frame(run):
    root, project = run
    folder = root / "patch/s193"
    _render(folder, project, 193, [19, 20, 21], patch=True, seam=True)
    arm = dial_score.score(root, project)["patched"]
    pair = arm["comparisons"]["s37_vs_s193"]
    assert pair["defects"] == ["max_temporal_mae"]
    assert pair["failed_frames"] == [22]
    assert not arm["whole_take_passed"]


def test_control_cannot_select_or_grant_partial_pass(run):
    root, project = run
    _render(root / "s811", project, 811, range(1, 97), control=True)
    report = dial_score.score(root, project)
    assert report["target_frames"] == [19, 20, 21]
    assert report["patched"]["comparisons"]["s37_vs_s193"]["passed"]
    assert not report["patched"]["whole_take_passed"]


@pytest.mark.parametrize(
    "file,key,value",
    [
        ("s37/receipt.json", "project_sha256", "wrong"),
        ("s193/render.json", "probe", True),
        ("s811/receipt.json", "frames_digest", "wrong"),
        ("s37/receipt.json", "median_interval_s", 2),
        ("s37/receipt.json", "frame_bytes", 10),
        ("s193/render.json", "gpu_denoise_requested", 1),
        ("patch/s37/receipt.json", "samples", 192),
        ("patch/s193/receipt.json", "adaptive", True),
        ("patch/s37/receipt.json", "times", [[19, 1], [21, 2], [20, 3]]),
        ("patch/s37/receipt.json", "times", [[19, 1], [20, 1], [21, 3]]),
        ("patch/s193/receipt.json", "process_wall_s", float("inf")),
        ("patch/s193/receipt.json", "frame_sha256", {}),
        ("patch/s193/render.json", "device", ["Other"]),
    ],
)
def test_invalid_receipt(run, file, key, value):
    root, project = run
    path = root / file
    path.write_text(json.dumps({**json.loads(path.read_text()), key: value}))
    with pytest.raises(ValueError):
        dial_score.score(root, project)


def test_extra_or_corrupted_png(run):
    root, project = run
    extra = root / "patch/s37/frame_0022.PNG"
    extra.write_bytes(b"extra")
    with pytest.raises(ValueError, match="timeline"):
        dial_score.score(root, project)
    extra.unlink()
    (root / "patch/s193/frame_0020.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="frame_sha256"):
        dial_score.score(root, project)


def test_reused_patch_even_with_updated_hash(run):
    root, project = run
    name = "frame_0020.png"
    copied = (root / "s37" / name).read_bytes()
    folder = root / "patch/s37"
    (folder / name).write_bytes(copied)
    path = folder / "receipt.json"
    receipt = json.loads(path.read_text())
    receipt["frame_sha256"][name] = sha256(copied).hexdigest()
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="Repeated PNG"):
        dial_score.score(root, project)
