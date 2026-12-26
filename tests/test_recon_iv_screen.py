"""Offline reconstruction screen checks against the public receipts and #160 controls."""

from itertools import product
from pathlib import Path
from statistics import fmean

import pytest
from PIL import Image

from experiments import continuation_verify
from experiments import recon_iv_plan as plan
from experiments import recon_iv_screen as screen
from experiments.halo_run import digest
from experiments.lathe_record import matches, read
from experiments.recon_iv_run import Trial, check_stages

PUBLIC = Path(__file__).resolve().parents[1] / "evidence" / "170-reconstruction"
PRIOR = PUBLIC.parent / "160-transport"
PAIRS = [(47, 48), (48, 49), (58, 59), (68, 69)]
IDENTICAL = ("default", "high", "balanced")


@pytest.fixture
def report():
    return read(PUBLIC / "screen.json")


def test_count_preserving_changes_to_timing_and_motion_are_detected(report):
    runs = list(report["runs"])
    runs[1] = runs[0]
    with pytest.raises(ValueError, match="timing arm"):
        screen.costs(runs)
    rows = report["relative_to_default"]["results"]["fast"]
    a, b = rows[1:3]
    assert (a["frame"], b["frame"]) == (47, 48)
    a["temporal_mae"], b["temporal_mae"] = b["temporal_mae"], a["temporal_mae"]
    with pytest.raises(ValueError, match="transition"):
        screen.motion_summary(rows)


@pytest.fixture
def collect(report, monkeypatch):
    """Substitute the public projections at the boundary with the native receipt verifier."""
    runs = {run["receipt"]["tag"]: run for run in report["runs"]}
    monkeypatch.setattr(Trial, "receipt", lambda trial, *_: runs[trial.tag]["receipt"])
    monkeypatch.setattr(screen, "digest", lambda path: runs[path.parent.name]["sha256"])
    return lambda: screen.collect(PUBLIC, PUBLIC)


def test_paired_batches_and_rebuilt_clocks(report, collect):
    build = read(PUBLIC / "build.json")
    build_pin = digest(PUBLIC / "build.json")
    matches(build, {"schema": "reconstruction-build/1", "transfer": "shared", "profile": 2})
    runs, cells = collect()
    assert runs == report["runs"] and len(runs) == 42 and len(cells) == 378
    assert len({run["sha256"] for run in runs}) == 42
    assert report["schema"] == "reconstruction-screen/1"
    assert report["speed_credit"] is report["temporal_qualified"] is False
    assert report["protocol_passed"] is None
    assert report["arms"] == {arm: list(config) for arm, config in plan.ARMS.items()}
    assert next(iter(plan.ARMS)) == "default"
    for run, (arm, trial) in zip(runs, plan.panel(), strict=True):
        r = run["receipt"]
        assert run["arm"] == arm and r["tag"] == trial.tag
        assert (r["scene"], r["name"], r["seed"]) == (trial.scene, trial.name, trial.seed)
        assert (r["quality"], r["variant"]) == plan.ARMS[arm]
        assert (r["size"], r["samples"], r["mode"], r["profile"]) == ([1920, 1080], 4, 2, 2)
        assert r["frames"] == [w["frame"] for w in r["writes"]] == list(plan.FRAMES)
        assert r["build"] == build_pin
        matches(r["code"], {k: build["sha256"][k] for k in ("relay", "reconstruct.metal")})
        continuation_verify.pinned(r, build)
        check_stages(r)

    matches(report, {"costs": screen.costs(runs)})
    for arm, cost in report["costs"].items():
        batches = [run["receipt"] for run in runs if run["arm"] == arm]
        rows = [w["worker"] for b in batches for w in b["writes"]]
        assert (cost["batches"], cost["frames"], cost["post_first"]) == (6, 54, 48)
        assert cost["batch_wall_per_frame_s"] == pytest.approx(
            fmean(b["wall_s"] for b in batches) / 9
        )
        assert cost["peak_worker_bytes"] == max(b["worker"]["peak_rss_bytes"] for b in batches)
        for key in screen.STAGES:
            assert cost["all_mean_s"][key] == fmean(w[key] for w in rows)
            assert cost["post_first_mean_s"][key] == fmean(w[key] for w in rows if w["index"] > 1)


def test_all_matching_transport_and_raw_control_outputs(report, collect):
    _, cells = collect()
    prior = [run["receipt"] for run in read(PRIOR / "timing.json")["runs"]]
    expected = {
        ("default", r["scene"], r["name"], r["seed"], w["frame"]): w["sha256"]
        for r in prior
        if r["policy"] == "full"
        for w in r["writes"]
    }
    assert len(expected) == 36
    assert {k: pin for k, (_, pin) in cells.items() if k[:2] == ("default", "hero")} == expected

    controls = read(PUBLIC / "controlled.json")
    assert controls["methods_quality_variant"] == report["arms"]
    assert set(controls["receipt_sha256"]) == {trial.tag for _, trial in plan.controls()}
    assert controls["identical_per_pose"] == {
        "film_all_methods": True,
        "small_and_low_half_methods": True,
    }
    assert controls["trace"] == {
        "build": digest(PUBLIC / "build.json"),
        "mode": 2,
        "profile": 2,
        "samples": 4,
        "seed": 37,
    }
    assert [(p["scene"], p["name"], p["frame"]) for p in controls["poses"]] == [
        ("hero", "original", 1),
        ("hero", "original", 48),
        ("fill", "edit", 58),
        ("fill", "edit", 69),
    ]
    for pose in controls["poses"]:
        if pose["scene"] == "hero":
            assert pose["size"] == [640, 360]  # No native-size comparison for these controls.
            continue
        assert pose["size"] == [1920, 1080]
        assert pose["png_sha256"] == {
            a: cells[a, "fill", "edit", 37, pose["frame"]][1] for a in plan.ARMS
        }


def test_paired_spatial_scores_and_mandatory_local_gate(report, collect):
    _, cells = collect()
    spatial = report["spatial"]
    prior = read(PRIOR / "quality.json")
    assert report["thresholds"] == prior["settings"]["thresholds"] == screen.score.LIMITS
    assert spatial["controls"] == prior["controls"]
    assert not any(c["references_qualified"] for c in spatial["controls"])
    baseline = spatial["summary"]["default"]
    assert baseline == prior["summary"]["full"]
    reference_poses = prior["results"]["full"]
    assert set(spatial["results"]) == set(spatial["summary"]) == set(plan.ARMS)
    for arm, poses in spatial["results"].items():
        summary = spatial["summary"][arm]
        assert summary == screen.score._pool(poses, baseline)
        assert summary["gates"]["max_temporal_mae"] is None
        assert summary["gates"]["min_block_ssim"] is False
        assert summary["gates"]["max_tile_mae"] is (arm != "linear")
        for pose, control, reference in zip(
            poses, spatial["controls"], reference_poses, strict=True
        ):
            shot, frame = pose["shot"], pose["frame"]
            assert (shot, frame) == (control["shot"], control["frame"])
            for row, base, seed in zip(pose["seeds"], reference["seeds"], plan.SEEDS, strict=True):
                assert (row["run_id"], row["sha256"]) == cells[arm, "hero", shot, seed, frame]
                assert row["seed"] == base["seed"] == seed
                if arm in IDENTICAL:
                    assert row == {**base, "run_id": row["run_id"]}
                assert row["noise_floor"] == control["noise_floor"]
                signed = (row["mse_xa"] + row["mse_xb"]) / 2 - control["noise_floor"]
                assert row["signed_mse"] == pytest.approx(signed, rel=1e-14, abs=0)
                delta = row["vs_full"]
                assert delta["delta"]["signed_mse"] == row["signed_mse"] - base["signed_mse"]
                assert delta["delta"]["recurrent"] == row["recurrent"] - base["recurrent"]
                assert delta["retained"] + delta["wins"] == base["recurrent"]
                assert delta["retained"] + delta["losses"] == row["recurrent"]
                assert 0 <= row["failures_both"] - row["recurrent"] <= control["disagreement"]
                for side in (row["a"], row["b"]):
                    assert side["min_block_ssim"] < 0.92 <= side["ssim"]
                    assert side["gates"]["min_block_ssim"] is False


def test_negative_signed_mse_and_a_repair_that_moves_the_defect(tmp_path, monkeypatch):
    # Three luma blocks. A value of 11 is between controls 10 and 12. Only 6 fails both.
    size = (48, 16)
    monkeypatch.setattr(screen.score, "SHOTS", ("edit",))
    monkeypatch.setattr(screen.score, "PROBES", (1,))
    monkeypatch.setattr(screen.score, "SIZE", size)
    monkeypatch.setattr(screen.score, "COUNT", 3)
    monkeypatch.setattr(screen.quality, "SIZE", size)
    monkeypatch.setattr(screen, "ARMS", ("default", "fast", "detail"))

    def picture(tag, levels):
        path = tmp_path / tag / "frame_0001.png"
        path.parent.mkdir()
        image = Image.new("RGB", size)
        for i, value in enumerate(levels):
            image.paste((value,) * 3, (16 * i, 0, 16 * i + 16, 16))
        image.save(path)
        return path

    refs = picture("a", [10] * 3), picture("b", [12] * 3)
    monkeypatch.setattr(screen.quality, "references", lambda *_: refs)
    cells = {}
    for arm, values in zip(screen.ARMS, ([6, 11, 11], [11] * 3, [11, 6, 11]), strict=True):
        pin = digest(picture(arm, values))
        for seed in plan.SEEDS:
            cells[arm, "hero", "edit", seed, 1] = arm, pin
    summary = screen.stills(tmp_path, tmp_path, cells)["summary"]
    assert summary["fast"]["signed_mse"] == pytest.approx(-1 / 255**2)
    assert summary["fast"]["recurrent"] == 0
    moved = summary["detail"]
    assert moved["recurrent"] == summary["default"]["recurrent"] == 2
    assert moved["vs_full"]["wins"] == moved["vs_full"]["losses"] == 2
    assert moved["gates"]["min_ssim"] and not moved["gates"]["min_block_ssim"]

    # The second seed reuses a cached comparison, but must still match its own file.
    key = "fast", "hero", "edit", 271, 1
    cells[key] = "detail", cells[key][1]
    with pytest.raises(ValueError, match="Changed candidate"):
        screen.stills(tmp_path, tmp_path, cells)


def test_proxy_motion_has_only_adjacent_frames_of_the_same_take(report, collect):
    _, cells = collect()
    proxy = report["relative_to_default"]
    assert report["transitions"] == [list(pair) for pair in PAIRS]
    for arm in plan.ARMS:
        rows = proxy["results"][arm]
        summary = proxy["summary"][arm]
        assert summary == screen.motion_summary(rows)
        assert (summary["frames"], summary["transitions"]) == (54, 24)
        assert summary["same_png"] == (54 if arm in IDENTICAL else 0)
        assert summary["worst"]["min_block_ssim"]["failures"] == 54 - summary["same_png"]
        keys = product(plan.SOURCES, plan.SEEDS, plan.FRAMES)
        for row, ((scene, name), seed, f) in zip(rows, keys, strict=True):
            tag, pin = cells[arm, scene, name, seed, f]
            assert (row["run_id"], row["frame"]) == (tag, f)
            assert row["same_png"] is (pin == cells["default", scene, name, seed, f][1])
            assert (row["temporal_mae"] is not None) == ((f - 1, f) in PAIRS)


def test_signed_residuals_reset_at_gaps(collect, monkeypatch):
    _, cells = collect()
    shifts = dict(zip(plan.FRAMES, [0, -5, 5, 4, -10, 0, 10, -10, 0], strict=True))

    def image(parent, cell, frame):
        value = 100 + frame + (shifts[frame] if cell[0].endswith("-fast") else 0)
        return Image.new("RGB", (16, 16), (value,) * 3)

    monkeypatch.setattr(screen, "_image", image)
    motion = screen.motion(PUBLIC, cells)
    for arm, rows in motion["results"].items():
        expected = {b: abs(shifts[b] - shifts[a]) / 255 if arm == "fast" else 0 for a, b in PAIRS}
        assert [r["temporal_mae"] for r in rows] == [expected.get(f) for f in plan.FRAMES] * 6


@pytest.mark.parametrize("problem", ["missing", "duplicate", "mixed device"])
def test_collection_rejects_corrupt_panel(report, collect, problem):
    writes = report["runs"][-1]["receipt"]["writes"]
    if problem == "missing":
        writes.pop()
    elif problem == "duplicate":
        writes[-1] = writes[0]
    else:
        writes[-1]["worker"]["device"] = "different"
    with pytest.raises(ValueError, match="Repeated frame|Missing or mismatched trial"):
        collect()


def test_incomplete_costs_and_motion_are_not_summarized(report):
    with pytest.raises(ValueError, match="Incomplete timing arm"):
        screen.costs(report["runs"][:-1])
    rows = report["relative_to_default"]["results"]["fast"]
    rows[2]["temporal_mae"] = None
    with pytest.raises(ValueError, match="Incomplete comparisons"):
        screen.motion_summary(rows)
