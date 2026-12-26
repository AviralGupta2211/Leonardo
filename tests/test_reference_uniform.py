"""Offline #186 replay with real, tiny PNGs and synthetic Cycles receipts."""

import json
import os
from hashlib import sha256
from itertools import product

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from experiments import reference_iv as iv
from experiments import reference_pair as pair
from experiments import reference_uniform as uniform

PRIOR = {"original": [1, 48], "edit": [96]}
EXTRA = {"original": [96], "edit": [1, 48]}
SEEDS = (16001, 18013)


def _write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def _batch(root, level, shot, seed, frames, *, extra=False, failure=False, copy=None, **settings):
    folder = root / f"{level}-{seed}-{shot}"
    folder.mkdir(parents=True, exist_ok=True)
    job = {
        "shot": shot,
        "project": settings.get("project", sha256(shot.encode()).hexdigest()),
        "backend": "cycles",
        "size": list(iv.SIZE),
        "frames": frames,
        "samples": level,
        "seed": seed,
        "adaptive": 0.0,
        "denoise": True,
    }
    _write(folder / "job.json", {**job, "dest": str(folder.resolve())})
    writes = []
    for f in frames:
        path = folder / f"frame_{f:04d}.png"
        image = Image.new("RGB", iv.SIZE, (100,) * 3)
        # Unique pixels per setting, shot, pose and seed. The two seeds differ by one code.
        value = 100 + list(pair.SEEDS).index(level) * 2 + pair.SEEDS[level].index(seed)
        image.putpixel((0, 0), (value, 100 + int(shot == "edit"), 100 + f % 7))
        if (seed == 14009 and f in PRIOR[shot]) or failure:
            image.paste((255,) * 3, (16, 16, 32, 24))
        if copy is not None:
            with Image.open(copy) as other:
                image = other.copy()
        info = PngInfo()
        info.add_text("test", f"{seed}-{shot}-{f}")
        image.save(path, pnginfo=info)
        writes.append({"frame": f, "seconds": 0.75 if extra else 0.25})
    worker = {
        **job,
        **iv.PIPELINE,
        "blender": "private-version",
        "devices": ["private-device"],
        "dither_intensity": 0.0,
        "use_adaptive_sampling": False,
        "writes": writes,
        **settings,
    }
    _write(folder / "worker.json", worker)
    for w in writes:
        w["sha256"] = iv.alloy_control.digest(folder / f"frame_{w['frame']:04d}.png")
    result = {
        **worker,
        "worker": {"wall_s": 1.75, "cpu_s": 1, "peak_rss_bytes": 300 if extra else 100},
        "wall_s": 5.0 if extra else 2.0,
        "driver_cpu_s": 0.5,
    }
    _write(folder / "result.json", result)
    return folder


@pytest.fixture
def study(tmp_path, monkeypatch):
    parent, extra, output, prior, dest = (
        tmp_path / name for name in ("retained", "new", "output", "pair.json", "result.json")
    )
    design = output / "forge/hero/design"
    design.mkdir(parents=True)
    sources = {}
    for shot in iv.SHOTS:
        sources[shot] = {"shot": shot, "project": sha256(shot.encode()).hexdigest()}
        for suffix in (".blend", ".json", "-report.json", "-report.measured.json"):
            (design / (shot + suffix)).touch()
    monkeypatch.setattr(iv, "SIZE", (32, 24))
    monkeypatch.setattr(iv, "_inputs", lambda path: (sources, {}))
    for level, seeds in pair.SEEDS.items():
        for shot, seed in product(iv.SHOTS, seeds):
            frames = PRIOR[shot] if level == 4096 else list(pair.FRAMES[level])
            _batch(parent, level, shot, seed, frames)
    pair.main([str(parent), str(output), str(prior), "--escalation"])
    for shot, seed in product(iv.SHOTS, SEEDS):
        _batch(extra, 4096, shot, seed, EXTRA[shot], extra=True)
    return parent, extra, output, prior, dest


def _cli(study):
    uniform.main(list(map(str, study)))
    return json.loads(study[-1].read_bytes())


def test_exact_replay_costs_and_all_cross_comparisons(study, monkeypatch):
    parent, _, output, prior, dest = study
    before = prior.read_bytes()
    old = json.loads(before)
    calls, inputs = [], iv._inputs

    def track(design):
        calls.append(design)
        return inputs(design)

    monkeypatch.setattr(iv, "_inputs", track)
    report = _cli(study)
    assert calls == [output / "forge/hero/design"] and len(report["runs"]) == 20
    assert (
        prior.read_bytes() == before and report["pair_final_sha256"] == sha256(before).hexdigest()
    )
    assert report["schema"] == "reference-uniform/1"
    assert report["speed_credit"] is False and report["protocol_passed"] is None
    assert report["references_frozen"] is False
    for key in ("primary", "escalation", "controls", "sources", "thresholds", "pipeline"):
        assert report[key] == old[key]
    assert report["runs"][:16] == old["runs"]
    assert [
        (r["samples"], r["shot"], r["seed"], [w["frame"] for w in r["writes"]])
        for r in report["runs"][16:]
    ] == [(4096, shot, seed, EXTRA[shot]) for shot, seed in product(iv.SHOTS, SEEDS)]
    for key, coverage, wall, render in [
        ("escalation", PRIOR, 8, 1.5),
        ("complement", EXTRA, 20, 4.5),
        ("uniform", {shot: [1, 48, 96] for shot in iv.SHOTS}, 28, 6),
    ]:
        panel = report[key]
        assert panel["frames_by_shot"] == coverage and panel["spatial_passed"]
        summary = panel["summary"]
        assert summary["sum_wall_s"] == wall and summary["sum_render_s"] == render
        assert (
            summary["seeds"] == list(SEEDS) and summary["gate_failures"]["max_temporal_mae"] is None
        )
        assert summary["pairs"] == (6 if key == "uniform" else 3)
        assert summary["max_worker_rss_bytes"] == (100 if key == "escalation" else 300)
        assert [(p["shot"], p["frame"]) for p in panel["poses"]] == [
            (shot, f) for shot, frames in coverage.items() for f in frames
        ]
        for lo in (256, 1024, 2048):
            changes = panel["changes"][f"{lo}_to_4096"]
            assert changes["cross"]["pairs"] == (4 if lo == 1024 else 12) * (summary["pairs"] // 3)
    combined = report["uniform"]
    assert combined["changes"]["2048_to_4096"]["wins"] == 3
    assert combined["changes"]["2048_to_4096"]["cross"]["failed_pairs"] > 0
    for p, base in zip(combined["poses"], old["primary"]["poses"], strict=True):
        assert p["within"]["2048"] == base["within"]["2048"]
        assert [tuple(x["seeds"]) for x in p["changes"]["2048_to_4096"]["cross"]] == list(
            product((12011, 14009), SEEDS)
        )
        source = "escalation" if p["frame"] in PRIOR[p["shot"]] else "complement"
        assert p in report[source]["poses"]
    assert str(parent.parent) not in dest.read_text() and "private-" not in dest.read_text()
    assert pair.audit(parent, output, escalation=True) == old
    with pytest.raises(ValueError, match="fresh"):
        _cli(study)


def test_failed_complement_keeps_every_failed_view_and_gate(study):
    for shot, frames in EXTRA.items():
        _batch(study[1], 4096, shot, 18013, frames, extra=True, failure=True)
    report = _cli(study)
    assert report["escalation"]["spatial_passed"]
    new, all_six = report["complement"], report["uniform"]
    assert new["failures"] == all_six["failures"]
    for panel in (new, all_six):
        assert not panel["spatial_passed"] and panel["summary"]["failed_pairs"] == 3
        assert panel["summary"]["failed_poses"] == [["original", 96], ["edit", 1], ["edit", 48]]
        for failure in panel["failures"]:
            gates = failure["gates"]
            assert set(gates) == iv.LIMITS.keys() - {"max_temporal_mae"}
            assert gates["min_block_ssim"]["xyxy"] == [16, 16, 32, 24]
            assert gates["max_tile_mae"]["channel"] == "R"


@pytest.mark.parametrize("fault", ["order", "boolean", "metric", "extra", "duplicate", "receipt"])
def test_entire_prior_report_and_all_retained_receipts_are_required(study, fault):
    parent, _, _, prior, dest = study
    old = json.loads(prior.read_bytes())
    if fault == "order":
        old["runs"].reverse()
    if fault == "boolean":
        old["escalation"]["spatial_passed"] = 1
    if fault == "metric":
        old["primary"]["poses"][0]["changes"]["256_to_2048"]["cross"][0]["ssim"] = 1
    if fault == "extra":
        old["private"] = str(parent)
    if fault == "receipt":
        path = parent / "256-4021-original/result.json"
        _write(path, {**json.loads(path.read_bytes()), "driver_cpu_s": 0.25})
    _write(prior, old)
    if fault == "duplicate":
        prior.write_text('{"speed_credit":false,' + prior.read_text()[1:])
    with pytest.raises(ValueError):
        _cli(study)
    assert not dest.exists()


@pytest.mark.parametrize(
    "fault",
    [
        "name",
        "stray",
        "file",
        "missing",
        "extra",
        "order",
        "overlap",
        "device",
        "version",
        "source",
    ],
)
def test_exact_complement_and_shared_identity(study, fault):
    root = study[1]
    folder = root / "4096-16001-edit"
    if fault == "name":
        folder.rename(root / "4096-016001-edit")
    elif fault == "stray":
        (root / "4096_wrong").mkdir()
    elif fault == "file":
        (root / "4096-16001-typo").touch()
    elif fault == "missing":
        (folder / "frame_0048.png").unlink()
    elif fault == "extra":
        (folder / "frame_0048.png.old").touch()
    elif fault in ("order", "overlap"):
        frames = [48, 1] if fault == "order" else [1, 96]
        _batch(root, 4096, "edit", 16001, frames, extra=True)
    else:
        override = {
            "device": {"devices": ["different-device"]},
            "version": {"blender": "different-version"},
            "source": {"project": "0" * 64},
        }[fault]
        for shot, seed in product(iv.SHOTS, SEEDS):
            _batch(root, 4096, shot, seed, EXTRA[shot], extra=True, **override)
    with pytest.raises(ValueError):
        _cli(study)
    assert not study[-1].exists()


def test_matching_but_failed_historical_panel_is_not_the_starting_point(study):
    parent, _, output, prior, dest = study
    _batch(parent, 4096, "original", 18013, [1, 48], failure=True)
    _write(prior, pair.audit(parent, output, escalation=True))
    with pytest.raises(ValueError, match="passing #173"):
        _cli(study)
    assert not dest.exists()


@pytest.mark.parametrize("alias", [False, True])
def test_rejects_copy_from_prior_view_even_with_distinct_metadata(study, alias):
    parent, extra, _, _, dest = study
    source = parent / "4096-16001-original/frame_0048.png"
    folder = _batch(extra, 4096, "original", 16001, [96], extra=True, copy=source)
    target = folder / "frame_0096.png"
    assert iv.alloy_control.digest(source) != iv.alloy_control.digest(target)
    if alias:
        target.unlink()
        target.hardlink_to(source)
        # Keep both timestamp chains and the substituted frame's receipt valid.
        t = source.stat().st_mtime_ns
        os.utime(folder / "job.json", ns=(t, t))
        result = folder / "result.json"
        record = json.loads(result.read_bytes())
        record["writes"][0]["sha256"] = iv.alloy_control.digest(source)
        _write(result, record)
    message = "Reused control file" if alias else "Reused decoded 4096 frame"
    with pytest.raises(ValueError, match=message):
        _cli(study)
    assert not dest.exists()


@pytest.mark.parametrize("part", ["retained", "new"])
def test_changed_receipt_during_scoring_is_not_published(study, monkeypatch, part):
    folder = (
        study[0] / "2048-12011-original" if part == "retained" else study[1] / "4096-18013-edit"
    )
    result = folder / "result.json"
    pose = pair._pose

    def change(*args):
        row = pose(*args)
        monkeypatch.setattr(pair, "_pose", pose)
        _write(result, {**json.loads(result.read_bytes()), "driver_cpu_s": 0.25})
        return row

    monkeypatch.setattr(pair, "_pose", change)
    with pytest.raises(ValueError, match="Changed"):
        _cli(study)
    assert not study[-1].exists()
