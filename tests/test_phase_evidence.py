"""Verify archive identity, paired device coverage and all measured control bindings."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from experiments import phase_probe as probe
from experiments import phase_sampler_report as screen

ROOT = Path(__file__).resolve().parents[1] / "evidence/184-phase"


def test_exact_files_and_device_coverage():
    pins = {
        "screen.json": "22138c95d866f8c9b024890b0d83642bb2863d221c2a907ca14b59cf8e1a1d6e",
        "device.json": "0fd8db12f3bf5b271c73a3c9b8c62af7f2f8f61ceb5027553e973bf4b1c3ffeb",
    }
    for name, expected in pins.items():
        assert sha256((ROOT / name).read_bytes()).hexdigest() == expected
    device = json.loads((ROOT / "device.json").read_bytes())
    assert device["pairs_per_policy"] == 273920
    assert device["pairs_sha256"] == probe.EXPECTED
    assert device["joint_quarters_preserved"] and not device["independence_tested"]
    assert device["dispatches"] == 4096
    coverage = device["coverage"]
    assert coverage["quarter"]["adjacent_4x4"] == coverage["joint"]["adjacent_4x4"] == 16256
    assert coverage["joint"]["adjacent_sixteenths"] == 16256
    assert coverage["quarter"]["adjacent_sixteenths"] == 0
    assert coverage["separated"]["full_groups"] == 15360


def test_control_images_recurrence_and_transition_scores():
    study = json.loads((ROOT / "screen.json").read_bytes())
    assert study["speed_credit"] is study["temporal_qualified"] is False
    assert study["protocol_passed"] is None
    assert len(study["runs"]) == 60 and study["retained"]["matched_png"] == 216
    prior = screen.prior()
    screen.verify(study["runs"], prior)
    assert screen.previous._witness(study) == screen.previous._witness(prior)
    assert study["thresholds"] == prior["thresholds"]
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


def test_fast_follows_grouping_on_each_view():
    section = json.loads((ROOT / "screen.json").read_bytes())["spatial"]
    by_arm = {
        arm: [sum(s["recurrent"] for s in p["seeds"]) for p in poses]
        for arm, poses in section["results"].items()
    }
    assert sum(by_arm["joint-fast"]) == 9344
    assert sum(by_arm["quarter-fast"]) == 5773
    assert sum(by_arm["default"]) == 5681
    for arm in ("pixel-fast", "separated-fast", "quarter-fast"):
        assert all(x < y for x, y in zip(by_arm[arm], by_arm["joint-fast"], strict=True))
        assert sum(by_arm["default"]) < sum(by_arm[arm]) < sum(by_arm["fast"])
    assert by_arm["separated-fast"][0] > by_arm["fast"][0]
    assert section["summary"]["quarter-fast"]["worst_recurrent"]["ssim"] < 0.161
