"""Small synthetic receipts and numeric block grids. No renderer or media files needed."""

import json
import os
from hashlib import sha256
from itertools import product
from statistics import fmean
from types import SimpleNamespace

import pytest

from experiments import reference_iv as ref

PRIVATE = "private-device-identifier"


def test_fixed_matrix_and_published_control_pins(tmp_path):
    parent, output = tmp_path / "study", tmp_path / "root"
    base = list(ref.plan(parent, output))
    all_runs = list(ref.plan(parent, output, True))
    assert len(base) == 8 and len(all_runs) == 12 and all_runs[:8] == base
    assert ref.SIZE == (1920, 1080)
    assert ref.SEEDS == {64: (101, 211), 256: (4021, 6043), 1024: (8069, 10037)}
    assert ref.FRAMES == {64: (1, 48, 96), 256: (1, 48, 96), 1024: (96,)}
    assert {c.folder for c in all_runs} == {
        (output / "forge/hero" / f"seed{seed}{shot}" if n == 64 else parent / f"{n}-{seed}-{shot}")
        for n, seeds in ref.SEEDS.items()
        for shot, seed in product(("original", "edit"), seeds)
    }
    raw = ref.ARCHIVE.read_bytes()
    assert sha256(raw).hexdigest() == ref.ARCHIVE_SHA256
    pins = json.loads(raw)["reference_sha256"]
    assert len(pins) == 6 and len({v for p in pins.values() for v in p}) == 12


def test_mean_shift_is_signed_symmetric_and_unbiased_on_independent_draws():
    def estimate(a, b):
        def squared(x, y):
            return 3 * (x - y) ** 2

        cross = [squared(x, y) for x, y in product(a, b)]
        return ref.mean_shift(squared(*a), squared(*b), cross, 1)

    # Seeds at each setting are independent draws from a two-point distribution.
    trials = [estimate((a, b), (c, d)) for a, b, c, d in product((1, 3), (1, 3), (2, 6), (2, 6))]
    assert fmean(trials) == pytest.approx((2 - 4) ** 2 / 255**2)
    assert estimate((0, 4), (2, 2)) == estimate((2, 2), (4, 0)) == -4 / 255**2
    assert estimate((5, 5), (5, 5)) == 0
    with pytest.raises(ValueError):
        ref.mean_shift(1, 2, [1, 2, 3], 1)


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def _edit(path, **fields):
    stat = path.stat()
    _write(path, {**json.loads(path.read_bytes()), **fields})
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))


def _design(design, shot):
    # Opaque byte tokens stand in for each design input. Only their digests are read.
    for suffix in (".blend", ".json", "-report.measured.json"):
        (design / (shot + suffix)).write_text(shot + suffix)
    _write(
        design / (shot + "-report.json"),
        {
            "passed": True,
            "frames_checked": 96,
            "blend_sha256": ref.alloy_control.digest(design / (shot + ".blend")),
            "plan_sha256": ref.alloy_control.digest(design / (shot + ".json")),
            "measured_sha256": ref.alloy_control.digest(design / (shot + "-report.measured.json")),
        },
    )
    return ref.alloy_control.inputs(design, shot)


def _receipt(case, source, pins):
    n, shot, seed, folder = case
    folder.mkdir(parents=True)
    job = {
        **source,
        "backend": "cycles",
        "size": list(ref.SIZE),
        "frames": list(ref.FRAMES[n]),
        "samples": n,
        "seed": seed,
        "adaptive": 0.02 if n == 64 else 0.0,
        "denoise": True,
    }
    _write(folder / "job.json", {**job, "dest": str(folder.resolve())})
    writes = []
    for frame in job["frames"]:
        path = folder / f"frame_{frame:04d}.png"
        path.write_text(f"{n}-{seed}-{shot}-{frame}")
        code = ref.alloy_control.digest(path)
        if n == 64:
            pins.setdefault(f"{shot}-{frame}", []).append(code)
        writes.append({"frame": frame, "seconds": 0.25, "sha256": code})
    worker = {
        **job,
        **ref.PIPELINE,
        "dither_intensity": 0.0,
        "blender": "private-version",
        "devices": [PRIVATE],
        "use_adaptive_sampling": n == 64,
        "writes": [{"frame": r["frame"], "seconds": r["seconds"]} for r in writes],
    }
    _write(folder / "worker.json", worker)
    _write(
        folder / "result.json",
        {
            **worker,
            "writes": writes,
            "driver_cpu_s": 0.1,
            "wall_s": 2.0,
            "worker": {"cpu_s": 2.5, "peak_rss_bytes": 128, "wall_s": 1.5},
        },
    )


def _token(path, expected, size):
    assert ref.alloy_control.digest(path) == expected
    n, seed, shot, frame = path.read_text().split("-")
    return SimpleNamespace(
        level=int(n),
        seed=int(seed),
        shot=shot,
        frame=int(frame),
        size=size,
        width=size[0],
        height=size[1],
    )


def _measure(frame, a, b):
    assert a.shot == b.shot and frame == a.frame == b.frame and a.seed != b.seed
    # The bottom row is clipped. Location 4 agrees within each pair but shifts across settings.
    if a.level == b.level:
        bad = {64: {0, 1, 5}, 256: {1, 2, 5}, 1024: {5}}[a.level]
        hot = {64: 0, 256: 1, 1024: None}[a.level]
    else:
        bad = {4, 0} if a.seed == ref.SEEDS[a.level][0] else {4}
        hot = None
    scores = [0.8 if i == 5 and i in bad else 0.91 if i in bad else 0.99 for i in range(6)]
    tiles = bytes(v for i in range(6) for v in (39 if i == hot else 38, 0, 0))
    row = {
        "frame": frame,
        "luma_mae": 0.025,
        "rgb_mae": 0.035,
        "temporal_mae": None,
        "ssim": fmean(scores),
        "min_block_ssim": min(scores),
        "max_tile_mae": max(tiles) / 255,
        "min_block_xyxy": ref.take_metrics._box(scores.index(min(scores)), a.size),
        "worst_tile_xyxy": ref.take_metrics._box(hot or 0, a.size),
        "worst_tile_channel": "R",
    }
    # Synthetic constant RGB codes give exact within and cross sums of squares.
    codes = {101: 0, 211: 4, 4021: 1, 6043: 3, 8069: 2, 10037: 2}
    sse = 3 * a.width * a.height * (codes[a.seed] - codes[b.seed]) ** 2
    return row, scores, tiles, sse


@pytest.fixture
def study(tmp_path, monkeypatch):
    parent, output = tmp_path / "new", tmp_path / "archive"
    design = output / "forge/hero/design"
    design.mkdir(parents=True)
    sources = {s: _design(design, s) for s in ref.SHOTS}
    monkeypatch.setattr(ref, "SIZE", (48, 24))
    pins = {}
    for case in ref.plan(parent, output, True):
        _receipt(case, sources[case.shot], pins)
    archive = tmp_path / "manifest.json"
    _write(
        archive,
        {
            "settings": {"reference_seeds": [101, 211]},
            "reference_sha256": pins,
            "results": {
                "uniform": [
                    {
                        "shot": shot,
                        "project": src["project"],
                        "code": {shot + "-report.json": src["audit_sha256"]},
                    }
                    for shot, src in sources.items()
                ]
            },
        },
    )
    monkeypatch.setattr(ref, "ARCHIVE", archive)
    monkeypatch.setattr(ref, "ARCHIVE_SHA256", ref.alloy_control.digest(archive))
    monkeypatch.setattr(
        ref.alloy_control, "frame_hash", lambda p, size: ref.alloy_control.digest(p)
    )
    monkeypatch.setattr(ref, "pinned", _token)
    monkeypatch.setattr(ref, "_measure", _measure)
    return parent, output, tmp_path / "public.json"


def test_base_report_is_sanitized_deterministic_and_location_aware(study):
    parent, output, dest = study
    args = list(map(str, study))
    ref.main(args)
    raw = dest.read_text()
    report = json.loads(raw)
    assert raw == json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    assert [r["receipt_sha256"] for r in report["runs"]] == [
        sha256((case.folder / "result.json").read_bytes()).hexdigest()
        for case in ref.plan(parent, output)
    ]
    for secret in (PRIVATE, "private-version", str(parent), str(output), '"dest"', '"devices"'):
        assert secret not in raw
    assert len(report["runs"]) == 8 and len(report["poses"]) == 6
    assert set(report["changes"]) == {"64_to_256"}
    assert not report["speed_credit"] and report["protocol_passed"] is None
    assert report["any_failure_256"] and not report["references_frozen"]
    within = report["poses"][0]["within"]["64"]
    assert within["disagreement_indices"] == [0, 1, 5]
    assert within["high_mae_indices"] == [0]
    assert within["gates"] == {
        "max_luma_mae": True,
        "max_rgb_mae": True,
        "max_tile_mae": False,
        "min_ssim": True,
        "min_block_ssim": False,
        "max_temporal_mae": None,
    }
    summary = report["summary"]["64"]
    assert summary["sum_wall_s"] == 8 and summary["sum_render_s"] == 3
    assert summary["disagreements"] == 18 and summary["blocks"] == 36
    assert summary["worst"]["min_block_ssim"]["xyxy"] == [32, 16, 48, 24]
    assert summary["worst"]["max_temporal_mae"] is None
    movement = report["changes"]["64_to_256"]
    assert (movement["wins"], movement["new"], movement["unresolved"]) == (6, 6, 12)
    assert movement["cross"]["pairs"] == 24 and movement["cross_any"] == 12
    assert movement["cross_all"] == movement["cross_all_within_agreement"] == 6
    pose = report["poses"][0]["changes"]["64_to_256"]
    assert pose["cross_all_indices"] == [4] and pose["cross_partial_indices"] == [0]
    assert pose["worst_unresolved"]["xyxy"] == [32, 16, 48, 24]
    assert pose["worst_shift"]["xyxy"] == [16, 16, 32, 24]
    assert pose["signed_mean_shift_mse"] == -5 / 255**2
    assert ref.audit(parent, output) == report
    with pytest.raises(ValueError, match="fresh"):
        ref.main(args)
    assert dest.read_text() == raw


def test_escalation_keeps_both_shots_and_compares_only_matching_poses(study):
    ref.main([*map(str, study), "--escalation"])
    report = json.loads(study[2].read_bytes())
    assert len(report["runs"]) == 12
    assert report["summary"]["1024"]["pairs"] == 2
    assert report["summary"]["1024"]["sum_render_s"] == 1.0
    assert report["changes"]["64_to_256"]["poses"] == 6
    for key in ("64_to_1024", "256_to_1024"):
        change = report["changes"][key]
        assert change["poses"] == 2 and change["wins"] == 4
        assert change["matched_disagreements"] == {key.split("_")[0]: 6, "1024": 2}
        assert change["matched_blocks"] == 12
        assert change["mean_delta"]["temporal_mae"] is None
        assert change["mean_delta"]["max_tile_mae"] == pytest.approx(-1 / 255)
        assert change["new"] == 0 and change["unresolved"] == 2
        assert change["cross"]["pairs"] == 8
    for pose in report["poses"]:
        last = pose["frame"] == 96
        assert ("1024" in pose["within"]) == last
        assert pose["unresolved_all_levels"] == ([5] if last else [1, 5])


def test_exact_spatial_limits_pass_without_temporal_credit(study, monkeypatch):
    def on_limit(frame, a, b):
        row, _, _, sse = _measure(frame, a, b)
        row.update(ssim=0.92, min_block_ssim=0.92, max_tile_mae=38 / 255)
        return row, [0.92] * 6, bytes([38, 0, 0] * 6), sse

    monkeypatch.setattr(ref, "_measure", on_limit)
    # A direct call to alloy_control.run may use integer zero for disabled adaptivity.
    for name in ("job.json", "worker.json", "result.json"):
        _edit(study[0] / "256-4021-original" / name, adaptive=0)
    report = ref.audit(*study[:2])
    assert not report["any_failure_256"] and report["protocol_passed"] is None
    assert report["summary"]["256"]["gate_failures"]["max_temporal_mae"] is None
    assert report["summary"]["256"]["disagreements"] == 0
    for pose in report["poses"]:
        assert pose["within"]["256"]["spatial_passed"]
        assert pose["changes"]["64_to_256"]["worst_unresolved"] is None
        assert pose["changes"]["64_to_256"]["worst_shift"] is None


@pytest.mark.parametrize(
    "field,bad",
    [
        ("seed", 4022),
        ("frames", [True, 48, 96]),
        ("size", [1280, 720]),
        ("samples", 64),
        ("adaptive", 0.02),
        ("adaptive", False),
        ("camera", "Other"),
        ("view", "Standard"),
        ("look", "None"),
        ("pixel_filter_type", "GAUSSIAN"),
        ("bounces", {}),
        ("use_animated_seed", 0),
        ("use_adaptive_sampling", True),
        ("denoiser", "other"),
        ("denoising_use_gpu", False),
        ("blender", "different"),
        ("devices", ["other"]),
        ("project", "forged"),
        ("scene_sha256", "forged"),
        ("audit_sha256", "forged"),
        ("measured_sha256", "forged"),
    ],
)
def test_rejects_even_consistently_changed_receipts(study, field, bad):
    folder = study[0] / "256-6043-edit"
    for kind in ("job", "worker", "result"):
        path = folder / (kind + ".json")
        if field in json.loads(path.read_bytes()):
            _edit(path, **{field: bad})
    with pytest.raises(ValueError):
        ref.main(list(map(str, study)))
    assert not study[2].exists()


def test_pinned_cap64_rejects_replaced_frame_and_rewritten_result(study):
    folder = study[1] / "forge/hero/seed101original"
    path = folder / "frame_0001.png"
    stat = path.stat()
    path.write_bytes(b"changed")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    writes = json.loads((folder / "result.json").read_bytes())["writes"]
    writes[0]["sha256"] = ref.alloy_control.digest(path)
    _edit(folder / "result.json", writes=writes)
    with pytest.raises(ValueError, match="Changed cap64"):
        ref.audit(*study[:2])


def test_rejects_changed_new_frame_before_scoring(study, monkeypatch):
    frame = study[0] / "256-4021-edit/frame_0048.png"
    stat = frame.stat()
    frame.write_text("replacement")
    os.utime(frame, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    monkeypatch.setattr(ref, "pinned", lambda *a, **kw: pytest.fail("Premature scoring"))
    with pytest.raises(ValueError, match="result.json"):
        ref.main(list(map(str, study)))
    assert not study[2].exists()


def test_same_file_cannot_supply_two_independent_seeds(study):
    first = study[0] / "256-4021-original/frame_0001.png"
    folder = study[0] / "256-6043-original"
    second = folder / first.name
    second.unlink()
    second.hardlink_to(first)
    # Even with a matching receipt and plausible file order, this is one file.
    os.utime(folder / "job.json", ns=(first.stat().st_atime_ns, first.stat().st_mtime_ns))
    writes = json.loads((folder / "result.json").read_bytes())["writes"]
    writes[0]["sha256"] = ref.alloy_control.digest(second)
    _edit(folder / "result.json", writes=writes)
    with pytest.raises(ValueError, match="Reused control file"):
        ref.audit(*study[:2])


def test_no_partial_escalation_or_silent_fallback(study):
    (study[0] / "1024-10037-edit/frame_0096.png").unlink()
    assert not ref.audit(*study[:2])["escalation"]
    with pytest.raises(ValueError, match="frames"):
        ref.main([*map(str, study), "--escalation"])
    assert not study[2].exists()


def test_rejects_nonfinite_time_and_changed_project(study):
    folder = study[0] / "256-4021-original"
    _edit(folder / "result.json", wall_s=float("nan"))
    with pytest.raises(ValueError, match="timing"):
        ref.audit(*study[:2])
    _edit(folder / "result.json", wall_s=2.0)
    (study[1] / "forge/hero/design/original.blend").write_bytes(b"other")
    with pytest.raises(ValueError, match="audit"):
        ref.audit(*study[:2])
