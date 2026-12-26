"""Replay #177 control identities, clocks and local comparisons from public data."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from experiments import strata_probe as probe
from experiments import strata_screen as screen

ROOT = Path(__file__).resolve().parents[1] / "evidence/177-strata"


def test_archive_is_the_independently_verified_projection():
    # Preserve timing-to-frame bindings and the program-to-policy mapping even if
    # someone swaps two whole arms and reproduces every aggregate. Integrity only.
    pins = {
        "screen.json": "0072548a293c0e8f9be0a4fdcb544a294aa0dd41a2f2f70ec297c43d66802acf",
        "device.json": "f5aaf2d958e799e7b9cfa52b4b4f29448b2e3d89cbce93213b62bc272fe9f8ff",
    }
    for path, expected in pins.items():
        assert sha256((ROOT / path).read_bytes()).hexdigest() == expected


def load():
    return json.loads((ROOT / "screen.json").read_text())


def test_device_coverage():
    raw = json.loads((ROOT / "device.json").read_text())
    assert raw["pairs_per_policy"] == sum(w * h * 4 for w, h, _, _ in probe.CASES)
    assert raw["joint_cpu_exact"] and raw["unchanged_exact"] and raw["changed_matches_joint"]
    assert raw["pairs_sha256"]["joint"] == probe.EXPECTED_JOINT
    assert raw["dispatches"] == 2048 and raw["full_tiles"] == 16256
    assert raw["edge_tiles"] == 1792
    low, high = raw["joint_min_max_q24"]
    assert 0 <= low < high < 2**24


def test_paired_replay():
    study = load()
    assert study["schema"] == "strata-screen/1"
    assert study["speed_credit"] is study["temporal_qualified"] is False
    assert study["protocol_passed"] is None
    prior = screen._prior()
    screen.check_reconstruction(study["runs"], prior)
    assert study["reconstruction"]["matched_png"] == 108
    assert study["thresholds"] == prior["thresholds"]
    assert screen._witness(study) == screen._witness(prior)
    assert len(study["runs"]) == 48
    costs = screen.costs(study["runs"])
    for arm, clocks in study["costs"].items():
        assert clocks["frames"] == 54 and clocks["post_first"] == 48
        for k, v in clocks.items():
            assert costs[arm][k] == pytest.approx(v)

    proxy = study["relative_to_default"]
    spatial = study["spatial"]
    for arm in screen.ARMS:
        stats = screen.motion_summary(proxy["results"][arm])
        assert stats["frames"] == 54 and stats["transitions"] == 24
        assert stats["same_png"] == (54 if arm == "default" else 0)
        assert stats["worst"]["min_block_ssim"]["failures"] == (0 if arm == "default" else 54)
        assert stats["worst"]["max_temporal_mae"]["failures"] == 0
        for field, item in stats["worst"].items():
            stored = proxy["summary"][arm]["worst"][field]
            for k, v in item.items():
                assert v == (pytest.approx(stored[k]) if isinstance(v, float) else stored[k])
        rows = spatial["results"][arm]
        assert len(rows) == 6
        observed = sum(seed["recurrent"] for p in rows for seed in p["seeds"])
        summary = spatial["summary"][arm]
        assert observed == summary["recurrent"]
        assert sum(p["recurrent_intersection"] for p in rows) == summary["recurrent_intersection"]
        assert summary["gates"]["min_block_ssim"] is False
        change = summary["vs_full"]
        assert observed == 5681 + change["losses"] - change["wins"]


def test_quality_and_work_move_in_different_directions():
    report = load()
    stats = report["spatial"]
    counts = {}
    for arm in screen.ARMS:
        counts[arm] = [sum(s["recurrent"] for s in p["seeds"]) for p in stats["results"][arm]]
    assert counts["default"] == [756, 900, 943, 898, 1034, 1150]
    assert counts["joint"] == [710, 843, 865, 864, 931, 1081]
    assert sum(counts["joint-fast"]) == 9344
    assert sum(counts["fast"]) == 6104
    times = report["costs"]
    assert times["default"]["batch_wall_per_frame_s"] < times["joint"]["batch_wall_per_frame_s"]
    assert stats["summary"]["joint"]["worst_recurrent"]["ssim"] < 0.30
