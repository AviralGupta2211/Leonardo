"""Synthetic receipts, tiny RGB fixtures and numeric grids. No private controls or renderer."""

import json
from itertools import product
from statistics import fmean
from types import SimpleNamespace

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from experiments import reference_iv as iv
from experiments import reference_pair as pair

FIXED = {256: (4021, 6043), 1024: (8069, 10037), 2048: (12011, 14009), 4096: (16001, 18013)}
SHOTS = ("original", "edit")
REQUIRED = {"original": [1, 96], "edit": [48]}


def _batch(study, level, seed, shot, frames, *, version="private-version", **overrides):
    folder = study.parent / f"{level}-{seed}-{shot}"
    folder.mkdir(parents=True)

    def write(name, **record):
        (folder / name).write_text(json.dumps(record))

    job = {
        **study.sources[shot],
        "backend": "cycles",
        "size": list(iv.SIZE),
        "frames": list(frames),
        "samples": level,
        "seed": seed,
        "adaptive": 0.0,
        "denoise": True,
        **overrides,
    }
    write("job.json", **job, dest=str(folder.resolve()))
    writes = []
    for frame in frames:
        path = folder / f"frame_{frame:04d}.png"
        study.write_frame(path, level, seed, shot, frame)
        writes.append({"frame": frame, "seconds": 0.25, "sha256": iv.alloy_control.digest(path)})
    worker = {
        **job,
        **iv.PIPELINE,
        "blender": version,
        "devices": ["private-gpu"],
        "dither_intensity": 0.0,
        "use_adaptive_sampling": False,
    }
    write("worker.json", **worker, writes=[{"frame": f, "seconds": 0.25} for f in frames])
    write(
        "result.json",
        **worker,
        writes=writes,
        wall_s=2.0,
        driver_cpu_s=0.5,
        worker={"wall_s": 1.5, "cpu_s": 1.25, "peak_rss_bytes": 200},
    )


def _pinned(path, expected, size):
    assert iv.alloy_control.digest(path) == expected
    level, seed, shot, frame = path.read_text().split("-")
    return SimpleNamespace(
        level=int(level),
        seed=int(seed),
        shot=shot,
        frame=int(frame),
        width=size[0],
        height=size[1],
        size=size,
    )


def _measure(faults, frame, a, b):
    assert a.shot == b.shot and a.frame == frame == b.frame and a.seed != b.seed
    fault = faults.get((a.level, a.shot, frame)) if a.level == b.level else "cross"
    scores = [0.99] * 4
    if fault == "cross":
        scores[1] = 0.9
        if a.seed == FIXED[a.level][0]:
            scores[2] = 0.91
    elif fault == "block":
        scores[3] = 0.9
    elif fault == "mean":
        scores = [0.91] * 4
    peak = 39 if fault == "tile" else 38
    tiles = bytes([0] * 11 + [peak])
    row = {
        "frame": frame,
        "luma_mae": 0.026 if fault == "luma" else 0.025,
        "rgb_mae": 0.036 if fault == "rgb" else 0.035,
        "temporal_mae": None,
        "ssim": fmean(scores),
        "min_block_ssim": min(scores),
        "max_tile_mae": peak / 255,
        "min_block_xyxy": iv.take_metrics._box(scores.index(min(scores)), a.size),
        "worst_tile_xyxy": iv.take_metrics._box(3, a.size),
        "worst_tile_channel": "B",
    }
    return row, scores, tiles, 3 * a.width * a.height * (a.seed % 100 - b.seed % 100) ** 2


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    s = SimpleNamespace(
        parent=tmp_path / "captures",
        output=tmp_path / "root",
        dest=tmp_path / "report.json",
        sources={shot: {"shot": shot, "project": "a" * 64} for shot in SHOTS},
        faults={
            (256, "edit", 1): "block",
            (1024, "edit", 96): "luma",
            (2048, "original", 1): "block",
            (2048, "original", 96): "tile",
            (2048, "edit", 48): "rgb",
            (4096, "original", 1): "block",
        },
    )
    design = s.output / "forge/hero/design"
    design.mkdir(parents=True)
    for shot in SHOTS:
        for suffix in (".blend", ".json", "-report.json", "-report.measured.json"):
            (design / (shot + suffix)).touch()
    monkeypatch.setattr(iv, "SIZE", (32, 24))
    monkeypatch.setattr(iv, "_inputs", lambda root: (s.sources, {}))
    return s


def _primary(s):
    for n in (256, 1024, 2048):
        for shot, seed in product(SHOTS, FIXED[n]):
            _batch(s, n, seed, shot, [96] if n == 1024 else [1, 48, 96])


@pytest.fixture
def study(inputs, monkeypatch):
    s = inputs

    def write_frame(path, level, seed, shot, frame):
        path.write_text(f"{level}-{seed}-{shot}-{frame}")

    s.write_frame = write_frame
    monkeypatch.setattr(
        iv.alloy_control, "frame_hash", lambda path, size: iv.alloy_control.digest(path)
    )
    monkeypatch.setattr(iv, "pinned", _pinned)
    monkeypatch.setattr(iv, "_measure", lambda *args: _measure(s.faults, *args))
    _primary(s)
    return s


def _add_escalation(study, coverage=REQUIRED, **settings):
    for shot, frames in coverage.items():
        for seed in FIXED[4096]:
            _batch(study, 4096, seed, shot, frames, **settings)


def _cli(study, *extra):
    pair.main([str(study.parent), str(study.output), str(study.dest), *extra])
    return json.loads(study.dest.read_text())


@pytest.mark.parametrize(
    "duplicate,source", [(14009, 12011), (18013, 16001), (18013, 12011), (None, None)]
)
def test_decoded_rgb_independence_hold_with_distinct_png_receipts(inputs, duplicate, source):
    # Exercise the real PNG verifier, decoder and six gates on 32x24 synthetic images.
    codes = {12011: 100, 14009: 101, 16001: 102, 18013: 103}
    target = {}

    def write_frame(path, level, seed, shot, frame):
        selected = (shot, frame) == ("edit", 48)
        rendered = source if selected and seed == duplicate else seed
        # Make exactly one 2048 view fail spatially when its two seeds are distinct.
        grey = 200 if selected and rendered == 14009 else 100
        image = Image.new("RGB", iv.SIZE, (grey,) * 3)
        image.putpixel((0, 0), (100, 100, codes.get(rendered, 80 + rendered % 10)))
        info = PngInfo()
        info.add_text("seed", str(seed))
        image.save(path, pnginfo=info)
        if selected:
            target[seed] = path

    inputs.write_frame = write_frame
    _primary(inputs)
    if duplicate != 14009:
        _add_escalation(inputs, {"edit": [48]})
    if duplicate is not None:
        assert not target[duplicate].samefile(target[source])
        assert iv.alloy_control.digest(target[duplicate]) != iv.alloy_control.digest(target[source])
        with Image.open(target[duplicate]) as a, Image.open(target[source]) as b:
            assert a.info["seed"] != b.info["seed"] and a.tobytes() == b.tobytes()
        level = 2048 if duplicate == 14009 else 4096
        with pytest.raises(ValueError, match=f"Hold {level} spp edit frame 48.*identical decoded"):
            _cli(inputs, *([] if level == 2048 else ["--escalation"]))
        assert not inputs.dest.exists()
    else:
        report = _cli(inputs, "--escalation")
        assert report["required_4096"] == {"edit": [48]}
        row = report["escalation"]["poses"][0]["within"]["4096"]
        assert row["luma_mae"] == 0 and row["spatial_passed"]
        assert row["mse"] == 1 / (32 * 24 * 3 * 255**2)


def test_plan_preserves_reference_iv():
    assert iv.SIZE == (1920, 1080)
    assert pair.SEEDS == FIXED
    assert pair.FRAMES == {256: (1, 48, 96), 1024: (96,), 2048: (1, 48, 96)}
    assert set(iv.FRAMES) == set(iv.SEEDS) == {64, 256, 1024}
    assert iv.LIMITS == {
        "max_luma_mae": 0.025,
        "max_rgb_mae": 0.035,
        "max_tile_mae": 0.15,
        "max_temporal_mae": 0.020,
        "min_ssim": 0.92,
        "min_block_ssim": 0.92,
    }


def test_primary_uses_every_seed_and_keeps_cross_failures_diagnostic(study):
    (study.parent / "4096-incomplete").mkdir()
    report = _cli(study)
    primary = report["primary"]
    assert report["escalation_seeds"] == [16001, 18013]
    assert report["required_4096"] == REQUIRED
    assert [failure["gates"] for failure in primary["failures"]] == [
        {"min_block_ssim": {"value": 0.9, "xyxy": [16, 16, 32, 24]}},
        {"max_tile_mae": {"value": 39 / 255, "xyxy": [16, 16, 32, 24], "channel": "B"}},
        {"max_rgb_mae": {"value": 0.036}},
    ]
    assert not primary["spatial_passed"] and report["escalation"] is None
    assert not report["speed_credit"] and report["protocol_passed"] is None
    assert report["thresholds"] == iv.LIMITS
    assert len(report["runs"]) == 12
    assert {n: v["pairs"] for n, v in report["controls"].items()} == {"256": 6, "1024": 2}
    summary = primary["summary"]
    assert summary["pairs"] == 6 and summary["failed_pairs"] == 3
    assert summary["sum_render_s"] == 3 and summary["sum_wall_s"] == 8
    assert summary["gate_failures"]["max_temporal_mae"] is None
    assert summary["worst"]["min_block_ssim"]["xyxy"] == [16, 16, 32, 24]
    assert primary["poses"][0]["within"]["2048"]["disagreement_indices"] == [3]
    assert primary["poses"][2]["within"]["2048"]["high_mae_indices"] == [3]
    assert primary["changes"]["256_to_2048"]["cross"]["pairs"] == 24
    assert primary["changes"]["1024_to_2048"]["cross"]["pairs"] == 8
    for pose in primary["poses"]:
        expected = [256, 1024] if pose["frame"] == 96 else [256]
        assert set(pose["changes"]) == {f"{n}_to_2048" for n in expected}
        for n in expected:
            c = pose["changes"][f"{n}_to_2048"]
            assert [tuple(r["seeds"]) for r in c["cross"]] == list(product(FIXED[n], FIXED[2048]))
            assert c["cross_all_indices"] == [1] and c["cross_partial_indices"] == [2]
            assert c["cross_all_within_agreement"] == 1
    raw = study.dest.read_text()
    assert str(study.parent) not in raw and "private-" not in raw
    assert report == pair.audit(study.parent, study.output)
    with pytest.raises(ValueError, match="fresh"):
        _cli(study)


def test_escalation_uses_exact_shot_subsets_and_never_replaces_primary(study):
    base = pair.audit(study.parent, study.output)
    _add_escalation(study)
    report = _cli(study, "--escalation")
    assert report["primary"] == base["primary"] and report["controls"] == base["controls"]
    assert len(report["runs"]) == 16
    follow = report["escalation"]
    assert follow["frames_by_shot"] == REQUIRED
    assert follow["summary"]["pairs"] == 3 and follow["summary"]["sum_render_s"] == 1.5
    assert follow["failures"] == base["primary"]["failures"][:1]
    assert follow["changes"]["2048_to_4096"]["unresolved"] == 1
    assert follow["changes"]["256_to_4096"]["cross"]["pairs"] == 12
    assert follow["changes"]["1024_to_4096"]["cross"]["pairs"] == 4
    assert set(iv.FRAMES) == set(iv.SEEDS) == {64, 256, 1024}


@pytest.mark.parametrize("fault", ["block", "tile", "luma", "rgb", "mean"])
def test_only_one_affected_shot_and_all_spatial_gates_trigger(study, fault):
    study.faults.clear()
    study.faults[2048, "edit", 48] = fault
    _add_escalation(study, {"edit": [48]})
    report = _cli(study, "--escalation")
    assert report["required_4096"] == {"edit": [48]}
    assert report["escalation"]["spatial_passed"] and not report["primary"]["spatial_passed"]
    assert report["escalation"]["summary"]["pairs"] == 1
    assert report["escalation"]["summary"]["sum_wall_s"] == 4
    if fault == "mean":
        assert set(report["primary"]["failures"][0]["gates"]) == {"min_ssim", "min_block_ssim"}


def test_empty_escalation_requires_empty_inventory(study):
    study.faults.clear()
    result = pair.audit(study.parent, study.output, escalation=True)
    assert result["required_4096"] == {} and result["escalation"] is None
    assert result["primary"]["spatial_passed"]
    _add_escalation(study, {"edit": [96]})
    with pytest.raises(ValueError, match="4096 batches"):
        _cli(study, "--escalation")
    assert not study.dest.exists()


def test_changed_primary_receipt_between_passes_invalidates_selection(study, monkeypatch):
    _add_escalation(study)
    panel = pair._panel

    def change_after_scoring(images, runs, level, coverage):
        result = panel(images, runs, level, coverage)
        path = study.parent / "2048-14009-edit/result.json"
        # Still a valid timing record, but no longer the one used to select failures.
        record = json.loads(path.read_bytes())
        path.write_text(json.dumps({**record, "driver_cpu_s": 0.25}))
        return result

    monkeypatch.setattr(pair, "_panel", change_after_scoring)
    with pytest.raises(ValueError, match="Changed primary controls"):
        _cli(study, "--escalation")
    assert not study.dest.exists()


@pytest.mark.parametrize("fault", ["extra", "missing", "receipt", "control"])
def test_exact_primary_inventory_and_lower_controls_required(study, fault):
    if fault == "extra":
        (study.parent / "2048-14010-edit").mkdir()
    elif fault == "missing":
        (study.parent / "2048-12011-original/frame_0048.png").unlink()
    elif fault == "receipt":
        path = study.parent / "2048-14009-edit/result.json"
        record = json.loads(path.read_bytes())
        record["writes"][0]["sha256"] = "0" * 64
        path.write_text(json.dumps(record))
    else:
        (study.parent / "1024-8069-edit/frame_0096.png").unlink()
    with pytest.raises(ValueError):
        _cli(study)
    assert not study.dest.exists()


@pytest.mark.parametrize(
    "coverage",
    [
        {"original": [1, 96]},
        {"original": [1], "edit": [48]},
        {"original": [1, 48, 96], "edit": [48]},
        {"original": [96, 1], "edit": [48]},
        {"original": [48], "edit": [1, 96]},
    ],
)
def test_no_incomplete_extra_reordered_or_swapped_escalation(study, coverage):
    _add_escalation(study, coverage)
    with pytest.raises(ValueError):
        _cli(study, "--escalation")
    assert not study.dest.exists()


@pytest.mark.parametrize("fault", ["seed", "extra", "missing", "png", "version", "adaptive"])
def test_rejects_stale_or_mixed_escalation(study, fault):
    changes = {
        "version": {"version": "another-version"},
        "adaptive": {"adaptive": 0.01},
    }
    _add_escalation(study, **changes.get(fault, {}))
    folder = study.parent / "4096-18013-edit"
    if fault == "seed":
        folder.rename(study.parent / "4096-18014-edit")
    if fault == "extra":
        (study.parent / "4096-16001-other").mkdir()
    if fault == "missing":
        (folder / "worker.json").unlink()
    if fault == "png":
        (folder / "frame_0001.png").touch()
    with pytest.raises(ValueError):
        _cli(study, "--escalation")
    assert not study.dest.exists()
